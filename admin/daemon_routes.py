"""Daemon lifecycle, host telemetry, emergency cleanup, and global VM proxy routes."""

import os
import shutil
import signal
import socket
import sqlite3
import subprocess
import time

import requests
from flask import Blueprint, Response, jsonify, request, session

from admin.config import (
    DAEMON_LOG_PATH,
    DAEMON_PID_PATH,
    LOG_DIR,
    ROOT_DIR,
    VM_UUID_RE,
    admin_required,
    daemon_headers,
    fix_db_perms,
    get_active_rootfs_path,
    get_backend_port,
    get_backend_url,
    get_daemon_bin,
    get_db_path,
    get_kernel_path,
    get_ssh_key_path,
)
from frontend.ws_console import accept_ws_connection, bridge_websocket_to_pty, close_ws_socket

daemon_bp = Blueprint("admin_daemon", __name__)


DAEMON_LOG_MAX_BYTES = 10 * 1024 * 1024  # 10 MB hard cap
DAEMON_LOG_KEEP_BYTES = 8 * 1024 * 1024  # Keep newest 8 MB on trim


def trim_log_file(path: str, max_bytes: int = DAEMON_LOG_MAX_BYTES, keep_bytes: int = DAEMON_LOG_KEEP_BYTES) -> bool:
    """Keep log file bounded to max_bytes by dropping oldest lines (FIFO queue)."""
    if not os.path.isfile(path):
        return False
    try:
        size = os.path.getsize(path)
        if size <= max_bytes:
            return False
        keep = min(keep_bytes, max_bytes)
        with open(path, "r+b") as f:
            f.seek(max(0, size - keep))
            tail = f.read()
            nl = tail.find(b"\n")
            if nl != -1 and nl + 1 < len(tail):
                tail = tail[nl + 1 :]
            f.seek(0)
            f.write(tail)
            f.truncate()
        return True
    except OSError:
        return False


def _reap_zombies() -> None:
    """Reap any exited child processes so they do not linger as zombies."""
    while True:
        try:
            pid, _ = os.waitpid(-1, os.WNOHANG)
            if pid <= 0:
                break
        except ChildProcessError:
            break
        except OSError:
            break


def _is_pid_alive_non_zombie(pid: int) -> bool:
    if not pid or pid <= 0:
        return False
    _reap_zombies()
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    stat_path = f"/proc/{pid}/stat"
    if os.path.exists(stat_path):
        try:
            with open(stat_path, "r", encoding="utf-8") as f:
                after_comm = f.read().rsplit(")", 1)[-1].strip()
            if after_comm and after_comm[0] in ("Z", "X"):
                return False
        except OSError:
            return False
    return True


def _is_backend_port_open() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", get_backend_port()), timeout=0.2):
            return True
    except OSError:
        return False


def _find_all_daemon_pids() -> list:
    _reap_zombies()
    pids = []
    if os.path.exists(DAEMON_PID_PATH):
        try:
            with open(DAEMON_PID_PATH, "r", encoding="utf-8") as f:
                pid = int(f.read().strip())
            if _is_pid_alive_non_zombie(pid):
                pids.append(pid)
        except (ValueError, OSError):
            pass
    try:
        out = subprocess.check_output(["pgrep", "-x", "cryospawn"], text=True).strip()
        for line in out.splitlines():
            try:
                p = int(line.strip())
                if _is_pid_alive_non_zombie(p) and p not in pids:
                    pids.append(p)
            except ValueError:
                pass
    except (subprocess.CalledProcessError, ValueError, FileNotFoundError):
        pass
    return pids


def find_daemon_pid():
    pids = _find_all_daemon_pids()
    if pids:
        return pids[0]
    if os.path.exists(DAEMON_PID_PATH):
        try:
            os.remove(DAEMON_PID_PATH)
        except OSError:
            pass
    return None


def is_daemon_http_alive() -> bool:
    try:
        r = requests.get(f"{get_backend_url()}/api/vms?all=true", headers=daemon_headers(), timeout=1.5)
        return r.status_code in (200, 401, 403)
    except requests.exceptions.RequestException:
        return False


def _systemd_unit_exists(unit_name: str) -> bool:
    return (
        os.path.exists(f"/etc/systemd/system/{unit_name}.service")
        or os.path.exists(f"/lib/systemd/system/{unit_name}.service")
    )


def _systemctl(action: str, unit_name: str) -> tuple[bool, str]:
    try:
        res = subprocess.run(
            ["systemctl", action, unit_name],
            capture_output=True,
            text=True,
            timeout=20,
        )
        out = (res.stderr or res.stdout or "").strip()
        return res.returncode == 0, out
    except Exception as exc:
        return False, str(exc)


def _get_frontend_port() -> int:
    try:
        return int(os.environ.get("CRYOSPAWN_FRONTEND_PORT", "8080"))
    except ValueError:
        return 8080


def _is_frontend_port_open() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", _get_frontend_port()), timeout=0.3):
            return True
    except OSError:
        return False


def _find_frontend_pids() -> list:
    pids = []
    try:
        out = subprocess.check_output(["pgrep", "-f", "(python.*frontend/app\\.py|gunicorn.*frontend\\.app)"], text=True).strip()
        for line in out.splitlines():
            try:
                p = int(line.strip())
                if p != os.getpid() and _is_pid_alive_non_zombie(p):
                    pids.append(p)
            except ValueError:
                pass
    except (subprocess.CalledProcessError, ValueError, FileNotFoundError):
        pass
    return pids


@daemon_bp.route("/api/admin/daemon/status", methods=["GET"])
@admin_required
def daemon_status():
    """Return live status, PID, port, and active kernel/rootfs info for the C++ daemon."""
    pid = find_daemon_pid()
    http_alive = is_daemon_http_alive()
    return jsonify({
        "running": bool(pid or http_alive),
        "pid": pid,
        "port": get_backend_port(),
        "http_alive": http_alive,
        "backend_url": get_backend_url(),
        "binary_exists": os.path.isfile(get_daemon_bin()),
        "active_rootfs": get_active_rootfs_path(),
        "active_rootfs_name": os.path.basename(get_active_rootfs_path()),
        "active_kernel": get_kernel_path(),
        "active_kernel_name": os.path.basename(get_kernel_path()),
        "is_root": os.geteuid() == 0,
    })


@daemon_bp.route("/api/admin/daemon/start", methods=["POST"])
@admin_required
def daemon_start():
    """Start the C++ daemon via systemd (if installed) or as a detached background process."""
    _reap_zombies()
    existing_pid = find_daemon_pid()
    if existing_pid or is_daemon_http_alive():
        return jsonify({"status": "already_running", "pid": existing_pid}), 200
    if os.geteuid() == 0 and _systemd_unit_exists("cryospawn-daemon"):
        ok, err = _systemctl("start", "cryospawn-daemon")
        if not ok:
            return jsonify({"error": err or "Failed to start cryospawn-daemon.service"}), 500
        for _ in range(20):
            if is_daemon_http_alive():
                fix_db_perms(get_db_path())
                return jsonify({"status": "started", "pid": find_daemon_pid(), "systemd": True}), 200
            time.sleep(0.15)
        return jsonify({"status": "starting", "pid": find_daemon_pid(), "systemd": True}), 200
    daemon_bin = get_daemon_bin()
    if not os.path.isfile(daemon_bin):
        return jsonify({"error": f"Daemon binary not found at {daemon_bin}"}), 404

    rootfs_path = get_active_rootfs_path()
    kernel_path = get_kernel_path()
    if not os.path.isfile(kernel_path):
        return jsonify({"error": f"Active kernel not found at {kernel_path}"}), 404
    if not os.path.isfile(rootfs_path):
        return jsonify({"error": f"Active RootFS not found at {rootfs_path}"}), 404

    os.makedirs(LOG_DIR, exist_ok=True)
    trim_log_file(DAEMON_LOG_PATH)
    log_file = open(DAEMON_LOG_PATH, "ab")
    env = os.environ.copy()
    env["CRYOSPAWN_BASE_PATH"] = ROOT_DIR
    env["CRYOSPAWN_DB_PATH"] = get_db_path()
    env["CRYOSPAWN_KERNEL_PATH"] = kernel_path
    env["CRYOSPAWN_ROOTFS_PATH"] = rootfs_path
    env["CRYOSPAWN_BACKEND_PORT"] = str(get_backend_port())

    cmd = [daemon_bin, "--kernel", kernel_path, "--rootfs", rootfs_path]
    stdbuf_bin = shutil.which("stdbuf")
    if stdbuf_bin:
        cmd = [stdbuf_bin, "-oL", "-eL"] + cmd

    proc = subprocess.Popen(
        cmd,
        cwd=ROOT_DIR,
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
    )
    log_file.close()
    with open(DAEMON_PID_PATH, "w", encoding="utf-8") as f:
        f.write(str(proc.pid))

    for _ in range(20):
        rc = proc.poll()
        if rc is not None:
            if os.path.exists(DAEMON_PID_PATH):
                try:
                    os.remove(DAEMON_PID_PATH)
                except OSError:
                    pass
            tail = ""
            if os.path.exists(DAEMON_LOG_PATH):
                try:
                    with open(DAEMON_LOG_PATH, "r", encoding="utf-8", errors="replace") as lf:
                        tail = "".join(lf.readlines()[-15:])
                except OSError:
                    pass
            return jsonify({
                "error": f"Daemon exited immediately with code {rc}. Check logs/cryospawn.log.",
                "logs": tail,
            }), 500
        if is_daemon_http_alive():
            fix_db_perms(get_db_path())
            return jsonify({
                "status": "started",
                "pid": find_daemon_pid() or proc.pid,
                "rootfs": rootfs_path,
                "kernel": kernel_path,
            }), 200
        time.sleep(0.15)

    return jsonify({"status": "starting", "pid": proc.pid, "rootfs": rootfs_path, "kernel": kernel_path}), 200


@daemon_bp.route("/api/admin/daemon/stop", methods=["POST"])
@admin_required
def daemon_stop():
    """Stop the C++ daemon via systemd or SIGTERM/SIGKILL."""
    if os.geteuid() == 0 and _systemd_unit_exists("cryospawn-daemon"):
        ok, err = _systemctl("stop", "cryospawn-daemon")
        if not ok:
            return jsonify({"error": err or "Failed to stop cryospawn-daemon.service"}), 500
        return jsonify({"status": "stopped", "systemd": True})
    pids = _find_all_daemon_pids()
    if not pids and not _is_backend_port_open():
        return jsonify({"status": "not_running"}), 200

    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass

    for _ in range(30):
        _reap_zombies()
        if not any(_is_pid_alive_non_zombie(p) for p in pids) and not _is_backend_port_open():
            break
        time.sleep(0.1)

    for pid in pids:
        if _is_pid_alive_non_zombie(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    for _ in range(15):
        _reap_zombies()
        if not any(_is_pid_alive_non_zombie(p) for p in pids) and not _is_backend_port_open():
            break
        time.sleep(0.1)

    if os.path.exists(DAEMON_PID_PATH):
        try:
            os.remove(DAEMON_PID_PATH)
        except OSError:
            pass
    return jsonify({"status": "stopped", "pid": pids[0] if pids else None})


@daemon_bp.route("/api/admin/daemon/restart", methods=["POST"])
@admin_required
def daemon_restart():
    """Restart the C++ daemon via systemd (preserving running VMs when KillMode=process) or stop+start."""
    if os.geteuid() == 0 and _systemd_unit_exists("cryospawn-daemon"):
        ok, err = _systemctl("restart", "cryospawn-daemon")
        if not ok:
            return jsonify({"error": err or "Failed to restart cryospawn-daemon.service"}), 500
        for _ in range(20):
            if is_daemon_http_alive():
                fix_db_perms(get_db_path())
                return jsonify({"status": "restarted", "pid": find_daemon_pid(), "systemd": True}), 200
            time.sleep(0.15)
        return jsonify({"status": "restarting", "pid": find_daemon_pid(), "systemd": True}), 200
    daemon_stop()
    time.sleep(0.25)
    return daemon_start()


@daemon_bp.route("/api/admin/frontend/status", methods=["GET"])
@admin_required
def frontend_status():
    """Return running status, PID, port, and systemd mode for the tenant web frontend."""
    use_systemd = _systemd_unit_exists("cryospawn-frontend")
    systemd_active = False
    if use_systemd:
        ok, _ = _systemctl("is-active", "cryospawn-frontend")
        systemd_active = ok
    pids = _find_frontend_pids()
    port_open = _is_frontend_port_open()
    return jsonify({
        "running": bool(systemd_active or pids or port_open),
        "pid": pids[0] if pids else None,
        "port": _get_frontend_port(),
        "port_open": port_open,
        "systemd": use_systemd,
        "systemd_active": systemd_active,
    })


@daemon_bp.route("/api/admin/frontend/start", methods=["POST"])
@admin_required
def frontend_start():
    if os.geteuid() == 0 and _systemd_unit_exists("cryospawn-frontend"):
        ok, err = _systemctl("start", "cryospawn-frontend")
        if not ok:
            return jsonify({"error": err or "Failed to start cryospawn-frontend.service"}), 500
        for _ in range(20):
            if _is_frontend_port_open():
                pids = _find_frontend_pids()
                return jsonify({"status": "started", "pid": pids[0] if pids else None, "systemd": True}), 200
            time.sleep(0.15)
        return jsonify({"status": "starting", "systemd": True}), 200

    pids = _find_frontend_pids()
    if pids or _is_frontend_port_open():
        return jsonify({"status": "already_running", "pid": pids[0] if pids else None}), 200

    venv_py = os.path.join(ROOT_DIR, ".venv", "bin", "python")
    py_bin = venv_py if os.path.isfile(venv_py) else shutil.which("python3") or "python3"
    app_path = os.path.join(ROOT_DIR, "frontend", "app.py")
    if not os.path.isfile(app_path):
        return jsonify({"error": f"Frontend entrypoint not found at {app_path}"}), 404

    os.makedirs(LOG_DIR, exist_ok=True)
    log_path = os.path.join(LOG_DIR, "frontend.log")
    log_file = open(log_path, "ab")

    # Drop privileges to repo owner when running as root without systemd
    preexec = None
    if os.geteuid() == 0:
        try:
            st = os.stat(ROOT_DIR)
            if st.st_uid != 0:
                uid, gid = st.st_uid, st.st_gid
                def _drop():
                    os.setgid(gid)
                    os.setuid(uid)
                preexec = _drop
        except OSError:
            pass

    proc = subprocess.Popen(
        [py_bin, app_path],
        cwd=ROOT_DIR,
        env=os.environ.copy(),
        stdout=log_file,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
        preexec_fn=preexec,
    )
    log_file.close()
    for _ in range(20):
        if proc.poll() is not None:
            return jsonify({"error": f"Frontend exited with code {proc.returncode}. Check logs/frontend.log."}), 500
        if _is_frontend_port_open():
            return jsonify({"status": "started", "pid": proc.pid}), 200
        time.sleep(0.15)
    return jsonify({"status": "starting", "pid": proc.pid}), 200


@daemon_bp.route("/api/admin/frontend/stop", methods=["POST"])
@admin_required
def frontend_stop():
    if os.geteuid() == 0 and _systemd_unit_exists("cryospawn-frontend"):
        ok, err = _systemctl("stop", "cryospawn-frontend")
        if not ok:
            return jsonify({"error": err or "Failed to stop cryospawn-frontend.service"}), 500
        return jsonify({"status": "stopped", "systemd": True})

    pids = _find_frontend_pids()
    if not pids and not _is_frontend_port_open():
        return jsonify({"status": "not_running"}), 200
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    for _ in range(25):
        if not any(_is_pid_alive_non_zombie(p) for p in pids) and not _is_frontend_port_open():
            break
        time.sleep(0.1)
    for pid in pids:
        if _is_pid_alive_non_zombie(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    return jsonify({"status": "stopped", "pid": pids[0] if pids else None})


@daemon_bp.route("/api/admin/frontend/restart", methods=["POST"])
@admin_required
def frontend_restart():
    if os.geteuid() == 0 and _systemd_unit_exists("cryospawn-frontend"):
        ok, err = _systemctl("restart", "cryospawn-frontend")
        if not ok:
            return jsonify({"error": err or "Failed to restart cryospawn-frontend.service"}), 500
        for _ in range(20):
            if _is_frontend_port_open():
                pids = _find_frontend_pids()
                return jsonify({"status": "restarted", "pid": pids[0] if pids else None, "systemd": True}), 200
            time.sleep(0.15)
        return jsonify({"status": "restarting", "systemd": True}), 200
    frontend_stop()
    time.sleep(0.25)
    return frontend_start()


@daemon_bp.route("/api/admin/daemon/logs", methods=["GET"])
@admin_required
def daemon_logs():
    lines = min(max(int(request.args.get("lines", 120)), 10), 1000)
    if not os.path.exists(DAEMON_LOG_PATH):
        return jsonify({"logs": "(No daemon log file yet at logs/cryospawn.log)"})
    trim_log_file(DAEMON_LOG_PATH)
    with open(DAEMON_LOG_PATH, "r", encoding="utf-8", errors="replace") as f:
        content = f.readlines()[-lines:]
    return jsonify({"logs": "".join(content)})


@daemon_bp.route("/api/admin/daemon/logs/clear", methods=["POST"])
@admin_required
def daemon_logs_clear():
    if os.path.exists(DAEMON_LOG_PATH):
        os.truncate(DAEMON_LOG_PATH, 0)
    return jsonify({"status": "cleared"})


@daemon_bp.route("/api/admin/telemetry", methods=["GET"])
@admin_required
def host_telemetry():
    mem = {}
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 2:
                    mem[parts[0].rstrip(":")] = int(parts[1])
    except OSError:
        pass

    mem_total_mb = round(mem.get("MemTotal", 0) / 1024, 1)
    mem_avail_mb = round(mem.get("MemAvailable", 0) / 1024, 1)
    load1, load5, load15 = (0.0, 0.0, 0.0)
    try:
        load1, load5, load15 = os.getloadavg()
    except OSError:
        pass

    disk = shutil.disk_usage(ROOT_DIR)
    taps = []
    try:
        out = subprocess.check_output(["ip", "-o", "link", "show"], text=True, stderr=subprocess.DEVNULL)
        for line in out.splitlines():
            if "cryo-" in line:
                taps.append(line.split(": ")[1].split("@")[0])
    except Exception:
        pass

    sockets = sorted(f for f in os.listdir("/tmp") if f.startswith("cryo-") and (f.endswith(".sock") or f.endswith(".socket")))
    return jsonify({
        "is_root": os.geteuid() == 0,
        "load_avg": [round(load1, 2), round(load5, 2), round(load15, 2)],
        "mem_total_mb": mem_total_mb,
        "mem_used_mb": round(mem_total_mb - mem_avail_mb, 1),
        "disk_total_gb": round(disk.total / (1024 ** 3), 2),
        "disk_free_gb": round(disk.free / (1024 ** 3), 2),
        "taps": taps,
        "sockets": sockets,
    })


@daemon_bp.route("/api/admin/emergency/hibernate-all", methods=["POST"])
@admin_required
def emergency_hibernate_all():
    """Hibernate every currently running MicroVM across all tenant accounts."""
    try:
        r = requests.get(f"{get_backend_url()}/api/vms?all=true", headers=daemon_headers(), timeout=5)
        if r.status_code != 200:
            return jsonify({"error": "Daemon returned non-200"}), 502
        vms = r.json()
    except requests.exceptions.RequestException as e:
        return jsonify({"error": f"Daemon unavailable: {e}"}), 502

    results = []
    for vm in vms:
        if vm.get("status") == "running":
            uuid = vm.get("uuid")
            try:
                hr = requests.post(
                    f"{get_backend_url()}/api/vms/{uuid}/hibernate?all=true",
                    headers=daemon_headers(),
                    timeout=10,
                )
                results.append({"uuid": uuid, "ok": hr.status_code == 200})
            except requests.exceptions.RequestException:
                results.append({"uuid": uuid, "ok": False})
    return jsonify({"hibernated": results})


@daemon_bp.route("/api/admin/emergency/delete-all-vms", methods=["POST"])
@admin_required
def emergency_delete_all_vms():
    """Permanently terminate and delete every MicroVM across all tenant accounts."""
    try:
        r = requests.get(f"{get_backend_url()}/api/vms?all=true", headers=daemon_headers(), timeout=5)
        if r.status_code != 200:
            return jsonify({"error": "Daemon returned non-200"}), 502
        vms = r.json()
    except requests.exceptions.RequestException as e:
        return jsonify({"error": f"Daemon unavailable: {e}"}), 502

    results = []
    for vm in vms:
        uuid = vm.get("uuid")
        if not uuid:
            continue
        try:
            dr = requests.delete(
                f"{get_backend_url()}/api/vms/{uuid}?all=true",
                headers=daemon_headers(),
                timeout=15,
            )
            results.append({"uuid": uuid, "ok": dr.status_code in (200, 404)})
        except requests.exceptions.RequestException:
            results.append({"uuid": uuid, "ok": False})
    return jsonify({"deleted": results})


_PREV_CPU = {}
_PREV_NET = {}


def _read_proc_cpu_and_rss(pid: int):
    cpu_ticks = 0
    rss_mb = 0.0
    try:
        with open(f"/proc/{pid}/stat", "r", encoding="utf-8") as f:
            parts = f.read().rsplit(")", 1)[-1].split()
            # fields after comm+state: utime is index 11, stime is index 12 (0-based after state=0)
            cpu_ticks = int(parts[11]) + int(parts[12])
        with open(f"/proc/{pid}/status", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    rss_mb = round(int(line.split()[1]) / 1024, 1)
                    break
    except (OSError, IndexError, ValueError):
        return None, 0.0
    return cpu_ticks, rss_mb


def _read_tap_bytes(tap_name: str):
    if not tap_name:
        return 0, 0
    base = f"/sys/class/net/{tap_name}/statistics"
    try:
        with open(f"{base}/rx_bytes", "r", encoding="utf-8") as f:
            rx = int(f.read().strip())
        with open(f"{base}/tx_bytes", "r", encoding="utf-8") as f:
            tx = int(f.read().strip())
        return rx, tx
    except OSError:
        return 0, 0


@daemon_bp.route("/api/admin/vms/metrics", methods=["GET"])
@admin_required
def vms_live_metrics():
    """On-demand per-VM PID CPU/RAM, TAP RX/TX, and sparse disk usage."""
    try:
        r = requests.get(f"{get_backend_url()}/api/vms?all=true", headers=daemon_headers(), timeout=5)
        if r.status_code != 200:
            return jsonify({"error": "Daemon unavailable"}), 502
        vms = r.json()
    except requests.exceptions.RequestException as e:
        return jsonify({"error": f"Daemon unavailable: {e}"}), 502

    pid_map = {}
    db_path = get_db_path()
    if os.path.exists(db_path):
        conn = sqlite3.connect(db_path, timeout=10)
        try:
            c = conn.cursor()
            c.execute("SELECT uuid, pid FROM vms")
            for u, p in c.fetchall():
                if u:
                    pid_map[u] = int(p or 0)
        except sqlite3.Error:
            pass
        finally:
            conn.close()

    now = time.monotonic()
    clk_tck = os.sysconf("SC_CLK_TCK") or 100
    metrics = {}

    for vm in vms:
        uuid = vm.get("uuid", "")
        hex_id = uuid[3:] if uuid.startswith("vm-") else uuid
        pid = pid_map.get(uuid, 0)
        tap = vm.get("tap_name", "")

        cpu_pct = 0.0
        rss_mb = 0.0
        if pid > 0 and vm.get("status") == "running":
            ticks, rss_mb = _read_proc_cpu_and_rss(pid)
            if ticks is not None:
                prev = _PREV_CPU.get(uuid)
                if prev is not None:
                    dt = max(0.1, now - prev[0])
                    cpu_pct = round(max(0.0, ((ticks - prev[1]) / clk_tck) / dt * 100.0), 1)
                _PREV_CPU[uuid] = (now, ticks)

        rx_bytes, tx_bytes = _read_tap_bytes(tap)
        rx_kbps, tx_kbps = 0.0, 0.0
        prev_net = _PREV_NET.get(uuid)
        if prev_net is not None and (rx_bytes >= prev_net[1] and tx_bytes >= prev_net[2]):
            dt = max(0.1, now - prev_net[0])
            rx_kbps = round((rx_bytes - prev_net[1]) / 1024.0 / dt, 2)
            tx_kbps = round((tx_bytes - prev_net[2]) / 1024.0 / dt, 2)
        _PREV_NET[uuid] = (now, rx_bytes, tx_bytes)

        disk_actual_mb = 0.0
        disk_alloc_mb = float((vm.get("rootfs_gb") or 3) * 1024)
        rootfs_file = os.path.join(ROOT_DIR, "instances", f"cryo-{hex_id}_rootfs.ext4")
        if os.path.isfile(rootfs_file):
            try:
                st = os.stat(rootfs_file)
                disk_actual_mb = round((st.st_blocks * 512) / (1024 * 1024), 1)
                disk_alloc_mb = round(st.st_size / (1024 * 1024), 1)
            except OSError:
                pass

        metrics[uuid] = {
            "pid": pid,
            "cpu_pct": cpu_pct,
            "ram_rss_mb": rss_mb,
            "ram_alloc_mb": vm.get("mem_mib", 512),
            "rx_kbps": rx_kbps,
            "tx_kbps": tx_kbps,
            "rx_total_mb": round(rx_bytes / (1024 * 1024), 2),
            "tx_total_mb": round(tx_bytes / (1024 * 1024), 2),
            "disk_actual_mb": disk_actual_mb,
            "disk_alloc_mb": disk_alloc_mb,
        }

    return jsonify({"metrics": metrics, "timestamp": time.time()})


@daemon_bp.route("/api/admin/emergency/cleanup-orphans", methods=["POST"])
@admin_required
def cleanup_orphans():
    removed_taps = []
    removed_sockets = []
    active_hexes = set()
    db_path = get_db_path()
    if os.path.exists(db_path):
        conn = sqlite3.connect(db_path, timeout=10)
        try:
            c = conn.cursor()
            c.execute("SELECT uuid FROM vms")
            for (u,) in c.fetchall():
                if u:
                    active_hexes.add(u[3:] if u.startswith("vm-") else u)
        except sqlite3.Error:
            pass
        finally:
            conn.close()

    for fname in os.listdir("/tmp"):
        if fname.startswith("cryo-") and (fname.endswith(".sock") or fname.endswith(".socket")):
            stem = fname[5:].split(".")[0].split("_")[0]
            if stem not in active_hexes:
                try:
                    os.unlink(os.path.join("/tmp", fname))
                    removed_sockets.append(fname)
                except OSError:
                    pass

    if os.geteuid() == 0:
        try:
            out = subprocess.check_output(["ip", "-o", "link", "show"], text=True, stderr=subprocess.DEVNULL)
            for line in out.splitlines():
                if "cryo-" in line:
                    tap = line.split(": ")[1].split("@")[0]
                    stem = tap[5:]
                    if stem not in active_hexes:
                        subprocess.run(["ip", "link", "set", "dev", tap, "down"], check=False, stderr=subprocess.DEVNULL)
                        res = subprocess.run(["ip", "link", "delete", tap, "type", "tun"], check=False, stderr=subprocess.DEVNULL)
                        if res.returncode != 0:
                            subprocess.run(["ip", "link", "delete", "dev", tap], check=False, stderr=subprocess.DEVNULL)
                        removed_taps.append(tap)
        except Exception:
            pass

    return jsonify({"removed_taps": removed_taps, "removed_sockets": removed_sockets})


@daemon_bp.route("/api/admin/daemon-api/<path:path>", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
@admin_required
def proxy_daemon_api(path):
    url = f"{get_backend_url()}/api/{path}"
    qs = request.query_string.decode("utf-8", errors="replace")
    if "all=" not in qs:
        qs = f"{qs}&all=true" if qs else "all=true"
    url = f"{url}?{qs}"

    headers = daemon_headers()
    if request.content_type:
        headers["Content-Type"] = request.content_type

    try:
        resp = requests.request(
            method=request.method,
            url=url,
            headers=headers,
            data=request.get_data(),
            allow_redirects=False,
            timeout=15,
        )
        excluded = {"content-encoding", "content-length", "transfer-encoding", "connection"}
        resp_headers = [(k, v) for k, v in resp.headers.items() if k.lower() not in excluded]
        return Response(resp.content, status=resp.status_code, headers=resp_headers)
    except requests.exceptions.RequestException as e:
        return jsonify({"error": f"C++ daemon unreachable: {e}"}), 502


@daemon_bp.route("/ws/admin/console/<vm_uuid>", websocket=True)
@daemon_bp.route("/ws/admin/console/<vm_uuid>", websocket=False)
def ws_admin_vm_console(vm_uuid):
    """Upgrade an admin WebSocket connection and bridge it to the VM's SSH PTY."""
    if not session.get("admin_authenticated"):
        return jsonify({"error": "Unauthorized"}), 401
    if not VM_UUID_RE.match(vm_uuid):
        return jsonify({"error": "Invalid VM UUID"}), 400
    sock, ws_err = accept_ws_connection(request)
    if ws_err is not None:
        body, code = ws_err
        return (jsonify(body), code) if body else Response("", status=code)

    hex_id = vm_uuid[3:] if vm_uuid.startswith("vm-") else vm_uuid
    uds_path = f"/tmp/cryo-{hex_id}_22.sock"
    session_name = request.args.get("session", "main")
    try:
        bridge_websocket_to_pty(sock, uds_path, key_path=get_ssh_key_path(), session_name=session_name)
    finally:
        close_ws_socket(sock)
    return Response("", status=204)
