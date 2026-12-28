"""CryoSpawn Tenant Web Frontend (non-root Flask app): handles user auth, projects, UI pages, WebSocket SSH console, and API proxying to the C++ daemon."""

from flask import Flask, send_from_directory, request, Response, session, redirect, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
import requests
import os
import re
import http.client
import json
import secrets
import socket

try:
    from frontend.ws_console import accept_ws_connection, bridge_websocket_to_pty, close_ws_socket
    from frontend.quotas import (
        check_vm_quota,
        check_volume_quota,
        delete_user_cascade,
        get_resource_summary,
    )
except ImportError:
    from ws_console import accept_ws_connection, bridge_websocket_to_pty, close_ws_socket
    from quotas import (
        check_vm_quota,
        check_volume_quota,
        delete_user_cascade,
        get_resource_summary,
    )

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


def _load_dotenv():
    """Load key=value pairs from `.env` into os.environ without overwriting existing variables."""
    env_path = os.path.join(ROOT_DIR, '.env')
    if not os.path.isfile(env_path):
        return
    try:
        with open(env_path, 'r', encoding='utf-8') as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith('#') or '=' not in s:
                    continue
                k, v = s.split('=', 1)
                k = k.strip()
                v = v.strip()
                if len(v) >= 2 and ((v[0] == v[-1] == '"') or (v[0] == v[-1] == "'")):
                    v = v[1:-1]
                if k and k not in os.environ:
                    os.environ[k] = v
    except OSError:
        pass


def get_internal_secret():
    _load_dotenv()
    return os.environ.get('CRYOSPAWN_INTERNAL_SECRET', '')


_load_dotenv()

app = Flask(__name__, static_folder='ui')
app.secret_key = os.environ.get('CRYOSPAWN_SECRET_KEY') or secrets.token_hex(32)
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
if os.environ.get('CRYOSPAWN_SECURE_COOKIES', '0') == '1':
    app.config['SESSION_COOKIE_SECURE'] = True
BACKEND_PORT = os.environ.get('CRYOSPAWN_BACKEND_PORT', '9090')
BACKEND_URL = os.environ.get('CRYOSPAWN_BACKEND_URL', f'http://127.0.0.1:{BACKEND_PORT}')
INTERNAL_SECRET = get_internal_secret()
DB_PATH = os.environ.get('CRYOSPAWN_DB_PATH', os.path.abspath(os.path.join(os.path.dirname(__file__), '../cryospawn.db')))
SSH_KEY_PATH = os.environ.get('CRYOSPAWN_SSH_KEY_PATH', os.path.abspath(os.path.join(os.path.dirname(__file__), '../ubuntu-24.04.id_rsa')))
PUBLIC_DOMAIN = os.environ.get('CRYOSPAWN_PUBLIC_DOMAIN', 'zibai.space').strip().lstrip('.')

PROJECT_NAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._ -]{0,63}\Z')
VM_UUID_RE = re.compile(r'^(?:vm-)?[a-fA-F0-9]{4,64}\Z')


def get_db_path():
    return os.environ.get('CRYOSPAWN_DB_PATH', DB_PATH)


def is_valid_project_name(name):
    if not isinstance(name, str):
        return False
    stripped = name.strip()
    if not stripped or '..' in stripped or '/' in stripped or '\\' in stripped:
        return False
    return bool(PROJECT_NAME_RE.match(stripped))


def table_exists(conn, table_name):
    c = conn.cursor()
    c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table_name,))
    return c.fetchone() is not None


def init_db():
    db_path = get_db_path()
    conn = sqlite3.connect(db_path, timeout=10)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT DEFAULT 'user'
                 )''')
    c.execute('''CREATE TABLE IF NOT EXISTS projects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(owner_id, name)
                 )''')
    conn.commit()
    conn.close()

    # Restrict DB permissions to owner + project group (0660)
    try:
        dir_gid = os.stat(ROOT_DIR).st_gid
    except OSError:
        dir_gid = -1
    for ext in ['', '-wal', '-shm']:
        p = db_path + ext
        if os.path.exists(p):
            try:
                if os.geteuid() == 0 and dir_gid >= 0:
                    os.chown(p, -1, dir_gid)
                os.chmod(p, 0o660)
            except Exception:
                pass

init_db()


@app.before_request
def _validate_active_user_session():
    """Verify signed session cookies still belong to an existing user in SQLite."""
    if 'user_id' not in session:
        return None
    if request.path in ('/app.js', '/style.css', '/tailwind.css', '/favicon.svg', '/login', '/api/auth/config', '/api/auth/login', '/api/auth/register'):
        return None
    conn = sqlite3.connect(get_db_path(), timeout=10)
    try:
        c = conn.cursor()
        c.execute("SELECT role, username FROM users WHERE id = ?", (session['user_id'],))
        row = c.fetchone()
    finally:
        conn.close()
    if row is None:
        session.clear()
        if request.path.startswith('/api/') or request.path.startswith('/ws/'):
            return jsonify({"error": "Session invalidated"}), 401
        return redirect('/login')
    session['role'] = row[0]
    session['username'] = row[1]
    return None


@app.after_request
def _prevent_auth_page_caching(response):
    """Prevent browsers/proxies from caching authenticated pages or API responses (blocks Back after logout)."""
    if request.path not in ('/app.js', '/style.css', '/tailwind.css', '/favicon.svg'):
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0, private'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '0'
    return response


# --- AUTH ROUTES ---
def _get_turnstile_config():
    """Return (site_key, secret_key) if optional Cloudflare Turnstile is configured, else (None, None)."""
    site_key = os.environ.get('TURNSTILE_SITE_KEY', '').strip()
    secret_key = os.environ.get('TURNSTILE_SECRET_KEY', '').strip()
    if site_key and secret_key:
        return site_key, secret_key
    return None, None


def _verify_turnstile_token(token, remote_ip=None):
    """Verify a Cloudflare Turnstile token when Turnstile is enabled via .env."""
    _, secret_key = _get_turnstile_config()
    if not secret_key:
        return True, None
    if not isinstance(token, str) or not token.strip():
        return False, "Please complete the verification checkbox"
    payload = {"secret": secret_key, "response": token.strip()}
    if remote_ip:
        payload["remoteip"] = remote_ip
    try:
        resp = requests.post(
            "https://challenges.cloudflare.com/turnstile/v0/siteverify",
            data=payload,
            timeout=5,
        )
        result = resp.json()
        if result.get("success"):
            return True, None
        return False, "Verification failed. Please try again."
    except Exception:
        return False, "Verification service unavailable. Please try again."


@app.route('/api/auth/config', methods=['GET'])
def auth_config():
    """Return public authentication widget configuration (never exposes secrets)."""
    site_key, _ = _get_turnstile_config()
    return jsonify({"turnstile_site_key": site_key})


@app.route('/api/auth/login', methods=['POST'])
def login():
    """Authenticate a tenant user via username/password and store user_id/role in the session."""
    raw_data = request.get_json(silent=True)
    data = raw_data if isinstance(raw_data, dict) else {}
    ok, err = _verify_turnstile_token(
        data.get('cf_turnstile_response') or data.get('cf-turnstile-response'),
        request.headers.get('CF-Connecting-IP') or request.remote_addr,
    )
    if not ok:
        return jsonify({"error": err}), 403
    username = data.get('username')
    password = data.get('password')
    if not isinstance(username, str) or not isinstance(password, str):
        return jsonify({"error": "Invalid credentials"}), 401
    
    conn = sqlite3.connect(get_db_path(), timeout=10)
    c = conn.cursor()
    c.execute("SELECT id, password_hash, role FROM users WHERE username = ?", (username,))
    user = c.fetchone()
    conn.close()
    
    if user and check_password_hash(user[1], password):
        session['user_id'] = user[0]
        session['role'] = user[2]
        session['username'] = username
        return jsonify({"status": "success", "role": user[2]})
    
    return jsonify({"error": "Invalid credentials"}), 401

@app.route('/api/auth/register', methods=['POST'])
def register():
    """Create a new tenant user account and immediately sign them in."""
    raw_data = request.get_json(silent=True)
    data = raw_data if isinstance(raw_data, dict) else {}
    ok, err = _verify_turnstile_token(
        data.get('cf_turnstile_response') or data.get('cf-turnstile-response'),
        request.headers.get('CF-Connecting-IP') or request.remote_addr,
    )
    if not ok:
        return jsonify({"error": err}), 403
    username = data.get('username', '').strip() if isinstance(data.get('username'), str) else ''
    password = data.get('password', '') if isinstance(data.get('password'), str) else ''
    if not username or not password:
        return jsonify({"error": "Username and password are required"}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters"}), 400

    conn = sqlite3.connect(get_db_path(), timeout=10)
    c = conn.cursor()
    try:
        c.execute("INSERT INTO users (username, password_hash, role) VALUES (?, ?, 'user')",
                  (username, generate_password_hash(password)))
        conn.commit()
        user_id = c.lastrowid
        conn.close()
        session['user_id'] = user_id
        session['username'] = username
        session['role'] = 'user'
        return jsonify({"status": "success", "role": "user"}), 201
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({"error": "Username already exists"}), 400

@app.route('/api/auth/change-password', methods=['POST'])
def change_password():
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    raw_data = request.get_json(silent=True)
    data = raw_data if isinstance(raw_data, dict) else {}
    curr_pw = data.get('current_password', '') if isinstance(data.get('current_password'), str) else ''
    new_pw = data.get('new_password', '') if isinstance(data.get('new_password'), str) else ''
    if not curr_pw or not new_pw:
        return jsonify({"error": "Current and new password are required"}), 400
    if len(new_pw) < 6:
        return jsonify({"error": "New password must be at least 6 characters"}), 400

    conn = sqlite3.connect(get_db_path(), timeout=10)
    c = conn.cursor()
    c.execute("SELECT password_hash FROM users WHERE id = ?", (session['user_id'],))
    row = c.fetchone()
    if not row or not check_password_hash(row[0], curr_pw):
        conn.close()
        return jsonify({"error": "Current password incorrect"}), 400

    c.execute("UPDATE users SET password_hash = ? WHERE id = ?",
              (generate_password_hash(new_pw), session['user_id']))
    conn.commit()
    conn.close()
    return jsonify({"status": "success", "message": "Password updated successfully"})

@app.route('/api/auth/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({"status": "success"})

@app.route('/api/auth/me', methods=['GET'])
def get_me():
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    return jsonify({
        "user_id": session['user_id'],
        "username": session['username'],
        "role": session['role'],
        "public_domain": os.environ.get('CRYOSPAWN_PUBLIC_DOMAIN', PUBLIC_DOMAIN).strip().lstrip('.'),
    })


@app.route('/api/config', methods=['GET'])
def get_public_config():
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    return jsonify({
        "public_domain": os.environ.get('CRYOSPAWN_PUBLIC_DOMAIN', PUBLIC_DOMAIN).strip().lstrip('.'),
    })


@app.route('/api/resources/summary', methods=['GET'])
def resource_summary():
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    return jsonify(get_resource_summary(get_db_path(), ROOT_DIR, user_id=session['user_id']))


@app.route('/api/auth/delete-account', methods=['POST'])
def delete_own_account():
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    raw_data = request.get_json(silent=True)
    data = raw_data if isinstance(raw_data, dict) else {}
    password = data.get('password', '') if isinstance(data.get('password'), str) else ''
    if not password:
        return jsonify({"error": "Password confirmation is required"}), 400

    db_path = get_db_path()
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        c = conn.cursor()
        c.execute("SELECT password_hash FROM users WHERE id = ?", (session['user_id'],))
        row = c.fetchone()
    finally:
        conn.close()

    if not row or not check_password_hash(row[0], password):
        return jsonify({"error": "Incorrect password"}), 401

    admin_headers = {'X-User-ID': '1', 'X-Role': 'admin'}
    if INTERNAL_SECRET:
        admin_headers['X-Internal-Secret'] = INTERNAL_SECRET

    res = delete_user_cascade(db_path, ROOT_DIR, session['user_id'], BACKEND_URL, admin_headers)
    session.clear()
    return jsonify({"status": "account_deleted", **res}), 200

# --- PROJECT ROUTES (Multi-tenant scoped by session['user_id']) ---
def _get_user_projects_map(conn, user_id):
    c = conn.cursor()
    projects_map = {}
    if table_exists(conn, 'projects'):
        c.execute(
            "SELECT name, description, created_at FROM projects WHERE owner_id = ? ORDER BY name COLLATE NOCASE ASC",
            (user_id,)
        )
        for name, description, created_at in c.fetchall():
            projects_map[name] = {
                "name": name,
                "description": description or "",
                "created_at": created_at,
                "persisted": True,
                "vm_count": 0,
                "running_count": 0,
                "hibernated_count": 0,
                "stopped_count": 0,
                "booting_count": 0,
            }

    if table_exists(conn, 'vms'):
        c.execute("SELECT project_name, status FROM vms WHERE owner_id = ?", (user_id,))
        for proj_name, status in c.fetchall():
            pname = (proj_name or '').strip() or 'default'
            if pname not in projects_map:
                projects_map[pname] = {
                    "name": pname,
                    "description": "",
                    "created_at": None,
                    "persisted": False,
                    "vm_count": 0,
                    "running_count": 0,
                    "hibernated_count": 0,
                    "stopped_count": 0,
                    "booting_count": 0,
                }
            entry = projects_map[pname]
            entry["vm_count"] += 1
            if status == "running":
                entry["running_count"] += 1
            elif status == "hibernated":
                entry["hibernated_count"] += 1
            elif status == "stopped":
                entry["stopped_count"] += 1
            else:
                entry["booting_count"] += 1

    return projects_map


@app.route('/api/projects', methods=['GET'])
def list_projects():
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    conn = sqlite3.connect(get_db_path(), timeout=10)
    try:
        projects_map = _get_user_projects_map(conn, session['user_id'])
        ordered = sorted(
            projects_map.values(),
            key=lambda p: (0 if p["name"] == "default" else 1, p["name"].lower())
        )
        return jsonify(ordered), 200
    finally:
        conn.close()


@app.route('/api/projects', methods=['POST'])
def create_project():
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    raw_data = request.get_json(silent=True)
    data = raw_data if isinstance(raw_data, dict) else {}
    name = (data.get('name') or '').strip() if isinstance(data.get('name'), str) else ''
    raw_desc = data.get('description', '')
    description = raw_desc.strip()[:200] if isinstance(raw_desc, str) else ''

    if not is_valid_project_name(name):
        return jsonify({
            "error": "Invalid project name. Use 1-64 characters: letters, numbers, spaces, '.', '_', or '-'."
        }), 400

    conn = sqlite3.connect(get_db_path(), timeout=10)
    try:
        c = conn.cursor()
        c.execute('''CREATE TABLE IF NOT EXISTS projects (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        owner_id INTEGER NOT NULL,
                        name TEXT NOT NULL,
                        description TEXT DEFAULT '',
                        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE(owner_id, name)
                     )''')
        try:
            c.execute(
                "INSERT INTO projects (owner_id, name, description) VALUES (?, ?, ?)",
                (session['user_id'], name, description)
            )
            conn.commit()
        except sqlite3.IntegrityError:
            return jsonify({"error": f"Project '{name}' already exists"}), 409

        projects_map = _get_user_projects_map(conn, session['user_id'])
        return jsonify({"status": "created", "project": projects_map[name]}), 201
    finally:
        conn.close()


@app.route('/api/projects/<project_name>', methods=['GET'])
def get_project_detail(project_name):
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    pname = project_name.strip()
    if not pname:
        return jsonify({"error": "Invalid project name"}), 400

    conn = sqlite3.connect(get_db_path(), timeout=10)
    try:
        projects_map = _get_user_projects_map(conn, session['user_id'])
        if pname not in projects_map:
            return jsonify({"error": "Project not found"}), 404
        return jsonify(projects_map[pname]), 200
    finally:
        conn.close()


@app.route('/api/projects/<project_name>', methods=['DELETE'])
def delete_project(project_name):
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    pname = project_name.strip()
    if not pname:
        return jsonify({"error": "Invalid project name"}), 400

    conn = sqlite3.connect(get_db_path(), timeout=10)
    try:
        c = conn.cursor()
        if table_exists(conn, 'vms'):
            if pname == 'default':
                c.execute(
                    "SELECT COUNT(*) FROM vms WHERE owner_id = ? AND (TRIM(COALESCE(project_name, '')) = '' OR TRIM(project_name) = 'default')",
                    (session['user_id'],)
                )
            else:
                c.execute(
                    "SELECT COUNT(*) FROM vms WHERE owner_id = ? AND TRIM(COALESCE(project_name, '')) = ?",
                    (session['user_id'], pname)
                )
            if c.fetchone()[0] > 0:
                return jsonify({
                    "error": "Cannot delete a project with active MicroVMs. Delete its MicroVMs first."
                }), 400

        if not table_exists(conn, 'projects'):
            return jsonify({"error": "Project not found"}), 404

        c.execute(
            "DELETE FROM projects WHERE owner_id = ? AND name = ?",
            (session['user_id'], pname)
        )
        conn.commit()
        if c.rowcount == 0:
            return jsonify({"error": "Project not found"}), 404
        return jsonify({"status": "deleted", "name": pname}), 200
    finally:
        conn.close()


# --- UI ROUTES ---
@app.route('/')
def index():
    if 'user_id' in session:
        return redirect('/dashboard')
    return send_from_directory(app.static_folder, 'landing.html')

@app.route('/home')
@app.route('/home/')
def serve_home_landing():
    """Serve the local landing page directly even when the user is already signed in."""
    return send_from_directory(app.static_folder, 'landing.html')

@app.route('/login')
@app.route('/login/')
def serve_login():
    return send_from_directory(app.static_folder, 'login.html')

@app.route('/dashboard')
@app.route('/dashboard/')
@app.route('/volumes')
@app.route('/volumes/')
@app.route('/networks')
@app.route('/networks/')
@app.route('/settings')
@app.route('/settings/')
def serve_protected_pages():
    if 'user_id' not in session:
        return redirect('/login')
    page = request.path.strip('/') + '.html'
    return send_from_directory(app.static_folder, page)

@app.route('/projects')
@app.route('/projects/')
def redirect_projects_index():
    if 'user_id' not in session:
        return redirect('/login')
    return redirect('/dashboard')

@app.route('/projects/<project_name>')
@app.route('/projects/<project_name>/')
def serve_project_page(project_name):
    if 'user_id' not in session:
        return redirect('/login')
    return send_from_directory(app.static_folder, 'project.html')


def _authorize_vm_console(vm_uuid):
    """Verify the current user owns `vm_uuid` and has SSH (port 22) exposed before opening a console."""
    if 'user_id' not in session:
        return None, ("Unauthorized", 401)
    if not isinstance(vm_uuid, str) or not VM_UUID_RE.match(vm_uuid):
        return None, ("Invalid VM UUID", 400)

    headers = {
        'X-User-ID': str(session['user_id']),
        'X-Role': session['role'],
    }
    sec = get_internal_secret()
    if sec:
        headers['X-Internal-Secret'] = sec

    try:
        resp = requests.request(
            method='GET',
            url=f"{BACKEND_URL}/api/vms/{vm_uuid}",
            headers=headers,
            allow_redirects=False,
            timeout=5,
        )
    except requests.exceptions.RequestException as e:
        return None, (f"C++ backend unavailable: {e}", 502)

    if resp.status_code != 200:
        try:
            err = resp.json().get('error', 'Forbidden or not found')
        except Exception:
            err = 'Forbidden or not found'
        return None, (err, resp.status_code)

    vm_data = resp.json()
    if not vm_data.get('ssh_exposed'):
        return None, ("SSH (Port 22) is not enabled for this VM. Enable SSH (Port 22) first.", 400)

    return vm_data, None


@app.route('/console/<vm_uuid>')
@app.route('/console/<vm_uuid>/')
def serve_console_page(vm_uuid):
    if 'user_id' not in session:
        return redirect('/login')
    if not VM_UUID_RE.match(vm_uuid):
        return jsonify({"error": "Invalid VM UUID"}), 400
    return send_from_directory(app.static_folder, 'console.html')


@app.route('/ws/console/<vm_uuid>', websocket=True)
@app.route('/ws/console/<vm_uuid>', websocket=False)
def ws_console(vm_uuid):
    """Upgrade the browser connection to WebSocket and bridge it to the VM's SSH PTY."""
    vm_data, err = _authorize_vm_console(vm_uuid)
    if err is not None:
        msg, code = err
        return jsonify({"error": msg}), code

    canonical_uuid = vm_data.get('uuid') or vm_uuid
    if not VM_UUID_RE.match(canonical_uuid):
        return jsonify({"error": "Invalid VM UUID"}), 400

    sock, ws_err = accept_ws_connection(request)
    if ws_err is not None:
        body, code = ws_err
        return (jsonify(body), code) if body else Response('', status=code)

    hex_id = canonical_uuid[3:] if canonical_uuid.startswith('vm-') else canonical_uuid
    uds_path = f"/tmp/cryo-{hex_id}_22.sock"
    session_name = request.args.get('session', 'main')
    try:
        bridge_websocket_to_pty(sock, uds_path, key_path=SSH_KEY_PATH, session_name=session_name)
    finally:
        close_ws_socket(sock)

    return Response('', status=204)

@app.route('/<path:filename>')
def serve_static(filename):
    if filename == 'index.html':
        if 'user_id' not in session:
            return redirect('/login')
        return redirect('/dashboard')
    if filename.endswith('.html'):
        if filename == 'login.html':
            return send_from_directory(app.static_folder, 'login.html')
        if 'user_id' not in session:
            return redirect('/login')
    return send_from_directory(app.static_folder, filename)

@app.route('/api/<path:path>', methods=['GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'OPTIONS'])
def proxy_api(path):
    if request.method == 'OPTIONS':
        allowed_origin = os.environ.get('CRYOSPAWN_CORS_ORIGIN', request.headers.get('Origin', ''))
        return Response('', status=200, headers={
            'Access-Control-Allow-Origin': allowed_origin or 'http://127.0.0.1:8080',
            'Access-Control-Allow-Methods': 'GET, POST, PUT, DELETE, PATCH, OPTIONS',
            'Access-Control-Allow-Headers': 'Content-Type'
        })

    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized API access"}), 401

    if '..' in path or '\\' in path or '%2e' in path.lower() or path.startswith('/'):
        return jsonify({"error": "Invalid API path"}), 400

    # Basic CSRF/Origin protection for browser requests carrying Origin
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        origin = request.headers.get('Origin', '')
        if origin:
            from urllib.parse import urlparse
            orig_host = urlparse(origin).netloc
            if orig_host and request.host and orig_host != request.host:
                return jsonify({"error": "Cross-origin request forbidden"}), 403

    raw_body = request.get_data()
    if request.method == 'POST' and path.rstrip('/') == 'vms':
        payload = request.get_json(force=True, silent=True) if raw_body else {}
        if not isinstance(payload, dict):
            return jsonify({"error": "Invalid JSON payload."}), 400
        raw_proj = payload.get('project')
        if raw_proj is None:
            target_proj = 'default'
        else:
            if not isinstance(raw_proj, str):
                return jsonify({"error": "Invalid project name."}), 400
            stripped_proj = raw_proj.strip()
            if stripped_proj and not is_valid_project_name(stripped_proj):
                return jsonify({
                    "error": "Invalid project name. Use 1-64 characters: letters, numbers, spaces, '.', '_', or '-'."
                }), 400
            target_proj = stripped_proj or 'default'

        conn = sqlite3.connect(get_db_path(), timeout=10)
        try:
            c = conn.cursor()
            if not table_exists(conn, 'projects'):
                return jsonify({"error": f"Project '{target_proj}' does not exist. Create the project first before deploying a MicroVM."}), 400
            c.execute(
                "SELECT 1 FROM projects WHERE owner_id = ? AND name = ?",
                (session['user_id'], target_proj)
            )
            if c.fetchone() is None:
                return jsonify({"error": f"Project '{target_proj}' does not exist. Create the project first before deploying a MicroVM."}), 400
        finally:
            conn.close()

        payload['project'] = target_proj
        raw_body = json.dumps(payload).encode('utf-8')

        try:
            req_rootfs_gb = max(3, int(payload.get('rootfs_gb', 3)))
        except (TypeError, ValueError):
            req_rootfs_gb = 3
        ok, err_msg = check_vm_quota(get_db_path(), ROOT_DIR, session['user_id'], req_rootfs_gb)
        if not ok:
            return jsonify({"error": err_msg}), 403

    if request.method == 'POST' and path.rstrip('/') == 'volumes' and raw_body:
        vol_payload = request.get_json(force=True, silent=True)
        if isinstance(vol_payload, dict) and 'size_gb' in vol_payload:
            try:
                req_vol_gb = int(vol_payload['size_gb'])
            except (TypeError, ValueError):
                req_vol_gb = 1
            ok, err_msg = check_volume_quota(get_db_path(), ROOT_DIR, req_vol_gb)
            if not ok:
                return jsonify({"error": err_msg}), 403
        
    url = f"{BACKEND_URL}/api/{path}"
    if request.query_string:
        url = f"{url}?{request.query_string.decode('utf-8', errors='replace')}"

    excluded_headers = ['content-encoding', 'content-length', 'transfer-encoding', 'connection', 'host', 'x-user-id', 'x-role', 'x-internal-secret']
    headers = {name: value for (name, value) in request.headers if name.lower() not in excluded_headers}
    
    # INJECT TRUSTED HEADERS
    headers['X-User-ID'] = str(session['user_id'])
    headers['X-Role'] = session['role']
    sec = get_internal_secret()
    if sec:
        headers['X-Internal-Secret'] = sec

    try:
        resp = requests.request(
            method=request.method,
            url=url,
            headers=headers,
            data=raw_body,
            allow_redirects=False,
            timeout=15
        )
        return Response(
            resp.content,
            status=resp.status_code,
            headers=[(name, value) for (name, value) in resp.headers.items() if name.lower() not in excluded_headers]
        )
    except requests.exceptions.RequestException as e:
        return jsonify({"error": "C++ backend unavailable", "details": str(e)}), 502

class _UnixHTTPConnection(http.client.HTTPConnection):
    """HTTP/1.1 client over a local Unix domain socket (used to proxy /vm/<hex>/ to Ghost Proxy)."""
    def __init__(self, uds_path, timeout=30):
        super().__init__("localhost", timeout=timeout)
        self.uds_path = uds_path

    def connect(self):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self.uds_path)
        self.sock = sock


@app.route('/vm/<hex_id>', methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS'])
@app.route('/vm/<hex_id>/', methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS'])
@app.route('/vm/<hex_id>/<path:subpath>', methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS'])
def proxy_vm_http(hex_id, subpath=""):
    """Forward `/vm/<hex>/...` HTTP requests directly to the VM's port-80 Ghost Proxy UDS."""
    if not re.fullmatch(r'[a-f0-9]{8}', hex_id or ''):
        return jsonify({"error": "Invalid VM ID"}), 400
    uds_path = f"/tmp/cryo-{hex_id}_80.sock"
    if not os.path.exists(uds_path):
        return jsonify({"error": "VM HTTP (port 80) proxy is not active"}), 502

    target = f"/{subpath}" if subpath else "/"
    if request.query_string:
        target = f"{target}?{request.query_string.decode('utf-8', errors='replace')}"

    hop_by_hop = {'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization', 'te', 'trailers', 'transfer-encoding', 'upgrade', 'content-length', 'host'}
    fwd_headers = {k: v for k, v in request.headers if k.lower() not in hop_by_hop}
    fwd_headers['Host'] = request.host
    fwd_headers['Connection'] = 'close'

    conn = _UnixHTTPConnection(uds_path, timeout=30)
    try:
        conn.request(request.method, target, body=request.get_data(), headers=fwd_headers)
        resp = conn.getresponse()
        body = resp.read()
        resp_headers = [(k, v) for k, v in resp.getheaders() if k.lower() not in hop_by_hop and k.lower() != 'content-encoding']
        return Response(body, status=resp.status, headers=resp_headers)
    except Exception as e:
        return jsonify({"error": "Failed to reach VM HTTP service", "details": str(e)}), 502
    finally:
        conn.close()


if __name__ == '__main__':
    host = os.environ.get('CRYOSPAWN_FRONTEND_HOST', '0.0.0.0').strip() or '0.0.0.0'
    port = int(os.environ.get('CRYOSPAWN_FRONTEND_PORT', 8080))
    print(f"[*] CryoSpawn Flask Dashboard running on http://{host}:{port}")
    print(f"[*] Proxying API calls to C++ Daemon at {BACKEND_URL}")
    app.run(host=host, port=port, threaded=True)
