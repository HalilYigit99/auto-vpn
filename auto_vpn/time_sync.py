import email.utils
import logging
import subprocess
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from auto_vpn.config import (
    TIME_SYNC_ATTEMPTS_PER_SOURCE,
    TIME_SYNC_CURL_TIMEOUT_SEC,
    TIME_SYNC_RETRY_DELAY_SEC,
    TIME_SYNC_SOURCES,
    TIMEZONE,
    WLAN_INTERFACE,
)

log = logging.getLogger(__name__)


def _parse_date_header(headers: str) -> datetime | None:
    for line in headers.splitlines():
        if line.lower().startswith("date:"):
            try:
                return email.utils.parsedate_to_datetime(line[5:].strip())
            except (TypeError, ValueError) as exc:
                log.debug("bad Date header %r: %s", line, exc)
    return None


def _fetch_date(url: str, insecure: bool) -> datetime | None:
    cmd = [
        "curl",
        "-sI",
        "-L",
        "--max-time",
        str(TIME_SYNC_CURL_TIMEOUT_SEC),
        "--interface",
        WLAN_INTERFACE,
    ]
    if insecure:
        cmd.append("-k")
    cmd.append(url)
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=TIME_SYNC_CURL_TIMEOUT_SEC + 5)
    except (subprocess.TimeoutExpired, OSError) as exc:
        log.debug("curl %s failed: %s", url, exc)
        return None
    if result.returncode != 0:
        log.debug("curl %s exit %s: %s", url, result.returncode, result.stderr.strip())
        return None
    return _parse_date_header(result.stdout)


def _apply_system_time(remote: datetime) -> None:
    if remote.tzinfo is None:
        remote = remote.replace(tzinfo=timezone.utc)
    local = remote.astimezone(ZoneInfo(TIMEZONE))
    local_str = local.strftime("%Y-%m-%d %H:%M:%S")

    subprocess.run(["timedatectl", "set-ntp", "false"], check=True, capture_output=True, text=True)
    subprocess.run(
        ["timedatectl", "set-time", local_str],
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(["hwclock", "-w"], capture_output=True, text=False)
    log.info("System clock set to %s %s (from HTTP Date)", local_str, TIMEZONE)


def sync_time_from_gsb_wifi() -> bool:
    """Set system time from HTTP Date on GSB-accessible hosts (wlan0). Always runs when called."""
    log.info("Syncing clock from GSB WiFi HTTP Date (service startup)")

    for url, insecure in TIME_SYNC_SOURCES:
        for attempt in range(1, TIME_SYNC_ATTEMPTS_PER_SOURCE + 1):
            remote = _fetch_date(url, insecure)
            if remote is None:
                log.warning(
                    "No Date header from %s (attempt %s/%s)",
                    url,
                    attempt,
                    TIME_SYNC_ATTEMPTS_PER_SOURCE,
                )
                if attempt < TIME_SYNC_ATTEMPTS_PER_SOURCE:
                    time.sleep(TIME_SYNC_RETRY_DELAY_SEC)
                continue
            try:
                _apply_system_time(remote)
                return True
            except subprocess.CalledProcessError as exc:
                log.error("Failed to set system time from %s: %s", url, exc.stderr or exc)
                break

    return False
