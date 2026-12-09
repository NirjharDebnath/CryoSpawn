#!/usr/bin/env bash
set -euo pipefail

# CryoSpawn Interactive Server Installer
# Sets up Firecracker, kernel/rootfs, C++ daemon (root), Admin panel (root),
# Tenant Frontend (non-root), Nginx, optional Cloudflare Tunnel, and systemd units.

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
    C_RESET=$'\033[0m'
    C_BOLD=$'\033[1m'
    C_DIM=$'\033[2m'
    C_RED=$'\033[31m'
    C_GREEN=$'\033[32m'
    C_YELLOW=$'\033[33m'
    C_BLUE=$'\033[34m'
    C_CYAN=$'\033[36m'
else
    C_RESET="" C_BOLD="" C_DIM="" C_RED="" C_GREEN="" C_YELLOW="" C_BLUE="" C_CYAN=""
fi

info() { echo -e "${C_CYAN}[*]${C_RESET} $*"; }
ok()   { echo -e "  ${C_GREEN}[✓]${C_RESET} $*"; }
warn() { echo -e "  ${C_YELLOW}[!]${C_RESET} $*"; }
err()  { echo -e "${C_RED}[-]${C_RESET} $*"; }

if [ "$(id -u)" -ne 0 ]; then
    warn "Please run install.sh with sudo: sudo bash install.sh"
    exit 1
fi

ARCH="$(uname -m)"
if [ "$ARCH" != "x86_64" ] && [ "$ARCH" != "aarch64" ]; then
    err "Unsupported architecture: ${ARCH}"
    exit 1
fi

if [ ! -e /dev/kvm ]; then
    warn "/dev/kvm not found. Firecracker requires KVM hardware virtualization."
    read -r -p "Continue anyway? [y/N]: " cont_kvm
    [[ "${cont_kvm,,}" == "y" ]] || exit 1
fi

echo -e "${C_BOLD}${C_CYAN}==========================================${C_RESET}"
echo -e "${C_BOLD}      CryoSpawn Interactive Installer     ${C_RESET}"
echo -e "${C_BOLD}${C_CYAN}==========================================${C_RESET}"
echo ""

# 1. Deployment Mode
echo "Select deployment mode:"
echo "  1) Local / LAN only (no domain, direct HTTP on frontend port)"
echo "  2) Public Domain + Nginx (reverse proxy)"
echo "  3) Public Domain + Nginx + Cloudflare Tunnel (zero open router ports)"
read -r -p "Deployment mode [1-3, default 1]: " MODE_CHOICE
MODE_CHOICE="${MODE_CHOICE:-1}"

USE_NGINX=0
USE_CLOUDFLARE=0
PUBLIC_DOMAIN=""
SECURE_COOKIES="0"

case "$MODE_CHOICE" in
    1)
        read -r -p "Also configure local Nginx (.cryo / cryospawn.*)? [y/N]: " local_nginx
        if [[ "${local_nginx,,}" == "y" ]]; then
            USE_NGINX=1
        fi
        ;;
    2)
        USE_NGINX=1
        read -r -p "Enter your domain (e.g. example.com): " PUBLIC_DOMAIN
        PUBLIC_DOMAIN="${PUBLIC_DOMAIN#http://}"
        PUBLIC_DOMAIN="${PUBLIC_DOMAIN#https://}"
        PUBLIC_DOMAIN="${PUBLIC_DOMAIN#.}"
        PUBLIC_DOMAIN="${PUBLIC_DOMAIN%/}"
        read -r -p "Serving over HTTPS (reverse proxy TLS)? [Y/n]: " use_tls
        [[ "${use_tls,,}" != "n" ]] && SECURE_COOKIES="1"
        ;;
    3)
        USE_NGINX=1
        USE_CLOUDFLARE=1
        SECURE_COOKIES="1"
        read -r -p "Enter your Cloudflare domain (e.g. example.com): " PUBLIC_DOMAIN
        PUBLIC_DOMAIN="${PUBLIC_DOMAIN#http://}"
        PUBLIC_DOMAIN="${PUBLIC_DOMAIN#https://}"
        PUBLIC_DOMAIN="${PUBLIC_DOMAIN#.}"
        PUBLIC_DOMAIN="${PUBLIC_DOMAIN%/}"
        ;;
    *)
        echo "[-] Invalid choice."
        exit 1
        ;;
esac

# 2. Bind Hosts & Ports Configuration
echo ""
echo "Configure service bind hosts & ports (press Enter for defaults):"
read -r -p "  C++ Daemon bind host (127.0.0.1=local, 0.0.0.0=LAN) [127.0.0.1]: " BACKEND_HOST
BACKEND_HOST="${BACKEND_HOST:-127.0.0.1}"
read -r -p "  C++ Daemon port [9090]: " BACKEND_PORT
BACKEND_PORT="${BACKEND_PORT:-9090}"
read -r -p "  Tenant Frontend bind host [0.0.0.0]: " FRONTEND_HOST
FRONTEND_HOST="${FRONTEND_HOST:-0.0.0.0}"
read -r -p "  Tenant Frontend port [8080]: " FRONTEND_PORT
FRONTEND_PORT="${FRONTEND_PORT:-8080}"
read -r -p "  Host Admin bind host (127.0.0.1=local, 0.0.0.0=LAN) [0.0.0.0]: " ADMIN_HOST
ADMIN_HOST="${ADMIN_HOST:-0.0.0.0}"
read -r -p "  Host Admin Panel port [9091]: " ADMIN_PORT
ADMIN_PORT="${ADMIN_PORT:-9091}"

NGINX_PORT="80"
if [ "$USE_NGINX" -eq 1 ]; then
    read -r -p "  Nginx HTTP listen port [80]: " NGINX_PORT
    NGINX_PORT="${NGINX_PORT:-80}"
fi

# 3. Non-root User for Frontend Service
DEFAULT_USER="${SUDO_USER:-}"
if [ -z "$DEFAULT_USER" ] || [ "$DEFAULT_USER" = "root" ]; then
    DEFAULT_USER="$(stat -c '%U' "$ROOT_DIR" 2>/dev/null || echo 'root')"
fi
echo ""
read -r -p "Linux user for non-root Frontend service [${DEFAULT_USER}]: " FRONTEND_USER
FRONTEND_USER="${FRONTEND_USER:-$DEFAULT_USER}"
if ! id "$FRONTEND_USER" >/dev/null 2>&1; then
    echo "[-] User '${FRONTEND_USER}' does not exist."
    exit 1
fi
FRONTEND_GROUP="$(id -gn "$FRONTEND_USER")"

# 4. Optional Cleanup
echo ""
read -r -p "Delete non-runtime files (pages/, benchmarks/, tests/, docs/READMEs) at the end? [y/N]: " DO_CLEANUP

echo ""
echo "[*] Installing system dependencies..."
export DEBIAN_FRONTEND=noninteractive
PKGS=(g++ libsqlite3-dev python3 python3-venv python3-pip curl iproute2 iptables openssh-client e2fsprogs util-linux)
if [ "$USE_NGINX" -eq 1 ]; then
    PKGS+=(nginx)
fi
apt-get update -qq
apt-get install -y -qq "${PKGS[@]}"

# 5. Install Firecracker if missing
if ! command -v firecracker >/dev/null 2>&1; then
    echo "[*] Installing Firecracker..."
    FC_VERSION="v1.10.1"
    FC_TMP="$(mktemp -d)"
    curl -fSL "https://github.com/firecracker-microvm/firecracker/releases/download/${FC_VERSION}/firecracker-${FC_VERSION}-${ARCH}.tgz" -o "${FC_TMP}/fc.tgz"
    tar -xzf "${FC_TMP}/fc.tgz" -C "${FC_TMP}"
    install -m 0755 "${FC_TMP}/release-${FC_VERSION}-${ARCH}/firecracker-${FC_VERSION}-${ARCH}" /usr/local/bin/firecracker
    rm -rf "${FC_TMP}"
    echo "  [✓] Firecracker installed at /usr/local/bin/firecracker"
else
    echo "  [✓] Firecracker found at $(command -v firecracker)"
fi

# 6. Download Kernel & RootFS
bash "${ROOT_DIR}/utils/download_assets.sh"

# 7. Ensure Guest SSH Key
SSH_KEY="${ROOT_DIR}/ubuntu-24.04.id_rsa"
if [ ! -f "$SSH_KEY" ]; then
    echo "[*] Generating guest SSH keypair..."
    ssh-keygen -t rsa -b 2048 -N "" -f "$SSH_KEY" -q
fi
chown "${FRONTEND_USER}:${FRONTEND_GROUP}" "$SSH_KEY" "${SSH_KEY}.pub" 2>/dev/null || true
chmod 0600 "$SSH_KEY"

# 8. Compile C++ Daemon
bash "${ROOT_DIR}/utils/cryo_server_compile.sh"

# 9. Python Virtualenv
echo "[*] Setting up Python virtual environment..."
if [ ! -d "${ROOT_DIR}/.venv" ]; then
    python3 -m venv "${ROOT_DIR}/.venv"
fi
"${ROOT_DIR}/.venv/bin/pip" install --upgrade pip -q
"${ROOT_DIR}/.venv/bin/pip" install -r "${ROOT_DIR}/requirements.txt" -q

# 10. Generate / Update .env (preserving existing secrets if present)
ENV_FILE="${ROOT_DIR}/.env"
if [ -f "$ENV_FILE" ]; then
    set -a
    # shellcheck disable=SC1091
    source "$ENV_FILE"
    set +a
fi

SECRET_KEY="${CRYOSPAWN_SECRET_KEY:-$(python3 -c 'import secrets; print(secrets.token_hex(32))')}"
INTERNAL_SECRET="${CRYOSPAWN_INTERNAL_SECRET:-$(python3 -c 'import secrets; print(secrets.token_hex(32))')}"
ADMIN_SECRET_KEY="${CRYOSPAWN_ADMIN_SECRET_KEY:-$(python3 -c 'import secrets; print(secrets.token_hex(32))')}"
ADMIN_USER="${CRYOSPAWN_ADMIN_USER:-hostadmin}"
ADMIN_PASSWORD="${CRYOSPAWN_ADMIN_PASSWORD:-$(python3 -c 'import secrets; print(secrets.token_urlsafe(16))')}"

if [ ! -f "$ENV_FILE" ]; then
    cat > "$ENV_FILE" <<'EOF'
# CryoSpawn Environment Configuration
# Edit this file and run: sudo cryospawn-ctl update
EOF
fi

upsert_env() {
    local key="$1"
    local val="$2"
    if grep -q "^${key}=" "$ENV_FILE"; then
        sed -i "s|^${key}=.*|${key}=${val}|" "$ENV_FILE"
    else
        printf '%s=%s\n' "$key" "$val" >> "$ENV_FILE"
    fi
}

upsert_env "CRYOSPAWN_BACKEND_HOST" "${BACKEND_HOST}"
upsert_env "CRYOSPAWN_BACKEND_PORT" "${BACKEND_PORT}"
upsert_env "CRYOSPAWN_FRONTEND_HOST" "${FRONTEND_HOST}"
upsert_env "CRYOSPAWN_FRONTEND_PORT" "${FRONTEND_PORT}"
upsert_env "CRYOSPAWN_ADMIN_HOST" "${ADMIN_HOST}"
upsert_env "CRYOSPAWN_ADMIN_PORT" "${ADMIN_PORT}"
upsert_env "CRYOSPAWN_NGINX_PORT" "${NGINX_PORT}"
upsert_env "CRYOSPAWN_PUBLIC_DOMAIN" "${PUBLIC_DOMAIN}"
upsert_env "CRYOSPAWN_SECURE_COOKIES" "${SECURE_COOKIES}"
upsert_env "CRYOSPAWN_SECRET_KEY" "${SECRET_KEY}"
upsert_env "CRYOSPAWN_INTERNAL_SECRET" "${INTERNAL_SECRET}"
upsert_env "CRYOSPAWN_ADMIN_USER" "${ADMIN_USER}"
upsert_env "CRYOSPAWN_ADMIN_PASSWORD" "${ADMIN_PASSWORD}"
upsert_env "CRYOSPAWN_ADMIN_SECRET_KEY" "${ADMIN_SECRET_KEY}"
chmod 0640 "$ENV_FILE"
chown "root:${FRONTEND_GROUP}" "$ENV_FILE"

# Ensure runtime directories & DB permissions for non-root frontend
mkdir -p "${ROOT_DIR}/logs" "${ROOT_DIR}/volumes" "${ROOT_DIR}/instances"
chown "${FRONTEND_USER}:${FRONTEND_GROUP}" "${ROOT_DIR}/logs"
if [ -f "${ROOT_DIR}/cryospawn.db" ]; then
    chown "root:${FRONTEND_GROUP}" "${ROOT_DIR}/cryospawn.db"* || true
    chmod 0660 "${ROOT_DIR}/cryospawn.db"* || true
fi

# 11. Nginx Setup
if [ "$USE_NGINX" -eq 1 ]; then
    bash "${ROOT_DIR}/nginx/server.sh" "$FRONTEND_PORT" "$NGINX_PORT"
fi

# 12. Cloudflare Tunnel Setup
if [ "$USE_CLOUDFLARE" -eq 1 ]; then
    if ! command -v cloudflared >/dev/null 2>&1; then
        echo "[*] Installing cloudflared..."
        CF_ARCH="amd64"
        [ "$ARCH" = "aarch64" ] && CF_ARCH="arm64"
        curl -fSL "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-${CF_ARCH}.deb" -o /tmp/cloudflared.deb
        dpkg -i /tmp/cloudflared.deb
        rm -f /tmp/cloudflared.deb
    fi

    if [ ! -f /root/.cloudflared/cert.pem ]; then
        echo "[*] Please authenticate cloudflared in your browser:"
        cloudflared tunnel login
    fi

    TUNNEL_NAME="cryospawn"
    if ! cloudflared tunnel list | grep -qw "$TUNNEL_NAME"; then
        cloudflared tunnel create "$TUNNEL_NAME"
    fi

    TUNNEL_ID="$(cloudflared tunnel list -o json | python3 -c "import sys,json; data=json.load(sys.stdin); print(next((t['id'] for t in data if t.get('name')=='${TUNNEL_NAME}'), ''))")"
    if [ -n "$TUNNEL_ID" ] && [ -n "$PUBLIC_DOMAIN" ]; then
        cloudflared tunnel route dns "$TUNNEL_NAME" "cryospawn.${PUBLIC_DOMAIN}" || true
        cloudflared tunnel route dns "$TUNNEL_NAME" "*.${PUBLIC_DOMAIN}" || true

        mkdir -p /etc/cloudflared
        cat > /etc/cloudflared/config.yml <<EOF
tunnel: ${TUNNEL_ID}
credentials-file: /root/.cloudflared/${TUNNEL_ID}.json

ingress:
  - hostname: "*.${PUBLIC_DOMAIN}"
    service: http://127.0.0.1:${NGINX_PORT}
  - hostname: "${PUBLIC_DOMAIN}"
    service: http://127.0.0.1:${NGINX_PORT}
  - service: http_status:404
EOF
        if [ ! -f /etc/systemd/system/cloudflared.service ]; then
            cloudflared service install || true
        fi
        systemctl enable --now cloudflared || true
        echo "  [✓] Cloudflare Tunnel configured for *.${PUBLIC_DOMAIN} -> 127.0.0.1:${NGINX_PORT}"
    else
        echo "  [!] Could not resolve tunnel ID automatically; configure /etc/cloudflared/config.yml manually."
    fi
fi

# 13. Install Systemd Services
echo "[*] Installing systemd services..."

cat > /etc/systemd/system/cryospawn-daemon.service <<EOF
[Unit]
Description=CryoSpawn C++17 Firecracker Hypervisor Daemon
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
WorkingDirectory=${ROOT_DIR}
EnvironmentFile=${ROOT_DIR}/.env
ExecStart="${ROOT_DIR}/internal/cryospawn"
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/cryospawn-admin.service <<EOF
[Unit]
Description=CryoSpawn Host Admin Panel (Root)
After=network.target cryospawn-daemon.service

[Service]
Type=simple
User=root
WorkingDirectory=${ROOT_DIR}
EnvironmentFile=${ROOT_DIR}/.env
ExecStart="${ROOT_DIR}/.venv/bin/python" -m admin.app
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/cryospawn-frontend.service <<EOF
[Unit]
Description=CryoSpawn Tenant Web Frontend (Non-Root)
After=network.target cryospawn-daemon.service

[Service]
Type=simple
User=${FRONTEND_USER}
Group=${FRONTEND_GROUP}
WorkingDirectory=${ROOT_DIR}
EnvironmentFile=${ROOT_DIR}/.env
ExecStart="${ROOT_DIR}/.venv/bin/python" "${ROOT_DIR}/frontend/app.py"
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

chmod +x "${ROOT_DIR}/utils/cryospawn-ctl.sh"
ln -sf "${ROOT_DIR}/utils/cryospawn-ctl.sh" /usr/local/bin/cryospawn-ctl
ln -sf "${ROOT_DIR}/utils/cryospawn-ctl.sh" /usr/local/bin/cryospawn

systemctl daemon-reload
systemctl enable --now cryospawn-daemon.service
systemctl enable --now cryospawn-admin.service
systemctl enable --now cryospawn-frontend.service

# 14. Optional Cleanup of Non-Runtime Files
if [[ "${DO_CLEANUP,,}" == "y" ]]; then
    echo "[*] Removing non-runtime documentation, test, and benchmark files..."
    rm -rf \
        "${ROOT_DIR}/pages" \
        "${ROOT_DIR}/benchmarks" \
        "${ROOT_DIR}/tests" \
        "${ROOT_DIR}/.github" \
        "${ROOT_DIR}/downloads" \
        "${ROOT_DIR}/README.md" \
        "${ROOT_DIR}/DESIGN.md" \
        "${ROOT_DIR}/ROADMAP.md" \
        "${ROOT_DIR}/zensical.toml" \
        "${ROOT_DIR}/nsdi20-paper-agache.pdf"
    echo "  [✓] Cleanup complete."
fi

echo ""
echo -e "${C_BOLD}${C_GREEN}==========================================${C_RESET}"
echo -e "${C_BOLD}       CryoSpawn Installation Ready!      ${C_RESET}"
echo -e "${C_BOLD}${C_GREEN}==========================================${C_RESET}"
if [ -n "$PUBLIC_DOMAIN" ]; then
    echo -e "  ${C_CYAN}Tenant Dashboard${C_RESET} : https://cryospawn.${PUBLIC_DOMAIN}"
else
    echo -e "  ${C_CYAN}Tenant Dashboard${C_RESET} : http://localhost:${FRONTEND_PORT}"
fi
echo -e "  ${C_CYAN}Host Admin Panel${C_RESET} : http://127.0.0.1:${ADMIN_PORT}  ${C_DIM}(user: ${ADMIN_USER})${C_RESET}"
echo -e "  ${C_CYAN}Admin Password${C_RESET}   : ${C_YELLOW}${ADMIN_PASSWORD}${C_RESET}  ${C_DIM}(saved in .env)${C_RESET}"
echo -e "  ${C_CYAN}Control CLI${C_RESET}      : sudo cryospawn-ctl [start|stop|update|status]"
echo ""
cryospawn-ctl status || true
