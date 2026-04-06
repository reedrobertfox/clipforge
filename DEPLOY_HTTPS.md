# ClipForge HTTPS Deployment (clipforge.click)

## One-time certificate issue

1. Ensure DNS A records point to your VPS:
- `clipforge.click -> <SERVER_IP>`
- `www.clipforge.click -> <SERVER_IP>`

2. Start app services first (without nginx requirement):

```bash
docker compose up -d db redis api worker frontend
```

3. Make scripts executable:

```bash
chmod +x scripts/init-letsencrypt.sh scripts/renew-letsencrypt.sh
```

4. Issue certificate and start HTTPS nginx:

```bash
./scripts/init-letsencrypt.sh your-email@clipforge.click
```

5. Verify:

```bash
curl -I https://clipforge.click
```

## Renewal

Run monthly (cron/systemd timer):

```bash
./scripts/renew-letsencrypt.sh
```

Recommended cron (daily at 03:17):

```bash
17 3 * * * cd /opt/clipforge && /bin/bash ./scripts/renew-letsencrypt.sh >> /var/log/clipforge-certbot.log 2>&1
```