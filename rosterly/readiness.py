"""Operator-only local setup and non-secret readiness checks."""

import importlib.metadata
import os
import re
import sqlite3
import tempfile
from pathlib import Path
from .mail import SMTPMailer, DeliveryError
from .documents import ocr_binary

GOOGLE_SETTINGS = {
    "ROSTERLY_SMTP_HOST": "smtp.gmail.com",
    "ROSTERLY_SMTP_PORT": "465",
    "ROSTERLY_SMTP_TLS": "ssl",
}


def configure_google(root, sender, password):
    """Called only after interactive prompts. Existing unrelated settings are retained."""
    root = Path(root).resolve()
    sender = sender.strip()
    password = password.replace(" ", "").strip()
    if not re.fullmatch(
        r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}", sender
    ):
        raise ValueError(
            "Enter one Google sending email address without a display name."
        )
    if not re.fullmatch(r"[A-Za-z0-9]{16}", password):
        raise ValueError(
            "Enter Google's 16-character app password, not your normal account password."
        )
    env = root / ".env"
    if env.is_symlink():
        raise ValueError("Refusing to replace a symlinked .env file.")
    existing = (
        env.read_text()
        if env.exists()
        else "ROSTERLY_CORPORATE_DOMAINS=transdevus.com\nROSTERLY_ORIGIN=http://127.0.0.1:8787\n"
    )
    secrets = root / "secrets"
    if secrets.is_symlink():
        raise ValueError("Use a real private secrets directory, not a symlink.")
    secrets.mkdir(mode=0o700, exist_ok=True)
    os.chmod(secrets, 0o700)
    descriptor, name = tempfile.mkstemp(prefix="google-smtp-", dir=secrets)
    secret = Path(name)
    try:
        with os.fdopen(descriptor, "w") as handle:
            handle.write(password + "\n")
        settings = dict(
            GOOGLE_SETTINGS,
            ROSTERLY_SMTP_USER=sender,
            ROSTERLY_MAIL_FROM=sender,
            ROSTERLY_SMTP_PASSWORD_FILE=str(secret),
        )
        lines = []
        for line in existing.splitlines():
            key = line.partition("=")[0].strip()
            if key not in settings and key != "ROSTERLY_SMTP_PASSWORD":
                lines.append(line)
        lines.extend(f'{key}="{value}"' for key, value in settings.items())
        descriptor, name = tempfile.mkstemp(prefix=".env-", dir=root)
        temporary = Path(name)
        try:
            with os.fdopen(descriptor, "w") as handle:
                handle.write("\n".join(lines) + "\n")
            os.replace(temporary, env)
        finally:
            temporary.unlink(missing_ok=True)
    except Exception:
        secret.unlink(missing_ok=True)
        raise
    return env


def readiness(root, database):
    """Returns only statuses; never serializes credentials or account/roster data."""
    root, database = Path(root), Path(database)
    results = []

    def item(name, ready, message):
        results.append(
            dict(check=name, status="PASS" if ready else "NEEDS SETUP", message=message)
        )

    for package in (
        "Flask",
        "waitress",
        "pdfplumber",
        "openpyxl",
        "Pillow",
        "defusedxml",
    ):
        try:
            version = importlib.metadata.version(package)
            item(package, True, version)
        except importlib.metadata.PackageNotFoundError:
            item(package, False, "Run python -m pip install -r requirements.txt.")
    binary = ocr_binary()
    item(
        "OCR",
        bool(binary),
        (
            "Tesseract found; run the live OCR test before accepting scans."
            if binary
            else "Install Tesseract; see Install-OCR.command. Scans/photos are unavailable until installed."
        ),
    )
    try:
        mailer = SMTPMailer(os.getenv("ROSTERLY_ORIGIN", "http://127.0.0.1:8787"))
        mailer.require_ready()
        item(
            "Email configuration",
            True,
            "Fields present. Run manage.py check-mail, then verify actual corporate inbox delivery.",
        )
    except (ValueError, OSError, DeliveryError):
        item(
            "Email configuration",
            False,
            "Run manage.py configure-google-mail privately; no credential values are displayed.",
        )
    if database.is_file():
        try:
            with sqlite3.connect(
                database.resolve().as_uri() + "?mode=ro", uri=True
            ) as db:
                valid = db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            item(
                "Registry database",
                valid,
                (
                    "SQLite quick check completed."
                    if valid
                    else "Database needs recovery review."
                ),
            )
        except sqlite3.Error:
            item("Registry database", False, "Cannot read the registry database.")
    else:
        item(
            "Registry database",
            False,
            "No registry exists yet; create a company after configuring email.",
        )
    item(
        "Deployment",
        False,
        "Local pilot selected. Public HTTPS hosting and offsite recovery remain unverified.",
    )
    return results
