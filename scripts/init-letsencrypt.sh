#!/usr/bin/env bash
set -euo pipefail

DOMAIN="clipforge.click"
WWW_DOMAIN="www.clipforge.click"
EMAIL="${1:-admin@clipforge.click}"

echo "[1/5] Preparing certbot volumes..."
mkdir -p certbot/conf certbot/www

echo "[2/5] Stopping nginx (if running) so standalone challenge can bind :80..."
docker compose stop nginx >/dev/null 2>&1 || true

echo "[3/5] Requesting Let's Encrypt certificate for ${DOMAIN} and ${WWW_DOMAIN}..."
docker compose run --rm --service-ports certbot certonly \
  --standalone \
  --preferred-challenges http \
  --agree-tos \
  --no-eff-email \
  --email "${EMAIL}" \
  -d "${DOMAIN}" \
  -d "${WWW_DOMAIN}"

echo "[4/5] Starting nginx with HTTPS enabled..."
docker compose up -d nginx

echo "[5/5] Done. Verify with:"
echo "curl -I https://${DOMAIN}"