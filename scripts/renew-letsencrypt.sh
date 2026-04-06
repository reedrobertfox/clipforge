#!/usr/bin/env bash
set -euo pipefail

echo "[1/2] Running certificate renewal (webroot)..."
docker compose run --rm certbot renew --webroot -w /var/www/certbot

echo "[2/2] Reloading nginx to pick up updated certificates..."
docker compose exec nginx nginx -s reload

echo "Done."