#!/usr/bin/env bash
set -euo pipefail

# CryoSpawn Nginx Ingress Generator
# Writes /etc/nginx/conf.d/cryospawn.conf (HTTP + WebSocket proxy to Tenant Frontend)
# using ports and domain from `.env`, then reloads Nginx. Used by install.sh and cryospawn-ctl.sh.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

if [ -f "${ROOT_DIR}/.env" ]; then
    set -a
    # shellcheck disable=SC1091
    source "${ROOT_DIR}/.env"
    set +a
fi

FRONTEND_PORT="${1:-${CRYOSPAWN_FRONTEND_PORT:-8080}}"
NGINX_PORT="${2:-${CRYOSPAWN_NGINX_PORT:-80}}"

SUDO=""
if [ "$(id -u)" -ne 0 ]; then
    SUDO="sudo"
fi

if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
    C_CYAN=$'\033[36m' C_GREEN=$'\033[32m' C_RESET=$'\033[0m'
else
    C_CYAN="" C_GREEN="" C_RESET=""
fi

echo -e "${C_CYAN}[*]${C_RESET} Configuring Nginx (listen :${NGINX_PORT} -> frontend :${FRONTEND_PORT})..."

SERVER_NAMES="cryospawn.* app.* admin.*"
if [ -n "${CRYOSPAWN_PUBLIC_DOMAIN:-}" ]; then
    SERVER_NAMES="${SERVER_NAMES} ${CRYOSPAWN_PUBLIC_DOMAIN}"
fi

$SUDO tee /etc/nginx/conf.d/cryospawn.conf >/dev/null <<EOF
# 1. Platform Ingress (Python Flask Dashboard & Auth API)
server {
    listen ${NGINX_PORT};
    server_name ${SERVER_NAMES};

    gzip on;
    gzip_vary on;
    gzip_proxied any;
    gzip_comp_level 5;
    gzip_min_length 256;
    gzip_types text/plain text/css text/javascript application/javascript application/json image/svg+xml;

    # Cache static frontend assets (app.js, style.css, tailwind.css, favicon.svg) at browser & CDN edge
    location ~* ^/(?:app\.js|style\.css|tailwind\.css|favicon\.svg)$ {
        proxy_pass http://127.0.0.1:${FRONTEND_PORT};
        proxy_set_header Host \$host;
        expires 1h;
        add_header Cache-Control "public, max-age=3600";
    }

    # Path-based MicroVM HTTP proxy for LAN/IP access: http://<host-ip>/vm/<hex>/
    location ~ "^/vm/([a-f0-9]{8})(/.*)?\$" {
        set \$vmhex \$1;
        set \$vmpath \$2;
        if (\$vmpath = "") {
            set \$vmpath "/";
        }
        rewrite "^/vm/[a-f0-9]{8}(/.*)?\$" \$vmpath break;
        proxy_pass http://unix:/tmp/cryo-\${vmhex}_80.sock;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_http_version 1.1;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_buffering off;
        proxy_read_timeout 3600s;
    }

    location / {
        proxy_pass http://127.0.0.1:${FRONTEND_PORT};
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_http_version 1.1;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_buffering off;
        proxy_read_timeout 3600s;
        proxy_send_timeout 3600s;
    }
}

# 2. MicroVM Dynamic Ingress (HTTP Port 80)
server {
    listen ${NGINX_PORT};
    server_name "~^(?:cryo-)?(?<vmhex>[a-f0-9]{8})\.(?<domain>.+)\$" ~^vm(?<vmid>\d+)\.cryo\$;

    location / {
        set \$sock "/tmp/cryo-\${vmhex}_80.sock";
        if (\$vmhex = "") {
            set \$sock "/tmp/cryo_vm_\${vmid}_80.sock";
        }

        proxy_pass http://unix:\$sock;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_http_version 1.1;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_buffering off;
        proxy_read_timeout 3600s;
    }
}
EOF

# Ensure systemd nginx service can read /tmp/cryo-*.sock (disable PrivateTmp)
if command -v systemctl >/dev/null 2>&1 && systemctl list-unit-files nginx.service >/dev/null 2>&1; then
    $SUDO mkdir -p /etc/systemd/system/nginx.service.d
    printf "[Service]\nPrivateTmp=false\n" | $SUDO tee /etc/systemd/system/nginx.service.d/override.conf >/dev/null
    $SUDO systemctl daemon-reload || true
fi

# Reload Nginx to apply the new config instantly if running
if command -v nginx >/dev/null 2>&1; then
    $SUDO nginx -t && ($SUDO systemctl restart nginx 2>/dev/null || $SUDO nginx -s reload || true)
fi
