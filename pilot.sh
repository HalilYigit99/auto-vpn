#!/usr/bin/env bash
# Pilot: run watcher without systemd (stop with ./pilot-stop.sh)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
LOG="$ROOT/pilot.log"
PIDFILE="$ROOT/pilot.pid"

cd "$ROOT"

LOCKFILE="$ROOT/pilot.lock"
exec 9>"$LOCKFILE"
if ! flock -n 9; then
  echo "Another pilot is already running (or stale lock). Run: ./pilot-stop.sh" >&2
  exit 1
fi

if [[ ! -f "$ROOT/.env" ]]; then
  echo "Missing $ROOT/.env" >&2
  echo "  cp .env.example .env && chmod 600 .env" >&2
  exit 1
fi

if [[ ! -f "$ROOT/device.conf" ]]; then
  echo "Missing $ROOT/device.conf — run: sudo ./install.sh" >&2
  exit 1
fi

chmod 600 "$ROOT/.env"

WLAN_IF="$(grep '^WLAN_INTERFACE=' "$ROOT/device.conf" | cut -d= -f2-)"

"$ROOT/.venv/bin/pip" install -q -r "$ROOT/requirements.txt"
if ! "$ROOT/.venv/bin/python" -c "from auto_vpn.settings import load_settings; load_settings()"; then
  echo "Fix .env (see .env.example): VPN_SERVER, VPN_USER, VPN_PASSWORD required" >&2
  exit 1
fi

if [[ -f "$PIDFILE" ]]; then
  old_pid="$(cat "$PIDFILE")"
  if kill -0 "$old_pid" 2>/dev/null; then
    echo "Pilot already running (pid $old_pid). Logs: tail -f $LOG" >&2
    exit 1
  fi
  rm -f "$PIDFILE"
fi

if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
  echo "Run: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi

: >"$LOG" 2>/dev/null || sudo truncate -s 0 "$LOG" 2>/dev/null || true
echo "=== pilot preflight ===" | tee -a "$LOG"
date -Is | tee -a "$LOG"
sudo wpa_cli -i "$WLAN_IF" status 2>/dev/null | grep -E '^ssid=|^wpa_state=' | tee -a "$LOG" || true
curl -s -o /dev/null -w "WiFi HTTP: %{http_code}\n" --interface "$WLAN_IF" --max-time 5 \
  http://connectivitycheck.gstatic.com/generate_204 | tee -a "$LOG" || true

echo "Starting pilot watcher (root) — stop with: ./pilot-stop.sh" | tee -a "$LOG"
nohup sudo "$ROOT/.venv/bin/python" -m auto_vpn >>"$LOG" 2>&1 &
echo $! >"$PIDFILE"
sleep 2

if kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  echo "Pilot pid $(cat "$PIDFILE")"
  echo "Logs: tail -f $LOG"
else
  echo "Pilot exited immediately — check $LOG" >&2
  exit 1
fi
