"""Authentication, tenancy, authorization, and recovery integration tests."""

import copy
import io
import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from rosterly.application import create_app
from rosterly.auth import digest
from rosterly.email_policy import EmailPolicy
from mail_fixture import TestMailer

PASSWORD = "a correct long test passphrase"
DAY = "2026-12-07"


class ApplicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = create_app(
            {
                "DATABASE": str(Path(self.temp.name) / "registry.sqlite3"),
                "TESTING": True,
                "SIGNUP": True,
                "CORPORATE_DOMAINS": ["example.test"],
                "MAILER": TestMailer(),
            }
        )
        self.auth = self.app.extensions["auth"]
        self.company_a = self.auth.register(
            "Company Alpha", "Alice", "alice@example.test", PASSWORD
        )
        self.company_b = self.auth.register(
            "Company Beta", "Bob", "bob@example.test", PASSWORD
        )
        self.a = self.app.test_client()
        self.b = self.app.test_client()
        self.csrf_a = self.login(self.a, "alice@example.test")
        self.csrf_b = self.login(self.b, "bob@example.test")

    def tearDown(self):
        self.temp.cleanup()

    def get(self, client, path):
        return client.get(path, base_url="http://127.0.0.1:8787")

    def post(self, client, path, data, csrf=None, origin=None):
        headers = {"X-Rosterly-Request": "1"}
        if csrf:
            headers["X-CSRF-Token"] = csrf
        if origin:
            headers["Origin"] = origin
        return client.post(
            path, json=data, headers=headers, base_url="http://127.0.0.1:8787"
        )

    def login(self, client, email, password=PASSWORD):
        with self.app.extensions["registry"].connect() as db:
            row = db.execute(
                "SELECT email_verified_at FROM users WHERE email=?", (email,)
            ).fetchone()
        if row and row["email_verified_at"] is None:
            token = self.auth.issue_verification(email, "existing-test-fixture")
            if token:
                self.auth.verify_email(token)
        r = self.post(client, "/api/auth/login", {"email": email, "password": password})
        self.assertEqual(r.status_code, 200, r.json)
        return r.json["csrf"]

    def action(self, client, csrf, action, data):
        version = self.get(client, "/api/workspace").json["version"]
        return self.post(
            client,
            "/api/action",
            {"version": version, "action": action, "data": data},
            csrf,
        )

    def sample(self, client=None, csrf=None):
        r = self.action(
            client or self.a, csrf or self.csrf_a, "reset", {"sample": True}
        )
        self.assertEqual(r.status_code, 200, r.json)

    def test_anonymous_data_denied(self):
        client = self.app.test_client()
        for path in [
            "/api/workspace",
            "/api/users",
            "/api/backup",
            "/api/audit",
            "/api/revisions",
            "/api/export?date=" + DAY,
        ]:
            with self.subTest(path=path):
                self.assertEqual(self.get(client, path).status_code, 401)

    def test_company_workspaces_and_user_lists_are_isolated(self):
        self.assertEqual(
            self.get(self.a, "/api/workspace").json["company"], "Company Alpha"
        )
        self.assertEqual(
            self.get(self.b, "/api/workspace").json["company"], "Company Beta"
        )
        self.sample()
        self.assertEqual(len(self.get(self.b, "/api/workspace").json["employees"]), 0)
        self.assertEqual(
            [u["email"] for u in self.get(self.a, "/api/users").json["users"]],
            ["alice@example.test"],
        )
        self.assertEqual(
            [u["email"] for u in self.get(self.b, "/api/users").json["users"]],
            ["bob@example.test"],
        )

    def test_no_cross_company_user_edit_or_password_reset(self):
        target = self.get(self.b, "/api/users").json["users"][0]["id"]
        for path, data in [
            ("/api/users/access", {"id": target, "role": "viewer", "active": False}),
            (
                "/api/users/reset",
                {"id": target, "password": "malicious long passphrase"},
            ),
        ]:
            self.assertEqual(
                self.post(self.a, path, data, self.csrf_a).status_code, 400
            )
        self.assertEqual(self.get(self.b, "/api/workspace").status_code, 200)

    def test_company_ids_in_payload_cannot_select_another_tenant(self):
        self.sample()
        self.assertEqual(
            self.action(
                self.b,
                self.csrf_b,
                "company",
                {"company": "Changed beta", "company_id": self.company_a},
            ).status_code,
            200,
        )
        self.assertEqual(
            self.get(self.a, "/api/workspace").json["company"], "Acme Operations"
        )
        self.assertEqual(
            self.get(self.b, "/api/workspace").json["company"], "Changed beta"
        )

    def test_csrf_origin_and_host_validation(self):
        data = {"version": 1, "action": "company", "data": {"company": "New"}}
        self.assertEqual(self.post(self.a, "/api/action", data).status_code, 403)
        self.assertEqual(
            self.post(
                self.a, "/api/action", data, self.csrf_a, "https://evil.example"
            ).status_code,
            403,
        )
        self.assertEqual(
            self.a.get("/api/workspace", base_url="http://evil.example").status_code,
            400,
        )

    def test_roles_are_enforced_server_side(self):
        self.sample()
        for role in ["viewer", "scheduler"]:
            uid = self.auth.create_user(
                role, role + "@example.test", PASSWORD, role, company_id=self.company_a
            )
            client = self.app.test_client()
            token = self.login(client, role + "@example.test")
            self.assertEqual(self.get(client, "/api/users").status_code, 403)
            self.assertEqual(self.get(client, "/api/backup").status_code, 403)
            self.assertEqual(self.get(client, "/api/audit").status_code, 403)
            self.assertEqual(
                self.action(client, token, "reset", {"sample": True}).status_code, 403
            )
            r = self.action(client, token, "generate", {"date": DAY})
            self.assertEqual(r.status_code, 403 if role == "viewer" else 200, r.json)

    def test_account_disabling_revokes_session(self):
        uid = self.auth.create_user(
            "Viewer",
            "viewer@example.test",
            PASSWORD,
            "viewer",
            company_id=self.company_a,
        )
        client = self.app.test_client()
        self.login(client, "viewer@example.test")
        with self.app.extensions["registry"].connect() as db:
            db.execute("UPDATE users SET employee_ref='ADM-1' WHERE role='admin'")
        r = self.post(
            self.a,
            "/api/users/access",
            {"id": uid, "role": "viewer", "active": False},
            self.csrf_a,
        )
        self.assertEqual(r.status_code, 400)  # no Company ID + password given
        r = self.post(
            self.a,
            "/api/users/access",
            {"id": uid, "role": "viewer", "active": False, "confirm_id": "adm-1", "confirm_password": PASSWORD},
            self.csrf_a,
        )
        self.assertEqual(r.status_code, 200, r.json)
        self.assertEqual(self.get(client, "/api/workspace").status_code, 401)

    def test_temporary_password_gate_and_session_revocation(self):
        self.auth.create_user(
            "New",
            "new@example.test",
            PASSWORD,
            "scheduler",
            True,
            company_id=self.company_a,
        )
        c = self.app.test_client()
        token = self.login(c, "new@example.test")
        self.assertEqual(self.get(c, "/api/workspace").status_code, 428)
        self.assertEqual(
            self.post(
                c,
                "/api/auth/password",
                {"current": PASSWORD, "password": "a different secure passphrase"},
                token,
            ).status_code,
            200,
        )
        self.assertEqual(self.get(c, "/api/workspace").status_code, 401)
        self.login(c, "new@example.test", "a different secure passphrase")
        self.assertEqual(self.get(c, "/api/workspace").status_code, 200)

    def test_last_admin_and_self_demotion_protected(self):
        uid = self.get(self.a, "/api/users").json["users"][0]["id"]
        self.assertEqual(
            self.post(
                self.a,
                "/api/users/access",
                {"id": uid, "role": "viewer", "active": False},
                self.csrf_a,
            ).status_code,
            400,
        )

    def test_login_rate_limit_and_no_raw_session_storage(self):
        c = self.app.test_client()
        for _ in range(10):
            self.assertEqual(
                self.post(
                    c,
                    "/api/auth/login",
                    {"email": "missing@example.test", "password": "wrong"},
                ).status_code,
                401,
            )
        self.assertEqual(
            self.post(
                c,
                "/api/auth/login",
                {"email": "missing@example.test", "password": "wrong"},
            ).status_code,
            429,
        )
        raw = self.a.get_cookie("rosterly_session", domain="127.0.0.1").value
        with self.app.extensions["registry"].connect() as db:
            self.assertIsNotNone(
                db.execute(
                    "SELECT 1 FROM sessions WHERE token=?", (digest(raw),)
                ).fetchone()
            )
            self.assertIsNone(
                db.execute("SELECT 1 FROM sessions WHERE token=?", (raw,)).fetchone()
            )
            self.assertNotIn(
                PASSWORD, db.execute("SELECT password FROM users LIMIT 1").fetchone()[0]
            )

    def test_expired_sessions_rejected(self):
        with self.app.extensions["registry"].connect() as db:
            db.execute("UPDATE sessions SET expires=0")
        self.assertEqual(self.get(self.a, "/api/workspace").status_code, 401)

    def test_approval_revisions_survive_reopen_and_reset(self):
        self.sample()
        self.assertEqual(
            self.action(self.a, self.csrf_a, "generate", {"date": DAY}).status_code, 200
        )
        self.assertEqual(
            self.action(self.a, self.csrf_a, "approve", {"date": DAY}).status_code, 200
        )
        revisions = self.get(self.a, "/api/revisions").json["revisions"]
        self.assertEqual(len(revisions), 1)
        rid = revisions[0]["id"]
        self.assertEqual(
            self.action(self.a, self.csrf_a, "reopen", {"date": DAY}).status_code, 200
        )
        self.assertEqual(
            self.action(
                self.a, self.csrf_a, "reset", {"company": "Alpha", "sample": False}
            ).status_code,
            200,
        )
        snapshot = self.get(self.a, f"/api/revisions/{rid}").json
        self.assertEqual(len(snapshot["payload"]["assignments"]), 14)
        self.assertEqual(self.get(self.b, f"/api/revisions/{rid}").status_code, 404)
        self.assertEqual(self.get(self.b, "/api/revisions").json["revisions"], [])

    def test_roundtrip_validation_concurrency_and_export(self):
        self.sample()
        self.action(self.a, self.csrf_a, "generate", {"date": DAY})
        state = self.get(self.a, "/api/workspace").json
        r = self.post(
            self.a,
            "/api/action",
            {"version": 0, "action": "generate", "data": {"date": DAY}},
            self.csrf_a,
        )
        self.assertEqual(r.status_code, 409)
        r = self.get(self.a, "/api/export?date=" + DAY)
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Central Studio", r.data)
        self.assertEqual(self.get(self.b, "/api/export?date=" + DAY).status_code, 404)
        self.assertEqual(
            self.action(
                self.a,
                self.csrf_a,
                "assign",
                {"date": DAY, "slot": "missing", "employee": "emp-0"},
            ).status_code,
            400,
        )

    def test_backup_contains_only_own_company_and_can_restore(self):
        self.sample()
        self.action(self.a, self.csrf_a, "generate", {"date": DAY})
        self.action(self.a, self.csrf_a, "approve", {"date": DAY})
        r = self.get(self.a, "/api/backup")
        self.assertEqual(r.status_code, 200)
        path = Path(self.temp.name) / "restore.sqlite3"
        path.write_bytes(r.data)
        db = sqlite3.connect(path)
        try:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(
                len(
                    json.loads(
                        db.execute("SELECT payload FROM workspace").fetchone()[0]
                    )["employees"]
                ),
                18,
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM revisions").fetchone()[0], 1
            )
            self.assertIsNone(
                db.execute(
                    "SELECT name FROM sqlite_master WHERE name='users'"
                ).fetchone()
            )
        finally:
            db.close()
        backups = list(
            (Path(self.temp.name) / "companies" / self.company_a / "backups").glob(
                "*.sqlite3"
            )
        )
        self.assertTrue(backups)

    def test_signup_validation_and_duplicate_email(self):
        c = self.app.test_client()
        r = self.post(
            c,
            "/api/auth/register",
            {
                "company": "Other",
                "name": "New",
                "email": "alice@example.test",
                "password": PASSWORD,
            },
        )
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.auth.count(), 2)
        self.assertEqual(
            self.post(
                c,
                "/api/auth/register",
                {
                    "company": "C",
                    "name": "N",
                    "email": "n@example.test",
                    "password": "short",
                },
            ).status_code,
            400,
        )

    def test_security_headers_and_errors(self):
        r = self.get(self.a, "/")
        self.assertIn("frame-ancestors 'none'", r.headers["Content-Security-Policy"])
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        r.close()
        self.assertIn("X-Request-ID", r.headers)
        self.assertEqual(self.get(self.a, "/api/health").json["status"], "ok")
        self.assertEqual(self.get(self.a, "/not-a-file").status_code, 404)

    def test_production_configuration_is_fail_closed(self):
        with self.assertRaises(ValueError):
            create_app(
                {
                    "MODE": "production",
                    "ORIGIN": "http://example.test",
                    "DATABASE": str(Path(self.temp.name) / "bad.db"),
                }
            )
        prod = create_app(
            {
                "MODE": "production",
                "ORIGIN": "https://app.example.test",
                "DATABASE": str(Path(self.temp.name) / "prod.db"),
                "SIGNUP": False,
            }
        )
        c = prod.test_client()
        r = c.post(
            "/api/auth/register",
            json={},
            base_url="https://app.example.test",
            headers={"X-Rosterly-Request": "1"},
        )
        self.assertEqual(r.status_code, 403)
        r = c.get("/", base_url="https://app.example.test")
        self.assertIn("max-age=", r.headers["Strict-Transport-Security"])
        r.close()


class RecoveryTests(unittest.TestCase):
    def test_platform_restore_revokes_sessions_and_preserves_company_data(self):
        from rosterly.operations import restore_backup, validate_backup, ServiceLock
        from rosterly.store import Store
        from rosterly.auth import Auth

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "registry.sqlite3"
            store = Store(path, demo=False)
            auth = Auth(store, EmailPolicy(["example.test"], testing=True))
            cid = auth.register(
                "Recoverable", "Owner", "recover@example.test", PASSWORD
            )
            verification = auth.issue_verification(
                "recover@example.test", "recovery-fixture"
            )
            auth.verify_email(verification)
            token, _, _ = auth.login("recover@example.test", PASSWORD, "127.0.0.1")
            backup = Path(temp) / "backup.sqlite3"
            store.backup(backup)
            self.assertIn("users", validate_backup(backup))
            auth.register("Later", "Other", "later@example.test", PASSWORD)
            restore_backup(backup, path)
            restored = Auth(
                Store(path, demo=False), EmailPolicy(["example.test"], testing=True)
            )
            self.assertEqual(restored.count(), 1)
            self.assertIsNone(restored.session(token))
            self.assertEqual(restored.company_name(cid), "Recoverable")
            self.assertTrue(list(Path(temp).glob("*.before-restore-*")))
            lock = Path(temp) / "service.lock"
            with ServiceLock(lock):
                with self.assertRaises(RuntimeError):
                    with ServiceLock(lock):
                        pass

    def test_invalid_backups_do_not_touch_live_database(self):
        from rosterly.operations import restore_backup
        from rosterly.store import Store

        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "live.sqlite3"
            Store(dest)
            before = dest.read_bytes()
            bad = Path(temp) / "invalid.sqlite3"
            bad.write_text("not a database")
            with self.assertRaises(sqlite3.DatabaseError):
                restore_backup(bad, dest)
            self.assertEqual(dest.read_bytes(), before)
