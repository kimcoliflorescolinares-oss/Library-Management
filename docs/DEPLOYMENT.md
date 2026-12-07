# CSAP LIBRIX — Deployment Guide

## 1. Server prerequisites

* Ubuntu 22.04+/Debian 12 (or any Linux host) with Python 3.12, MySQL 8.0, Nginx.
* A domain name and TLS certificate — **camera access for QR scanning requires HTTPS**
  except on `localhost`.

## 2. Database

```sql
CREATE DATABASE csap_librix CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'csap_user'@'localhost' IDENTIFIED WITH mysql_native_password BY '<strong-password>';
GRANT ALL PRIVILEGES ON csap_librix.* TO 'csap_user'@'localhost';
FLUSH PRIVILEGES;
```

## 3. Application

```bash
git clone <repository> /srv/csap-librix
cd /srv/csap-librix
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt gunicorn
cp .env.example .env      # edit values
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_csap
.venv/bin/python manage.py collectstatic --noinput
.venv/bin/python manage.py create_admin --username admin --email admin@csap.edu.ph --password '<strong>'
```

Production `.env` essentials:

```
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=<64+ random characters>
DJANGO_ALLOWED_HOSTS=librix.csap.edu.ph
DJANGO_CSRF_TRUSTED_ORIGINS=https://librix.csap.edu.ph
DB_NAME=csap_librix
DB_USER=csap_user
DB_PASSWORD=<strong-password>
DB_HOST=127.0.0.1
DB_PORT=3306
OPENAI_API_KEY=<key kept only on the server>
```

With `DEBUG=False` the project automatically enables secure cookies, HTTPS redirect,
HSTS (1 year), `SECURE_CONTENT_TYPE_NOSNIFF` and `X-Frame-Options: DENY`.

## 4. Gunicorn

`/etc/systemd/system/csap-librix.service`:

```ini
[Unit]
Description=CSAP LIBRIX (Gunicorn)
After=network.target mysql.service

[Service]
User=www-data
Group=www-data
WorkingDirectory=/srv/csap-librix
EnvironmentFile=/srv/csap-librix/.env
ExecStart=/srv/csap-librix/.venv/bin/gunicorn config.wsgi:application \
    --bind 127.0.0.1:8000 --workers 3 --timeout 60
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now csap-librix
```

## 5. Nginx

```nginx
server {
    listen 443 ssl http2;
    server_name librix.csap.edu.ph;

    ssl_certificate     /etc/letsencrypt/live/librix.csap.edu.ph/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/librix.csap.edu.ph/privkey.pem;

    client_max_body_size 6M;

    location /static/ { alias /srv/csap-librix/staticfiles/; expires 7d; }
    location /media/  { alias /srv/csap-librix/media/; expires 7d; }

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 90;
    }
}

server {
    listen 80;
    server_name librix.csap.edu.ph;
    return 301 https://$host$request_uri;
}
```

`admin/` can be restricted to the campus network if desired.

## 6. Maintenance

* Backups: **Dashboard → Backup & restore**, or `manage.py dumpdata` via cron.
  Keep `backups/` outside the web root (the project already excludes it from static/media).
* Restore: type the exact filename in the restore dialog (a safety snapshot is taken first).
* Updates: `git pull`, `pip install -r requirements.txt`, `migrate`, `collectstatic`,
  `systemctl restart csap-librix`.
* Monitor the `csap_librix` and `django.request` loggers.

## 7. Scheduled jobs (optional)

```cron
# Notify students about due and overdue books every morning at 7:30
30 7 * * * cd /srv/csap-librix && .venv/bin/python manage.py shell -c \
  "from apps.circulation.services import send_due_reminders, expire_reservations; send_due_reminders(); expire_reservations()"
```

## 8. Offline / no-AI operation

If `OPENAI_API_KEY` is not set, or the provider fails, the assistant automatically falls
back to answers built from live catalog rows and labels them clearly. The rest of CSAP
LIBRIX is unaffected.
