#!/usr/bin/env bash
set -euo pipefail

# CryoSpawn All-in-One Service Controller
# Supports: start | stop | update (reloads .env, syncs ports/Nginx, restarts services) | status

SOURCE="${BASH_SOURCE[0]}"
while [ -L "$SOURCE" ]; do
    DIR="$(cd -P "$(dirname "$SOURCE")" && pwd)"
    SOURCE="$(readlink "$SOURCE")"
    [[ "$SOURCE" != /* ]] && SOURCE="$DIR/$SOURCE"
done
SCRIPT_DIR="$(cd -P "$(dirname "$SOURCE")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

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

info()    { echo -e "${C_CYAN}[*]${C_RESET} $*"; }
ok()      { echo -e "  ${C_GREEN}[✓]${C_RESET} $*"; }
warn()    { echo -e "  ${C_YELLOW}[!]${C_RESET} $*"; }
err()     { echo -e "${C_RED}[-]${C_RESET} $*"; }

SUDO=""
if [ "$(id -u)" -ne 0 ]; then
    SUDO="sudo"
fi

unit_exists() {
    [ -f "/etc/systemd/system/${1}.service" ] || [ -f "/lib/systemd/system/${1}.service" ]
}

is_port_listening() {
    local port="$1"
    if command -v ss >/dev/null 2>&1; then
        ss -ltn 2>/dev/null | grep -qE "[:.]${port}\b"
    else
        python3 -c "import socket; s=socket.socket(); s.settimeout(0.2); s.connect(('127.0.0.1', int('${port}'))); s.close()" 2>/dev/null
    fi
}

load_env() {
    if [ -f "${ROOT_DIR}/.env" ]; then
        set -a
        # shellcheck disable=SC1091
        source "${ROOT_DIR}/.env"
        set +a
    fi
}

env_has_key() {
    local key="$1"
    local env_file="${ROOT_DIR}/.env"
    [ -f "$env_file" ] && grep -qE "^[[:space:]]*${key}=" "$env_file"
}

prompt_missing_env() {
    local key="$1"
    local label="$2"
    local default_val="$3"
    local env_file="${ROOT_DIR}/.env"
    if env_has_key "$key"; then
        return 0
    fi
    local val=""
    read -r -p "  ${label} [${default_val}]: " val
    val="${val:-$default_val}"
    echo "${key}=${val}" >> "$env_file"
}

ensure_env_fields() {
    local env_file="${ROOT_DIR}/.env"
    if [ ! -f "$env_file" ]; then
        warn "No .env found at ${env_file}; creating one..."
        printf "# CryoSpawn Environment Configuration\n" > "$env_file"
    fi

    local missing=0
    for k in CRYOSPAWN_BACKEND_HOST CRYOSPAWN_BACKEND_PORT CRYOSPAWN_FRONTEND_HOST CRYOSPAWN_FRONTEND_PORT CRYOSPAWN_ADMIN_HOST CRYOSPAWN_ADMIN_PORT CRYOSPAWN_NGINX_PORT CRYOSPAWN_PUBLIC_DOMAIN CRYOSPAWN_SECURE_COOKIES CRYOSPAWN_SECRET_KEY CRYOSPAWN_INTERNAL_SECRET CRYOSPAWN_ADMIN_USER CRYOSPAWN_ADMIN_PASSWORD CRYOSPAWN_ADMIN_SECRET_KEY; do
        if ! env_has_key "$k"; then
            missing=1
            break
        fi
    done

    if [ "$missing" -eq 1 ]; then
        info "Checking .env — prompting for missing fields (existing values are kept):"
        prompt_missing_env "CRYOSPAWN_BACKEND_HOST"   "C++ Daemon bind host (0.0.0.0=LAN)" "127.0.0.1"
        prompt_missing_env "CRYOSPAWN_BACKEND_PORT"   "C++ Daemon port"                   "9090"
        prompt_missing_env "CRYOSPAWN_FRONTEND_HOST"  "Tenant Frontend bind host"         "0.0.0.0"
        prompt_missing_env "CRYOSPAWN_FRONTEND_PORT"  "Tenant Frontend port"              "8080"
        prompt_missing_env "CRYOSPAWN_ADMIN_HOST"     "Host Admin bind host (0.0.0.0=LAN)" "0.0.0.0"
        prompt_missing_env "CRYOSPAWN_ADMIN_PORT"     "Host Admin Panel port"             "9091"
        prompt_missing_env "CRYOSPAWN_NGINX_PORT"     "Nginx HTTP listen port"     "80"
        prompt_missing_env "CRYOSPAWN_PUBLIC_DOMAIN"  "Public domain (blank=local)" ""
        prompt_missing_env "CRYOSPAWN_SECURE_COOKIES" "Secure HTTPS cookies (1/0)" "0"
        prompt_missing_env "CRYOSPAWN_ADMIN_USER"     "Host Admin username"        "hostadmin"

        if ! env_has_key "CRYOSPAWN_ADMIN_PASSWORD"; then
            local gen_pw
            gen_pw="$(python3 -c 'import secrets; print(secrets.token_urlsafe(16))')"
            local pw_in=""
            read -r -p "  Host Admin password [auto-generate]: " pw_in
            echo "CRYOSPAWN_ADMIN_PASSWORD=${pw_in:-$gen_pw}" >> "$env_file"
        fi
        if ! env_has_key "CRYOSPAWN_SECRET_KEY"; then
            echo "CRYOSPAWN_SECRET_KEY=$(python3 -c 'import secrets; print(secrets.token_hex(32))')" >> "$env_file"
        fi
        if ! env_has_key "CRYOSPAWN_INTERNAL_SECRET"; then
            echo "CRYOSPAWN_INTERNAL_SECRET=$(python3 -c 'import secrets; print(secrets.token_hex(32))')" >> "$env_file"
        fi
        if ! env_has_key "CRYOSPAWN_ADMIN_SECRET_KEY"; then
            echo "CRYOSPAWN_ADMIN_SECRET_KEY=$(python3 -c 'import secrets; print(secrets.token_hex(32))')" >> "$env_file"
        fi
        ok "Updated ${env_file}"
    fi
    load_env
}

do_install_services() {
    if [ "$(id -u)" -ne 0 ]; then
        err "Please run with sudo: sudo bash utils/cryospawn-ctl.sh install-services"
        exit 1
    fi
    load_env

    local default_user="${SUDO_USER:-}"
    if [ -z "$default_user" ] || [ "$default_user" = "root" ]; then
        default_user="$(stat -c '%U' "$ROOT_DIR" 2>/dev/null || echo 'root')"
    fi
    read -r -p "Linux user for non-root Frontend service [${default_user}]: " frontend_user
    frontend_user="${frontend_user:-$default_user}"
    if ! id "$frontend_user" >/dev/null 2>&1; then
        err "User '${frontend_user}' does not exist."
        exit 1
    fi
    local frontend_group
    frontend_group="$(id -gn "$frontend_user")"

    if [ ! -x "${ROOT_DIR}/internal/cryospawn" ]; then
        info "Compiling C++ daemon..."
        bash "${ROOT_DIR}/utils/cryo_server_compile.sh"
    fi

    ensure_env_fields
    chmod 0640 "${ROOT_DIR}/.env"
    chown "root:${frontend_group}" "${ROOT_DIR}/.env" 2>/dev/null || true

    mkdir -p "${ROOT_DIR}/logs" "${ROOT_DIR}/volumes" "${ROOT_DIR}/instances"
    chown "${frontend_user}:${frontend_group}" "${ROOT_DIR}/logs" 2>/dev/null || true
    if [ -f "${ROOT_DIR}/cryospawn.db" ]; then
        chown "root:${frontend_group}" "${ROOT_DIR}/cryospawn.db"* 2>/dev/null || true
        chmod 0660 "${ROOT_DIR}/cryospawn.db"* 2>/dev/null || true
    fi

    local py_bin="${ROOT_DIR}/.venv/bin/python"
    [ -x "$py_bin" ] || py_bin="$(command -v python3)"
    local admin_bind="${CRYOSPAWN_ADMIN_HOST:-0.0.0.0}:${CRYOSPAWN_ADMIN_PORT:-9091}"
    local frontend_bind="${CRYOSPAWN_FRONTEND_HOST:-0.0.0.0}:${CRYOSPAWN_FRONTEND_PORT:-8080}"
    local admin_exec="\"${py_bin}\" -m admin.app"
    local frontend_exec="\"${py_bin}\" \"${ROOT_DIR}/frontend/app.py\""
    if "$py_bin" -c "import gunicorn" >/dev/null 2>&1; then
        admin_exec="\"${py_bin}\" -m gunicorn --worker-class gthread --workers 1 --threads 16 --timeout 0 --bind ${admin_bind} admin.app:app"
        frontend_exec="\"${py_bin}\" -m gunicorn --worker-class gthread --workers 1 --threads 24 --timeout 0 --bind ${frontend_bind} frontend.app:app"
    fi

    info "Registering systemd services for existing repo (${ROOT_DIR})..."
    cat > /etc/systemd/system/cryospawn-daemon.service <<EOF
[Unit]
Description=CryoSpawn C++17 Firecracker Orchestrator Daemon
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
KillMode=process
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
KillMode=process
WorkingDirectory=${ROOT_DIR}
EnvironmentFile=${ROOT_DIR}/.env
ExecStart=${admin_exec}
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
User=${frontend_user}
Group=${frontend_group}
WorkingDirectory=${ROOT_DIR}
EnvironmentFile=${ROOT_DIR}/.env
ExecStart=${frontend_exec}
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

    ln -sf "${ROOT_DIR}/utils/cryospawn-ctl.sh" /usr/local/bin/cryospawn-ctl
    ln -sf "${ROOT_DIR}/utils/cryospawn-ctl.sh" /usr/local/bin/cryospawn
    systemctl daemon-reload
    systemctl enable cryospawn-daemon.service cryospawn-admin.service cryospawn-frontend.service

    ok "Registered & enabled cryospawn-daemon, cryospawn-admin, cryospawn-frontend"
    ok "Symlinked ${C_BOLD}cryospawn${C_RESET} & ${C_BOLD}cryospawn-ctl${C_RESET} -> /usr/local/bin/"
    echo ""
    echo -e "  Run ${C_CYAN}sudo cryospawn start${C_RESET} (stop any manual daemon/python processes first if ports are in use)."
    echo ""
    do_status
}

do_enable() {
    info "Enabling CryoSpawn services on boot..."
    for unit in cryospawn-daemon cryospawn-admin cryospawn-frontend; do
        if unit_exists "$unit"; then
            $SUDO systemctl enable "$unit"
            ok "Enabled ${C_BOLD}${unit}.service${C_RESET}"
        else
            warn "${unit}.service not installed (run install-services first)"
        fi
    done
    echo ""
    sleep 0.4
    do_status
}

do_disable() {
    info "Disabling CryoSpawn auto-start on boot..."
    for unit in cryospawn-daemon cryospawn-admin cryospawn-frontend; do
        if unit_exists "$unit"; then
            $SUDO systemctl disable "$unit"
            ok "Disabled ${C_BOLD}${unit}.service${C_RESET}"
        fi
    done
    echo ""
    sleep 0.4
    do_status
}

do_start() {
    load_env
    info "Starting CryoSpawn services..."
    for unit in cryospawn-daemon cryospawn-admin cryospawn-frontend; do
        if unit_exists "$unit"; then
            $SUDO systemctl start "$unit"
            ok "Started ${C_BOLD}${unit}.service${C_RESET}"
        else
            warn "${unit}.service not installed (run install.sh first)"
        fi
    done
    if [ -f /etc/nginx/conf.d/cryospawn.conf ] && unit_exists nginx; then
        $SUDO systemctl start nginx || true
    fi
    if [ -f /etc/cloudflared/config.yml ] && unit_exists cloudflared; then
        $SUDO systemctl start cloudflared || true
    fi
    echo -e "${C_GREEN}[✓] Start complete.${C_RESET}"
    echo ""
    sleep 0.4
    do_status
}

do_stop() {
    info "Stopping CryoSpawn services..."
    for unit in cryospawn-frontend cryospawn-admin cryospawn-daemon; do
        if unit_exists "$unit"; then
            $SUDO systemctl stop "$unit" || true
            ok "Stopped ${C_BOLD}${unit}.service${C_RESET}"
        fi
    done
    echo -e "${C_GREEN}[✓] Stop complete.${C_RESET}"
    echo ""
    sleep 0.4
    do_status
}

do_update() {
    info "Applying .env configuration and restarting CryoSpawn..."
    load_env

    local frontend_port="${CRYOSPAWN_FRONTEND_PORT:-8080}"
    local nginx_port="${CRYOSPAWN_NGINX_PORT:-80}"

    if [ -f /etc/nginx/conf.d/cryospawn.conf ] && command -v nginx >/dev/null 2>&1; then
        info "Syncing Nginx (:${nginx_port} -> frontend :${frontend_port})..."
        bash "${ROOT_DIR}/nginx/server.sh" "$frontend_port" "$nginx_port"
    fi

    if [ -f /etc/cloudflared/config.yml ]; then
        if grep -qE "service:\s*http://127\.0\.0\.1:[0-9]+" /etc/cloudflared/config.yml; then
            $SUDO sed -i -E "s|(service:\s*http://127\.0\.0\.1:)[0-9]+|\1${nginx_port}|g" /etc/cloudflared/config.yml
            if unit_exists cloudflared; then
                $SUDO systemctl restart cloudflared || true
                ok "Updated cloudflared local origin port to :${nginx_port}"
            fi
        fi
    fi

    if [ -f /etc/systemd/system/cryospawn-daemon.service ] && ! grep -q '^KillMode=' /etc/systemd/system/cryospawn-daemon.service; then
        $SUDO sed -i '/^\[Service\]/a KillMode=process' /etc/systemd/system/cryospawn-daemon.service
        ok "Patched cryospawn-daemon.service with KillMode=process (preserves running MicroVMs on restart)"
    fi

    $SUDO systemctl daemon-reload
    for unit in cryospawn-daemon cryospawn-admin cryospawn-frontend; do
        if unit_exists "$unit"; then
            $SUDO systemctl restart "$unit"
            ok "Restarted ${C_BOLD}${unit}.service${C_RESET}"
        fi
    done
    echo -e "${C_GREEN}[✓] Configuration applied and services restarted.${C_RESET}"
    echo ""
    sleep 0.4
    do_status
}

print_unit_row() {
    local unit="$1"
    local role="$2"
    local port="$3"

    local active="not-installed"
    local enabled="-"
    if unit_exists "$unit"; then
        active="$(systemctl is-active "$unit" 2>/dev/null | head -n1 || true)"
        [ -n "$active" ] || active="inactive"
        enabled="$(systemctl is-enabled "$unit" 2>/dev/null | head -n1 || true)"
        [ -n "$enabled" ] || enabled="disabled"
    fi

    local active_col="${C_RED}${active}${C_RESET}"
    if [ "$active" = "active" ]; then
        active_col="${C_GREEN}${active}${C_RESET}"
    elif [ "$active" = "activating" ] || [ "$active" = "reloading" ]; then
        active_col="${C_YELLOW}${active}${C_RESET}"
    elif [ "$active" = "not-installed" ]; then
        active_col="${C_DIM}${active}${C_RESET}"
    fi

    local enabled_col="${C_YELLOW}${enabled}${C_RESET}"
    if [ "$enabled" = "enabled" ]; then
        enabled_col="${C_CYAN}${enabled}${C_RESET}"
    elif [ "$enabled" = "-" ]; then
        enabled_col="${C_DIM}-${C_RESET}"
    fi

    local port_plain="-"
    local port_color="${C_DIM}"
    if [ -n "$port" ] && [ "$port" != "-" ]; then
        if is_port_listening "$port"; then
            port_plain=":${port} (listening)"
            port_color="${C_GREEN}"
        else
            port_plain=":${port} (closed)"
        fi
    elif [ "$unit" = "cloudflared" ]; then
        port_plain="outbound tunnel"
    fi

    local port_padded
    printf -v port_padded "%-19s" "$port_plain"
    local port_str="${port_color}${port_padded}${C_RESET}"

    printf "  %-26s %-22b %-20b %b %s\n" \
        "${unit}.service" "$active_col" "$enabled_col" "$port_str" "${C_DIM}${role}${C_RESET}"
}

do_status() {
    load_env
    local backend_host="${CRYOSPAWN_BACKEND_HOST:-127.0.0.1}"
    local backend_port="${CRYOSPAWN_BACKEND_PORT:-9090}"
    local admin_host="${CRYOSPAWN_ADMIN_HOST:-0.0.0.0}"
    local admin_port="${CRYOSPAWN_ADMIN_PORT:-9091}"
    local frontend_host="${CRYOSPAWN_FRONTEND_HOST:-0.0.0.0}"
    local frontend_port="${CRYOSPAWN_FRONTEND_PORT:-8080}"
    local nginx_port="${CRYOSPAWN_NGINX_PORT:-80}"
    local pub_domain="${CRYOSPAWN_PUBLIC_DOMAIN:-}"

    echo -e "${C_BOLD}${C_BLUE}CryoSpawn Services & Ports${C_RESET}"
    printf "  ${C_DIM}%-26s %-13s %-11s %-19s %s${C_RESET}\n" "SERVICE" "ACTIVE" "ENABLED" "PORT" "ROLE"
    print_unit_row "cryospawn-daemon"   "root · C++ Orchestrator (${backend_host})"   "$backend_port"
    print_unit_row "cryospawn-admin"    "root · host admin (${admin_host})"          "$admin_port"
    print_unit_row "cryospawn-frontend" "non-root · tenant UI (${frontend_host})"    "$frontend_port"
    if unit_exists nginx || [ -f /etc/nginx/conf.d/cryospawn.conf ]; then
        print_unit_row "nginx"          "ingress proxy"             "$nginx_port"
    fi
    if unit_exists cloudflared || [ -f /etc/cloudflared/config.yml ]; then
        print_unit_row "cloudflared"    "Cloudflare Tunnel"         "-"
    fi

    echo ""
    echo -e "${C_BOLD}Endpoints:${C_RESET}"
    echo -e "  ${C_CYAN}Daemon API${C_RESET}   : http://${backend_host}:${backend_port}"
    echo -e "  ${C_CYAN}Host Admin${C_RESET}   : http://${admin_host}:${admin_port}"
    if [ -n "$pub_domain" ]; then
        echo -e "  ${C_CYAN}Tenant UI${C_RESET}    : https://cryospawn.${pub_domain} ${C_DIM}(bind: http://${frontend_host}:${frontend_port})${C_RESET}"
    else
        echo -e "  ${C_CYAN}Tenant UI${C_RESET}    : http://${frontend_host}:${frontend_port}"
    fi
}

ACTION="${1:-}"
if [ -z "$ACTION" ]; then
    echo -e "${C_BOLD}${C_CYAN}==========================================${C_RESET}"
    echo -e "${C_BOLD}       CryoSpawn Service Controller       ${C_RESET}"
    echo -e "${C_BOLD}${C_CYAN}==========================================${C_RESET}"
    echo -e "  ${C_GREEN}1)${C_RESET} Start CryoSpawn services"
    echo -e "  ${C_RED}2)${C_RESET} Stop CryoSpawn services"
    echo -e "  ${C_YELLOW}3)${C_RESET} Update / Apply .env config & restart"
    echo -e "  ${C_CYAN}4)${C_RESET} Register systemd services for this existing repo"
    echo -e "  ${C_BLUE}5)${C_RESET} Enable auto-start on boot"
    echo -e "  ${C_DIM}6)${C_RESET} Disable auto-start on boot"
    echo ""
    read -r -p "Choose an option [1-6]: " choice
    case "$choice" in
        1) ACTION="start" ;;
        2) ACTION="stop" ;;
        3) ACTION="update" ;;
        4) ACTION="install-services" ;;
        5) ACTION="enable" ;;
        6) ACTION="disable" ;;
        *) err "Invalid choice."; exit 1 ;;
    esac
fi

case "$ACTION" in
    start) do_start ;;
    stop) do_stop ;;
    update|reload) do_update ;;
    restart) do_stop && do_start ;;
    enable) do_enable ;;
    disable) do_disable ;;
    install-services|register) do_install_services ;;
    status) do_status ;;
    *)
        echo "Usage: $(basename "$0") [start|stop|restart|update|enable|disable|status|install-services]"
        exit 1
        ;;
esac
