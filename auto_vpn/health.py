import logging
import subprocess

from auto_vpn.config import (
    GSB_WIFI_PROBE_URLS,
    HTTP_TIMEOUT_SEC,
    VPN_EGRESS_PROBE_URL,
    VPN_TUN_PREFIX,
    WLAN_INTERFACE,
)
from auto_vpn import vpn
from auto_vpn.vpn import vpn_interface_name

log = logging.getLogger(__name__)


def _http_reachable(url: str, interface: str | None, insecure: bool = False) -> bool:
    cmd = [
        "curl",
        "-s",
        "-o",
        "/dev/null",
        "-w",
        "%{http_code}",
        "--max-time",
        str(HTTP_TIMEOUT_SEC),
    ]
    if interface:
        cmd.extend(["--interface", interface])
    if insecure:
        cmd.append("-k")
    cmd.append(url)
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=HTTP_TIMEOUT_SEC + 5,
        )
        if result.returncode != 0:
            log.debug("curl %s via %s failed: %s", url, interface, result.stderr.strip())
            return False
        code = result.stdout.strip()
        if not code.isdigit():
            return False
        return int(code) < 500
    except (subprocess.TimeoutExpired, OSError) as exc:
        log.debug("http probe failed: %s", exc)
        return False


def _interface_ipv4(iface: str) -> str | None:
    try:
        result = subprocess.run(
            ["ip", "-4", "addr", "show", iface],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode != 0:
            return None
        for line in result.stdout.splitlines():
            line = line.strip()
            if line.startswith("inet "):
                return line.split()[1].split("/")[0]
    except (subprocess.TimeoutExpired, OSError):
        return None
    return None


def wifi_on_gsb_ready() -> bool:
    """GSBWIFI has no general internet; portal reachability on wlan0 is enough."""
    for url, insecure in GSB_WIFI_PROBE_URLS:
        if _http_reachable(url, WLAN_INTERFACE, insecure):
            return True
    return False


def vpn_has_egress() -> bool:
    iface = vpn_interface_name() or "tun0"
    return _http_reachable(VPN_EGRESS_PROBE_URL, iface, insecure=True)


def vpn_is_healthy() -> bool:
    if vpn.in_setup_grace() and vpn.is_running():
        return True
    if not vpn.is_running():
        return False
    iface = vpn_interface_name()
    if not iface:
        return False
    addr = _interface_ipv4(iface)
    if not addr:
        log.debug("VPN interface %s has no IPv4 yet", iface)
        return False
    if addr.startswith(VPN_TUN_PREFIX):
        return True
    log.warning("VPN address %s on %s (expected %s*)", addr, iface, VPN_TUN_PREFIX)
    return True
