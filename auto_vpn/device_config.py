"""Load machine-specific settings from device.conf in project root."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEVICE_CONF = PROJECT_ROOT / "device.conf"
DEVICE_CONF_EXAMPLE = PROJECT_ROOT / "device.conf.example"

_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")


@dataclass(frozen=True)
class DeviceConfig:
    target_ssid: str
    wlan_interface: str
    eth_interface: str
    timezone: str
    gateway_ipv4: str


def _parse_device_conf(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line_no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError(f"{path}:{line_no}: expected KEY=value")
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not _KEY_RE.match(key):
            raise ValueError(f"{path}:{line_no}: invalid key {key!r}")
        if not value:
            raise ValueError(f"{path}:{line_no}: empty value for {key}")
        values[key] = value
    return values


def _build(values: dict[str, str]) -> DeviceConfig:
    required = (
        "TARGET_SSID",
        "WLAN_INTERFACE",
        "ETH_INTERFACE",
        "TIMEZONE",
        "GATEWAY_IPV4",
    )
    missing = [key for key in required if key not in values]
    if missing:
        raise ValueError(f"{DEVICE_CONF}: missing keys: {', '.join(missing)}")

    gateway = values["GATEWAY_IPV4"]
    if gateway.count(".") != 3:
        raise ValueError(f"{DEVICE_CONF}: GATEWAY_IPV4 must be an IPv4 address, got {gateway!r}")

    return DeviceConfig(
        target_ssid=values["TARGET_SSID"],
        wlan_interface=values["WLAN_INTERFACE"],
        eth_interface=values["ETH_INTERFACE"],
        timezone=values["TIMEZONE"],
        gateway_ipv4=gateway,
    )


@lru_cache(maxsize=1)
def load_device_config() -> DeviceConfig:
    if not DEVICE_CONF.is_file():
        raise FileNotFoundError(
            f"{DEVICE_CONF} not found. Copy {DEVICE_CONF_EXAMPLE.name} to device.conf "
            "or run: sudo ./install.sh"
        )
    return _build(_parse_device_conf(DEVICE_CONF))


def write_device_conf(
    *,
    target_ssid: str,
    wlan_interface: str,
    eth_interface: str,
    timezone: str,
    gateway_ipv4: str,
    path: Path | None = None,
) -> Path:
    dest = path or DEVICE_CONF
    body = (
        "# auto-vpn cihaz ayarları (install.sh tarafından oluşturulur)\n"
        f"TARGET_SSID={target_ssid}\n"
        f"WLAN_INTERFACE={wlan_interface}\n"
        f"ETH_INTERFACE={eth_interface}\n"
        f"TIMEZONE={timezone}\n"
        f"GATEWAY_IPV4={gateway_ipv4}\n"
    )
    dest.write_text(body, encoding="utf-8")
    dest.chmod(0o644)
    load_device_config.cache_clear()
    log.info("Wrote %s", dest)
    return dest
