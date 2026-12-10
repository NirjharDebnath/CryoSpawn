"""Shared configuration, auth helpers, and path resolvers for CryoSpawn Admin."""

import os
import re
import secrets
from functools import wraps

from flask import jsonify, session

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def load_dotenv() -> None:
    """Load key=value pairs from `.env` into os.environ without overwriting existing variables."""
    env_path = os.path.join(ROOT_DIR, ".env")
    if not os.path.isfile(env_path):
        return
    try:
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                k, v = s.split("=", 1)
                k = k.strip()
                v = v.strip()
                if len(v) >= 2 and ((v[0] == v[-1] == '"') or (v[0] == v[-1] == "'")):
                    v = v[1:-1]
                if k and k not in os.environ:
                    os.environ[k] = v
    except OSError:
        pass


load_dotenv()
LOG_DIR = os.path.join(ROOT_DIR, "logs")
DAEMON_LOG_PATH = os.path.join(LOG_DIR, "cryospawn.log")
DAEMON_PID_PATH = "/tmp/cryospawn_daemon.pid"

VM_UUID_RE = re.compile(r"^(?:vm-)?[a-fA-F0-9]{4,64}\Z")
SQLITE_TABLE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\Z")
ROOTFS_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.ext4\Z")

_BOOT_FALLBACK_PASSWORD = None


def get_backend_port() -> int:
    return int(os.environ.get("CRYOSPAWN_BACKEND_PORT", "9090"))


def get_backend_url() -> str:
    return os.environ.get("CRYOSPAWN_BACKEND_URL", f"http://127.0.0.1:{get_backend_port()}")


def get_db_path() -> str:
    return os.environ.get("CRYOSPAWN_DB_PATH", os.path.join(ROOT_DIR, "cryospawn.db"))


def get_daemon_bin() -> str:
    return os.environ.get("CRYOSPAWN_DAEMON_BIN", os.path.join(ROOT_DIR, "internal", "cryospawn"))


def get_kernel_dir() -> str:
    env_k = os.environ.get("CRYOSPAWN_KERNEL_PATH")
    if env_k:
        return os.path.dirname(os.path.abspath(env_k))
    return os.path.join(ROOT_DIR, "vmlinux")


def _active_kernel_marker() -> str:
    return os.path.join(get_kernel_dir(), ".active_kernel")


def get_kernel_path() -> str:
    env_k = os.environ.get("CRYOSPAWN_KERNEL_PATH")
    if env_k:
        return os.path.abspath(env_k)
    marker = _active_kernel_marker()
    if os.path.isfile(marker):
        try:
            with open(marker, "r", encoding="utf-8") as f:
                name = f.read().strip()
            if name and "/" not in name and ".." not in name:
                candidate = os.path.join(get_kernel_dir(), name)
                if os.path.isfile(candidate):
                    return candidate
        except OSError:
            pass
    default_k = os.path.join(get_kernel_dir(), "ubuntu-vmlinux.bin")
    if os.path.isfile(default_k):
        return default_k
    kdir = get_kernel_dir()
    if os.path.isdir(kdir):
        for fname in sorted(os.listdir(kdir)):
            if not fname.startswith(".") and os.path.isfile(os.path.join(kdir, fname)):
                return os.path.join(kdir, fname)
    return default_k


def set_active_kernel_name(name: str) -> str:
    if not name or "/" in name or "\\" in name or ".." in name:
        raise ValueError("Invalid kernel filename")
    target = os.path.join(get_kernel_dir(), name)
    if not os.path.isfile(target):
        raise FileNotFoundError(f"Kernel not found: {name}")
    with open(_active_kernel_marker(), "w", encoding="utf-8") as f:
        f.write(name)
    return target


def get_ssh_key_path() -> str:
    return os.environ.get("CRYOSPAWN_SSH_KEY_PATH", os.path.join(ROOT_DIR, "ubuntu-24.04.id_rsa"))


def get_rootfs_dir() -> str:
    env_rf = os.environ.get("CRYOSPAWN_ROOTFS_PATH")
    if env_rf:
        return os.path.dirname(os.path.abspath(env_rf))
    return os.path.join(ROOT_DIR, "rootfs")


def _active_marker_path() -> str:
    return os.path.join(get_rootfs_dir(), ".active_rootfs")


def get_active_rootfs_path() -> str:
    env_rf = os.environ.get("CRYOSPAWN_ROOTFS_PATH")
    if env_rf:
        return os.path.abspath(env_rf)
    marker = _active_marker_path()
    if os.path.isfile(marker):
        try:
            with open(marker, "r", encoding="utf-8") as f:
                name = f.read().strip()
            if ROOTFS_NAME_RE.match(name):
                candidate = os.path.join(get_rootfs_dir(), name)
                if os.path.isfile(candidate):
                    return candidate
        except OSError:
            pass
    default_rf = os.path.join(get_rootfs_dir(), "ubuntu-rootfs.ext4")
    if os.path.isfile(default_rf):
        return default_rf
    rdir = get_rootfs_dir()
    if os.path.isdir(rdir):
        for fname in sorted(os.listdir(rdir)):
            if ROOTFS_NAME_RE.match(fname) and os.path.isfile(os.path.join(rdir, fname)):
                return os.path.join(rdir, fname)
    return default_rf


def set_active_rootfs_name(name: str) -> str:
    if not ROOTFS_NAME_RE.match(name):
        raise ValueError("Invalid rootfs filename (must end in .ext4)")
    target = os.path.join(get_rootfs_dir(), name)
    if not os.path.isfile(target):
        raise FileNotFoundError(f"RootFS not found: {name}")
    with open(_active_marker_path(), "w", encoding="utf-8") as f:
        f.write(name)
    return target


def fix_db_perms(db_path: str) -> None:
    try:
        dir_gid = os.stat(ROOT_DIR).st_gid
    except OSError:
        dir_gid = -1
    for ext in ("", "-wal", "-shm"):
        p = db_path + ext
        if os.path.exists(p):
            try:
                if os.geteuid() == 0 and dir_gid >= 0:
                    os.chown(p, -1, dir_gid)
                os.chmod(p, 0o660)
            except OSError:
                pass


def get_fallback_password() -> str:
    global _BOOT_FALLBACK_PASSWORD
    env_pw = os.environ.get("CRYOSPAWN_ADMIN_PASSWORD", "")
    if env_pw:
        return env_pw
    if _BOOT_FALLBACK_PASSWORD is None:
        _BOOT_FALLBACK_PASSWORD = secrets.token_urlsafe(12)
    return _BOOT_FALLBACK_PASSWORD


def daemon_headers() -> dict:
    load_dotenv()
    headers = {"X-User-ID": "1", "X-Role": "admin"}
    sec = os.environ.get("CRYOSPAWN_INTERNAL_SECRET", "")
    if sec:
        headers["X-Internal-Secret"] = sec
    return headers


def admin_required(fn):
    """Decorator that rejects unauthenticated admin API requests with HTTP 401."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("admin_authenticated"):
            return jsonify({"error": "Admin authentication required"}), 401
        return fn(*args, **kwargs)

    return wrapper
