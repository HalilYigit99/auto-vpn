import logging
import subprocess

from auto_vpn.config import TARGET_SSID, WLAN_INTERFACE

log = logging.getLogger(__name__)


def _wpa_status() -> dict[str, str]:
    result = subprocess.run(
        ["wpa_cli", "-i", WLAN_INTERFACE, "status"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if result.returncode != 0:
        log.warning("wpa_cli failed: %s", result.stderr.strip() or result.stdout)
        return {}
    status: dict[str, str] = {}
    for line in result.stdout.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            status[key] = value
    return status


def interface_is_up() -> bool:
    operstate = f"/sys/class/net/{WLAN_INTERFACE}/operstate"
    try:
        with open(operstate, encoding="utf-8") as fh:
            return fh.read().strip() == "up"
    except OSError:
        return False


def on_target_wifi() -> bool:
    if not interface_is_up():
        return False
    status = _wpa_status()
    if status.get("wpa_state") != "COMPLETED":
        return False
    return status.get("ssid") == TARGET_SSID
