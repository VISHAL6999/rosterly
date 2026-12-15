#!/usr/bin/env python3
"""Offline operator tools. Credentials are entered through non-echoing prompts."""

import argparse
import getpass
import os
from pathlib import Path
from datetime import datetime, timezone
from rosterly.auth import Auth
from rosterly.store import Store
from rosterly.operations import ServiceLock, restore_backup, validate_backup
from rosterly.mail import SMTPMailer

ROOT = Path(__file__).resolve().parent


def main():
    from rosterly.config import load_environment

    load_environment(Path(__file__).resolve().parent / ".env")
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="Rosterly platform administration")
    parser.add_argument(
        "--database",
        type=Path,
        default=Path(os.getenv("ROSTERLY_DATABASE", ROOT / "data/registry.sqlite3")),
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor")
    sub.add_parser("configure-google-mail")
    sub.add_parser("check-mail")
    sub.add_parser("create-company")
    sub.add_parser("list-companies")
    domain = sub.add_parser("set-company-domain")
    domain.add_argument("--company-id", required=True)
    domain.add_argument("--domain", required=True)
    domain.add_argument("--confirm", action="store_true")
    resend = sub.add_parser("resend-verification")
    resend.add_argument("--email", required=True)
    admin = sub.add_parser("add-admin")
    admin.add_argument("--company-id", required=True)
    reset = sub.add_parser("reset-password")
    reset.add_argument("--email", required=True)
    backup = sub.add_parser("backup-all")
    backup.add_argument("--output", type=Path, required=True)
    restore = sub.add_parser("restore")
    restore.add_argument("--backup", type=Path, required=True)
    restore.add_argument("--company-id")
    restore.add_argument("--confirm", action="store_true")
    verify = sub.add_parser("verify-backup")
    verify.add_argument("path", type=Path)
    args = parser.parse_args()
    if args.command == "doctor":
        from rosterly.readiness import readiness

        for row in readiness(ROOT, args.database):
            print(f'{row["status"]}: {row["check"]} — {row["message"]}')
        return
    if args.command == "configure-google-mail":
        from rosterly.readiness import configure_google

        with ServiceLock(args.database.parent / "service.lock"):
            print("Google SMTP setup. No message is sent during setup.")
            print(
                "Use a Google app password. Never enter your normal Google account password."
            )
            sender = input("Google sending email address: ").strip()
            password = getpass.getpass("16-character Google app password (hidden): ")
            configure_google(ROOT, sender, password)
        print("Google SMTP settings saved privately. Restart Rosterly to load them.")
        print("Next: python manage.py check-mail (connects securely; sends no email).")
        return
    if args.command == "check-mail":
        SMTPMailer(
            os.getenv("ROSTERLY_ORIGIN", "http://127.0.0.1:8787")
        ).check_connection()
        print(
            "SMTP TLS connection and authentication passed. No email sent. Verify a real corporate mailbox before launch."
        )
        return
    if args.command == "verify-backup":
        validate_backup(args.path)
        print("Backup integrity verified.")
        return
    registry = Store(args.database, demo=False)
    auth = Auth(registry)
    lock = args.database.parent / "service.lock"
    if args.command == "create-company":
        with ServiceLock(lock):
            company = input("Company name: ").strip()
            name = input("Administrator name: ").strip()
            email = input("Administrator email: ").strip()
            password = getpass.getpass("Administrator password (12+ characters): ")
            if password != getpass.getpass("Confirm password: "):
                raise ValueError("Passwords do not match.")
            mailer = SMTPMailer(os.getenv("ROSTERLY_ORIGIN", "http://127.0.0.1:8787"))
            mailer.require_ready()
            company_id = auth.register(company, name, email, password)
            token = auth.issue_verification(email, "operator")
            if token:
                mailer.send_verification(auth.policy.email(email), token)
            print(
                "Verification email sent. Mailbox verification is required before sign-in."
            )
            print("Company created:", company_id)
    elif args.command == "set-company-domain":
        if not args.confirm:
            raise ValueError(
                "Changing the corporate domain locks all company users until reverified. Pass --confirm to proceed."
            )
        with ServiceLock(lock):
            auth.set_company_domain(args.company_id, args.domain)
        print(
            "Company domain changed. Existing sessions and verification links revoked."
        )
    elif args.command in ("resend-verification", "add-admin"):
        with ServiceLock(lock):
            mailer = SMTPMailer(os.getenv("ROSTERLY_ORIGIN", "http://127.0.0.1:8787"))
            mailer.require_ready()
            if args.command == "add-admin":
                name = input("Administrator name: ").strip()
                email = input("Corporate email: ").strip()
                password = getpass.getpass("Temporary password (12+ characters): ")
                if password != getpass.getpass("Confirm password: "):
                    raise ValueError("Passwords do not match.")
                auth.create_user(
                    name,
                    email,
                    password,
                    "admin",
                    True,
                    company_id=args.company_id,
                    actor="operator",
                )
            else:
                email = args.email
            token = auth.issue_verification(email, "operator")
            if token:
                mailer.send_verification(auth.policy.email(email), token)
            print(
                "If an eligible unverified account exists, a verification email has been sent."
            )
    elif args.command == "list-companies":
        with registry.connect() as db:
            for row in db.execute("SELECT id,name FROM companies ORDER BY name"):
                print(row["id"], row["name"])
    elif args.command == "reset-password":
        with ServiceLock(lock):
            with registry.connect() as db:
                row = db.execute(
                    "SELECT id,company_id FROM users WHERE email=?", (args.email,)
                ).fetchone()
            if not row:
                raise ValueError("Account not found.")
            password = getpass.getpass("New temporary password (12+ characters): ")
            if password != getpass.getpass("Confirm password: "):
                raise ValueError("Passwords do not match.")
            auth.reset_password(row["id"], password, company_id=row["company_id"])
            print("Password reset. All user sessions revoked.")
    elif args.command == "backup-all":
        # Offline snapshot preserves registry/company consistency across the platform.
        with ServiceLock(lock):
            output = args.output.resolve()
            if output.exists():
                raise ValueError("Use a new output directory for each backup.")
            output.mkdir(parents=True, mode=0o700)
            registry.backup(output / "registry.sqlite3")
            for path in sorted(
                (args.database.parent / "companies").glob("*/workspace.sqlite3")
            ):
                Store(path).backup(
                    output / "companies" / path.parent.name / "workspace.sqlite3"
                )
            (output / "BACKUP.txt").write_text(
                "Rosterly platform backup\nCreated UTC: "
                + datetime.now(timezone.utc).isoformat()
                + "\nRestore registry and all company databases while stopped.\n"
            )
            print("Platform backup created at", output)
    elif args.command == "restore":
        if not args.confirm:
            raise ValueError(
                "Stop the service and pass --confirm to restore. Existing data is preserved as a before-restore backup."
            )
        if args.company_id and (
            len(args.company_id) != 32
            or any(c not in "0123456789abcdef" for c in args.company_id)
        ):
            raise ValueError("Invalid company identifier.")
        destination = (
            args.database.parent / "companies" / args.company_id / "workspace.sqlite3"
            if args.company_id
            else args.database
        )
        tables = validate_backup(args.backup)
        if ("users" in tables) == bool(args.company_id):
            raise ValueError("Use --company-id only for company workspace backups.")
        with ServiceLock(lock):
            restore_backup(args.backup, destination)
        print(
            "Restore complete. Previous database preserved; registry restores revoke login sessions."
        )


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError) as exc:
        raise SystemExit(str(exc))
