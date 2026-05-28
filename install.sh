#!/usr/bin/env bash
# auto-vpn production kurulumu (systemd). Pilot çalışıyorsa durdurur.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
UNIT_SRC="$ROOT/systemd/auto-vpn.service.in"
UNIT_DST="/etc/systemd/system/auto-vpn.service"
CLEANUP_SRC="$ROOT/systemd/auto-vpn-eth0-cleanup.service.in"
CLEANUP_DST="/etc/systemd/system/auto-vpn-eth0-cleanup.service"
DEVICE_CONF="$ROOT/device.conf"
SKIP_RESTART=0

usage() {
  cat <<'EOF'
Kullanım: sudo ./install.sh [seçenekler]

Seçenekler:
  --no-restart   Servisleri yeniden başlatma (çalışan VPN’i kesmemek için)
  -h, --help     Bu metni göster
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --no-restart) SKIP_RESTART=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Bilinmeyen seçenek: $1" >&2; usage; exit 1 ;;
  esac
done

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Kök olarak çalıştırın: sudo $0" >&2
  exit 1
fi

if [[ ! -f "$ROOT/.env" ]]; then
  echo "Önce $ROOT/.env oluşturun (.env.example dosyasına bakın)" >&2
  exit 1
fi

INSTALL_USER="$(stat -c '%U' "$ROOT/.env")"
chmod 600 "$ROOT/.env"

_read_conf() {
  local key="$1" default="${2:-}"
  if [[ -f "$DEVICE_CONF" ]] && grep -q "^${key}=" "$DEVICE_CONF"; then
    grep "^${key}=" "$DEVICE_CONF" | cut -d= -f2-
  else
    echo "$default"
  fi
}

_prompt() {
  local var_name="$1" label="$2" default="$3"
  local input
  read -rp "${label} [${default}]: " input
  if [[ -z "$input" ]]; then
    printf -v "$var_name" '%s' "$default"
  else
    printf -v "$var_name" '%s' "$input"
  fi
}

echo "==> Ön kontroller"

MISSING=()
for bin in openconnect nft networkctl curl wpa_cli ip; do
  if ! command -v "$bin" >/dev/null; then
    MISSING+=("$bin")
  fi
done
if ((${#MISSING[@]})); then
  echo "Eksik paket/komut: ${MISSING[*]}" >&2
  echo "  apt install openconnect nftables curl wpasupplicant systemd" >&2
  exit 1
fi

if command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q "Status: active"; then
  echo "Not: UFW etkin — gateway açılınca eth <-> tun yönlendirme kuralları eklenecek."
fi

for svc in systemd-networkd wpa_supplicant; do
  if ! systemctl is-active --quiet "$svc"; then
    echo "Uyarı: $svc etkin değil (Wi-Fi / eth0 için gerekli)" >&2
  fi
done

echo ""
echo "==> Cihaz ayarları (device.conf)"
echo "    Arayüz adlarını bu makineye göre girin (ip link ile kontrol edebilirsiniz)."
echo ""

def_ssid="$(_read_conf TARGET_SSID GSBWIFI)"
def_wlan="$(_read_conf WLAN_INTERFACE wlan0)"
def_eth="$(_read_conf ETH_INTERFACE eth0)"
def_tz="$(_read_conf TIMEZONE Europe/Istanbul)"
def_gw="$(_read_conf GATEWAY_IPV4 192.168.50.1)"

_prompt TARGET_SSID "Hedef Wi-Fi SSID" "$def_ssid"
_prompt WLAN_INTERFACE "Wi-Fi arayüzü" "$def_wlan"
_prompt ETH_INTERFACE "LAN arayüzü (istemcilere internet)" "$def_eth"
_prompt TIMEZONE "Saat dilimi" "$def_tz"
_prompt GATEWAY_IPV4 "LAN gateway IPv4 (Pi’nin vereceği adres)" "$def_gw"

cat >"$DEVICE_CONF" <<EOF
# auto-vpn cihaz ayarları — $(date -Is)
TARGET_SSID=${TARGET_SSID}
WLAN_INTERFACE=${WLAN_INTERFACE}
ETH_INTERFACE=${ETH_INTERFACE}
TIMEZONE=${TIMEZONE}
GATEWAY_IPV4=${GATEWAY_IPV4}
EOF
chmod 644 "$DEVICE_CONF"
echo "Kaydedildi: $DEVICE_CONF"

if [[ -x "$ROOT/pilot-stop.sh" ]]; then
  echo ""
  echo "==> Pilot durduruluyor (varsa)"
  "$ROOT/pilot-stop.sh" || true
fi

if pgrep -f "$ROOT/.venv/bin/python -m auto_vpn" >/dev/null 2>&1; then
  echo "Hata: Watcher hâlâ çalışıyor. Elle durdurun." >&2
  pgrep -af "$ROOT/.venv/bin/python -m auto_vpn" >&2 || true
  exit 1
fi

echo ""
echo "==> Python sanal ortamı ($INSTALL_USER)"

if ! sudo -u "$INSTALL_USER" python3 -c "import ensurepip" &>/dev/null; then
  echo "python3-venv kuruluyor (bir kez)..."
  apt-get install -y python3-venv || apt-get install -y python3.14-venv
fi

if [[ ! -d "$ROOT/.venv" ]]; then
  sudo -u "$INSTALL_USER" python3 -m venv "$ROOT/.venv"
fi

sudo -u "$INSTALL_USER" "$ROOT/.venv/bin/pip" install -q -r "$ROOT/requirements.txt"

if ! "$ROOT/.venv/bin/python" -c "from auto_vpn.settings import load_settings; load_settings()"; then
  echo "Hata: .env geçersiz (VPN_SERVER, VPN_USER, VPN_PASSWORD gerekli)" >&2
  exit 1
fi

if ! "$ROOT/.venv/bin/python" -c "from auto_vpn.device_config import load_device_config; load_device_config()"; then
  echo "Hata: device.conf okunamadı" >&2
  exit 1
fi

install_unit() {
  local src="$1" dst="$2"
  sed "s|@INSTALL_ROOT@|$ROOT|g" "$src" >"$dst"
}

echo ""
echo "==> systemd unit dosyaları"

install_unit "$UNIT_SRC" "$UNIT_DST"
install_unit "$CLEANUP_SRC" "$CLEANUP_DST"
systemctl daemon-reload
systemctl enable auto-vpn-eth0-cleanup.service
systemctl enable auto-vpn.service

if [[ "$SKIP_RESTART" -eq 1 ]]; then
  echo ""
  echo "Kurulum tamam (--no-restart: servisler yeniden başlatılmadı)."
  echo "  Yeni kod için: sudo systemctl restart auto-vpn"
  exit 0
fi

systemctl restart auto-vpn-eth0-cleanup.service
systemctl restart auto-vpn.service

echo ""
echo "Kurulum tamamlandı."
echo "  Durum:   systemctl status auto-vpn"
echo "  Günlük:  journalctl -u auto-vpn -f"
echo "  Temizlik: systemctl status auto-vpn-eth0-cleanup"

if systemctl is-active --quiet auto-vpn.service; then
  echo "auto-vpn.service çalışıyor."
else
  echo "Uyarı: auto-vpn.service etkin değil — journalctl -u auto-vpn -b" >&2
  exit 1
fi
