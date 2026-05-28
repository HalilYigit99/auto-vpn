import logging
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT_ROOT / ".env"


@dataclass(frozen=True)
class Settings:
    vpn_server: str
    vpn_user: str
    vpn_password: str


def _missing_keys() -> list[str]:
    required = ("VPN_SERVER", "VPN_USER", "VPN_PASSWORD")
    return [key for key in required if not os.environ.get(key, "").strip()]


@lru_cache(maxsize=1)
def load_settings() -> Settings:
    if not ENV_FILE.is_file():
        raise FileNotFoundError(f"Environment file missing: {ENV_FILE}")

    mode = ENV_FILE.stat().st_mode & 0o777
    if mode & 0o077:
        log.warning(".env is readable by group/others (mode %03o); use chmod 600", mode)

    load_dotenv(ENV_FILE, override=True)

    missing = _missing_keys()
    if missing:
        raise ValueError(
            f"Missing or empty in {ENV_FILE}: {', '.join(missing)}. "
            "Copy .env.example and set VPN_PASSWORD."
        )

    return Settings(
        vpn_server=os.environ["VPN_SERVER"].strip(),
        vpn_user=os.environ["VPN_USER"].strip(),
        vpn_password=os.environ["VPN_PASSWORD"].strip(),
    )


def openconnect_args(user: str) -> list[str]:
    return [
        "--protocol=gp",
        f"--user={user}",
        "--passwd-on-stdin",
        "--no-dtls",
        "--mtu",
        "1200",
        "--force-dpd=20",
        "--timestamp",
    ]
