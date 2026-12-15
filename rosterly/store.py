"""Transactional SQLite workspace, persistent audit events, and schedule revisions."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
import sqlite3
from pathlib import Path
from .sample import workspace

SCHEMA_VERSION = 6


class ConflictError(Exception):
    pass


class Store:
    def __init__(self, path, demo=True):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            if db.execute("PRAGMA user_version").fetchone()[0] > SCHEMA_VERSION:
                raise RuntimeError(
                    "Database belongs to a newer application. Do not downgrade."
                )
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
            CREATE TABLE IF NOT EXISTS workspace (id INTEGER PRIMARY KEY CHECK(id=1),payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY AUTOINCREMENT,at TEXT NOT NULL,actor TEXT NOT NULL,action TEXT NOT NULL,details TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS revisions (id INTEGER PRIMARY KEY AUTOINCREMENT,at TEXT NOT NULL,actor TEXT NOT NULL,date TEXT NOT NULL,payload TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS revisions_date ON revisions(date,id);
            """)
            initial = (
                workspace()
                if demo
                else dict(
                    company="Your company",
                    sample=False,
                    locations=[],
                    employees=[],
                    shifts=[],
                    plans={},
                    activity=[],
                    version=0,
                )
            )
            db.execute(
                "INSERT OR IGNORE INTO workspace VALUES (1,?)", (json.dumps(initial),)
            )
            db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        os.chmod(self.path, 0o600)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def log(db, actor, action, details):
        db.execute(
            "INSERT INTO audit(at,actor,action,details) VALUES (?,?,?,?)",
            (
                datetime.now(timezone.utc).isoformat(),
                actor,
                action,
                json.dumps(details),
            ),
        )

    def read(self):
        with self.connect() as db:
            return json.loads(
                db.execute("SELECT payload FROM workspace WHERE id=1").fetchone()[0]
            )

    def update(self, version, change, actor="local", action="update", details=None):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            state = json.loads(
                db.execute("SELECT payload FROM workspace WHERE id=1").fetchone()[0]
            )
            if state["version"] != version:
                raise ConflictError(
                    "The workspace changed in another tab. Refresh and try again."
                )
            change(state)
            state["version"] += 1
            days = state.pop("_revisions", [])
            if action == "approve" and not days:
                day = (details or {}).get("date")
                if day:
                    days = [day]
            for day in dict.fromkeys(days):
                plan = state["plans"].get(day, {})
                if plan.get("status") == "approved" or plan.get("shift_status"):
                    db.execute(
                        "INSERT INTO revisions(at,actor,date,payload) VALUES (?,?,?,?)",
                        (
                            datetime.now(timezone.utc).isoformat(),
                            actor,
                            day,
                            json.dumps(plan),
                        ),
                    )
            db.execute(
                "UPDATE workspace SET payload=? WHERE id=1", (json.dumps(state),)
            )
            self.log(db, actor, action, details or {})
            return state

    def events(self, before=None, since=None, until=None, actor=None, actions=None, limit=200, actors=None):
        """Newest-first audit events, optionally filtered (times are UTC ISO strings)."""
        query, args = "SELECT * FROM audit WHERE 1=1", []
        for clause, value in (("at<?", before), ("at>=?", since), ("at<?", until), ("actor=?", actor)):
            if value:
                query += " AND " + clause
                args.append(value)
        for column, values in (("action", actions), ("actor", actors)):
            if values is not None:
                values = list(values)[:30000]
                query += f" AND {column} IN ({','.join('?' * len(values)) or 'NULL'})"
                args += values
        query += " ORDER BY at DESC, id DESC LIMIT ?"
        args.append(max(1, min(int(limit), 1000)))
        with self.connect() as db:
            return [dict(r, details=json.loads(r["details"])) for r in db.execute(query, args)]

    def revisions(self, day=None):
        with self.connect() as db:
            query = "SELECT id,at,actor,date FROM revisions"
            args = ()
            if day:
                query += " WHERE date=?"
                args = (day,)
            return [
                dict(r) for r in db.execute(query + " ORDER BY id DESC LIMIT 200", args)
            ]

    def revision(self, revision_id):
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM revisions WHERE id=?", (revision_id,)
            ).fetchone()
            return dict(row, payload=json.loads(row["payload"])) if row else None

    def backup(self, destination):
        path = Path(destination)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.resolve() == self.path.resolve():
            raise ValueError("Backup cannot overwrite the live database.")
        with self.connect() as source:
            target = sqlite3.connect(path)
            try:
                source.backup(target)
            finally:
                target.close()
        os.chmod(path, 0o600)
