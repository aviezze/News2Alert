#!/usr/bin/env bash
# Starts every part of the small version. When one part ends, all end, and the host starts them again.
set -u
export PORT="${PORT:-10000}" SITE_ADDRESS="${SITE_ADDRESS:-${RENDER_EXTERNAL_URL:-}}"
export API_HOST=127.0.0.1:8000 SERVER_SITE=/etc/caddy/small.caddy
export MALLOC_ARENA_MAX=2 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export XDG_DATA_HOME=/tmp/caddy XDG_CONFIG_HOME=/tmp/caddy

redis-server --save "" --appendonly no --bind 127.0.0.1 --maxmemory 64mb --maxmemory-policy allkeys-lru &
# It needs none of the secrets.
env -u DATABASE_URL -u TELEGRAM_BOT_TOKEN -u GOOGLE_CLIENT_SECRET -u GEMINI_API_KEY -u MAIL_KEY -u MAIL_PASSWORD GOMEMLIMIT=30MiB caddy run --adapter caddyfile --config /etc/caddy/Caddyfile &
python -m news2alert.cloud &
wait -n
code=$?
echo "A part of the site ended (code $code), so everything stops and starts again."
kill $(jobs -p) 2> /dev/null
exit 1
