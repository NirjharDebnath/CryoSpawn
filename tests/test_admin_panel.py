import os
import sqlite3
import tempfile
import unittest
from unittest.mock import MagicMock, patch

test_db = tempfile.mktemp(suffix=".db")
test_rootfs = tempfile.mktemp(suffix=".ext4")
os.environ["CRYOSPAWN_DB_PATH"] = test_db
os.environ["CRYOSPAWN_ROOTFS_PATH"] = test_rootfs
os.environ["CRYOSPAWN_ADMIN_USER"] = "hostadmin"
os.environ["CRYOSPAWN_ADMIN_PASSWORD"] = "supersecret-host-pw"
os.environ["CRYOSPAWN_ADMIN_SECRET_KEY"] = "admin-test-secret"

from werkzeug.security import generate_password_hash
import admin.app as admin_app


class AdminPanelTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._prev_db = os.environ.get("CRYOSPAWN_DB_PATH")
        cls._prev_rf = os.environ.get("CRYOSPAWN_ROOTFS_PATH")
        os.environ["CRYOSPAWN_DB_PATH"] = test_db
        os.environ["CRYOSPAWN_ROOTFS_PATH"] = test_rootfs
        with open(test_rootfs, "wb") as f:
            f.write(b"GOLDEN_ROOTFS_DATA")
        conn = sqlite3.connect(test_db)
        c = conn.cursor()
        c.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, role TEXT DEFAULT 'user')")
        c.execute("INSERT INTO users (username, password_hash, role) VALUES (?, ?, 'user')", ("regular", generate_password_hash("userpass123")))
        c.execute("INSERT INTO users (username, password_hash, role) VALUES (?, ?, 'admin')", ("dbadmin", generate_password_hash("dbadminpass")))
        conn.commit()
        conn.close()

    @classmethod
    def tearDownClass(cls):
        if cls._prev_db is not None:
            os.environ["CRYOSPAWN_DB_PATH"] = cls._prev_db
        if cls._prev_rf is not None:
            os.environ["CRYOSPAWN_ROOTFS_PATH"] = cls._prev_rf
        for p in [test_db, test_db + "-wal", test_db + "-shm", test_rootfs, test_rootfs + ".staging.ext4", test_rootfs + ".bak"]:
            if os.path.exists(p):
                os.remove(p)

    def test_01_unauthenticated_blocked(self):
        client = admin_app.app.test_client()
        for page in ["/", "/vms", "/rootfs", "/database"]:
            self.assertEqual(client.get(page, follow_redirects=False).status_code, 302)
        for ep in ["/api/admin/me", "/api/admin/telemetry", "/api/admin/daemon/status", "/api/admin/sqlite/tables", "/api/admin/rootfs/info", "/api/admin/rootfs/list", "/ws/admin/console/vm-1234"]:
            self.assertEqual(client.get(ep).status_code, 401)

    def test_02_non_admin_user_rejected_and_admin_accepted(self):
        client = admin_app.app.test_client()
        r_user = client.post("/api/admin/login", json={"username": "regular", "password": "userpass123"})
        self.assertEqual(r_user.status_code, 401)

        r_bad = client.post("/api/admin/login", json={"username": "hostadmin", "password": "wrong"})
        self.assertEqual(r_bad.status_code, 401)

        r_ok = client.post("/api/admin/login", json={"username": "hostadmin", "password": "supersecret-host-pw"})
        self.assertEqual(r_ok.status_code, 200)
        for page in ["/", "/vms", "/rootfs", "/database"]:
            with client.get(page) as p:
                self.assertEqual(p.status_code, 200)

    def test_03_sqlite_inspector_redacts_hashes_and_manages_users(self):
        client = admin_app.app.test_client()
        client.post("/api/admin/login", json={"username": "dbadmin", "password": "dbadminpass"})

        res = client.get("/api/admin/sqlite/tables")
        self.assertEqual(res.status_code, 200)
        users = res.json["tables"]["users"]
        self.assertTrue(all(u["password_hash"] == "***redacted***" for u in users))

        c_res = client.post("/api/admin/users", json={"username": "friend1", "password": "friendpass123", "role": "user"})
        self.assertEqual(c_res.status_code, 201)

        # Custom SQL SELECT, UPDATE, and syntax error handling
        q_sel = client.post("/api/admin/sqlite/query", json={"sql": "SELECT username, role FROM users WHERE username = 'friend1';"})
        self.assertEqual(q_sel.status_code, 200)
        self.assertEqual(q_sel.json["mode"], "select")
        self.assertEqual(q_sel.json["rows"], [["friend1", "user"]])

        q_upd = client.post("/api/admin/sqlite/query", json={"sql": "UPDATE users SET role = 'admin' WHERE username = 'friend1';"})
        self.assertEqual(q_upd.status_code, 200)
        self.assertEqual(q_upd.json["rows_affected"], 1)

        q_err = client.post("/api/admin/sqlite/query", json={"sql": "SELECT * FROM nonexistent_table;"})
        self.assertEqual(q_err.status_code, 400)

    def test_04_daemon_proxy_injects_admin_and_all_true(self):
        client = admin_app.app.test_client()
        client.post("/api/admin/login", json={"username": "hostadmin", "password": "supersecret-host-pw"})

        with patch("admin.daemon_routes.requests.request") as mock_req:
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.content = b"[]"
            mock_resp.headers = {}
            mock_req.return_value = mock_resp

            res = client.get("/api/admin/daemon-api/vms")
            self.assertEqual(res.status_code, 200)
            self.assertIn("all=true", mock_req.call_args[1]["url"])
            self.assertEqual(mock_req.call_args[1]["headers"]["X-Role"], "admin")

    def test_05_rootfs_stage_promote_rollback(self):
        client = admin_app.app.test_client()
        client.post("/api/admin/login", json={"username": "hostadmin", "password": "supersecret-host-pw"})

        self.assertEqual(client.post("/api/admin/rootfs/stage").status_code, 200)
        with open(test_rootfs + ".staging.ext4", "wb") as f:
            f.write(b"UPDATED_STAGING")
        self.assertEqual(client.post("/api/admin/rootfs/promote").status_code, 200)
        with open(test_rootfs, "rb") as f:
            self.assertEqual(f.read(), b"UPDATED_STAGING")
        self.assertEqual(client.post("/api/admin/rootfs/rollback").status_code, 200)
        with open(test_rootfs, "rb") as f:
            self.assertEqual(f.read(), b"GOLDEN_ROOTFS_DATA")

    def test_06_multi_rootfs_list_clone_select_delete(self):
        client = admin_app.app.test_client()
        client.post("/api/admin/login", json={"username": "hostadmin", "password": "supersecret-host-pw"})

        base_name = os.path.basename(test_rootfs)
        # Cannot delete active rootfs
        self.assertEqual(client.post("/api/admin/rootfs/delete", json={"name": base_name}).status_code, 400)
        # Path traversal blocked
        self.assertEqual(client.post("/api/admin/rootfs/clone", json={"source": base_name, "target": "../evil.ext4"}).status_code, 400)

        # Clone into variant
        c_res = client.post("/api/admin/rootfs/clone", json={"source": base_name, "target": "ubuntu-java"})
        self.assertEqual(c_res.status_code, 201)
        self.assertEqual(c_res.json["name"], "ubuntu-java.ext4")

        l_res = client.get("/api/admin/rootfs/list")
        self.assertEqual(l_res.status_code, 200)
        names = [i["name"] for i in l_res.json["images"]]
        self.assertIn("ubuntu-java.ext4", names)

        # Delete cloned variant
        self.assertEqual(client.post("/api/admin/rootfs/delete", json={"name": "ubuntu-java.ext4"}).status_code, 200)

    def test_07_quotas_metrics_delete_all_and_cascade_user_delete(self):
        client = admin_app.app.test_client()
        client.post("/api/admin/login", json={"username": "hostadmin", "password": "supersecret-host-pw"})

        # Quotas GET / PUT validation
        q_get = client.get("/api/admin/quotas")
        self.assertEqual(q_get.status_code, 200)
        self.assertIn("quotas", q_get.json)

        q_bad = client.put("/api/admin/quotas", json={"rootfs_soft_limit_gb": 50, "rootfs_hard_limit_gb": 20})
        self.assertEqual(q_bad.status_code, 400)

        q_ok = client.put("/api/admin/quotas", json={"rootfs_soft_limit_gb": 10, "rootfs_hard_limit_gb": 25, "volumes_hard_limit_gb": 15})
        self.assertEqual(q_ok.status_code, 200)
        self.assertEqual(q_ok.json["quotas"]["rootfs_hard_limit_gb"], 25)

        with patch("admin.daemon_routes.requests.get") as m_get, patch("admin.daemon_routes.requests.delete") as m_del:
            r_vms = MagicMock()
            r_vms.status_code = 200
            r_vms.json.return_value = [{"uuid": "vm-aaa11111", "name": "v1", "status": "running", "tap_name": "cryo-aaa11111", "mem_mib": 512, "rootfs_gb": 3}]
            m_get.return_value = r_vms

            r_d = MagicMock()
            r_d.status_code = 200
            m_del.return_value = r_d

            # Metrics endpoint
            m_res = client.get("/api/admin/vms/metrics")
            self.assertEqual(m_res.status_code, 200)
            self.assertIn("vm-aaa11111", m_res.json["metrics"])

            # Delete all VMs endpoint
            da_res = client.post("/api/admin/emergency/delete-all-vms")
            self.assertEqual(da_res.status_code, 200)
            self.assertTrue(da_res.json["deleted"][0]["ok"])

        # Cascade user delete
        client.post("/api/admin/users", json={"username": "cascadetest", "password": "password123", "role": "user"})
        conn = sqlite3.connect(test_db)
        c = conn.cursor()
        c.execute("SELECT id FROM users WHERE username='cascadetest'")
        uid = c.fetchone()[0]
        c.execute("CREATE TABLE IF NOT EXISTS projects (id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id INTEGER NOT NULL, name TEXT NOT NULL)")
        c.execute("INSERT INTO projects (owner_id, name) VALUES (?, 'p1')", (uid,))
        conn.commit()
        conn.close()

        del_res = client.delete(f"/api/admin/users/{uid}")
        self.assertEqual(del_res.status_code, 200)
        conn = sqlite3.connect(test_db)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM projects WHERE owner_id = ?", (uid,)).fetchone()[0], 0)
        conn.close()

    def test_08_log_trim_fifo_queue(self):
        from admin.daemon_routes import trim_log_file
        tmp_log = tempfile.mktemp(suffix=".log")
        try:
            with open(tmp_log, "wb") as f:
                for i in range(100):
                    f.write((f"line-{i:04d}-" + ("x" * 20) + "\n").encode("utf-8"))
            trimmed = trim_log_file(tmp_log, max_bytes=1000, keep_bytes=500)
            self.assertTrue(trimmed)
            self.assertLessEqual(os.path.getsize(tmp_log), 500)
            with open(tmp_log, "r", encoding="utf-8") as f:
                text = f.read()
            self.assertNotIn("line-0000-", text)
            self.assertIn("line-0099-", text)
        finally:
            if os.path.exists(tmp_log):
                os.remove(tmp_log)


if __name__ == "__main__":
    unittest.main()
