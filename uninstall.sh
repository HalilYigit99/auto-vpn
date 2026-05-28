#!/usr/bin/env bash
# auto-vpn systemd kurulumunu kaldırır. Proje, .env ve .venv kalır.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
UNIT_DST="/etc/systemd/system/auto-vpn.service"
CLEANUP_DST="/etc/systemd/system/auto-vpn-eth0-cleanup.service"
DEVICE_CONF="$ROOT/device.conf"

_read_conf() {
  local key="$1" default="${2:-eth0}"
  if [[ -f "$DEVICE_CONF" ]] && grep -q "^${key}=" "$DEVICE_CONF"; then
    grep "^${key}=" "$DEVICE_CONF" | cut -d= -f2-
  else
    echo "$default"
  fi
}

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Kök olarak çalıştırın: sudo $0" >&2
  exit 1
fi

ETH_IF="$(_read_conf ETH_INTERFACE eth0)"

echo "==> Pilot ve watcher durduruluyor"

if [[ -x "$ROOT/pilot-stop.sh" ]]; then
  "$ROOT/pilot-stop.sh" || true
fi

systemctl stop auto-vpn.service 2>/dev/null || true
systemctl stop auto-vpn-eth0-cleanup.service 2>/dev/null || true

if pgrep -f "$ROOT/.venv/bin/python -m auto_vpn" >/dev/null 2>&1; then
  echo "Kalan watcher süreçleri sonlandırılıyor..."
  pkill -f "$ROOT/.venv/bin/python -m auto_vpn" 2>/dev/null || true
  sleep 1
fi

if pgrep -x openconnect >/dev/null; then
  echo "openconnect durduruluyor..."
  pkill -INT openconnect 2>/dev/null || true
  sleep 2
fi

echo "==> LAN gateway sıfırlanıyor ($ETH_IF)"

if [[ -x "$ROOT/.venv/bin/python" ]]; then
  "$ROOT/.venv/bin/python" -c "from auto_vpn import gateway; gateway.disable()" 2>/dev/null || true
else
  nft delete table inet auto_vpn 2>/dev/null || true
  rm -f "/etc/systemd/network/15-auto-vpn-${ETH_IF}.network"
  rm -f /etc/systemd/network/15-auto-vpn-eth0.network
  if [[ -L /etc/systemd/network/10-netplan-${ETH_IF}.network ]] \
    && [[ "$(readlink "/etc/systemd/network/10-netplan-${ETH_IF}.network")" == "/dev/null" ]]; then
    rm -f "/etc/systemd/network/10-netplan-${ETH_IF}.network"
  fi
  if [[ -L /etc/systemd/network/10-netplan-eth0.network ]] \
    && [[ "$(readlink /etc/systemd/network/10-netplan-eth0.network)" == "/dev/null" ]]; then
    rm -f /etc/systemd/network/10-netplan-eth0.network
  fi
  rm -f /run/systemd/network/99-auto-vpn-eth0.network
  rm -f /run/auto-vpn/eth-gateway /run/auto-vpn/openconnect.pid
  echo 0 > /proc/sys/net/ipv4/ip_forward 2>/dev/null || true
  if command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q "Status: active"; then
    ufw route delete allow in on "$ETH_IF" out on tun0 2>/dev/null || true
    ufw route delete allow in on tun0 out on "$ETH_IF" 2>/dev/null || true
  fi
  networkctl reload 2>/dev/null || true
  networkctl reconfigure "$ETH_IF" 2>/dev/null || true
fi

echo "==> systemd unit dosyaları kaldırılıyor"

systemctl disable auto-vpn.service 2>/dev/null || true
systemctl disable auto-vpn-eth0-cleanup.service 2>/dev/null || true
rm -f "$UNIT_DST" "$CLEANUP_DST"
systemctl daemon-reload
systemctl reset-failed auto-vpn.service 2>/dev/null || true
systemctl reset-failed auto-vpn-eth0-cleanup.service 2>/dev/null || true

echo ""
echo "Kaldırma tamamlandı."
echo "  Kalan:     $ROOT (.env, device.conf, .venv, pilot betikleri)"
echo "  Yeniden:   sudo $ROOT/install.sh"
echo "  Pilot:     $ROOT/pilot.sh"
