import logging
import sys
import time

from auto_vpn import config
from auto_vpn import gateway
from auto_vpn.health import vpn_has_egress, vpn_is_healthy, wifi_on_gsb_ready
from auto_vpn.settings import load_settings
from auto_vpn.tailscale import restart_tailscale
from auto_vpn import time_sync
from auto_vpn import vpn
from auto_vpn import wifi
from auto_vpn.vpn import vpn_interface_name

log = logging.getLogger(__name__)


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )


def _on_vpn_session_active() -> None:
    tun = vpn_interface_name() or "tun0"
    restart_tailscale()
    gateway.enable(tun)


def _teardown_vpn() -> None:
    vpn.stop()
    gateway.disable()


def run() -> None:
    settings = load_settings()
    last_connect_attempt = 0.0
    vpn_session_active = False
    time_synced_this_run = False

    log.info(
        "auto-vpn watcher started (SSID=%s, server=%s, user=%s, retry=%ss)",
        config.TARGET_SSID,
        settings.vpn_server,
        settings.vpn_user,
        config.VPN_RETRY_SEC,
    )
    gateway.disable()

    while True:
        try:
            if not wifi.on_target_wifi():
                if vpn.is_running() or gateway.is_enabled():
                    log.info("Left %s — stopping VPN and eth0 gateway", config.TARGET_SSID)
                _teardown_vpn()
                vpn_session_active = False
                time.sleep(config.CHECK_INTERVAL_SEC)
                continue

            if vpn.is_running():
                if vpn_session_active or vpn_is_healthy():
                    if not vpn_session_active:
                        vpn_session_active = True
                        log.info("VPN session established")
                        _on_vpn_session_active()
                    else:
                        gateway.ensure(vpn_interface_name() or "tun0")
                    time.sleep(config.CHECK_INTERVAL_SEC)
                    continue

            if not wifi_on_gsb_ready():
                log.warning("On %s but GSB WiFi not reachable on %s — waiting", config.TARGET_SSID, config.WLAN_INTERFACE)
                time.sleep(config.CHECK_INTERVAL_SEC)
                continue

            if not time_synced_this_run:
                if time_sync.sync_time_from_gsb_wifi():
                    time_synced_this_run = True
                else:
                    log.warning("Clock sync failed — will retry before VPN")
                    time.sleep(config.CHECK_INTERVAL_SEC)
                    continue

            if vpn.is_running() and not vpn_is_healthy():
                if vpn.in_setup_grace() or vpn_session_active:
                    time.sleep(config.CHECK_INTERVAL_SEC)
                    continue
                log.warning("VPN up but unhealthy — restarting")
                _teardown_vpn()
                vpn_session_active = False
                last_connect_attempt = time.monotonic()

            now = time.monotonic()
            since_attempt = now - last_connect_attempt
            if since_attempt < config.VPN_RETRY_SEC:
                time.sleep(min(config.CHECK_INTERVAL_SEC, config.VPN_RETRY_SEC - since_attempt))
                continue

            last_connect_attempt = now
            log.info("Connecting VPN (retry interval %ss)", config.VPN_RETRY_SEC)
            if vpn.start(settings):
                time.sleep(config.VPN_HEALTH_SETTLE_SEC)
                if vpn.is_running() and vpn_is_healthy():
                    vpn_session_active = True
                    log.info("VPN session established")
                    if vpn_has_egress():
                        log.info("VPN egress OK (tun0 -> internet)")
                    else:
                        log.warning("VPN up but egress probe failed — eth0 NAT may still work for routed traffic")
                    _on_vpn_session_active()
                else:
                    log.warning("VPN process exited or tun0 not ready — will retry")
                    _teardown_vpn()
                    vpn_session_active = False
            else:
                vpn_session_active = False

        except Exception:
            log.exception("Watcher loop error")
            _teardown_vpn()
            vpn_session_active = False

        time.sleep(config.CHECK_INTERVAL_SEC)


def main() -> None:
    _setup_logging()
    run()


if __name__ == "__main__":
    main()
