"""Database-backed identities, login throttling, and revocable opaque sessions."""

import hashlib
import os
import re
import secrets
import time
from .email_policy import EmailPolicy
from werkzeug.security import generate_password_hash, check_password_hash

ROLES = ("admin", "scheduler", "viewer", "staff")
LEVELS = ("L1", "L2", "L3", "L4", "L5", "L6")
MANAGER_LEVELS = ("L4", "L5", "L6")
STAFF_LIMIT = 10_000
USERS_TABLE = (
    "CREATE TABLE {name}(id TEXT PRIMARY KEY,name TEXT NOT NULL,email TEXT NOT NULL UNIQUE COLLATE NOCASE,"
    "password TEXT NOT NULL,role TEXT NOT NULL CHECK(role IN ('admin','scheduler','viewer','staff')),"
    "active INTEGER NOT NULL DEFAULT 1,must_change INTEGER NOT NULL DEFAULT 0,"
    "company_id TEXT NOT NULL REFERENCES companies(id),email_verified_at REAL,"
    "level TEXT,employee_ref TEXT,requested_level TEXT)"
)


def level_of(user):
    """Effective level: staff use their roster level; managers default to L5, admins L6."""
    level = (user or {}).get("level")
    if level in LEVELS:
        return level
    role = (user or {}).get("role")
    return {"admin": "L6", "scheduler": "L5", "viewer": "L4"}.get(role, "L1")


def sees_flags(user):
    return (user or {}).get("role") == "admin" or (
        (user or {}).get("role") in ("scheduler", "viewer") and level_of(user) in ("L5", "L6")
    )


def migrate_users(path):
    """Rebuild the users table once so it accepts staff accounts and levels."""
    import sqlite3

    db = sqlite3.connect(path, timeout=30)
    try:
        row = db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='users'"
        ).fetchone()
        if not row or "'staff'" in row[0]:
            return
        db.execute("PRAGMA foreign_keys=OFF")
        db.execute("BEGIN IMMEDIATE")
        columns = [r[1] for r in db.execute("PRAGMA table_info(users)")]
        db.execute(USERS_TABLE.format(name="users_v5"))
        shared = ",".join(c for c in columns if c in (
            "id", "name", "email", "password", "role", "active", "must_change", "company_id", "email_verified_at"))
        db.execute(f"INSERT INTO users_v5 ({shared}) SELECT {shared} FROM users")
        db.execute("DROP TABLE users")
        db.execute("ALTER TABLE users_v5 RENAME TO users")
        if "email_verified_at" not in columns and db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sessions'"
        ).fetchone():
            db.execute("DELETE FROM sessions")
        db.execute("COMMIT")
        db.execute("PRAGMA foreign_keys=ON")
    finally:
        db.close()
SESSION_SECONDS = 8 * 3600


class EmailVerificationRequired(ValueError):
    pass


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def password_valid(password):
    if not isinstance(password, str) or not 12 <= len(password) <= 256:
        raise ValueError("Use a password between 12 and 256 characters.")
    return password


def public_user(row):
    return {
        k: row[k]
        for k in (
            "id",
            "name",
            "email",
            "role",
            "active",
            "must_change",
            "company_id",
            "email_verified_at",
            "level",
            "employee_ref",
            "requested_level",
            "branch",
            "all_branches",
        )
        if k in row.keys()
    } | {"effective_level": level_of(dict(row)), "sees_flags": sees_flags(dict(row))}


class Auth:
    def __init__(self, store, policy=None):
        self.store = store
        self.policy = policy or EmailPolicy(
            os.getenv("ROSTERLY_CORPORATE_DOMAINS", "transdevus.com")
        )
        migrate_users(store.path)
        with store.connect() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS companies(id TEXT PRIMARY KEY,name TEXT NOT NULL,created_at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,name TEXT NOT NULL,email TEXT NOT NULL UNIQUE COLLATE NOCASE,password TEXT NOT NULL,role TEXT NOT NULL CHECK(role IN ('admin','scheduler','viewer','staff')),active INTEGER NOT NULL DEFAULT 1,must_change INTEGER NOT NULL DEFAULT 0,company_id TEXT NOT NULL REFERENCES companies(id),email_verified_at REAL,level TEXT,employee_ref TEXT,requested_level TEXT);
            CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id TEXT REFERENCES users(id),csrf TEXT NOT NULL,expires REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS login_attempts(key TEXT NOT NULL,at REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS attempts_key ON login_attempts(key,at);
            """)
        with store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            user_columns = {r["name"] for r in db.execute("PRAGMA table_info(users)")}
            if "email_verified_at" not in user_columns:
                db.execute("ALTER TABLE users ADD COLUMN email_verified_at REAL")
                db.execute("DELETE FROM sessions")
            company_columns = {
                r["name"] for r in db.execute("PRAGMA table_info(companies)")
            }
            if "corporate_domain" not in company_columns:
                db.execute("ALTER TABLE companies ADD COLUMN corporate_domain TEXT")
                for company in db.execute("SELECT id FROM companies").fetchall():
                    admin = db.execute(
                        "SELECT email FROM users WHERE company_id=? AND role='admin' ORDER BY rowid LIMIT 1",
                        (company["id"],),
                    ).fetchone()
                    if admin and "@" in admin["email"]:
                        db.execute(
                            "UPDATE companies SET corporate_domain=? WHERE id=?",
                            (admin["email"].rsplit("@", 1)[1].lower(), company["id"]),
                        )
            db.execute(
                "CREATE TABLE IF NOT EXISTS email_verifications(token TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),email TEXT NOT NULL,expires REAL NOT NULL,created REAL NOT NULL)"
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS verification_user ON email_verifications(user_id)"
            )
            db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS users_employee ON users(company_id,employee_ref) WHERE employee_ref IS NOT NULL"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS passkeys(id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,public_key BLOB NOT NULL,sign_count INTEGER NOT NULL DEFAULT 0,label TEXT NOT NULL,created REAL NOT NULL,last_used REAL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS passkey_challenges(challenge TEXT PRIMARY KEY,user_id TEXT,kind TEXT NOT NULL,expires REAL NOT NULL)"
            )
            # Branches: city or regional offices. Each has its own workspace;
            # people at the headquarters branch (and admins) see every branch.
            db.execute(
                "CREATE TABLE IF NOT EXISTS branches(id TEXT PRIMARY KEY,company_id TEXT NOT NULL REFERENCES companies(id),name TEXT NOT NULL,area TEXT NOT NULL DEFAULT '',hq INTEGER NOT NULL DEFAULT 0,created REAL NOT NULL)"
            )
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS branch_name ON branches(company_id,name COLLATE NOCASE)")
            if "branch" not in user_columns:
                db.execute("ALTER TABLE users ADD COLUMN branch TEXT")
            # Only the admin and people the admin authorizes can switch between branches.
            if "all_branches" not in user_columns:
                db.execute("ALTER TABLE users ADD COLUMN all_branches INTEGER NOT NULL DEFAULT 0")
            # Extra verification for admins: email, text message or authenticator app.
            db.execute(
                "CREATE TABLE IF NOT EXISTS second_factor(user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,method TEXT NOT NULL,secret TEXT,phone TEXT,created REAL NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS second_factor_pending(user_id TEXT PRIMARY KEY,method TEXT NOT NULL,secret TEXT,phone TEXT,expires REAL NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS factor_codes(user_id TEXT PRIMARY KEY,code_hash TEXT NOT NULL,expires REAL NOT NULL,tries INTEGER NOT NULL DEFAULT 0,sent_at REAL NOT NULL)"
            )
        self.dummy_hash = generate_password_hash(secrets.token_urlsafe(32))

    def count(self):
        with self.store.connect() as db:
            return db.execute("SELECT count(*) FROM users").fetchone()[0]

    def company_count(self):
        with self.store.connect() as db:
            return db.execute("SELECT count(*) FROM companies").fetchone()[0]

    def create_user(
        self,
        name,
        email,
        password,
        role="admin",
        must_change=False,
        actor="system",
        first=False,
        company_id=None,
        level=None,
    ):
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 180:
            raise ValueError("Enter a name of 1–180 characters.")
        email = self.policy.email(email, self.company_domain(company_id))
        if role not in ROLES or role == "staff":
            raise ValueError("Choose admin, scheduler, or viewer.")
        level = level or None
        if level is not None and level not in MANAGER_LEVELS:
            raise ValueError("Manager accounts use level L4, L5 or L6.")
        if not company_id:
            raise ValueError("Company identity is required.")
        password_valid(password)
        user_id = secrets.token_hex(16)
        hashed = generate_password_hash(password)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if first and db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                raise ValueError("Initial setup is complete.")
            if (
                db.execute(
                    "SELECT count(*) FROM users WHERE company_id=? AND role!='staff'", (company_id,)
                ).fetchone()[0]
                >= 100
            ):
                raise ValueError("This company has reached its 100-user limit.")
            if db.execute(
                "SELECT 1 FROM users WHERE email=?", (email.strip(),)
            ).fetchone():
                raise ValueError("This email is already registered.")
            db.execute(
                "INSERT INTO users (id,name,email,password,role,active,must_change,company_id,level) VALUES (?,?,?,?,?,1,?,?,?)",
                (
                    user_id,
                    name.strip(),
                    email.strip().lower(),
                    hashed,
                    role,
                    int(must_change),
                    company_id,
                    level,
                ),
            )
            self.store.log(
                db, actor, "user_created", {"user_id": user_id, "role": role, "level": level}
            )
        return user_id

    def session(self, raw):
        if not raw or len(raw) > 128:
            return None
        with self.store.connect() as db:
            row = db.execute(
                "SELECT s.*,u.name,u.email,u.role,u.active,u.must_change,u.company_id,u.email_verified_at,u.level,u.employee_ref,u.requested_level,u.branch,u.all_branches FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>? AND u.active=1 AND u.email_verified_at IS NOT NULL",
                (digest(raw), time.time()),
            ).fetchone()
            if not row:
                return None
            try:
                self.policy.email(row["email"], self.company_domain(row["company_id"]))
            except ValueError:
                return None
            return dict(row, id=row["user_id"])

    def login(self, email, password, ip):
        if (
            not isinstance(email, str)
            or not isinstance(password, str)
            or len(email) > 254
            or len(password) > 256
        ):
            raise ValueError("Invalid email or password.")
        now = time.time()
        keys = ["email:" + digest(email.strip().lower()), "ip:" + digest(ip)]
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM login_attempts WHERE at<?", (now - 900,))
            for key in keys:
                limit = 10 if key.startswith("email:") else 50
                if (
                    db.execute(
                        "SELECT count(*) FROM login_attempts WHERE key=? AND at>?",
                        (key, now - 900),
                    ).fetchone()[0]
                    >= limit
                ):
                    raise PermissionError(
                        "Too many sign-in attempts. Try again in 15 minutes."
                    )
            for key in keys:
                db.execute("INSERT INTO login_attempts VALUES (?,?)", (key, now))
            row = db.execute(
                "SELECT * FROM users WHERE email=?", (email.strip(),)
            ).fetchone()
        valid = check_password_hash(
            row["password"] if row else self.dummy_hash, password
        )
        if not row or not valid or not row["active"]:
            raise ValueError("Invalid email or password.")
        self.policy.email(row["email"], self.company_domain(row["company_id"]))
        if row["email_verified_at"] is None:
            raise EmailVerificationRequired(
                "Verify your corporate email before signing in. Request a new verification email if needed."
            )
        raw, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        with self.store.connect() as db:
            db.execute("DELETE FROM sessions WHERE expires<?", (now,))
            db.execute("DELETE FROM login_attempts WHERE key=?", (keys[0],))
            db.execute(
                "INSERT INTO sessions VALUES (?,?,?,?)",
                (digest(raw), row["id"], csrf, now + SESSION_SECONDS),
            )
            self.store.log(db, row["id"], "signed_in", {})
        return raw, csrf, public_user(row)

    def logout(self, raw):
        with self.store.connect() as db:
            db.execute("DELETE FROM sessions WHERE token=?", (digest(raw or ""),))

    def users(self, company_id):
        with self.store.connect() as db:
            return [
                public_user(r)
                for r in db.execute(
                    "SELECT * FROM users WHERE company_id=? ORDER BY name",
                    (company_id,),
                )
            ]

    def password(self, user_id, old, new):
        password_valid(new)
        if not isinstance(old, str) or len(old) > 256:
            raise ValueError("Enter your current password.")
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
            if not row or not check_password_hash(row["password"], old):
                raise ValueError("The current password is incorrect.")
            if check_password_hash(row["password"], new):
                raise ValueError("Choose a different password.")
            db.execute(
                "UPDATE users SET password=?,must_change=0 WHERE id=?",
                (generate_password_hash(new), user_id),
            )
            db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
            self.store.log(db, user_id, "password_changed", {})

    CONFIRM_TRIES = 5

    def factor(self, user_id):
        with self.store.connect() as db:
            row = db.execute("SELECT * FROM second_factor WHERE user_id=?", (user_id,)).fetchone()
            return dict(row) if row else None

    def _code_ok(self, db, user_id, factor, code, now):
        from . import second_factor as sf

        if factor["method"] == "totp":
            return sf.check_totp(factor["secret"], code, at=now)
        row = db.execute("SELECT * FROM factor_codes WHERE user_id=?", (user_id,)).fetchone()
        code = sf.clean_code(code)
        if not row or not code or row["expires"] < now or row["tries"] >= 5:
            return False
        if secrets.compare_digest(row["code_hash"], sf.code_hash(code)):
            db.execute("DELETE FROM factor_codes WHERE user_id=?", (user_id,))
            return True
        db.execute("UPDATE factor_codes SET tries=tries+1 WHERE user_id=?", (user_id,))
        return False

    def confirm_identity(self, user_id, work_id, password, purpose, code=None):
        """Admin proves it is really them before an access change: own Company ID + password
        (+ the code from their chosen extra check, when they turned one on)."""
        now = time.time()
        key = "confirm:" + digest(user_id)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM login_attempts WHERE at<?", (now - 900,))
            row = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
            if not row or not row["employee_ref"]:
                raise ValueError("Link your own Company ID first (Team access, Your admin ID).")
            if db.execute("SELECT count(*) FROM login_attempts WHERE key=? AND at>?", (key, now - 900)).fetchone()[0] >= self.CONFIRM_TRIES:
                raise PermissionError("Too many wrong tries. Access changes are locked for 15 minutes.")
            factor = db.execute("SELECT * FROM second_factor WHERE user_id=?", (user_id,)).fetchone()
        if factor and not str(code or "").strip():
            raise ValueError("Enter the 6-digit code from your " + {"email": "email", "sms": "text message", "totp": "authenticator app"}[factor["method"]] + ".")
        given = work_id.strip().casefold() if isinstance(work_id, str) else ""
        ok = (isinstance(password, str) and len(password) <= 256
              and secrets.compare_digest(given.encode(), row["employee_ref"].strip().casefold().encode())
              & check_password_hash(row["password"], password if isinstance(password, str) else ""))
        if ok and factor:
            with self.store.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                ok = self._code_ok(db, user_id, dict(factor), code, now)
            if not ok:
                with self.store.connect() as db:
                    db.execute("INSERT INTO login_attempts VALUES (?,?)", (key, now))
                    self.store.log(db, user_id, "identity_check_failed", {"for": purpose, "step": "code"})
                raise ValueError("The code is not correct or has expired. Send a new one and try again.")
        with self.store.connect() as db:
            if not ok:
                db.execute("INSERT INTO login_attempts VALUES (?,?)", (key, now))
                self.store.log(db, user_id, "identity_check_failed", {"for": purpose})
            else:
                db.execute("DELETE FROM login_attempts WHERE key=?", (key,))
                self.store.log(db, user_id, "identity_confirmed", {"for": purpose})
        if not ok:
            raise ValueError("Your Company ID or password is not correct.")

    def issue_code(self, user_id):
        """A fresh 6-digit code for email or text. One every 30 seconds at most."""
        from . import second_factor as sf

        now = time.time()
        code = sf.new_code()
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT sent_at FROM factor_codes WHERE user_id=?", (user_id,)).fetchone()
            if row and now - row["sent_at"] < 30:
                raise PermissionError("A code was just sent. Wait 30 seconds before asking for another.")
            db.execute("INSERT OR REPLACE INTO factor_codes VALUES (?,?,?,0,?)",
                       (user_id, sf.code_hash(code), now + sf.CODE_SECONDS, now))
        return code

    def start_factor(self, user_id, method, phone=None):
        from . import second_factor as sf

        if method not in sf.METHODS:
            raise ValueError("Choose email, text message or authenticator app.")
        secret = sf.new_secret() if method == "totp" else None
        phone = sf.normalize_phone(phone) if method == "sms" else None
        with self.store.connect() as db:
            db.execute("INSERT OR REPLACE INTO second_factor_pending VALUES (?,?,?,?,?)",
                       (user_id, method, secret, phone, time.time() + sf.CODE_SECONDS))
        return dict(method=method, secret=secret, phone=phone)

    def finish_factor(self, user_id, code):
        now = time.time()
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            pending = db.execute("SELECT * FROM second_factor_pending WHERE user_id=? AND expires>?", (user_id, now)).fetchone()
            if not pending:
                raise ValueError("Setup timed out. Start again.")
            if not self._code_ok(db, user_id, dict(pending), code, now):
                ok = False
            else:
                ok = True
                db.execute("INSERT OR REPLACE INTO second_factor VALUES (?,?,?,?,?)",
                           (user_id, pending["method"], pending["secret"], pending["phone"], now))
                db.execute("DELETE FROM second_factor_pending WHERE user_id=?", (user_id,))
                self.store.log(db, user_id, "second_factor_on", {"method": pending["method"]})
        if not ok:
            raise ValueError("That code is not correct. Check it and try again.")
        return pending["method"]

    def remove_factor(self, user_id):
        with self.store.connect() as db:
            if db.execute("DELETE FROM second_factor WHERE user_id=?", (user_id,)).rowcount:
                self.store.log(db, user_id, "second_factor_off", {})

    def link_employee_ref(self, user_id, work_id, password):
        """An admin links their own Company ID (checked against the employee list by the caller)."""
        if not isinstance(work_id, str) or not 1 <= len(work_id.strip()) <= 64:
            raise ValueError("Enter your Company ID.")
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
            if not row or not isinstance(password, str) or not check_password_hash(row["password"], password):
                raise ValueError("Your password is not correct.")
            if row["employee_ref"]:
                raise ValueError("Your Company ID is already linked.")
            if db.execute("SELECT 1 FROM users WHERE company_id=? AND employee_ref=? COLLATE NOCASE AND id<>?",
                          (row["company_id"], work_id.strip(), user_id)).fetchone():
                raise ValueError("Another account already uses this Company ID.")
            db.execute("UPDATE users SET employee_ref=? WHERE id=?", (work_id.strip(), user_id))
            self.store.log(db, user_id, "company_id_linked", {})

    def access(self, actor, target, role, active, company_id, level=None, all_branches=None):
        if role not in ROLES or type(active) is not bool:
            raise ValueError("Invalid access settings.")
        level = level or None
        if level is not None and level not in LEVELS:
            raise ValueError("Choose a level from L1 to L6.")
        if role == "staff" and level in MANAGER_LEVELS:
            raise ValueError("Staff accounts use L1, L2 or L3. Give L4 and above manager access.")
        if role in ("scheduler", "viewer") and level not in (None,) + MANAGER_LEVELS:
            raise ValueError("Manager accounts use level L4, L5 or L6.")
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM users WHERE id=? AND company_id=?", (target, company_id)
            ).fetchone()
            if not row:
                raise ValueError("User not found.")
            if role == "staff" and not row["employee_ref"]:
                raise ValueError("Only accounts linked to a work ID can use the staff app.")
            if target == actor and (role != "admin" or not active):
                raise ValueError("You cannot remove your own administrator access.")
            if (
                row["role"] == "admin"
                and row["active"]
                and (role != "admin" or not active)
            ):
                if (
                    db.execute(
                        "SELECT count(*) FROM users WHERE role='admin' AND active=1 AND company_id=?",
                        (company_id,),
                    ).fetchone()[0]
                    <= 1
                ):
                    raise ValueError("Keep at least one active administrator.")
            if level is None and role == "staff":
                level = row["level"] if row["level"] in ("L1", "L2", "L3") else "L1"
            db.execute(
                "UPDATE users SET role=?,active=?,level=?,requested_level=CASE WHEN ? THEN NULL ELSE requested_level END WHERE id=?",
                (role, int(active), level, int(role != "staff"), target),
            )
            if all_branches is not None:
                db.execute("UPDATE users SET all_branches=? WHERE id=?",
                           (int(bool(all_branches) and role in ("scheduler", "viewer")), target))
            db.execute("DELETE FROM sessions WHERE user_id=?", (target,))
            details = {"user_id": target, "role": role, "active": active, "level": level}
            if all_branches is not None:
                details["all_branches"] = bool(all_branches) and role in ("scheduler", "viewer")
            self.store.log(db, actor, "user_access_changed", details)

    def reset_password(self, user_id, password, actor="operator", company_id=None):
        password_valid(password)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute(
                "SELECT 1 FROM users WHERE id=? AND company_id=?", (user_id, company_id)
            ).fetchone():
                raise ValueError("User not found.")
            db.execute(
                "UPDATE users SET password=?,must_change=1 WHERE id=?",
                (generate_password_hash(password), user_id),
            )
            db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
            self.store.log(db, actor, "password_reset", {"user_id": user_id})

    def register(self, company, name, email, password):
        if not isinstance(company, str) or not 1 <= len(company.strip()) <= 180:
            raise ValueError("Enter a company name of 1–180 characters.")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 180:
            raise ValueError("Enter your name.")
        email = self.policy.email(email)
        password_valid(password)
        hashed = generate_password_hash(password)
        company_id = secrets.token_hex(16)
        user_id = secrets.token_hex(16)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute(
                "SELECT 1 FROM users WHERE email=?", (email.strip(),)
            ).fetchone():
                raise ValueError("This email is already registered. Sign in instead.")
            db.execute(
                "INSERT INTO companies (id,name,created_at,corporate_domain) VALUES (?,?,?,?)",
                (company_id, company.strip(), time.time(), email.rsplit("@", 1)[1]),
            )
            db.execute(
                "INSERT INTO users (id,name,email,password,role,active,must_change,company_id) VALUES (?,?,?,?,?,1,0,?)",
                (
                    user_id,
                    name.strip(),
                    email.strip().lower(),
                    hashed,
                    "admin",
                    company_id,
                ),
            )
            self.store.log(
                db, user_id, "company_registered", {"company_id": company_id}
            )
        return company_id

    def company_name(self, company_id):
        with self.store.connect() as db:
            row = db.execute(
                "SELECT name FROM companies WHERE id=?", (company_id,)
            ).fetchone()
            if not row:
                raise ValueError("Company not found.")
            return row["name"]

    def company_domain(self, company_id):
        with self.store.connect() as db:
            row = db.execute(
                "SELECT corporate_domain FROM companies WHERE id=?", (company_id,)
            ).fetchone()
            if not row or not row["corporate_domain"]:
                raise ValueError(
                    "The company corporate domain must be configured by the service operator."
                )
            return row["corporate_domain"]

    def issue_verification(self, email, ip):
        email = self.policy.email(email)
        now = time.time()
        keys = ["verify-email:" + digest(email), "verify-ip:" + digest(ip)]
        raw = secrets.token_urlsafe(32)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM login_attempts WHERE at<?", (now - 900,))
            for key, limit in zip(keys, [3, 10]):
                if (
                    db.execute(
                        "SELECT count(*) FROM login_attempts WHERE key=? AND at>?",
                        (key, now - 900),
                    ).fetchone()[0]
                    >= limit
                ):
                    raise PermissionError(
                        "Too many verification requests. Try again in 15 minutes."
                    )
            for key in keys:
                db.execute("INSERT INTO login_attempts VALUES (?,?)", (key, now))
            user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            if not user or not user["active"] or user["email_verified_at"] is not None:
                return None
            company = db.execute(
                "SELECT corporate_domain FROM companies WHERE id=?",
                (user["company_id"],),
            ).fetchone()
            self.policy.email(email, company["corporate_domain"])
            db.execute(
                "DELETE FROM email_verifications WHERE user_id=? OR expires<?",
                (user["id"], now),
            )
            db.execute(
                "INSERT INTO email_verifications VALUES (?,?,?,?,?)",
                (digest(raw), user["id"], email, now + 1800, now),
            )
            self.store.log(db, user["id"], "verification_requested", {})
        return raw

    def verify_email(self, token):
        if not isinstance(token, str) or not 20 <= len(token) <= 128:
            raise ValueError(
                "This verification link is invalid or expired. Request a new one."
            )
        now = time.time()
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT v.*,u.active,u.company_id,u.email AS current_email FROM email_verifications v JOIN users u ON u.id=v.user_id WHERE v.token=? AND v.expires>?",
                (digest(token), now),
            ).fetchone()
            if not row or not row["active"] or row["email"] != row["current_email"]:
                raise ValueError(
                    "This verification link is invalid or expired. Request a new one."
                )
            company = db.execute(
                "SELECT corporate_domain FROM companies WHERE id=?",
                (row["company_id"],),
            ).fetchone()
            self.policy.email(row["email"], company["corporate_domain"])
            db.execute(
                "UPDATE users SET email_verified_at=? WHERE id=?", (now, row["user_id"])
            )
            db.execute(
                "DELETE FROM email_verifications WHERE user_id=?", (row["user_id"],)
            )
            db.execute("DELETE FROM sessions WHERE user_id=?", (row["user_id"],))
            self.store.log(db, row["user_id"], "corporate_email_verified", {})
        return True

    def discard_verification(self, token):
        with self.store.connect() as db:
            db.execute(
                "DELETE FROM email_verifications WHERE token=?", (digest(token),)
            )

    def set_company_domain(self, company_id, domain):
        domain = self.policy.domain(domain)
        if domain not in self.policy.domains:
            raise ValueError("Approve the domain in ROSTERLY_CORPORATE_DOMAINS first.")
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute(
                "SELECT 1 FROM companies WHERE id=?", (company_id,)
            ).fetchone():
                raise ValueError("Company not found.")
            db.execute(
                "UPDATE companies SET corporate_domain=? WHERE id=?",
                (domain, company_id),
            )
            db.execute(
                "UPDATE users SET email_verified_at=NULL WHERE company_id=?",
                (company_id,),
            )
            db.execute(
                "DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE company_id=?)",
                (company_id,),
            )
            db.execute(
                "DELETE FROM email_verifications WHERE user_id IN (SELECT id FROM users WHERE company_id=?)",
                (company_id,),
            )
            self.store.log(
                db,
                "operator",
                "corporate_domain_changed",
                {"company_id": company_id, "domain": domain},
            )

    def create_staff(self, company_id, name, email, password, employee_ref, level, requested_level=None, branch=None,
                     manager_level=None, all_branches=False):
        """Self sign-up for an employee: one account per work ID. Staff app, or manager access
        (L4-L6) when an administrator set that level on the employee list."""
        email = self.policy.email(email, self.company_domain(company_id))
        password_valid(password)
        if level not in ("L1", "L2", "L3"):
            level = "L1"
        user_id = secrets.token_hex(16)
        hashed = generate_password_hash(password)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
                raise ValueError("This email already has an account. Sign in instead.")
            if db.execute(
                "SELECT 1 FROM users WHERE company_id=? AND employee_ref=?",
                (company_id, employee_ref),
            ).fetchone():
                raise ValueError(
                    "This work ID already has an account. Sign in, or ask your lead to reset it."
                )
            if (
                db.execute(
                    "SELECT count(*) FROM users WHERE company_id=? AND role='staff'",
                    (company_id,),
                ).fetchone()[0]
                >= STAFF_LIMIT
            ):
                raise ValueError("This company has reached its employee account limit.")
            manager = manager_level in MANAGER_LEVELS
            db.execute(
                "INSERT INTO users (id,name,email,password,role,active,must_change,company_id,level,employee_ref,requested_level,branch,all_branches) VALUES (?,?,?,?,?,1,0,?,?,?,?,?,?)",
                (user_id, name.strip()[:180] or "Employee", email, hashed, "scheduler" if manager else "staff", company_id,
                 manager_level if manager else level, employee_ref,
                 None if manager else (requested_level if requested_level in MANAGER_LEVELS else None), branch,
                 int(manager and bool(all_branches))),
            )
            details = {"user_id": user_id, "level": manager_level if manager else level,
                       "requested_level": None if manager else requested_level}
            if manager:
                details.update(manager_access=True, all_branches=bool(all_branches))
            self.store.log(db, user_id, "staff_account_created", details)
        return user_id

    # ---- branches -------------------------------------------------------
    def branches(self, company_id):
        """The company's branches, headquarters first. A company that never
        added a branch has one implicit headquarters (its original workspace)."""
        with self.store.connect() as db:
            rows = [dict(r) for r in db.execute(
                "SELECT id,name,area,hq FROM branches WHERE company_id=? ORDER BY hq DESC,name COLLATE NOCASE",
                (company_id,))]
        for r in rows:
            r["hq"] = bool(r["hq"])
        return rows

    def save_branch(self, actor, company_id, branch_id, name, area, hq=None):
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
            raise ValueError("Enter a branch name of 1–80 characters.")
        area = str(area or "").strip()[:120]
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("SELECT * FROM branches WHERE company_id=?", (company_id,)).fetchall()
            if any(r["name"].casefold() == name.strip().casefold() and r["id"] != branch_id for r in rows):
                raise ValueError("A branch with this name already exists.")
            if branch_id:
                if not any(r["id"] == branch_id for r in rows):
                    raise ValueError("Branch not found.")
                db.execute("UPDATE branches SET name=?,area=? WHERE id=?", (name.strip(), area, branch_id))
            else:
                if len(rows) >= 200:
                    raise ValueError("Up to 200 branches.")
                branch_id = secrets.token_hex(16)
                first = not rows  # the first branch is the headquarters: it keeps the existing workspace
                db.execute("INSERT INTO branches(id,company_id,name,area,hq,created) VALUES (?,?,?,?,?,?)",
                           (branch_id, company_id, name.strip(), area, int(first), time.time()))
            if hq:
                db.execute("UPDATE branches SET hq=CASE WHEN id=? THEN 1 ELSE 0 END WHERE company_id=?", (branch_id, company_id))
            self.store.log(db, actor, "branch_saved", {"branch": branch_id, "name": name.strip()})
        return branch_id

    def remove_branch(self, actor, company_id, branch_id):
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM branches WHERE id=? AND company_id=?", (branch_id, company_id)).fetchone()
            if not row:
                raise ValueError("Branch not found.")
            if row["hq"]:
                raise ValueError("The headquarters branch can't be removed. Make another branch headquarters first.")
            db.execute("UPDATE users SET branch=NULL WHERE company_id=? AND branch=?", (company_id, branch_id))
            db.execute("DELETE FROM branches WHERE id=?", (branch_id,))
            self.store.log(db, actor, "branch_removed", {"branch": branch_id, "name": row["name"]})

    def set_branch(self, actor, company_id, user_id, branch_id):
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if branch_id and not db.execute("SELECT 1 FROM branches WHERE id=? AND company_id=?", (branch_id, company_id)).fetchone():
                raise ValueError("Choose a branch from the list.")
            if not db.execute("SELECT 1 FROM users WHERE id=? AND company_id=?", (user_id, company_id)).fetchone():
                raise ValueError("User not found.")
            db.execute("UPDATE users SET branch=? WHERE id=?", (branch_id or None, user_id))
            self.store.log(db, actor, "user_branch_changed", {"user_id": user_id, "branch": branch_id or None})

    def companies_for(self, email):
        """Companies an employee with this email could belong to."""
        email = self.policy.email(email)
        domain = email.rsplit("@", 1)[1]
        with self.store.connect() as db:
            rows = db.execute("SELECT id,corporate_domain FROM companies ORDER BY created_at").fetchall()
        return [r["id"] for r in rows if not self.policy.domains or r["corporate_domain"] == domain]

    def start_session(self, user_id, action="signed_in"):
        now = time.time()
        raw, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        with self.store.connect() as db:
            row = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
            if not row or not row["active"]:
                raise ValueError("This account is not active.")
            if row["email_verified_at"] is None:
                raise EmailVerificationRequired(
                    "Verify your work email before signing in."
                )
            db.execute("DELETE FROM sessions WHERE expires<?", (now,))
            db.execute(
                "INSERT INTO sessions VALUES (?,?,?,?)",
                (digest(raw), row["id"], csrf, now + SESSION_SECONDS),
            )
            self.store.log(db, row["id"], action, {})
        return raw, csrf, public_user(row)

    def user(self, user_id):
        with self.store.connect() as db:
            row = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
            return dict(row) if row else None
