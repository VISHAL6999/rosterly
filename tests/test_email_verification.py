"""Corporate-domain gates and end-to-end verification without real email delivery."""

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from rosterly.application import create_app
from rosterly.auth import Auth, digest
from rosterly.store import Store
from rosterly.email_policy import EmailPolicy
from rosterly.mail import SMTPMailer, DeliveryError
from mail_fixture import TestMailer

PASSWORD = "corporate verification test passphrase"


class CorporateEmailTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.mail = TestMailer()
        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE": str(Path(self.temp.name) / "registry.sqlite3"),
                "SIGNUP": True,
                "MAILER": self.mail,
                "CORPORATE_DOMAINS": ["transdevus.com", "othercorp.com"],
            }
        )
        self.client = self.app.test_client()
        self.auth = self.app.extensions["auth"]

    def tearDown(self):
        self.temp.cleanup()

    def post(self, path, data, csrf=None):
        headers = {"X-Rosterly-Request": "1"}
        if csrf:
            headers["X-CSRF-Token"] = csrf
        return self.client.post(
            path, json=data, headers=headers, base_url="http://127.0.0.1:8787"
        )

    def get(self, path):
        return self.client.get(path, base_url="http://127.0.0.1:8787")

    def register(self, email="owner@transdevus.com"):
        return self.post(
            "/api/auth/register",
            {
                "company": "Transit Company",
                "name": "Owner",
                "email": email,
                "password": PASSWORD,
            },
        )

    def verify(self):
        return self.post("/api/auth/verify", {"token": self.mail.messages[-1][1]})

    def login(self, email="owner@transdevus.com"):
        return self.post("/api/auth/login", {"email": email, "password": PASSWORD})

    def test_signup_verification_then_login(self):
        r = self.register()
        self.assertEqual(r.status_code, 201, r.json)
        self.assertTrue(r.json["verification_required"])
        self.assertEqual(self.mail.messages[-1][0], "owner@transdevus.com")
        r = self.login()
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json["code"], "email_verification_required")
        self.assertEqual(self.get("/api/workspace").status_code, 401)
        self.assertEqual(self.verify().status_code, 200)
        self.assertEqual(
            self.get("/api/workspace").status_code, 401
        )  # no automatic session
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.get("/api/workspace").status_code, 200)

    def test_personal_unapproved_reserved_and_lookalike_domains_rejected(self):
        for email in [
            "a@gmail.com",
            "a@outlook.com",
            "a@yahoo.com",
            "a@icloud.com",
            "a@proton.me",
            "a@mailinator.com",
            "a@unapproved.com",
            "a@fake.transdevus.com",
            "a@transdevus.com.evil.com",
            "a@example.com",
            "a@transdevus.com.",
        ]:
            with self.subTest(email=email):
                # Service-layer tests avoid the intended public-signup attempt limit.
                with self.assertRaises(ValueError):
                    self.auth.register("C", "Name", email, PASSWORD)
        self.assertEqual(self.auth.count(), 0)

    def test_email_parser_ambiguities_are_rejected(self):
        for email in [
            "Name <a@transdevus.com>",
            "a@transdevus.com\r\nBcc: b@evil.com",
            "a..b@transdevus.com",
            '"a@evil.com"@transdevus.com',
            "a@transdevus.com,other@evil.com",
            " a@transdevus.com",
            "a@transdevus.com/path",
        ]:
            with self.subTest(email=email), self.assertRaises(ValueError):
                self.auth.policy.email(email)
        self.assertEqual(
            self.auth.policy.email("Name+tag@TRANSDEVUS.COM"), "name+tag@transdevus.com"
        )

    def test_token_is_hashed_single_use_and_not_in_response(self):
        r = self.register()
        token = self.mail.messages[-1][1]
        self.assertNotIn(token, r.get_data(as_text=True))
        with self.app.extensions["registry"].connect() as db:
            self.assertIsNotNone(
                db.execute(
                    "SELECT 1 FROM email_verifications WHERE token=?", (digest(token),)
                ).fetchone()
            )
            self.assertIsNone(
                db.execute(
                    "SELECT 1 FROM email_verifications WHERE token=?", (token,)
                ).fetchone()
            )
        self.assertEqual(self.verify().status_code, 200)
        self.assertEqual(self.verify().status_code, 400)

    def test_resending_invalidates_previous_link(self):
        self.register()
        old = self.mail.messages[-1][1]
        r = self.post(
            "/api/auth/resend-verification", {"email": "owner@transdevus.com"}
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(self.mail.messages), 2)
        self.assertEqual(self.post("/api/auth/verify", {"token": old}).status_code, 400)
        self.assertEqual(self.verify().status_code, 200)

    def test_expired_or_address_mismatched_tokens_cannot_activate(self):
        self.register()
        token = self.mail.messages[-1][1]
        with self.app.extensions["registry"].connect() as db:
            db.execute("UPDATE email_verifications SET expires=0")
        self.assertEqual(
            self.post("/api/auth/verify", {"token": token}).status_code, 400
        )
        self.post("/api/auth/resend-verification", {"email": "owner@transdevus.com"})
        with self.app.extensions["registry"].connect() as db:
            db.execute(
                "UPDATE email_verifications SET email='different@transdevus.com'"
            )
        self.assertEqual(self.verify().status_code, 400)
        self.assertEqual(self.login().status_code, 403)

    def test_disabled_accounts_cannot_verify(self):
        self.register()
        with self.app.extensions["registry"].connect() as db:
            db.execute("UPDATE users SET active=0")
        self.assertEqual(self.verify().status_code, 400)

    def test_company_invite_uses_same_domain_and_remains_locked(self):
        self.register()
        self.verify()
        token = self.login().json["csrf"]
        with self.app.extensions["registry"].connect() as db:
            db.execute("UPDATE users SET employee_ref='ADM-1' WHERE role='admin'")
        data = {
            "name": "Colleague",
            "email": "staff@othercorp.com",
            "password": PASSWORD,
            "role": "viewer",
            "confirm_id": "ADM-1",
            "confirm_password": PASSWORD,
        }
        self.assertEqual(self.post("/api/users", data, token).status_code, 400)
        data["email"] = "staff@transdevus.com"
        self.assertEqual(self.post("/api/users", data, token).status_code, 201)
        self.assertEqual(self.login("staff@transdevus.com").status_code, 403)
        self.assertEqual(self.verify().status_code, 200)
        self.assertEqual(self.login("staff@transdevus.com").status_code, 200)
        self.assertEqual(
            self.get("/api/workspace").status_code, 428
        )  # still requires temporary-password change

    def test_resend_unknown_and_verified_accounts_has_same_public_response(self):
        self.register()
        self.verify()
        r1 = self.post(
            "/api/auth/resend-verification", {"email": "owner@transdevus.com"}
        )
        r2 = self.post(
            "/api/auth/resend-verification", {"email": "unknown@transdevus.com"}
        )
        self.assertEqual(r1.json, r2.json)
        self.assertEqual(len(self.mail.messages), 1)

    def test_resend_is_rate_limited(self):
        self.register()
        for _ in range(2):
            self.assertEqual(
                self.post(
                    "/api/auth/resend-verification", {"email": "owner@transdevus.com"}
                ).status_code,
                200,
            )
        self.assertEqual(
            self.post(
                "/api/auth/resend-verification", {"email": "owner@transdevus.com"}
            ).status_code,
            429,
        )

    def test_changing_company_domain_revokes_verified_sessions(self):
        self.register()
        self.verify()
        self.login()
        company_id = self.get("/api/auth/status").json["user"]["company_id"]
        self.auth.set_company_domain(company_id, "othercorp.com")
        self.assertEqual(self.get("/api/workspace").status_code, 401)
        self.assertEqual(self.login().status_code, 401)

    def test_missing_smtp_fails_closed_without_creating_account(self):
        with patch.dict(
            os.environ,
            {
                "ROSTERLY_SMTP_HOST": "",
                "ROSTERLY_MAIL_FROM": "",
                "ROSTERLY_SMTP_USER": "",
                "ROSTERLY_SMTP_PASSWORD": "",
            },
            clear=True,
        ):
            app = create_app(
                {
                    "TESTING": True,
                    "DATABASE": str(Path(self.temp.name) / "no-smtp.sqlite3"),
                    "SIGNUP": True,
                }
            )
        r = app.test_client().post(
            "/api/auth/register",
            json={
                "company": "C",
                "name": "Owner",
                "email": "a@transdevus.com",
                "password": PASSWORD,
            },
            headers={"X-Rosterly-Request": "1"},
            base_url="http://127.0.0.1:8787",
        )
        self.assertEqual(r.status_code, 503)
        self.assertEqual(app.extensions["auth"].count(), 0)

    def test_delivery_failure_never_unlocks_account_or_leaves_usable_link(self):
        def fail(*args):
            raise DeliveryError("Delivery failed; account locked.")

        self.mail.send_verification = fail
        r = self.register()
        self.assertEqual(r.status_code, 503)
        self.assertEqual(self.login().status_code, 403)
        with self.app.extensions["registry"].connect() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM email_verifications").fetchone()[0], 0
            )

    def test_legacy_accounts_are_not_grandfathered_verified(self):
        path = Path(self.temp.name) / "old.sqlite3"
        store = Store(path, demo=False)
        with store.connect() as db:
            db.executescript("""
             CREATE TABLE companies(id TEXT PRIMARY KEY,name TEXT,created_at REAL);
             CREATE TABLE users(id TEXT PRIMARY KEY,name TEXT,email TEXT,password TEXT,role TEXT,active INTEGER,must_change INTEGER,company_id TEXT);
             CREATE TABLE sessions(token TEXT PRIMARY KEY,user_id TEXT,csrf TEXT,expires REAL);
             INSERT INTO companies VALUES ('c','Legacy',0);
             INSERT INTO users VALUES ('u','Old','old@transdevus.com','unused','admin',1,0,'c');
             INSERT INTO sessions VALUES ('oldtoken','u','csrf',9999999999);
            """)
        migrated = Auth(store)
        with store.connect() as db:
            self.assertIsNone(
                db.execute("SELECT email_verified_at FROM users").fetchone()[0]
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM sessions").fetchone()[0], 0
            )
        self.assertEqual(migrated.company_domain("c"), "transdevus.com")

    def test_personal_domains_cannot_be_allowlisted(self):
        with self.assertRaises(ValueError):
            EmailPolicy(["gmail.com"])
        with self.assertRaises(ValueError):
            EmailPolicy(["example.com"])

    def test_mail_transport_injection_is_forbidden_outside_tests(self):
        with self.assertRaises(ValueError):
            create_app(
                {
                    "DATABASE": str(Path(self.temp.name) / "injected.sqlite3"),
                    "MAILER": TestMailer(),
                }
            )


class SMTPTests(unittest.TestCase):
    def test_starttls_uses_certificate_validation_and_fragment_link(self):
        settings = {
            "ROSTERLY_SMTP_HOST": "smtp.example.test",
            "ROSTERLY_SMTP_PORT": "587",
            "ROSTERLY_SMTP_TLS": "starttls",
            "ROSTERLY_SMTP_USER": "user",
            "ROSTERLY_SMTP_PASSWORD": "not-real",
            "ROSTERLY_MAIL_FROM": "verify@sender.test",
        }
        with patch.dict(os.environ, settings, clear=True), patch(
            "rosterly.mail.smtplib.SMTP"
        ) as factory:
            smtp = factory.return_value.__enter__.return_value
            SMTPMailer("https://rosterly.company.test").send_verification(
                "staff@transdevus.com", "random-test-token"
            )
            context = smtp.starttls.call_args.kwargs["context"]
            self.assertTrue(context.check_hostname)
            message = smtp.send_message.call_args.args[0]
            self.assertEqual(message["To"], "staff@transdevus.com")
            self.assertIn("/#verify=random-test-token", message.get_content())

    def test_plaintext_smtp_and_invalid_sender_are_rejected(self):
        with patch.dict(os.environ, {"ROSTERLY_SMTP_TLS": "none"}, clear=True):
            with self.assertRaises(ValueError):
                SMTPMailer("https://app.test")
        with patch.dict(
            os.environ,
            {"ROSTERLY_MAIL_FROM": "a@sender.test\r\nBcc:x@evil.com"},
            clear=True,
        ):
            with self.assertRaises(ValueError):
                SMTPMailer("https://app.test")
