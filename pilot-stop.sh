#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
PIDFILE="$ROOT/pilot.pid"

if [[ -f "$PIDFILE" ]]; then
  pid="$(cat "$PIDFILE")"
  if kill -0 "$pid" 2>/dev/null; then
    echo "Stopping pilot watcher (pid $pid)..."
    sudo kill "$pid" 2>/dev/null || kill "$pid" 2>/dev/null || true
    sleep 2
  fi
  rm -f "$PIDFILE"
fi

# Stop any leftover watcher started with sudo
while read -r pid; do
  if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
    echo "Stopping auto_vpn python (pid $pid)..."
    sudo kill "$pid" 2>/dev/null || true
  fi
done < <(pgrep -f "$ROOT/.venv/bin/python -m auto_vpn" 2>/dev/null || true)
sleep 1

if pgrep -x openconnect >/dev/null; then
  echo "Stopping openconnect..."
  sudo pkill -INT openconnect || true
  sleep 2
fi

if [[ -x "$ROOT/.venv/bin/python" ]]; then
  sudo "$ROOT/.venv/bin/python" -c "from auto_vpn import gateway; gateway.disable()" 2>/dev/null || true
fi

echo "Pilot stopped."
