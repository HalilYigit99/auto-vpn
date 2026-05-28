import logging
import os
import subprocess
import tempfile
from pathlib import Path

from auto_vpn.config import (
    DRACUT_DEFAULT_MASK,
    ETH_INTERFACE,
    GATEWAY_IPV4,
    GATEWAY_NETWORK_DROPIN,
    GATEWAY_STATE_FILE,
    LEGACY_GATEWAY_DROPIN,
    NETPLAN_ETH0_MASK,
)

log = logging.getLogger(__name__)

# Eski kurulumlardan kalan dosya adları
_LEGACY_DROPINS = (
    Path(f"/etc/systemd/network/15-auto-vpn-{ETH_INTERFACE}.network"),
    Path("/etc/systemd/network/15-auto-vpn-eth0.network"),
    Path("/run/systemd/network/99-auto-vpn-eth0.network"),
)
_LEGACY_NETPLAN_MASK = Path("/etc/systemd/network/10-netplan-eth0.network")


def is_enabled() -> bool:
    return GATEWAY_STATE_FILE.is_file()


def _run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    log.debug("run: %s", " ".join(cmd))
    return subprocess.run(cmd, capture_output=True, text=True, check=check, timeout=60)


def _remove_legacy_dropins() -> None:
    paths = {LEGACY_GATEWAY_DROPIN, *_LEGACY_DROPINS}
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            log.warning("Could not remove %s: %s", path, exc)


def _mask_netplan_eth() -> None:
    NETPLAN_ETH0_MASK.parent.mkdir(parents=True, exist_ok=True)
    if NETPLAN_ETH0_MASK.is_symlink() and os.readlink(NETPLAN_ETH0_MASK) == "/dev/null":
        return
    if NETPLAN_ETH0_MASK.exists() and not NETPLAN_ETH0_MASK.is_symlink():
        log.warning(
            "%s exists and is not our mask — leaving it untouched",
            NETPLAN_ETH0_MASK,
        )
        return
    NETPLAN_ETH0_MASK.symlink_to("/dev/null")
    log.info("Masked netplan profile: %s -> /dev/null", NETPLAN_ETH0_MASK)


def _unmask_netplan_eth() -> None:
    for path in (NETPLAN_ETH0_MASK, _LEGACY_NETPLAN_MASK):
        if not path.is_symlink():
            continue
        if os.readlink(path) != "/dev/null":
            log.warning("Not removing %s (unexpected symlink target)", path)
            continue
        path.unlink(missing_ok=True)
        log.info("Restored netplan profile (removed mask %s)", path)


def _mask_dracut_default() -> None:
    DRACUT_DEFAULT_MASK.parent.mkdir(parents=True, exist_ok=True)
    if DRACUT_DEFAULT_MASK.is_symlink() and os.readlink(DRACUT_DEFAULT_MASK) == "/dev/null":
        return
    if DRACUT_DEFAULT_MASK.exists() and not DRACUT_DEFAULT_MASK.is_symlink():
        log.warning("%s exists and is not our mask — leaving untouched", DRACUT_DEFAULT_MASK)
        return
    DRACUT_DEFAULT_MASK.symlink_to("/dev/null")
    log.info("Masked dracut default profile: %s -> /dev/null", DRACUT_DEFAULT_MASK)


def _unmask_dracut_default() -> None:
    if not DRACUT_DEFAULT_MASK.is_symlink():
        return
    if os.readlink(DRACUT_DEFAULT_MASK) != "/dev/null":
        log.warning("Not removing %s (unexpected symlink target)", DRACUT_DEFAULT_MASK)
        return
    DRACUT_DEFAULT_MASK.unlink(missing_ok=True)
    log.info("Restored dracut default profile (removed mask %s)", DRACUT_DEFAULT_MASK)


def _gateway_dropin_content() -> str:
    return f"""# auto-vpn gateway ({ETH_INTERFACE})
[Match]
Name={ETH_INTERFACE}

[Network]
Address={GATEWAY_IPV4}/24
IPv4Forwarding=yes
DHCPServer=yes

[DHCPServer]
PoolOffset=100
PoolSize=100
EmitDNS=yes
DNS=8.8.8.8
"""


def _write_gateway_dropin() -> None:
    GATEWAY_NETWORK_DROPIN.parent.mkdir(parents=True, exist_ok=True)
    GATEWAY_NETWORK_DROPIN.write_text(_gateway_dropin_content(), encoding="utf-8")
    GATEWAY_NETWORK_DROPIN.chmod(0o644)
    log.info("LAN profile: gateway -> %s", GATEWAY_NETWORK_DROPIN)
    _remove_legacy_dropins()


def _nft_rules(tun_iface: str) -> str:
    return f"""# NAT and forward: {ETH_INTERFACE} LAN -> {tun_iface} (VPN WAN)
table inet auto_vpn {{
	chain forward {{
		type filter hook forward priority filter; policy drop;
		iifname "{ETH_INTERFACE}" oifname "{tun_iface}" accept
		iifname "{tun_iface}" oifname "{ETH_INTERFACE}" ct state established,related accept
	}}

	chain postrouting {{
		type nat hook postrouting priority srcnat; policy accept;
		oifname "{tun_iface}" masquerade
	}}
}}
"""


def _apply_nft(tun_iface: str) -> None:
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        suffix=".nft",
        delete=False,
    ) as tmp:
        tmp.write(_nft_rules(tun_iface))
        tmp_path = tmp.name
    try:
        _run(["nft", "-f", tmp_path], check=True)
    finally:
        Path(tmp_path).unlink(missing_ok=True)


def _reconfigure_eth() -> None:
    _run(["networkctl", "reload"])
    result = _run(["networkctl", "reconfigure", ETH_INTERFACE], check=False)
    if result.returncode != 0:
        log.warning("networkctl reconfigure %s: %s", ETH_INTERFACE, result.stderr.strip())


def _active_network_file() -> str | None:
    result = _run(["networkctl", "status", ETH_INTERFACE], check=False)
    for line in result.stdout.splitlines():
        if "Network File:" in line:
            return line.split("Network File:", 1)[1].strip()
    return None


def _has_gateway_address() -> bool:
    result = _run(["ip", "-4", "addr", "show", ETH_INTERFACE], check=False)
    return f"inet {GATEWAY_IPV4}/" in result.stdout


def _gateway_network_applied() -> bool:
    active = _active_network_file()
    expected = str(GATEWAY_NETWORK_DROPIN)
    if active != expected:
        log.warning("%s network file is %s (expected %s)", ETH_INTERFACE, active, expected)
        return False
    if not _has_gateway_address():
        log.warning("%s does not have %s/24 yet", ETH_INTERFACE, GATEWAY_IPV4)
        return False
    return True


def _set_forwarding(enabled: bool) -> None:
    value = "1" if enabled else "0"
    Path("/proc/sys/net/ipv4/ip_forward").write_text(f"{value}\n", encoding="utf-8")


def _ufw_active() -> bool:
    result = _run(["ufw", "status"], check=False)
    return result.returncode == 0 and "Status: active" in result.stdout


def _ufw_route_allow(in_iface: str, out_iface: str) -> None:
    _run(
        ["ufw", "route", "delete", "allow", "in", "on", in_iface, "out", "on", out_iface],
        check=False,
    )
    result = _run(
        ["ufw", "route", "allow", "in", "on", in_iface, "out", "on", out_iface],
        check=False,
    )
    if result.returncode != 0:
        log.warning(
            "ufw route allow in on %s out on %s failed: %s",
            in_iface,
            out_iface,
            result.stderr.strip() or result.stdout.strip(),
        )


def _ufw_enable_routing(tun_iface: str) -> None:
    if not _ufw_active():
        return
    _ufw_route_allow(ETH_INTERFACE, tun_iface)
    _ufw_route_allow(tun_iface, ETH_INTERFACE)
    log.info("UFW route allow: %s <-> %s", ETH_INTERFACE, tun_iface)


def _ufw_route_delete(in_iface: str, out_iface: str) -> None:
    _run(
        ["ufw", "route", "delete", "allow", "in", "on", in_iface, "out", "on", out_iface],
        check=False,
    )


def _ufw_disable_routing(tun_iface: str) -> None:
    if not _ufw_active():
        return
    _ufw_route_delete(ETH_INTERFACE, tun_iface)
    _ufw_route_delete(tun_iface, ETH_INTERFACE)
    log.info("UFW route rules removed for %s <-> %s", ETH_INTERFACE, tun_iface)


def enable(tun_iface: str = "tun0") -> None:
    if is_enabled() and _gateway_network_applied():
        _ufw_enable_routing(tun_iface)
        log.debug("LAN gateway already enabled and configured")
        return

    if is_enabled():
        log.info("Gateway state present but network not applied — reconfiguring")

    log.info("Enabling LAN gateway on %s -> %s (VPN)", ETH_INTERFACE, tun_iface)
    _set_forwarding(True)
    _mask_netplan_eth()
    _mask_dracut_default()
    _write_gateway_dropin()
    _reconfigure_eth()
    _apply_nft(tun_iface)
    _ufw_enable_routing(tun_iface)

    GATEWAY_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    GATEWAY_STATE_FILE.write_text(f"tun={tun_iface}\n", encoding="utf-8")

    if _gateway_network_applied():
        log.info("LAN gateway active (%s/24, DHCP .100-.199)", GATEWAY_IPV4)
    else:
        log.error(
            "Gateway state written but networkd did not apply %s — check: networkctl status %s",
            GATEWAY_NETWORK_DROPIN,
            ETH_INTERFACE,
        )


def disable() -> None:
    legacy_present = any(p.is_file() or p.is_symlink() for p in _LEGACY_DROPINS)
    if (
        not is_enabled()
        and not GATEWAY_NETWORK_DROPIN.is_file()
        and not NETPLAN_ETH0_MASK.is_symlink()
        and not legacy_present
    ):
        _remove_legacy_dropins()
        return

    log.info("Disabling LAN gateway — restoring DHCP client on %s", ETH_INTERFACE)
    tun_iface = "tun0"
    if GATEWAY_STATE_FILE.is_file():
        for line in GATEWAY_STATE_FILE.read_text(encoding="utf-8").splitlines():
            if line.startswith("tun="):
                tun_iface = line.split("=", 1)[1].strip() or tun_iface
                break
    _ufw_disable_routing(tun_iface)
    _run(["nft", "delete", "table", "inet", "auto_vpn"], check=False)

    try:
        GATEWAY_NETWORK_DROPIN.unlink(missing_ok=True)
    except OSError as exc:
        log.warning("Could not remove %s: %s", GATEWAY_NETWORK_DROPIN, exc)
    for path in _LEGACY_DROPINS:
        path.unlink(missing_ok=True)
    _unmask_netplan_eth()
    _unmask_dracut_default()
    _remove_legacy_dropins()
    _reconfigure_eth()
    _set_forwarding(False)

    try:
        GATEWAY_STATE_FILE.unlink(missing_ok=True)
    except OSError:
        pass

    log.info("DHCP client mode restored on %s", ETH_INTERFACE)


def ensure(tun_iface: str = "tun0") -> None:
    """Re-apply LAN gateway if VPN is up but networkd profile drifted."""
    if not is_enabled():
        return
    if _gateway_network_applied():
        _ufw_enable_routing(tun_iface)
        return
    log.warning("LAN gateway state set but %s not configured — reapplying", ETH_INTERFACE)
    enable(tun_iface)


def _needs_boot_cleanup() -> bool:
    if GATEWAY_STATE_FILE.is_file():
        return True
    if GATEWAY_NETWORK_DROPIN.is_file() or NETPLAN_ETH0_MASK.is_symlink():
        return True
    if DRACUT_DEFAULT_MASK.is_symlink():
        return True
    return any(p.is_file() or p.is_symlink() for p in (*_LEGACY_DROPINS, _LEGACY_NETPLAN_MASK))


def boot_cleanup() -> None:
    """Reset LAN gateway after unclean shutdown; idempotent, safe on every boot."""
    if not _needs_boot_cleanup():
        log.debug("Boot cleanup: nothing to do")
        return
    log.info("Boot cleanup: removing gateway leftovers on %s", ETH_INTERFACE)
    disable()


def _main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    boot_cleanup()


if __name__ == "__main__":
    _main()
