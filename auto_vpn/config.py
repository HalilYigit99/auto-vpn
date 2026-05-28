from pathlib import Path

from auto_vpn.device_config import load_device_config

PROJECT_ROOT = Path(__file__).resolve().parent.parent

_device = load_device_config()

TARGET_SSID = _device.target_ssid
WLAN_INTERFACE = _device.wlan_interface
ETH_INTERFACE = _device.eth_interface
TIMEZONE = _device.timezone
GATEWAY_IPV4 = _device.gateway_ipv4

# eth0: VPN on -> LAN gateway; VPN off -> DHCP client (home router)
GATEWAY_STATE_FILE = Path("/run/auto-vpn/eth-gateway")
# zzzz-* sorts after 10-netplan and 15-auto-vpn; beats /run/zzzz-dracut-default.network
GATEWAY_NETWORK_DROPIN = Path(f"/etc/systemd/network/zzzz-z-auto-vpn-{ETH_INTERFACE}.network")
NETPLAN_ETH0_MASK = Path(f"/etc/systemd/network/10-netplan-{ETH_INTERFACE}.network")
DRACUT_DEFAULT_MASK = Path("/etc/systemd/network/zzzz-dracut-default.network")
LEGACY_GATEWAY_DROPIN = Path(f"/run/systemd/network/99-auto-vpn-{ETH_INTERFACE}.network")

OPENCONNECT_BIN = "/usr/sbin/openconnect"
PID_FILE = Path("/run/auto-vpn/openconnect.pid")

CHECK_INTERVAL_SEC = 15
VPN_RETRY_SEC = 30
VPN_CONNECT_TIMEOUT_SEC = 90

GSB_WIFI_PROBE_URLS: list[tuple[str, bool]] = [
    ("http://wifi.gsb.gov.tr", False),
    ("https://wifi.gsb.gov.tr", True),
]
VPN_EGRESS_PROBE_URL = "https://example.com"
HTTP_TIMEOUT_SEC = 5

VPN_TUN_PREFIX = "10.200."
VPN_HEALTH_SETTLE_SEC = 3

TIME_SYNC_SOURCES: list[tuple[str, bool]] = [
    ("http://wifi.gsb.gov.tr", False),
    ("https://wifi.gsb.gov.tr", True),
    ("http://amasya.edu.tr", False),
    ("https://amasya.edu.tr", True),
]
TIME_SYNC_CURL_TIMEOUT_SEC = 12
TIME_SYNC_ATTEMPTS_PER_SOURCE = 2
TIME_SYNC_RETRY_DELAY_SEC = 3

TAILSCALE_UNIT = "tailscaled.service"
