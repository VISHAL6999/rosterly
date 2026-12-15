"""Private Google setup and fail-closed SMTP readiness checks."""

import os
import smtplib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from rosterly.config import load_environment
from rosterly.mail import SMTPMailer, DeliveryError
from rosterly.readiness import configure_google, readiness


class ReadinessTests(unittest.TestCase):
    def test_google_setup_preserves_company_settings_and_private_modes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env").write_text(
                "ROSTERLY_CORPORATE_DOMAINS=transdevus.com\nROSTERLY_ORIGIN=http://127.0.0.1:8787\nROSTERLY_SMTP_PASSWORD=old-inline-secret\n# Keep this comment\n"
            )
            configure_google(root, "rosterly@company.test", "abcd efgh ijkl mnop")
            with patch.dict(os.environ, {}, clear=True):
                load_environment(root / ".env")
                mailer = SMTPMailer(os.environ["ROSTERLY_ORIGIN"])
                self.assertEqual(
                    (mailer.host, mailer.port, mailer.mode),
                    ("smtp.gmail.com", 465, "ssl"),
                )
                self.assertEqual(mailer.sender, "rosterly@company.test")
                self.assertEqual(mailer.password, "abcdefghijklmnop")
                self.assertEqual(
                    os.environ["ROSTERLY_CORPORATE_DOMAINS"], "transdevus.com"
                )
            text = (root / ".env").read_text()
            self.assertNotIn("old-inline-secret", text)
            self.assertNotIn("abcdefghijklmnop", text)
            self.assertIn("# Keep this comment", text)
            self.assertEqual((root / ".env").stat().st_mode & 0o777, 0o600)
            secret = next((root / "secrets").iterdir())
            self.assertEqual(secret.stat().st_mode & 0o777, 0o600)
            self.assertEqual((root / "secrets").stat().st_mode & 0o777, 0o700)

    def test_invalid_google_inputs_do_not_create_settings(self):
        for sender, password in [
            ("bad\nheader@company.test", "abcdefghijklmnop"),
            ("not-an-address", "abcdefghijklmnop"),
            ("sender@company.test", "normal-password"),
        ]:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                with self.assertRaises(ValueError):
                    configure_google(root, sender, password)
                self.assertFalse((root / ".env").exists())
                self.assertFalse((root / "secrets").exists())

    def test_google_setup_rejects_env_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "target"
            target.write_text("unchanged")
            (root / ".env").symlink_to(target)
            with self.assertRaises(ValueError):
                configure_google(root, "sender@company.test", "abcdefghijklmnop")
            self.assertEqual(target.read_text(), "unchanged")

    def mailer(self, mode="ssl"):
        with patch.dict(
            os.environ,
            dict(
                ROSTERLY_SMTP_HOST="smtp.gmail.com",
                ROSTERLY_SMTP_USER="sender@company.test",
                ROSTERLY_MAIL_FROM="sender@company.test",
                ROSTERLY_SMTP_PASSWORD="private-app-secret",
                ROSTERLY_SMTP_PASSWORD_FILE="",
                ROSTERLY_SMTP_TLS=mode,
            ),
            clear=True,
        ):
            return SMTPMailer("https://rosterly.company.test")

    def test_ssl_readiness_authenticates_but_never_sends(self):
        with patch("rosterly.mail.smtplib.SMTP_SSL") as factory:
            smtp = factory.return_value.__enter__.return_value
            smtp.noop.return_value = (250, b"OK")
            self.mailer().check_connection()
            self.assertEqual(factory.call_args.kwargs["context"].verify_mode, 2)
            self.assertTrue(factory.call_args.kwargs["context"].check_hostname)
            smtp.login.assert_called_once_with(
                "sender@company.test", "private-app-secret"
            )
            smtp.send_message.assert_not_called()
            smtp.sendmail.assert_not_called()

    def test_starttls_is_completed_before_authentication(self):
        with patch("rosterly.mail.smtplib.SMTP") as factory:
            smtp = factory.return_value.__enter__.return_value
            smtp.noop.return_value = (250, b"OK")
            self.mailer("starttls").check_connection()
            names = [call[0] for call in smtp.method_calls]
            self.assertLess(names.index("starttls"), names.index("login"))
            self.assertEqual(names.count("ehlo"), 2)
            smtp.send_message.assert_not_called()

    def test_smtp_failure_does_not_expose_provider_or_secret(self):
        with patch(
            "rosterly.mail.smtplib.SMTP_SSL",
            side_effect=smtplib.SMTPAuthenticationError(
                535, b"private-app-secret upstream details"
            ),
        ):
            with self.assertRaises(DeliveryError) as caught:
                self.mailer().check_connection()
            self.assertNotIn("private-app-secret", str(caught.exception))
            self.assertNotIn("upstream", str(caught.exception))

    def test_doctor_does_not_create_database_or_leak_secrets(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, {}, clear=True
        ), patch("rosterly.readiness.ocr_binary", return_value=None):
            root = Path(directory)
            result = readiness(root, root / "absent.sqlite3")
            self.assertFalse((root / "absent.sqlite3").exists())
            statuses = {r["check"]: r["status"] for r in result}
            self.assertEqual(statuses["Email configuration"], "NEEDS SETUP")
            self.assertEqual(statuses["OCR"], "NEEDS SETUP")
            self.assertEqual(statuses["Deployment"], "NEEDS SETUP")
