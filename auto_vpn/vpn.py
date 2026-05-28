import logging
import os
import signal
import subprocess
import threading
import time
from pathlib import Path

from auto_vpn.config import OPENCONNECT_BIN, PID_FILE, VPN_CONNECT_TIMEOUT_SEC
from auto_vpn.settings import Settings, openconnect_args

log = logging.getLogger(__name__)

_process: subprocess.Popen[str] | None = None
_log_thread: threading.Thread | None = None
_connecting_since: float | None = None
SETUP_GRACE_SEC = 30


def in_setup_grace() -> bool:
    if _connecting_since is None:
        return False
    return time.monotonic() - _connecting_since < SETUP_GRACE_SEC


def _vpn_interface_candidates() -> list[str]:
    names: list[str] = []
    net_path = Path("/sys/class/net")
    if not net_path.is_dir():
        return names
    for entry in net_path.iterdir():
        name = entry.name
        if name.startswith("tun") or name.startswith("vpns"):
            names.append(name)
    return sorted(names)


def vpn_interface_name() -> str | None:
    ifaces = _vpn_interface_candidates()
    return ifaces[0] if ifaces else None


def is_running() -> bool:
    global _process
    if _process is not None and _process.poll() is None:
        return True
    if PID_FILE.is_file():
        try:
            pid = int(PID_FILE.read_text(encoding="utf-8").strip())
        except ValueError:
            return False
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    return False


def _stream_output(proc: subprocess.Popen[str]) -> None:
    if proc.stdout is None:
        return
    for line in proc.stdout:
        log.info("openconnect: %s", line.rstrip())


def _write_pid(pid: int) -> None:
    PID_FILE.parent.mkdir(parents=True, exist_ok=True)
    PID_FILE.write_text(f"{pid}\n", encoding="utf-8")


def _clear_pid() -> None:
    try:
        PID_FILE.unlink(missing_ok=True)
    except OSError:
        pass


def start(settings: Settings) -> bool:
    global _process, _log_thread, _connecting_since
    _connecting_since = time.monotonic()
    if is_running():
        log.debug("openconnect already running")
        return vpn_interface_name() is not None

    cmd = [
        OPENCONNECT_BIN,
        settings.vpn_server,
        *openconnect_args(settings.vpn_user),
    ]
    log.info("Starting openconnect to %s as %s", settings.vpn_server, settings.vpn_user)
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    assert proc.stdin is not None
    proc.stdin.write(settings.vpn_password + "\n")
    proc.stdin.close()

    _process = proc
    _write_pid(proc.pid)
    _log_thread = threading.Thread(target=_stream_output, args=(proc,), daemon=True)
    _log_thread.start()

    deadline = time.monotonic() + VPN_CONNECT_TIMEOUT_SEC
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            log.error("openconnect exited early with code %s", proc.returncode)
            _process = None
            _clear_pid()
            return False
        if vpn_interface_name() is not None:
            log.info("VPN interface up: %s", vpn_interface_name())
            _connecting_since = None
            return True
        time.sleep(1)

    log.error("Timed out waiting for VPN interface")
    stop()
    return False


def stop() -> None:
    global _process, _log_thread, _connecting_since
    _connecting_since = None
    pid: int | None = None
    if _process is not None and _process.poll() is None:
        pid = _process.pid
    elif PID_FILE.is_file():
        try:
            pid = int(PID_FILE.read_text(encoding="utf-8").strip())
        except ValueError:
            pid = None

    if pid is not None:
        log.info("Stopping openconnect (pid %s)", pid)
        try:
            os.killpg(pid, signal.SIGINT)
        except ProcessLookupError:
            try:
                os.kill(pid, signal.SIGINT)
            except ProcessLookupError:
                pass
        except OSError as exc:
            log.warning("Could not signal openconnect: %s", exc)

    if _process is not None:
        try:
            _process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(_process.pid, signal.SIGKILL)
            except OSError:
                pass
        _process = None

    _log_thread = None
    _clear_pid()
