"""Operator backup/restore functions. Restore is an offline operation."""

import json
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path
from datetime import datetime, timezone
from .store import Store


def validate_backup(path):
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError("Backup file does not exist.")
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    try:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Backup failed SQLite integrity verification.")
        tables = {
            r[0]
            for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if not {"workspace", "audit", "revisions"} <= tables:
            raise ValueError("Not a Rosterly database.")
        payload = json.loads(
            db.execute("SELECT payload FROM workspace WHERE id=1").fetchone()[0]
        )
        if not isinstance(payload, dict) or not {
            "company",
            "employees",
            "locations",
            "shifts",
            "plans",
            "version",
        } <= set(payload):
            raise ValueError("Invalid workspace payload.")
        return tables
    finally:
        db.close()


def restore_backup(backup, destination):
    """Caller holds service lock. Keep previous live database and discard sessions."""
    backup = Path(backup).resolve()
    destination = Path(destination).resolve()
    if backup == destination:
        raise ValueError("Backup must be separate from live database.")
    tables = validate_backup(backup)
    if destination.exists():
        existing = validate_backup(destination)
        if ("users" in existing) != ("users" in tables):
            raise ValueError("Registry and company backups cannot be interchanged.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp = tempfile.mkstemp(dir=destination.parent, suffix=".restore")
    os.close(descriptor)
    temporary = Path(temp)
    try:
        source = sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True)
        target = sqlite3.connect(temporary)
        try:
            source.backup(target)
            if "sessions" in tables:
                target.execute("DELETE FROM sessions")
            target.commit()
        finally:
            source.close()
            target.close()
        if destination.exists():
            saved = destination.with_name(
                destination.name
                + ".before-restore-"
                + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            )
            Store(destination).backup(saved)
            for suffix in ("-wal", "-shm"):
                Path(str(destination) + suffix).unlink(missing_ok=True)
        os.replace(temporary, destination)
        os.chmod(destination, 0o600)
    finally:
        temporary.unlink(missing_ok=True)


class ServiceLock:
    """One running service / offline restore at a time. Linux and macOS."""

    def __init__(self, path):
        self.path = Path(path)
        self.handle = None

    def __enter__(self):
        import fcntl

        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = self.path.open("a")
        try:
            fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.handle.close()
            raise RuntimeError(
                "The service is already running. Stop it before this operation."
            ) from None
        return self

    def __exit__(self, *args):
        import fcntl

        fcntl.flock(self.handle, fcntl.LOCK_UN)
        self.handle.close()
