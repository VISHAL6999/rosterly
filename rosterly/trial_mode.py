"""Explicit local trial isolation. Trial identities never imply mailbox ownership."""

import sqlite3
import time
from pathlib import Path
from .email_policy import EmailPolicy


class TrialEmailPolicy(EmailPolicy):
    def __init__(self):
        super().__init__([], testing=True)

    def email(self, value, company_domain=None):
        return self.normalize_email(value)


class TrialMailer:
    ready = False

    def require_ready(self):
        pass

    def send_verification(self, *args):
        raise RuntimeError("The local trial must never send verification email.")


def check_registry_edition(database, trial):
    path = Path(database).resolve()
    if trial and (path.parent.name != "trial-data" or path.name != "registry.sqlite3"):
        raise ValueError(
            "Local trial requires its separate trial-data/registry.sqlite3 database."
        )
    if not path.exists() or path.stat().st_size == 0:
        return
    connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    try:
        tables = {
            r[0]
            for r in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        row = (
            connection.execute(
                "SELECT edition FROM application_edition WHERE id=1"
            ).fetchone()
            if "application_edition" in tables
            else None
        )
        expected = "trial" if trial else "corporate"
        if row and row[0] != expected:
            raise ValueError(
                "Trial and corporate account databases cannot be interchanged."
            )
        if trial and not row and tables:
            raise ValueError(
                "The trial cannot open an existing unmarked company database. Choose a fresh trial folder."
            )
    finally:
        connection.close()


def mark_registry_edition(store, trial):
    with store.connect() as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS application_edition(id INTEGER PRIMARY KEY CHECK(id=1),edition TEXT NOT NULL)"
        )
        db.execute(
            "INSERT OR IGNORE INTO application_edition VALUES (1,?)",
            ("trial" if trial else "corporate",),
        )


def activate_trial_account(store, policy, email):
    # The timestamp satisfies shared session mechanics only in a marked trial
    # database. No email was sent and no real mailbox ownership is asserted.
    with store.connect() as db:
        db.execute(
            "UPDATE users SET email_verified_at=? WHERE email=?",
            (time.time(), policy.email(email)),
        )
        store.log(
            db,
            "local-trial",
            "trial_account_activated_without_mailbox_verification",
            {},
        )
