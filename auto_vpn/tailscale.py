import logging
import subprocess

from auto_vpn.config import TAILSCALE_UNIT

log = logging.getLogger(__name__)


def restart_tailscale() -> None:
    log.info("Restarting %s after VPN connect", TAILSCALE_UNIT)
    result = subprocess.run(
        ["systemctl", "restart", TAILSCALE_UNIT],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode != 0:
        log.error(
            "tailscale restart failed (exit %s): %s",
            result.returncode,
            result.stderr.strip() or result.stdout.strip(),
        )
        return
    log.info("Tailscale restarted successfully")
