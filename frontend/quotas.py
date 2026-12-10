"""Shared resource quotas, usage summary, and cascading user deletion helpers."""

import os
import shutil
import sqlite3
import requests

DEFAULT_QUOTAS = {
    "rootfs_soft_limit_gb": 20,
    "rootfs_hard_limit_gb": 40,
    "max_vm_rootfs_gb": 15,
    "volumes_hard_limit_gb": 30,
    "max_vms_per_user": 10,
}


def _fix_perms(db_path: str) -> None:
    """Ensure SQLite and WAL/SHM files stay group-writable for non-root frontend access."""
    for ext in ("", "-wal", "-shm"):
        p = db_path + ext
        if os.path.exists(p):
            try:
                os.chmod(p, 0o666)
            except OSError:
                pass


def ensure_quotas_table(conn: sqlite3.Connection) -> None:
    """Create the single-row `quotas` table if missing and seed default limits."""
    c = conn.cursor()
    c.execute(
        """CREATE TABLE IF NOT EXISTS quotas (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            rootfs_soft_limit_gb INTEGER NOT NULL DEFAULT 20,
            rootfs_hard_limit_gb INTEGER NOT NULL DEFAULT 40,
            max_vm_rootfs_gb INTEGER NOT NULL DEFAULT 15,
            volumes_hard_limit_gb INTEGER NOT NULL DEFAULT 30,
            max_vms_per_user INTEGER NOT NULL DEFAULT 10
        )"""
    )
    c.execute(
        """INSERT OR IGNORE INTO quotas
           (id, rootfs_soft_limit_gb, rootfs_hard_limit_gb, max_vm_rootfs_gb, volumes_hard_limit_gb, max_vms_per_user)
           VALUES (1, ?, ?, ?, ?, ?)""",
        (
            DEFAULT_QUOTAS["rootfs_soft_limit_gb"],
            DEFAULT_QUOTAS["rootfs_hard_limit_gb"],
            DEFAULT_QUOTAS["max_vm_rootfs_gb"],
            DEFAULT_QUOTAS["volumes_hard_limit_gb"],
            DEFAULT_QUOTAS["max_vms_per_user"],
        ),
    )
    conn.commit()


def get_quotas(db_path: str) -> dict:
    """Read current global storage and per-user VM limits from SQLite. Used by frontend and admin."""
    if not os.path.exists(db_path):
        return dict(DEFAULT_QUOTAS)
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        ensure_quotas_table(conn)
        c = conn.cursor()
        c.execute(
            "SELECT rootfs_soft_limit_gb, rootfs_hard_limit_gb, max_vm_rootfs_gb, volumes_hard_limit_gb, max_vms_per_user FROM quotas WHERE id = 1"
        )
        row = c.fetchone()
        if not row:
            return dict(DEFAULT_QUOTAS)
        return {
            "rootfs_soft_limit_gb": int(row[0]),
            "rootfs_hard_limit_gb": int(row[1]),
            "max_vm_rootfs_gb": int(row[2]),
            "volumes_hard_limit_gb": int(row[3]),
            "max_vms_per_user": int(row[4]),
        }
    finally:
        conn.close()


def update_quotas(db_path: str, payload: dict) -> dict:
    """Validate and save updated quota limits from the Admin Overview form."""
    current = get_quotas(db_path)
    updated = {}
    for key in DEFAULT_QUOTAS:
        val = payload.get(key, current[key])
        try:
            ival = int(val)
        except (TypeError, ValueError):
            raise ValueError(f"Invalid integer for {key}")
        if ival < 1 or ival > 10000:
            raise ValueError(f"{key} must be between 1 and 10000")
        updated[key] = ival

    if updated["rootfs_soft_limit_gb"] > updated["rootfs_hard_limit_gb"]:
        raise ValueError("rootfs_soft_limit_gb cannot exceed rootfs_hard_limit_gb")

    conn = sqlite3.connect(db_path, timeout=10)
    try:
        ensure_quotas_table(conn)
        c = conn.cursor()
        c.execute(
            """UPDATE quotas SET
               rootfs_soft_limit_gb = ?,
               rootfs_hard_limit_gb = ?,
               max_vm_rootfs_gb = ?,
               volumes_hard_limit_gb = ?,
               max_vms_per_user = ?
               WHERE id = 1""",
            (
                updated["rootfs_soft_limit_gb"],
                updated["rootfs_hard_limit_gb"],
                updated["max_vm_rootfs_gb"],
                updated["volumes_hard_limit_gb"],
                updated["max_vms_per_user"],
            ),
        )
        conn.commit()
        _fix_perms(db_path)
        return updated
    finally:
        conn.close()


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    c = conn.cursor()
    c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,))
    return c.fetchone() is not None


def get_resource_summary(
    db_path: str,
    root_dir: str,
    user_id=None,
    include_host_info: bool = False,
) -> dict:
    q = get_quotas(db_path)
    total_vms = 0
    total_rootfs_gb = 0
    total_volumes_gb = 0
    user_vms = 0

    if os.path.exists(db_path):
        conn = sqlite3.connect(db_path, timeout=10)
        try:
            c = conn.cursor()
            if _table_exists(conn, "vms"):
                try:
                    c.execute("SELECT COUNT(*), COALESCE(SUM(COALESCE(rootfs_gb, 3)), 0) FROM vms")
                    row = c.fetchone()
                    total_vms, total_rootfs_gb = int(row[0] or 0), int(row[1] or 0)
                except sqlite3.OperationalError:
                    c.execute("SELECT COUNT(*) FROM vms")
                    total_vms = int(c.fetchone()[0] or 0)
                    total_rootfs_gb = total_vms * 3
                if user_id is not None:
                    c.execute("SELECT COUNT(*) FROM vms WHERE owner_id = ?", (int(user_id),))
                    user_vms = int(c.fetchone()[0] or 0)
            if _table_exists(conn, "volumes"):
                c.execute("SELECT COALESCE(SUM(size_gb), 0) FROM volumes")
                total_volumes_gb = int(c.fetchone()[0] or 0)
        finally:
            conn.close()

    usage = {
        "total_vms": total_vms,
        "user_vms": user_vms,
        "total_rootfs_gb": total_rootfs_gb,
        "total_volumes_gb": total_volumes_gb,
    }

    if include_host_info:
        disk = shutil.disk_usage(root_dir if os.path.isdir(root_dir) else "/")
        actual_instances_mb = 0.0
        inst_dir = os.path.join(root_dir, "instances")
        if os.path.isdir(inst_dir):
            for fname in os.listdir(inst_dir):
                fp = os.path.join(inst_dir, fname)
                if os.path.isfile(fp):
                    try:
                        actual_instances_mb += (os.stat(fp).st_blocks * 512) / (1024 * 1024)
                    except OSError:
                        pass
        usage["actual_instances_gb"] = round(actual_instances_mb / 1024, 2)
        usage["host_disk_free_gb"] = round(disk.free / (1024 ** 3), 2)
        usage["host_disk_total_gb"] = round(disk.total / (1024 ** 3), 2)

    return {
        "quotas": q,
        "usage": usage,
        "available": {
            "rootfs_remaining_gb": max(0, q["rootfs_hard_limit_gb"] - total_rootfs_gb),
            "volumes_remaining_gb": max(0, q["volumes_hard_limit_gb"] - total_volumes_gb),
            "user_vms_remaining": max(0, q["max_vms_per_user"] - user_vms),
            "soft_limit_exceeded": total_rootfs_gb >= q["rootfs_soft_limit_gb"],
        },
    }


def check_vm_quota(db_path: str, root_dir: str, user_id: int, requested_rootfs_gb: int):
    """Verify a new VM request fits within per-VM, per-user, and host-wide RootFS limits."""
    summary = get_resource_summary(db_path, root_dir, user_id=user_id)
    q = summary["quotas"]
    u = summary["usage"]

    if u["user_vms"] >= q["max_vms_per_user"]:
        return False, f"VM quota exceeded: maximum {q['max_vms_per_user']} MicroVMs per user reached."
    if requested_rootfs_gb > q["max_vm_rootfs_gb"]:
        return False, f"RootFS quota exceeded: max {q['max_vm_rootfs_gb']} GB allowed per VM (requested {requested_rootfs_gb} GB)."
    if u["total_rootfs_gb"] + requested_rootfs_gb > q["rootfs_hard_limit_gb"]:
        rem = summary["available"]["rootfs_remaining_gb"]
        return False, f"RootFS hard limit exceeded: {u['total_rootfs_gb']} GB used of {q['rootfs_hard_limit_gb']} GB ({rem} GB remaining)."
    return True, None


def check_volume_quota(db_path: str, root_dir: str, requested_size_gb: int):
    """Verify a new elastic volume fits within the global volumes hard limit."""
    summary = get_resource_summary(db_path, root_dir)
    q = summary["quotas"]
    u = summary["usage"]
    if u["total_volumes_gb"] + requested_size_gb > q["volumes_hard_limit_gb"]:
        rem = summary["available"]["volumes_remaining_gb"]
        return False, f"Volume quota exceeded: {u['total_volumes_gb']} GB used of {q['volumes_hard_limit_gb']} GB ({rem} GB remaining)."
    return True, None


def delete_user_cascade(
    db_path: str,
    root_dir: str,
    user_id: int,
    backend_url: str,
    daemon_headers: dict,
) -> dict:
    """Terminate all user VMs, detach/delete volumes, projects, links, and user row."""
    terminated_vms = []
    deleted_volumes = []

    if not os.path.exists(db_path):
        return {"deleted": False, "error": "Database not found"}

    conn = sqlite3.connect(db_path, timeout=10)
    try:
        c = conn.cursor()
        vm_rows = []
        if _table_exists(conn, "vms"):
            try:
                c.execute("SELECT slot_id, uuid FROM vms WHERE owner_id = ?", (user_id,))
                vm_rows = c.fetchall()
            except sqlite3.OperationalError:
                vm_rows = []

        vol_rows = []
        if _table_exists(conn, "volumes"):
            c.execute("SELECT id FROM volumes WHERE owner_id = ?", (user_id,))
            vol_rows = [r[0] for r in c.fetchall()]
    finally:
        conn.close()

    # 1. Ask daemon to terminate every VM owned by user (cleans TAPs, proxies, disks, snapshots)
    for _slot, uuid in vm_rows:
        if uuid:
            try:
                r = requests.delete(
                    f"{backend_url}/api/vms/{uuid}?all=true",
                    headers=daemon_headers,
                    timeout=10,
                )
                if r.status_code in (200, 404):
                    terminated_vms.append(uuid)
            except requests.exceptions.RequestException:
                pass

    # 2. Ask daemon to delete volumes (or unlink directly if daemon is offline)
    for vid in vol_rows:
        try:
            requests.post(f"{backend_url}/api/volumes/{vid}/detach?all=true", headers=daemon_headers, timeout=5)
            r = requests.delete(f"{backend_url}/api/volumes/{vid}?all=true", headers=daemon_headers, timeout=5)
            if r.status_code in (200, 404):
                deleted_volumes.append(vid)
                continue
        except requests.exceptions.RequestException:
            pass
        vol_file = os.path.join(root_dir, "volumes", f"vol_{vid}.ext4")
        if os.path.exists(vol_file):
            try:
                os.remove(vol_file)
            except OSError:
                pass
        deleted_volumes.append(vid)

    # 3. Clean up any remaining SQLite rows owned by user (handles offline daemon too)
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        c = conn.cursor()
        if _table_exists(conn, "network_links"):
            c.execute(
                "DELETE FROM network_links WHERE owner_id = ? OR vm1_id IN (SELECT slot_id FROM vms WHERE owner_id = ?) OR vm2_id IN (SELECT slot_id FROM vms WHERE owner_id = ?)",
                (user_id, user_id, user_id),
            )
        if _table_exists(conn, "vms"):
            c.execute("DELETE FROM vms WHERE owner_id = ?", (user_id,))
        if _table_exists(conn, "volumes"):
            c.execute("DELETE FROM volumes WHERE owner_id = ?", (user_id,))
        if _table_exists(conn, "projects"):
            c.execute("DELETE FROM projects WHERE owner_id = ?", (user_id,))
        if _table_exists(conn, "users"):
            c.execute("DELETE FROM users WHERE id = ?", (user_id,))
            user_deleted = c.rowcount > 0
        else:
            user_deleted = False
        conn.commit()
        _fix_perms(db_path)
    finally:
        conn.close()

    return {
        "deleted": user_deleted,
        "terminated_vms": terminated_vms,
        "deleted_volumes": deleted_volumes,
    }
