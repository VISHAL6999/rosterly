from contextlib import closing
import tempfile
import unittest
from pathlib import Path
from rosterly.application import create_app
from rosterly.email_policy import EmailPolicy
from rosterly.trial_mode import TrialEmailPolicy
from mail_fixture import TestMailer

PASSWORD = "a separate trial passphrase"
ORIGIN = "http://127.0.0.1:8788"


class TrialTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.config = dict(
            MODE="trial",
            ORIGIN=ORIGIN,
            SIGNUP=True,
            DATABASE=str(self.root / "trial-data/registry.sqlite3"),
        )
        self.app = create_app(self.config)
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp.cleanup()

    def post(self, path, payload, csrf=None, origin=ORIGIN):
        headers = {"X-Rosterly-Request": "1", "Origin": origin}
        if csrf:
            headers["X-CSRF-Token"] = csrf
        return self.client.post(path, json=payload, headers=headers, base_url=ORIGIN)

    def register(self, email):
        return self.post(
            "/api/auth/register",
            dict(
                company="Sample company",
                name="Sample Manager",
                email=email,
                password=PASSWORD,
            ),
        )

    def test_any_valid_email_can_register_and_login_without_mail(self):
        for email in [
            "sample@gmail.com",
            "sample@yahoo.com",
            "sample@outlook.com",
            "sample@arbitrary.test",
        ]:
            with self.subTest(email=email):
                registered = self.register(email)
                self.assertEqual(registered.status_code, 201, registered.json)
                self.assertFalse(registered.json["verification_required"])
                response = self.post(
                    "/api/auth/login", dict(email=email, password=PASSWORD)
                )
                self.assertEqual(response.status_code, 200, response.json)
                self.assertIn("rosterly_trial_session=", response.headers["Set-Cookie"])
                self.assertNotIn("rosterly_session=", response.headers["Set-Cookie"])
                self.assertEqual(
                    self.client.get("/api/workspace", base_url=ORIGIN).status_code, 200
                )
        self.assertFalse(self.app.testing)
        self.assertFalse(self.app.extensions["mailer"].ready)

    def test_trial_label_and_no_mail_configuration(self):
        result = self.client.get("/api/auth/status", base_url=ORIGIN).json
        self.assertTrue(result["trial_mode"])
        self.assertFalse(result["email_verification_required"])
        self.assertFalse(result["email_delivery_configured"])

    def test_trial_csv_preview_import_and_break_schedule(self):
        self.register("csv-demo@gmail.com")
        login = self.post(
            "/api/auth/login", dict(email="csv-demo@gmail.com", password=PASSWORD)
        ).json
        headers = login["csrf"]
        workspace = self.client.get("/api/workspace", base_url=ORIGIN).json
        files = []
        templates = (
            Path(__file__).resolve().parents[1] / "templates/three-shift-example"
        )
        for kind in ["locations", "employees"]:
            files.append(
                dict(
                    name=kind + ".csv",
                    kind=kind,
                    content=(templates / (kind + ".csv")).read_text(),
                )
            )
        preview = self.post(
            "/api/import/preview",
            dict(version=workspace["version"], files=files),
            headers,
        )
        self.assertEqual(preview.status_code, 200, preview.json)
        imported = self.post(
            "/api/action",
            dict(
                version=workspace["version"],
                action="import_batch",
                data=dict(
                    files=files,
                    preview_version=preview.json["version"],
                    fingerprint=preview.json["fingerprint"],
                ),
            ),
            headers,
        )
        self.assertEqual(imported.status_code, 200, imported.json)
        generated = self.post(
            "/api/action",
            dict(
                version=imported.json["version"],
                action="generate",
                data=dict(date="2026-12-11"),
            ),
            headers,
        )
        self.assertEqual(generated.status_code, 200, generated.json)
        coverage = generated.json["plans"]["2026-12-11"]["coverage"]
        self.assertEqual(len(coverage["breaks"]), 66)
        self.assertFalse(coverage["gaps"])

    def test_bad_addresses_and_short_password_rejected(self):
        policy = TrialEmailPolicy()
        for value in [
            "not-an-email",
            "a@",
            " a@gmail.com",
            "a@@gmail.com",
            "a b@gmail.com",
            "a@localhost",
        ]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                policy.email(value)
        result = self.post(
            "/api/auth/register",
            dict(company="Demo", name="Test", email="a@gmail.com", password="short"),
        )
        self.assertEqual(result.status_code, 400)

    def test_default_corporate_policy_unchanged(self):
        policy = EmailPolicy(["transdevus.com"])
        self.assertEqual(policy.email("Demo@transdevus.com"), "demo@transdevus.com")
        for email in [
            "demo@gmail.com",
            "demo@yahoo.com",
            "demo@transdevus.com.attacker.com",
        ]:
            with self.subTest(email=email), self.assertRaises(ValueError):
                policy.email(email)
        app = create_app(
            dict(
                TESTING=True,
                DATABASE=str(self.root / "company/registry.sqlite3"),
                MAILER=TestMailer(),
                SIGNUP=True,
            )
        )
        client = app.test_client()
        data = dict(
            company="Company",
            name="Test",
            email="demo@transdevus.com",
            password=PASSWORD,
        )
        registered = client.post(
            "/api/auth/register",
            json=data,
            headers={"X-Rosterly-Request": "1"},
            base_url="http://127.0.0.1:8787",
        )
        self.assertEqual(registered.status_code, 201)
        self.assertTrue(registered.json["verification_required"])
        login = client.post(
            "/api/auth/login",
            json=data,
            headers={"X-Rosterly-Request": "1"},
            base_url="http://127.0.0.1:8787",
        )
        self.assertEqual(login.status_code, 403)
        self.assertEqual(login.json["code"], "email_verification_required")

    def test_database_editions_cannot_be_interchanged(self):
        self.register("a@transdevus.com")
        with self.assertRaisesRegex(ValueError, "cannot be interchanged"):
            create_app(dict(MODE="local", DATABASE=self.config["DATABASE"]))
        corporate = self.root / "corporate/registry.sqlite3"
        create_app(dict(DATABASE=str(corporate)))
        with self.assertRaisesRegex(ValueError, "separate trial-data"):
            create_app(dict(self.config, DATABASE=str(corporate)))
        copied = self.root / "other/trial-data/registry.sqlite3"
        copied.parent.mkdir(parents=True)
        import sqlite3

        with closing(sqlite3.connect(corporate)) as source, closing(
            sqlite3.connect(copied)
        ) as target:
            source.backup(target)
        with self.assertRaisesRegex(ValueError, "cannot be interchanged"):
            create_app(dict(self.config, DATABASE=str(copied)))

    def test_remote_origins_rejected_and_csrf_still_required(self):
        for origin in [
            "http://0.0.0.0:8788",
            "https://company.com",
            "http://127.0.0.1:8787",
        ]:
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                create_app(dict(self.config, ORIGIN=origin))
        self.assertEqual(
            self.post(
                "/api/auth/register", {}, origin="https://attacker.test"
            ).status_code,
            403,
        )
        self.register("a@gmail.com")
        self.post("/api/auth/login", dict(email="a@gmail.com", password=PASSWORD))
        self.assertEqual(
            self.post(
                "/api/action", dict(version=0, action="sample", data={})
            ).status_code,
            403,
        )

    def test_trial_signup_and_company_data_remain_isolated(self):
        self.register("first@gmail.com")
        self.register("second@yahoo.com")
        first = self.post(
            "/api/auth/login", dict(email="first@gmail.com", password=PASSWORD)
        ).json
        state = self.client.get("/api/workspace", base_url=ORIGIN).json
        changed = self.post(
            "/api/action",
            dict(
                version=state["version"],
                action="company",
                data=dict(company="First only", timezone="America/Los_Angeles"),
            ),
            first["csrf"],
        )
        self.assertEqual(changed.status_code, 200, changed.json)
        self.post("/api/auth/login", dict(email="second@yahoo.com", password=PASSWORD))
        self.assertNotEqual(
            self.client.get("/api/workspace", base_url=ORIGIN).json["company"],
            "First only",
        )
