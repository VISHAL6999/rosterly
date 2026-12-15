#!/bin/bash
# Phone test: gives this Mac's Rosterly trial a temporary https link (Cloudflare
# quick tunnel) so a phone can use Face ID / fingerprint, location and reminders.
# Needs cloudflared (brew install cloudflared). Control+C stops both.
cd "$(dirname "$0")" || exit 1
command -v cloudflared >/dev/null || { echo "Install cloudflared first: brew install cloudflared"; exit 1; }
LOG=$(mktemp)
cloudflared tunnel --no-autoupdate --url http://localhost:8788 >"$LOG" 2>&1 &
TUNNEL=$!
trap 'kill $TUNNEL 2>/dev/null' EXIT
for _ in $(seq 1 60); do
  LINK=$(grep -Eo 'https://[a-z0-9-]+\.trycloudflare\.com' "$LOG" | head -1)
  [ -n "$LINK" ] && break
  sleep 1
done
[ -n "$LINK" ] || { echo "The tunnel did not start:"; cat "$LOG"; exit 1; }
echo "Open this on your phone: $LINK"
echo "On this Mac, keep using: http://localhost:8788"
.venv/bin/python trial.py --no-browser --phone-link "$LINK"
