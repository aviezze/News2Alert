#!/usr/bin/env bash
# Puts News2Alert on an Ubuntu 24.04 server. put-online.bat runs it for you on Azure.
# On any other server, run this in the project folder: sudo bash deploy/server.sh
# It is safe to run again, for example after copying a newer version over this folder. Accounts stay.
set -Eeuo pipefail
export HOME="${HOME:-/root}" DEBIAN_FRONTEND=noninteractive
cd "$(dirname "$0")/.."
stage() { printf '\n== %s\n' "$*"; }
trap 'stage "Failed at line $LINENO of deploy/server.sh"' ERR

if [ "$(id -u)" != 0 ]; then
  echo "Run it with sudo: sudo bash deploy/server.sh"
  exit 1
fi

# Settings. new.env comes from deploy/azure.py. By hand, two questions take its place.
if [ ! -f .env ] && [ ! -f new.env ]; then
  read -rp "The address of your site, for example news2alert.me: " domain
  domain=$(printf '%s' "$domain" | tr '[:upper:]' '[:lower:]' | sed -E 's#^https?://##; s#[/[:space:]].*$##')
  if ! printf '%s' "$domain" | grep -Eq '^([a-z0-9-]+\.)+[a-z]{2,}$'; then
    echo "That is not an address. Nothing was changed."
    exit 1
  fi
  read -rsp "Your Telegram bot's token, or Enter to do without: " token
  echo
  (umask 077 && printf 'SITE_DOMAIN=%s\nTELEGRAM_BOT_TOKEN=%s\n' "$domain" "$token" > new.env)
fi
(
  umask 077
  touch .env
  first() { grep -q "^$1=" .env || printf '%s=%s\n' "$1" "$2" >> .env; } # stays as it was the first time
  put() { { grep -v "^$1=" .env || true; printf '%s=%s\n' "$1" "$2"; } > .env.new && mv .env.new .env; }
  if [ -f new.env ]; then
    while IFS= read -r line || [ -n "$line" ]; do [ -z "$line" ] || put "${line%%=*}" "${line#*=}"; done < new.env
    rm new.env
  fi
  first COMPOSE_FILE docker-compose.yml:deploy/server.yml
  first POSTGRES_PASSWORD "$(openssl rand -hex 24)"
  first OWNER_CODE "$(openssl rand -hex 24)"
  put SITE_ADDRESS "https://$(sed -n 's/^SITE_DOMAIN=//p' .env)"
)
domain=$(sed -n 's/^SITE_DOMAIN=//p' .env)

stage "1 of 4: Docker"
if [ "$(awk '/^MemTotal/ {print int($2 / 1024)}' /proc/meminfo)" -lt 7000 ] && [ -z "$(swapon --show --noheadings)" ]; then
  echo "Adding 4 GB of swap, because this server has little memory."
  fallocate -l 4G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile > /dev/null
  swapon /swapfile
  echo "/swapfile none swap sw 0 0" >> /etc/fstab
fi
if ! docker compose version > /dev/null 2>&1 || ! docker buildx version > /dev/null 2>&1; then
  # A new server may still be updating itself. Then the package tool is busy for some minutes.
  for try in $(seq 20); do
    apt-get -q update < /dev/null && apt-get -q install -y docker.io docker-compose-v2 docker-buildx < /dev/null && break
    if [ "$try" = 20 ]; then stage "Failed: Docker could not be installed"; exit 1; fi
    sleep 15
  done
fi

stage "2 of 4: Building the site. The first time takes about 10 minutes"
docker compose build worker < /dev/null
docker compose build frontend < /dev/null

stage "3 of 4: Starting"
docker compose up -d --remove-orphans < /dev/null
docker compose restart web < /dev/null # reads deploy/Caddyfile again after an update
docker image prune -f > /dev/null

# Every night: accounts, watchlists and Telegram connections. The last 14 copies stay in backups/.
cat > /etc/cron.daily/news2alert-backup << EOF
#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$PWD"
mkdir -p backups
docker compose exec -T db sh -c 'pg_dump -U "\$POSTGRES_USER" -d "\$POSTGRES_DB" --data-only -t real.accounts -t real.desk -t real.chats' | gzip > backups/new.gz
mv backups/new.gz "backups/\$(date +%F).sql.gz"
ls -t backups/*.sql.gz | tail -n +15 | xargs -r rm --
EOF
chmod 755 /etc/cron.daily/news2alert-backup

stage "4 of 4: The https certificate"
answers=no
for _ in $(seq 60); do
  if curl -fsS --max-time 5 --resolve "$domain:443:127.0.0.1" "https://$domain/api/auth/me" > /dev/null 2>&1; then
    answers=yes
    break
  fi
  sleep 5
done
if [ "$answers" = no ]; then
  docker compose ps -a
  docker compose logs --tail 25 web api
  stage "Failed: https://$domain does not answer. Does the address point to this server, and are ports 80 and 443 open?"
  exit 1
fi

echo "It works. Now a look at what this server can reach."
docker compose exec -T api news2alert check-bot < /dev/null || true
docker compose exec -T news news2alert check-news < /dev/null || true
docker compose exec -T worker news2alert check-yahoo < /dev/null || true

stage "Done"
echo "Your site: https://$domain"
if curl -fsS http://127.0.0.1:3000/api/auth/me | grep -q '"first":true'; then
  echo "Make your own account first. This link lets you own the site: https://$domain/#owner=$(sed -n 's/^OWNER_CODE=//p' .env)"
fi
