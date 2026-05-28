# auto-vpn

Raspberry Pi üzerinde hedef Wi-Fi ağına (ör. kurumsal SSID) bağlandığında **GlobalProtect** VPN’e (`openconnect`) otomatik bağlanan, saati HTTP üzerinden senkronize eden, **Tailscale**’i yeniden başlatan ve LAN arayüzünden internet paylaşan (DHCP + NAT → VPN tüneli) servis.

## Gereksinimler

- Raspberry Pi OS / Ubuntu, `systemd`
- `openconnect`, `nftables`, `curl`, `wpa_cli`, `systemd-networkd`
- Kök yetkisi (systemd servisi root çalışır)
- UFW etkinse gateway açılınca `eth ↔ tun` yönlendirme kuralları otomatik eklenir

## Hızlı kurulum

```bash
git clone <repo-url> auto-vpn && cd auto-vpn

cp .env.example .env
# .env içinde VPN_SERVER, VPN_USER, VPN_PASSWORD düzenleyin
chmod 600 .env

python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

sudo ./install.sh
```

`install.sh` sizden **device.conf** değerlerini sorar (SSID, `wlan0` / `eth0` adları, saat dilimi, LAN gateway IP). Bu dosya proje kökünde düz metin olarak saklanır ve repoya **girmez**.

## Yapılandırma dosyaları

| Dosya | Repoda | Açıklama |
|--------|--------|----------|
| `.env` | Hayır (`.env.example` var) | VPN sunucu ve kimlik bilgileri |
| `device.conf` | Hayır (`device.conf.example` var) | SSID, arayüz adları, saat dilimi, LAN IP |
| `device.conf.example` | Evet | Örnek şablon |

### device.conf örneği

```ini
TARGET_SSID=GSBWIFI
WLAN_INTERFACE=wlan0
ETH_INTERFACE=eth0
TIMEZONE=Europe/Istanbul
GATEWAY_IPV4=192.168.50.1
```

Arayüz adları için: `ip link`

## Production (systemd)

```bash
./pilot-stop.sh          # pilot kullandıysanız
sudo ./install.sh
journalctl -u auto-vpn -f
```

- Boot sırası: `auto-vpn-eth0-cleanup` → `auto-vpn`
- Sadece kod güncellediyseniz: `sudo systemctl restart auto-vpn`
- Servisi kesmeden unit güncellemek: `sudo ./install.sh --no-restart`

## Pilot (test)

```bash
./pilot.sh
tail -f pilot.log
./pilot-stop.sh
```

## Kaldırma

```bash
sudo ./uninstall.sh
```

Proje dizini, `.env`, `device.conf` ve `.venv` kalır.

## Davranış

| Durum | LAN arayüzü (`ETH_INTERFACE`) |
|--------|-------------------------------|
| Hedef SSID dışında / VPN kapalı | Netplan DHCP istemci |
| VPN oturumu açık | `GATEWAY_IPV4/24`, DHCP havuzu, NAT → `tun0` |

- Hedef Wi-Fi’de genelde `wlan0` üzerinden genel internet yok; VPN WAN olur.
- Servis başına bir kez HTTP `Date` ile saat ayarı.
- VPN yeniden deneme aralığı 30 sn.

## Dosya yapısı

```
auto-vpn/
├── auto_vpn/           # Python paketi
├── systemd/            # unit şablonları (.in), ağ örnekleri
├── install.sh          # Türkçe kurulum
├── uninstall.sh
├── pilot.sh / pilot-stop.sh
├── .env.example
└── device.conf.example
```
