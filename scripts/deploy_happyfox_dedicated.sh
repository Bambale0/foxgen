#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'
umask 027

PROJECT_DIR="${PROJECT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
EXPECTED_SHA="${1:-$(git -C "$PROJECT_DIR" rev-parse HEAD)}"
API_ORIGIN="${HAPPYFOX_API_ORIGIN:-}"
APP_ORIGIN="${HAPPYFOX_APP_ORIGIN:-}"
MAX_APP_ORIGIN="${HAPPYFOX_MAX_APP_ORIGIN:-$APP_ORIGIN}"
LANDING_ORIGIN="${HAPPYFOX_LANDING_ORIGIN:-}"
DATABASE_NAME="${HAPPYFOX_DATABASE_NAME:-happyfox_cutover}"
TELEGRAM_WEBHOOK_IP="${HAPPYFOX_TELEGRAM_WEBHOOK_IP:-94.26.90.168}"
RUNTIME_ENV="$PROJECT_DIR/.env.happyfox.runtime"

[[ "$EXPECTED_SHA" =~ ^[0-9a-f]{40}$ ]] || {
  echo "Expected a full 40-character deployment SHA" >&2
  exit 1
}
[[ "$DATABASE_NAME" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || {
  echo "HAPPYFOX_DATABASE_NAME must be a simple SQL identifier" >&2
  exit 1
}
for origin_name in API_ORIGIN APP_ORIGIN MAX_APP_ORIGIN; do
  origin="${!origin_name}"
  [[ "$origin" =~ ^https://[^/]+$ ]] || {
    echo "$origin_name must be an HTTPS origin without a path" >&2
    exit 1
  }
done
if [[ -n "$LANDING_ORIGIN" && ! "$LANDING_ORIGIN" =~ ^https://[^/]+$ ]]; then
  echo "LANDING_ORIGIN must be empty or an HTTPS origin without a path" >&2
  exit 1
fi

cd "$PROJECT_DIR"
command -v docker >/dev/null 2>&1 || {
  echo "Docker CLI is required on the HappyFox production host" >&2
  exit 1
}
docker compose version >/dev/null 2>&1 || {
  echo "Docker Compose v2 plugin is required on the HappyFox production host" >&2
  exit 1
}
docker buildx version >/dev/null 2>&1 || {
  echo "Docker Buildx CLI plugin is required on the HappyFox production host" >&2
  exit 1
}
[[ -s .env && -s "$RUNTIME_ENV" ]] || {
  echo "HappyFox production env files are missing" >&2
  exit 1
}
origin_url="$(git remote get-url origin)"
main_sha="$(git ls-remote "$origin_url" refs/heads/main | awk '{print $1}')"
[[ "$main_sha" == "$EXPECTED_SHA" ]] || {
  echo "Requested SHA is no longer the current origin/main" >&2
  exit 1
}
[[ "$(git rev-parse HEAD)" == "$EXPECTED_SHA" ]] || {
  echo "Checkout SHA does not match requested deployment SHA" >&2
  exit 1
}

bash scripts/install_russian_trusted_ca.sh
python3 scripts/recover_happyfox_channel_runtime.py "$PROJECT_DIR"

# Start the isolated data plane, then back up the legacy PostgreSQL database
# and ensure the dedicated HappyFox database/schema before the bot can start.
docker compose -f compose.infra.yml up -d
for i in $(seq 1 60); do
  if docker exec foxgen-postgres-1 sh -lc 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"' >/dev/null 2>&1 \
     && docker exec foxgen-redis-1 sh -lc 'REDISCLI_AUTH="$FOXGEN_REDIS_PASSWORD" redis-cli ping' 2>/dev/null | grep -qx PONG; then
    break
  fi
  sleep 2
  [[ "$i" -lt 60 ]] || { echo "HappyFox data plane did not become ready" >&2; exit 1; }
done
HAPPYFOX_DATABASE_NAME="$DATABASE_NAME" HAPPYFOX_PUBLIC_ORIGIN="$API_ORIGIN" \
  python3 scripts/prepare_happyfox_production.py "$PROJECT_DIR"

# Old media URLs are rewritten only after every referenced file is present on
# the new host. Missing legacy media blocks production startup without damage.
python3 scripts/validate_happyfox_legacy_media.py \
  --database-name "$DATABASE_NAME" \
  --new-origin "$API_ORIGIN" \
  --rewrite-old-origin

python3 - "$RUNTIME_ENV" "$API_ORIGIN" "$APP_ORIGIN" "$MAX_APP_ORIGIN" "$DATABASE_NAME" "$TELEGRAM_WEBHOOK_IP" <<'PY'
from pathlib import Path
import ipaddress
import os
import sys
from urllib.parse import urlsplit, urlunsplit

path = Path(sys.argv[1])
api = sys.argv[2].rstrip("/")
app = sys.argv[3].rstrip("/")
max_app = sys.argv[4].rstrip("/")
database_name = sys.argv[5]
telegram_webhook_ip = sys.argv[6].strip()
values: dict[str, str] = {}
for raw in path.read_text(encoding="utf-8").splitlines():
    line = raw.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    key, value = line.split("=", 1)
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        value = value[1:-1]
    values[key.strip()] = value

values["WEBHOOK_HOST"] = api
values["STATIC_BASE_URL"] = api
values["MINI_APP_URL"] = f"{app}/mini-app/"
values["YOOKASSA_RETURN_URL"] = f"{app}/mini-app/"
values["PERSIST_PROVIDER_RESULTS"] = "1"
values["TELEGRAM_WEBHOOK_URL"] = f"{api}/webhook"
if not telegram_webhook_ip:
    raise SystemExit("HAPPYFOX_TELEGRAM_WEBHOOK_IP must not be empty")
try:
    ipaddress.ip_address(telegram_webhook_ip)
except ValueError as exc:
    raise SystemExit("HAPPYFOX_TELEGRAM_WEBHOOK_IP must be a valid IP address") from exc
values["TELEGRAM_WEBHOOK_IP_ADDRESS"] = telegram_webhook_ip

database_url = values.get("DATABASE_URL", "").strip()
if database_url:
    parsed = urlsplit(database_url)
    if parsed.scheme not in {"postgres", "postgresql"}:
        raise SystemExit("HappyFox dedicated runtime requires PostgreSQL DATABASE_URL")
    values["DATABASE_URL"] = urlunsplit(
        (parsed.scheme, parsed.netloc, f"/{database_name}", parsed.query, parsed.fragment)
    )

if values.get("MAX_ENABLED", "").lower() in {"1", "true", "yes", "on"}:
    max_path = values.get("MAX_WEBHOOK_PATH", "/max/webhook") or "/max/webhook"
    if not max_path.startswith("/"):
        raise SystemExit("MAX_WEBHOOK_PATH must start with /")
    values["MAX_WEBHOOK_URL"] = f"{api}{max_path}"
    values["MAX_MINI_APP_URL"] = f"{max_app}/mini-app/"
    if not values.get("MAX_PAYMENT_RETURN_URL", "").startswith("https://max.ru/"):
        values["MAX_PAYMENT_RETURN_URL"] = f"{max_app}/mini-app/"


def quote(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"

out = [
    "# HappyFox dedicated-host runtime overlay",
    "# Secret values are preserved; public origins and DB target are canonicalized on deploy.",
]
out.extend(f"{key}={quote(values[key])}" for key in sorted(values))
tmp = path.with_suffix(path.suffix + ".tmp")
tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
os.chmod(tmp, 0o600)
tmp.replace(path)
PY

python3 scripts/validate_happyfox_env.py .env .env.happyfox.runtime .env.postgres

# Fail before building/starting the application if initial TLS bootstrap has
# not provisioned all four hostnames and the direct Telegram route.
nginx_site="/etc/nginx/sites-available/happyfox.conf"
certbot_options="/etc/letsencrypt/options-ssl-nginx.conf"
cert="/etc/letsencrypt/live/happyfox/fullchain.pem"
key="/etc/letsencrypt/live/happyfox/privkey.pem"
for prerequisite in "$nginx_site" "$certbot_options" "$cert" "$key"; do
  [[ -s "$prerequisite" ]] || {
    echo "HappyFox TLS prerequisite is missing: $prerequisite" >&2
    exit 1
  }
done
nginx -t
telegram_egress_status="$(curl -sS -o /dev/null -w '%{http_code}' \
  --connect-timeout 5 --max-time 12 https://api.telegram.org/ || true)"
[[ "$telegram_egress_status" =~ ^[23][0-9]{2}$ ]] || {
  echo "Direct Telegram Bot API egress failed: HTTP $telegram_egress_status" >&2
  exit 1
}

install -m 0755 scripts/happyfox_docker_prune.sh /usr/local/sbin/happyfox-docker-prune
install -m 0644 deploy/systemd/happyfox-docker-prune.service /etc/systemd/system/happyfox-docker-prune.service
install -m 0644 deploy/systemd/happyfox-docker-prune.timer /etc/systemd/system/happyfox-docker-prune.timer
systemctl daemon-reload
systemctl enable --now happyfox-docker-prune.timer

for path in data static/uploads logs backups outputs; do
  install -d -m 0755 "$path"
  chown -R 10001:10001 "$path"
done

if docker inspect foxgen-happyfox-bot >/dev/null 2>&1; then
  current_state="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' foxgen-happyfox-bot 2>/dev/null || true)"
  if [[ "$current_state" == "healthy" ]]; then
    docker exec -e SEND_BACKUP_TO_ADMINS=0 foxgen-happyfox-bot bash /app/scripts/backup_db.sh
  fi
fi

docker build \
  --build-arg "NEXT_PUBLIC_MINIAPP_ORIGIN=$APP_ORIGIN" \
  --build-arg "NEXT_PUBLIC_MINIAPP_API_ORIGIN=$API_ORIGIN" \
  --build-arg "VCS_REF=$EXPECTED_SHA" \
  --build-arg "BUILD_DATE=$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  -t foxgen-happyfox-bot:local .

image_revision="$(docker inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' foxgen-happyfox-bot:local)"
[[ "$image_revision" == "$EXPECTED_SHA" ]]

# Apply PostgreSQL migrations and init_db before the long-running bot starts.
# This turns schema compatibility into a deploy gate instead of a startup race.
docker run --rm \
  --network foxgen_backend \
  --env-file "$RUNTIME_ENV" \
  -e PYTHONPATH=/app \
  --entrypoint python \
  foxgen-happyfox-bot:local \
  /app/scripts/migrate_happyfox_schema.py

COMPOSE_PROJECT_NAME=foxgen-happyfox HAPPYFOX_IMAGE=foxgen-happyfox-bot:local \
  docker compose -f compose.backend.yml up -d --no-build bot

for i in $(seq 1 60); do
  health="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' foxgen-happyfox-bot 2>/dev/null || true)"
  [[ "$health" == "healthy" ]] && break
  if [[ "$health" == "unhealthy" || "$health" == "exited" ]]; then
    docker logs --tail 150 foxgen-happyfox-bot >&2 || true
    exit 1
  fi
  sleep 2
  [[ "$i" -lt 60 ]] || { docker logs --tail 150 foxgen-happyfox-bot >&2 || true; exit 1; }
done

runtime_revision="$(docker inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' foxgen-happyfox-bot)"
[[ "$runtime_revision" == "$EXPECTED_SHA" ]]

for webroot in /var/www/happyfox-app /var/www/happyfox-max /var/www/happyfox-landing; do
  install -d -m 0755 "$webroot/mini-app"
  find "$webroot/mini-app" -mindepth 1 -maxdepth 1 -exec rm -rf {} +
done
cid="$(docker create foxgen-happyfox-bot:local)"
trap 'docker rm -f "$cid" >/dev/null 2>&1 || true' EXIT
docker cp "$cid:/app/frontend/miniapp-v0/out/." /var/www/happyfox-app/mini-app/
docker cp "$cid:/app/frontend/miniapp-v0/out/." /var/www/happyfox-max/mini-app/
docker cp "$cid:/app/frontend/miniapp-v0/out/." /var/www/happyfox-landing/mini-app/
docker rm "$cid" >/dev/null
trap - EXIT
find /var/www/happyfox-app /var/www/happyfox-max /var/www/happyfox-landing -type d -exec chmod 0755 {} +
find /var/www/happyfox-app /var/www/happyfox-max /var/www/happyfox-landing -type f -exec chmod 0644 {} +

for seo_file in robots.txt sitemap.xml; do
  source_file="/var/www/happyfox-landing/mini-app/${seo_file}"
  [[ -s "$source_file" ]] || { echo "Missing HappyFox SEO artifact: $source_file" >&2; exit 1; }
  install -m 0644 "$source_file" "/var/www/happyfox-landing/${seo_file}"
done

[[ "$(tr -d '\r\n' </var/www/happyfox-app/mini-app/revision.txt)" == "$EXPECTED_SHA" ]]
[[ "$(tr -d '\r\n' </var/www/happyfox-max/mini-app/revision.txt)" == "$EXPECTED_SHA" ]]

nginx_site="/etc/nginx/sites-available/happyfox.conf"
certbot_options="/etc/letsencrypt/options-ssl-nginx.conf"
[[ -s "$nginx_site" && -s "$certbot_options" ]] || {
  echo "HappyFox nginx or Certbot SSL options are missing" >&2
  exit 1
}
nginx_site_backup="$(mktemp)"
certbot_options_backup="$(mktemp)"
cp -a "$nginx_site" "$nginx_site_backup"
cp -a "$certbot_options" "$certbot_options_backup"
python3 scripts/tune_happyfox_nginx.py \
  --site "$nginx_site" \
  --certbot-options "$certbot_options" \
  --max-app-origin "$MAX_APP_ORIGIN"
if ! nginx -t; then
  cp -a "$nginx_site_backup" "$nginx_site"
  cp -a "$certbot_options_backup" "$certbot_options"
  rm -f "$nginx_site_backup" "$certbot_options_backup"
  nginx -t
  echo "HappyFox nginx tuning failed; previous configuration restored" >&2
  exit 1
fi
rm -f "$nginx_site_backup" "$certbot_options_backup"
systemctl reload nginx

curl -fsS --retry 8 --retry-delay 2 --retry-all-errors --max-time 20 "$API_ORIGIN/health" >/dev/null
live_revision="$(curl -fsS --retry 8 --retry-delay 2 --retry-all-errors --max-time 20 "$APP_ORIGIN/mini-app/revision.txt?revision=$EXPECTED_SHA")"
[[ "$live_revision" == "$EXPECTED_SHA" ]]
if [[ "$MAX_APP_ORIGIN" != "$APP_ORIGIN" ]]; then
  max_live_revision="$(curl -fsS --retry 8 --retry-delay 2 --retry-all-errors --max-time 20 "$MAX_APP_ORIGIN/mini-app/revision.txt?revision=$EXPECTED_SHA")"
  [[ "$max_live_revision" == "$EXPECTED_SHA" ]]
fi
if [[ -n "$LANDING_ORIGIN" ]]; then
  curl -fsS --retry 5 --retry-delay 2 --retry-all-errors --max-time 20 "$LANDING_ORIGIN/" | grep -Fq 'https://t.me/'
  robots_body="$(curl -fsS --retry 5 --retry-delay 2 --retry-all-errors --max-time 20 "$LANDING_ORIGIN/robots.txt")"
  grep -Fq "Sitemap: ${LANDING_ORIGIN}/sitemap.xml" <<<"$robots_body" || {
    echo "HappyFox public robots.txt is missing canonical sitemap directive" >&2
    exit 1
  }
  sitemap_body="$(curl -fsS --retry 5 --retry-delay 2 --retry-all-errors --max-time 20 "$LANDING_ORIGIN/sitemap.xml")"
  grep -Fq "<loc>${LANDING_ORIGIN}/</loc>" <<<"$sitemap_body" || {
    echo "HappyFox public sitemap.xml is not the canonical XML sitemap" >&2
    exit 1
  }
fi

miniapp_origins=("$APP_ORIGIN")
if [[ -n "$LANDING_ORIGIN" && "$LANDING_ORIGIN" != "$APP_ORIGIN" ]]; then
  miniapp_origins+=("$LANDING_ORIGIN")
fi
if [[ "$MAX_APP_ORIGIN" != "$APP_ORIGIN" && "$MAX_APP_ORIGIN" != "$LANDING_ORIGIN" ]]; then
  miniapp_origins+=("$MAX_APP_ORIGIN")
fi
for miniapp_origin in "${miniapp_origins[@]}"; do
  root_options_status="$(curl -sS -o /dev/null -w '%{http_code}' -X OPTIONS --max-time 20 \
    -H 'Origin: https://max.ru' "$miniapp_origin/mini-app/" || true)"
  [[ "$root_options_status" == "204" ]] || {
    echo "HappyFox Mini App root OPTIONS failed for $miniapp_origin: $root_options_status" >&2
    exit 1
  }

  root_post_status="$(curl -sS -o /dev/null -w '%{http_code}' -X POST --max-time 20 \
    "$miniapp_origin/mini-app/" || true)"
  [[ "$root_post_status" == "200" ]] || {
    echo "HappyFox Mini App root POST failed for $miniapp_origin: $root_post_status" >&2
    exit 1
  }

  bootstrap_status="$(curl -sS -o /dev/null -w '%{http_code}' -X POST --max-time 20 \
    -H 'Content-Type: application/json' -d '{}' "$miniapp_origin/mini-app/api/bootstrap" || true)"
  [[ "$bootstrap_status" =~ ^(400|401|403)$ ]] || {
    echo "HappyFox Mini App bootstrap ingress failed for $miniapp_origin: $bootstrap_status" >&2
    exit 1
  }
done

# The compatibility route redirects only GET. Use a real GET while collecting
# response headers; `curl -I` would send HEAD and miss the nginx condition.
max_launch_location="$(curl -sS -D - -o /dev/null --max-time 20 "$API_ORIGIN/max/webhook" \
  | awk 'BEGIN{IGNORECASE=1} /^location:/ {gsub(/\r/, "", $2); print $2; exit}' || true)"
[[ "$max_launch_location" == "$MAX_APP_ORIGIN/mini-app/" ]] || {
  echo "MAX launch compatibility redirect mismatch: $max_launch_location" >&2
  exit 1
}

max_status="$(curl -sS -o /dev/null -w '%{http_code}' -X POST --max-time 20 \
  -H 'Content-Type: application/json' -d '{}' "$API_ORIGIN/max/webhook" || true)"
[[ "$max_status" == "401" ]]

yookassa_status="$(curl -sS -o /dev/null -w '%{http_code}' -X POST --max-time 20 \
  -H 'Content-Type: application/json' -d '{}' "$API_ORIGIN/yookassa/webhook" || true)"
[[ "$yookassa_status" == "200" ]]

kie_status="$(curl -sS -o /dev/null -w '%{http_code}' -X POST --max-time 20 \
  -H 'Content-Type: application/json' -d '{}' "$API_ORIGIN/webhook/kie_ai" || true)"
[[ "$kie_status" =~ ^(400|401|403)$ ]]

docker exec foxgen-happyfox-bot python /app/scripts/ensure_telegram_webhook.py
docker exec foxgen-happyfox-bot python -m scripts.check_max_connectivity
docker logs foxgen-happyfox-bot 2>&1 | grep -F "$API_ORIGIN/max/webhook" >/dev/null

docker exec -e SEND_BACKUP_TO_ADMINS=0 foxgen-happyfox-bot bash /app/scripts/backup_db.sh

echo "[happyfox-dedicated] DEPLOY_OK revision=$EXPECTED_SHA api=$API_ORIGIN telegram_app=$APP_ORIGIN max_app=$MAX_APP_ORIGIN landing=${LANDING_ORIGIN:-none} db=$DATABASE_NAME"
