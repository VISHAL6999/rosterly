"""Authenticated multi-company WSGI application."""

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import base64
import binascii
import csv
import io
import json
import re
import logging
import os
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit
from flask import (
    Flask,
    request,
    jsonify,
    g,
    make_response,
    send_file,
    send_from_directory,
)
from werkzeug.exceptions import HTTPException
from .auth import Auth, SESSION_SECONDS, public_user, EmailVerificationRequired, sees_flags, level_of
from . import timeclock, webauthn, service
from .push import VapidKeys, valid_subscription, send as push_send
from .email_policy import EmailPolicy
from .mail import SMTPMailer, DeliveryError
from .store import Store, ConflictError
from .service import change, auto_approve
from .shift_approval import due_shifts
from .scheduler import slots_for, schedule_review
from .imports import ImportValidationError, prepare_import, fingerprint

ROOT = Path(__file__).resolve().parents[1]
ADMIN_ACTIONS = {"company", "reset", "task_defaults", "labor_rules"}
PLANNER_ACTIONS = {
    "time_off_decide",
    "employee",
    "location",
    "shift",
    "delete",
    "generate",
    "needs",
    "assign",
    "absence",
    "approve",
    "reopen",
    "import",
    "import_batch",
    "mission",
    "time_off",
    "time_off_remove",
}
COOKIE = "rosterly_session"


def create_app(config=None):
    cfg = dict(
        MODE=os.getenv("ROSTERLY_MODE", "local"),
        DATABASE=os.getenv("ROSTERLY_DATABASE", str(ROOT / "data/registry.sqlite3")),
        SIGNUP=None,
        ORIGIN=os.getenv("ROSTERLY_ORIGIN", "http://127.0.0.1:8787"),
        DEMO=False,
        CORPORATE_DOMAINS=os.getenv("ROSTERLY_CORPORATE_DOMAINS", "transdevus.com"),
        MAILER=None,
        SETUP_TOKEN=None,
    )
    cfg.update(config or {})
    if cfg["MODE"] not in ("local", "production", "trial"):
        raise ValueError("ROSTERLY_MODE must be local, production or trial.")
    origin = urlsplit(cfg["ORIGIN"])
    if (
        origin.scheme not in ("http", "https")
        or not origin.netloc
        or origin.path
        or origin.query
        or origin.fragment
        or origin.username
    ):
        raise ValueError(
            "ROSTERLY_ORIGIN must be a single origin, without a path or credentials."
        )
    production = cfg["MODE"] == "production"
    trial = cfg["MODE"] == "trial"
    cookie = "rosterly_trial_session" if trial else COOKIE
    # Phone test: the trial may be reached through a temporary Cloudflare
    # https link (cloudflared on this computer forwards it to port 8788).
    phone_test = trial and origin.scheme == "https" and not origin.port and str(
        origin.hostname or ""
    ).endswith(".trycloudflare.com")
    if trial and not phone_test and (
        origin.scheme != "http"
        or origin.hostname not in ("127.0.0.1", "localhost")
        or origin.port != 8788
    ):
        raise ValueError("Trial mode is restricted to http://localhost:8788 or http://127.0.0.1:8788.")
    if cfg["SIGNUP"] is None:
        cfg["SIGNUP"] = os.getenv("ROSTERLY_SIGNUP", "0" if production else "1") == "1"
    if production and origin.scheme != "https":
        raise ValueError("Production requires an HTTPS ROSTERLY_ORIGIN.")
    if not production and not phone_test and origin.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError("Local mode only accepts localhost origins.")
    app = Flask(__name__, static_folder=None)
    app.config.update(
        cfg,
        MAX_CONTENT_LENGTH=16_000_000,
        TRUSTED_HOSTS=[origin.hostname] + (["127.0.0.1", "localhost"] if trial else []),
        TESTING=cfg.get("TESTING", False),
    )
    document_slots = threading.BoundedSemaphore(2)
    from .trial_mode import (
        check_registry_edition,
        mark_registry_edition,
        TrialEmailPolicy,
        TrialMailer,
        activate_trial_account,
    )

    check_registry_edition(cfg["DATABASE"], trial)
    registry = Store(cfg["DATABASE"], demo=False)
    mark_registry_edition(registry, trial)
    policy = (
        TrialEmailPolicy()
        if trial
        else EmailPolicy(cfg["CORPORATE_DOMAINS"], testing=bool(cfg.get("TESTING")))
    )
    if cfg["MAILER"] is not None and not cfg.get("TESTING"):
        raise ValueError("Custom mail transports are allowed only in automated tests.")
    mailer = (
        TrialMailer()
        if trial
        else (cfg["MAILER"] if cfg["MAILER"] is not None else SMTPMailer(cfg["ORIGIN"]))
    )
    auth = Auth(registry, policy)
    app.extensions["mailer"] = mailer
    tenant_lock = threading.Lock()
    tenant_stores = {}

    def server_id(value):
        return bool(value) and len(value) == 32 and all(c in "0123456789abcdef" for c in value)

    def tenant_store(company_id, branch_id=None):
        """A branch's workspace. The headquarters branch (or a company without
        branches) uses the company's original workspace; every other branch has
        its own, so one branch's data never mixes with another's."""
        # Only server-generated identifiers from the authenticated identity select files.
        if not server_id(company_id) or (branch_id is not None and not server_id(branch_id)):
            raise ValueError("Invalid company identity.")
        if branch_id and any(b["id"] == branch_id and b["hq"] for b in auth.branches(company_id)):
            branch_id = None
        key = (company_id, branch_id)
        with tenant_lock:
            if key not in tenant_stores:
                base = registry.path.parent / "companies" / company_id
                path = base / "branches" / branch_id / "workspace.sqlite3" if branch_id else base / "workspace.sqlite3"
                fresh = not path.exists()
                item = Store(path, demo=False)
                timeclock.ensure(item)
                if fresh:
                    item.update(
                        0, lambda s: s.update(company=auth.company_name(company_id))
                    )
                tenant_stores[key] = item
            return tenant_stores[key]

    def branch_ids(company_id):
        """Every workspace of a company: None is headquarters."""
        return [None] + [b["id"] for b in auth.branches(company_id) if not b["hq"]]

    def branch_access(user):
        """(branches this user may open, the one they are in now, all-branch access)."""
        branches = auth.branches(user["company_id"])
        if not branches:
            return [], None, True
        hq = next((b for b in branches if b["hq"]), branches[0])
        own = next((b for b in branches if b["id"] == user.get("branch")), None) or hq
        # Admin, plus people the admin authorized, may open every branch. Everyone else
        # (L4-L6 included, even at headquarters) sees only the branch they work at.
        everything = user.get("role") == "admin" or bool(user.get("all_branches"))
        visible = branches if everything and user.get("role") != "staff" else [own]
        wanted = request.headers.get("X-Rosterly-Branch", "") or request.args.get("b", "")
        current = next((b for b in visible if b["id"] == wanted), own)
        return visible, current, everything and user.get("role") != "staff"

    def find_employee(company_id, ref):
        """(branch id, employee) for a Company ID in any of the company's branches."""
        for branch_id in branch_ids(company_id):
            person = timeclock.employee_by_ref(tenant_store(company_id, branch_id).read(), ref)
            if person:
                return branch_id, person
        return None, None

    app.extensions["registry"] = registry
    app.extensions["auth"] = auth
    app.extensions["tenant_store"] = tenant_store
    vapid = VapidKeys(registry)
    push_contact = os.getenv("ROSTERLY_PUSH_CONTACT", f"mailto:rosterly@{origin.hostname}")
    backup_lock = threading.Lock()

    def daily_backup(store):
        destination = (
            store.path.parent
            / "backups"
            / time.strftime("rosterly-%Y-%m-%d.sqlite3", time.gmtime())
        )
        with backup_lock:
            if not destination.exists():
                # Backup is committed atomically; failed copies are never mistaken for a good backup.
                temporary = destination.with_suffix(".partial")
                store.backup(temporary)
                os.replace(temporary, destination)

    def error(message, status):
        return jsonify(error=message), status

    def json_body():
        value = request.get_json()
        if not isinstance(value, dict):
            raise ValueError("Request body must be a JSON object.")
        return value

    def require(role):
        if g.user["role"] not in role:
            from werkzeug.exceptions import Forbidden

            raise Forbidden("Your account does not have permission for this action.")

    # Phone-test mode: phones use the https link; the Mac itself can keep using
    # http://localhost:8788, which never passes through the public link.
    local_host = "localhost:8788"
    local_origin = "http://" + local_host

    def on_local():
        return phone_test and request.host == local_host

    def secure_cookie():
        return production or (phone_test and not on_local())

    def allowed_origin():
        return local_origin if on_local() else cfg["ORIGIN"]

    @app.before_request
    def security():
        g.started = time.monotonic()
        g.request_id = secrets.token_hex(8)
        g.user = None
        # Exact Host validation prevents DNS rebinding. Never trust forwarded headers by default.
        if request.host != origin.netloc and not on_local():
            if (
                trial
                and request.method == "GET"
                and request.host in ("127.0.0.1:8788", "localhost:8788")
                and not request.path.startswith("/api/")
            ):
                # Passkeys need a name, not a number: send old bookmarks to localhost.
                from flask import redirect

                return redirect((local_origin if phone_test else cfg["ORIGIN"]) + request.path, 302)
            return error("Unrecognized application host.", 400)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if request.headers.get("Origin") not in (None, allowed_origin()):
                return error("Request origin rejected.", 403)
            if request.headers.get("X-Rosterly-Request") != "1":
                return error("Request header missing.", 403)
            if not request.is_json:
                return error("Use application/json.", 415)
        if not request.path.startswith("/api/") or request.path == "/api/health":
            return
        session = auth.session(request.cookies.get(cookie))
        if session:
            g.user = session
            g.branches, g.branch, g.all_branches = branch_access(session)
            g.store = tenant_store(session["company_id"], g.branch["id"] if g.branch else None)
        public = {
            "/api/auth/status",
            "/api/auth/login",
            "/api/auth/setup",
            "/api/auth/register",
            "/api/auth/verify",
            "/api/auth/resend-verification",
            "/api/auth/staff-signup",
            "/api/auth/staff-company",
            "/api/auth/passkey/options",
            "/api/auth/passkey/login",
        }
        if request.path in public:
            return
        if not session:
            return error("Sign in to continue.", 401)
        if session["role"] == "staff" and not request.path.startswith(
            ("/api/auth/", "/api/me", "/api/push/")
        ):
            return error("This page is for leads and managers.", 403)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            token = request.headers.get("X-CSRF-Token", "")
            if not secrets.compare_digest(token, session["csrf"]):
                return error("Security token expired. Reload and try again.", 403)
        if session["must_change"] and request.path not in (
            "/api/auth/password",
            "/api/auth/logout",
        ):
            return error("Change your temporary password before continuing.", 428)

    @app.after_request
    def headers(response):
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "X-Frame-Options": "DENY",
                "Permissions-Policy": "camera=(), microphone=(), geolocation=(self), publickey-credentials-get=(self), publickey-credentials-create=(self)",
                "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' https://photon.komoot.io; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
                "X-Request-ID": getattr(g, "request_id", "unknown"),
            }
        )
        if production:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        # Do not log payloads, cookies, query strings, passwords, or employee information.
        if request.path.startswith("/api/"):
            app.logger.info(
                "request id=%s method=%s path=%s status=%s ms=%.1f",
                getattr(g, "request_id", ""),
                request.method,
                request.path,
                response.status_code,
                (time.monotonic() - getattr(g, "started", time.monotonic())) * 1000,
            )
        return response

    @app.errorhandler(Exception)
    def exceptions(exc):
        if isinstance(exc, ImportValidationError):
            return jsonify(error=str(exc), errors=exc.errors), 422
        if isinstance(exc, DeliveryError):
            return error(str(exc), 503)
        if isinstance(exc, ConflictError):
            return error(str(exc), 409)
        if isinstance(exc, HTTPException):
            return error(exc.description, exc.code)
        if isinstance(exc, PermissionError):
            return error(str(exc), 429)
        if isinstance(exc, (ValueError, TypeError, KeyError, AttributeError)):
            return error(
                str(exc) if isinstance(exc, ValueError) else "Invalid request fields.",
                400,
            )
        if isinstance(exc, sqlite3.OperationalError):
            app.logger.exception("database operation failed request=%s", g.request_id)
            return error("The database is temporarily unavailable. Try again.", 503)
        app.logger.exception("request failed id=%s", getattr(g, "request_id", ""))
        return error(
            "Unexpected server error. Contact the administrator with the request ID.",
            500,
        )

    @app.get("/")
    def index():
        return send_from_directory(ROOT / "web", "index.html")

    @app.get("/<name>")
    def static(name):
        if name not in (
            "app.js",
            "style.css",
            "icon.svg",
            "icon-192.png",
            "icon-512.png",
            "manifest.webmanifest",
            "sw.js",
        ):
            return error("Not found.", 404)
        response = send_from_directory(ROOT / "web", name)
        if name == "manifest.webmanifest":
            response.mimetype = "application/manifest+json"
        if name == "sw.js":
            response.headers["Service-Worker-Allowed"] = "/"
        return response

    @app.get("/api/health")
    def health():
        with registry.connect() as db:
            db.execute("SELECT 1").fetchone()
        return jsonify(status="ok", version="6.0.0", edition=cfg["MODE"])

    @app.get("/api/auth/status")
    def status():
        return jsonify(
            user=public_user(g.user) if g.user else None,
            csrf=g.user["csrf"] if g.user else None,
            setup_required=auth.count() == 0,
            has_companies=auth.company_count() > 0,
            setup_enabled=bool(cfg["SETUP_TOKEN"]) and not production,
            signup_enabled=cfg["SIGNUP"],
            mode=cfg["MODE"],
            approved_domains=sorted(policy.domains),
            email_verification_required=not trial,
            trial_mode=trial,
            public_origin=cfg["ORIGIN"],
            email_delivery_configured=bool(mailer.ready),
        )

    @app.post("/api/auth/setup")
    def setup():
        data = json_body()
        token = data.get("token")
        if (
            production
            or not cfg["SETUP_TOKEN"]
            or not isinstance(token, str)
            or not secrets.compare_digest(token, cfg["SETUP_TOKEN"])
        ):
            return error("Use the setup link printed in the local terminal.", 403)
        if auth.count():
            raise ValueError("Initial setup is complete.")
        policy.email(data.get("email"))
        mailer.require_ready()
        auth.register(
            data.get("company"),
            data.get("name"),
            data.get("email"),
            data.get("password"),
        )
        send_verification(data.get("email"))
        return jsonify(ok=True, verification_required=not trial), 201

    @app.post("/api/auth/register")
    def register():
        if not cfg["SIGNUP"]:
            return error(
                "Company registration is managed by the service operator.", 403
            )
        data = json_body()
        # Shared persistent throttling, independent from authentication failure buckets.
        now = time.time()
        key = "signup:" + str(request.remote_addr)
        with registry.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM login_attempts WHERE at<?", (now - 900,))
            if (
                db.execute(
                    "SELECT count(*) FROM login_attempts WHERE key=?", (key,)
                ).fetchone()[0]
                >= 5
            ):
                return error("Too many registration attempts. Try later.", 429)
            db.execute("INSERT INTO login_attempts VALUES (?,?)", (key, now))
        policy.email(data.get("email"))
        mailer.require_ready()
        auth.register(
            data.get("company"),
            data.get("name"),
            data.get("email"),
            data.get("password"),
        )
        send_verification(data.get("email"))
        return jsonify(ok=True, verification_required=not trial), 201

    def send_verification(email):
        if trial:
            activate_trial_account(registry, policy, email)
            return
        mailer.require_ready()
        try:
            token = auth.issue_verification(email, request.remote_addr or "unknown")
        except PermissionError as exc:
            from werkzeug.exceptions import TooManyRequests

            raise TooManyRequests(str(exc)) from None
        if token:
            try:
                mailer.send_verification(policy.email(email), token)
            except DeliveryError:
                auth.discard_verification(token)
                raise

    @app.post("/api/auth/resend-verification")
    def resend_verification():
        send_verification(json_body().get("email"))
        return jsonify(
            ok=True,
            message="If an eligible unverified account exists, a verification email has been sent.",
        )

    @app.post("/api/auth/verify")
    def verify():
        now = time.time()
        key = "verify-token-ip:" + str(request.remote_addr)
        with registry.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM login_attempts WHERE at<?", (now - 900,))
            if (
                db.execute(
                    "SELECT count(*) FROM login_attempts WHERE key=?", (key,)
                ).fetchone()[0]
                >= 30
            ):
                return error(
                    "Too many verification attempts. Try again in 15 minutes.", 429
                )
            db.execute("INSERT INTO login_attempts VALUES (?,?)", (key, now))
        auth.verify_email(json_body().get("token"))
        return jsonify(
            ok=True, message="Your corporate email is verified. Sign in to continue."
        )

    @app.post("/api/auth/login")
    def login():
        data = json_body()
        try:
            raw, csrf, user = auth.login(
                data.get("email"),
                data.get("password"),
                request.remote_addr or "unknown",
            )
        except PermissionError as exc:
            return error(str(exc), 429)
        except EmailVerificationRequired as exc:
            return jsonify(error=str(exc), code="email_verification_required"), 403
        except ValueError as exc:
            return error(str(exc), 401)
        response = jsonify(user=user, csrf=csrf)
        response.set_cookie(
            cookie,
            raw,
            max_age=SESSION_SECONDS,
            httponly=True,
            secure=secure_cookie(),
            samesite="Lax",
            path="/",
        )
        return response

    @app.post("/api/auth/logout")
    def logout():
        auth.logout(request.cookies.get(cookie))
        response = jsonify(ok=True)
        response.delete_cookie(cookie, secure=secure_cookie(), httponly=True, samesite="Lax")
        return response

    @app.post("/api/auth/password")
    def password():
        data = json_body()
        auth.password(g.user["id"], data.get("current"), data.get("password"))
        response = jsonify(ok=True)
        response.delete_cookie(cookie, secure=secure_cookie(), httponly=True, samesite="Lax")
        return response

    def current_state():
        """Read the workspace, first approving any shift whose end time passed."""
        for _ in range(3):
            state = g.store.read()
            if not due_shifts(state):
                return state
            try:
                return g.store.update(
                    state["version"], auto_approve, "system", "auto_approve", {}
                )
            except ConflictError:
                continue
        return g.store.read()

    @app.get("/api/workspace")
    def workspace():
        return jsonify(current_state())

    @app.get("/api/schedule/review")
    def review_schedule():
        return jsonify(schedule_review(current_state(), request.args.get("date", "")))

    @app.post("/api/action")
    def action():
        data = json_body()
        action = data.get("action")
        details = data.get("data", {})
        if not isinstance(action, str) or action not in ADMIN_ACTIONS | PLANNER_ACTIONS:
            raise ValueError("Unknown action.")
        require(("admin",) if action in ADMIN_ACTIONS else ("admin", "scheduler"))
        if action == "time_off_decide" and not (g.user["role"] == "admin" or level_of(g.user) in ("L5", "L6")):
            from werkzeug.exceptions import Forbidden

            raise Forbidden("Only an Operation Supervisor (L5) or Operations Manager (L6) can decide time off.")
        if type(data.get("version")) is not int or not isinstance(details, dict):
            raise ValueError("Invalid workspace version or action data.")
        # Resets preserve audit and approval revisions; a full database backup precedes every day's first write.
        daily_backup(g.store)
        audit_details = {
            k: details[k]
            for k in ("id", "kind", "date", "employee", "replacement")
            if k in details and isinstance(details[k], str)
        }
        if action == "employee":
            current = g.store.read()
            details = onboarding_access(
                dict(details), next((e for e in current["employees"] if e["id"] == details.get("id")), None),
                not g.branch or bool(g.branch.get("hq")))
        details = dict(details, _by=g.user.get("name") or g.user.get("email") or "Manager")

        def apply(state):
            auto_approve(state)
            marker = state["activity"][0] if state.get("activity") else None
            change(state, action, details)
            audit_details["summary"] = new_activity(state, marker)

        result = g.store.update(
            data["version"],
            apply,
            g.user["id"],
            action,
            audit_details,
        )
        return jsonify(result)

    @app.post("/api/documents/extract")
    def extract_upload():
        require(("admin", "scheduler"))
        from .documents import MAX_UPLOAD, SUPPORTED

        data = json_body()
        name, content = data.get("name"), data.get("content")
        if (
            not isinstance(name, str)
            or not 1 <= len(name) <= 180
            or Path(name).suffix.lower() not in SUPPORTED
        ):
            raise ValueError(
                "Upload XLSX, DOCX, PDF, PNG, JPG, CSV, TSV, or UTF-8 TXT with a filename up to 180 characters."
            )
        if not isinstance(content, str) or len(content) > 5_333_336:
            raise ValueError("Choose a document up to 4 MB.")
        try:
            raw = base64.b64decode(content, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError(
                "Document encoding is invalid. Select the file again."
            ) from None
        if not raw or len(raw) > MAX_UPLOAD:
            raise ValueError("Choose a nonempty document up to 4 MB.")
        if not document_slots.acquire(blocking=False):
            return error("Document readers are busy. Please try again shortly.", 429)
        try:
            # A disposable process bounds parser CPU/memory and keeps uploads out of persistent storage.
            result = subprocess.run(
                [sys.executable, "-m", "rosterly.document_worker"],
                input=json.dumps({"name": name, "content": content}).encode(),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                cwd=ROOT,
                timeout=35,
                check=False,
            )
            if result.returncode or len(result.stdout) > 6_000_000:
                return error(
                    "Document could not be processed within the resource limits. Try a smaller file.",
                    422,
                )
            payload = json.loads(result.stdout)
            if "error" in payload:
                return error(payload["error"], 422)
            return jsonify(payload["result"])
        except subprocess.TimeoutExpired:
            return error(
                "Document reading timed out. Split the file or upload a smaller document.",
                422,
            )
        finally:
            document_slots.release()

    @app.post("/api/import/preview")
    def import_preview():
        require(("admin", "scheduler"))
        data = json_body()
        state = g.store.read()
        if type(data.get("version")) is not int or data["version"] != state["version"]:
            raise ConflictError(
                "The workspace changed. Refresh and preview the files again."
            )
        _, summary = prepare_import(state, data.get("files"))
        return jsonify(
            summary=summary,
            version=state["version"],
            fingerprint=fingerprint(data["files"], state["version"]),
        )

    def confirm_admin(data, purpose):
        """Every access change needs the admin's own Company ID and password (user decision),
        plus the code from their extra check when they turned one on."""
        auth.confirm_identity(g.user["id"], data.get("confirm_id"), data.get("confirm_password"), purpose,
                              data.get("confirm_code"))

    def onboarding_access(data, old, hq):
        """Access is decided when the employee is added (user decision): an administrator who
        saves someone as L4-L6 gives them manager access on sign-up, and a headquarters leader
        can be marked to oversee every branch. Only an administrator can set either, and it
        needs the admin's own Company ID and password like every other access change."""
        confirm = {k: data.pop(k, None) for k in ("confirm_id", "confirm_password", "confirm_code")}
        data.pop("access_ok", None)
        wanted = data.pop("all_branches", None)
        level = str(data.get("level", (old or {}).get("level")) or "").strip().upper()
        # L5 and L6 are onboarded only by seniors (user decision): the admin, a senior manager (L6)
        # at headquarters, or the branch's own senior manager (L6, own branch only). Everyone
        # else (the hiring team) adds L1-L4.
        senior = g.user["role"] == "admin" or (g.user["role"] == "scheduler" and level_of(g.user) == "L6")
        if level in ("L5", "L6") and (not old or old.get("level") != level) and not senior:
            from werkzeug.exceptions import Forbidden

            raise Forbidden("Only the admin or a senior manager (L6) can add L5 and L6 team members.")
        if not senior or level not in ("L4", "L5", "L6"):
            return data
        # All branches: only the admin or a senior who oversees all branches can hand it out.
        may_all = g.user["role"] == "admin" or bool(g.all_branches)
        every = (bool(wanted) if wanted is not None else bool((old or {}).get("all_branches"))) and hq and len(g.branches) > 1
        if not may_all:
            every = bool((old or {}).get("all_branches")) and hq and len(g.branches) > 1
        if (not old or old.get("level") != level or not old.get("access_ok")
                or bool(old.get("all_branches")) != every):
            confirm_admin(confirm, "employee_access")
        return dict(data, access_ok=True, all_branches=every)

    def deliver_code(method, phone, code):
        """Send a code by email or text. The local trial never sends: it shows the code on screen."""
        from . import second_factor as sf

        if trial:
            return dict(sent_to="this screen (local trial)", trial_code=code)
        if method == "email":
            mailer.send_code(g.user["email"], code)
            return dict(sent_to=sf.mask_email(g.user["email"]))
        try:
            sf.send_sms(phone, f"Your Rosterly code is {code}. It expires in 10 minutes. Don't share it.")
        except RuntimeError as exc:
            raise DeliveryError(str(exc)) from None
        return dict(sent_to=sf.mask_phone(phone))

    @app.get("/api/account/second-factor")
    def factor_status():
        from . import second_factor as sf

        require(("admin",))
        f = auth.factor(g.user["id"])
        _, me = find_employee(g.user["company_id"], g.user.get("employee_ref") or "")
        return jsonify(people_phone=(me or {}).get("work_phone") or "", email=g.user["email"],
                       method=f["method"] if f else None, label=sf.METHODS.get(f["method"]) if f else "Off",
                       destination=(sf.mask_phone(f["phone"]) if f["method"] == "sms" else sf.mask_email(g.user["email"]) if f["method"] == "email" else "Authenticator app") if f else "",
                       email_ready=bool(trial or mailer.ready), sms_ready=bool(trial or sf.sms_ready()), trial=bool(trial))

    @app.post("/api/account/second-factor/start")
    def factor_start():
        from . import second_factor as sf

        require(("admin",))
        data = json_body()
        confirm_admin(data, "change the extra verification")
        method = data.get("method")
        if method == "email" and not (trial or mailer.ready):
            raise ValueError("Email codes need company email delivery set up first. Choose another method.")
        if method == "sms" and not (trial or sf.sms_ready()):
            raise ValueError("Text message codes need an SMS service. Ask your IT team to set it up, or choose another method.")
        phone = data.get("phone")
        if method == "sms" and not str(phone or "").strip():
            _, me = find_employee(g.user["company_id"], g.user.get("employee_ref") or "")
            phone = (me or {}).get("work_phone")
            if not phone:
                raise ValueError("Add your work phone on your People row, or type a mobile number.")
        pending = auth.start_factor(g.user["id"], method, phone)
        if method == "totp":
            uri = sf.otpauth_uri(pending["secret"], g.user["email"])
            return jsonify(method=method, secret=pending["secret"], uri=uri, qr=sf.qr_svg(uri, scale=5))
        return jsonify(method=method, **deliver_code(method, pending["phone"], auth.issue_code(g.user["id"])))

    @app.post("/api/account/second-factor/finish")
    def factor_finish():
        from . import second_factor as sf

        require(("admin",))
        method = auth.finish_factor(g.user["id"], json_body().get("code"))
        return jsonify(ok=True, method=method, label=sf.METHODS[method])

    @app.post("/api/account/second-factor/send")
    def factor_send():
        require(("admin",))
        f = auth.factor(g.user["id"])
        if not f or f["method"] == "totp":
            raise ValueError("Open your authenticator app for the code." if f else "No extra verification is turned on.")
        return jsonify(**deliver_code(f["method"], f["phone"], auth.issue_code(g.user["id"])))

    @app.post("/api/account/second-factor/off")
    def factor_off():
        require(("admin",))
        confirm_admin(json_body(), "turn off the extra verification")
        auth.remove_factor(g.user["id"])
        return jsonify(ok=True)

    @app.post("/api/account/company-id")
    def link_company_id():
        require(("admin",))
        data = json_body()
        ref = str(data.get("work_id") or "").strip()
        _, person = find_employee(g.user["company_id"], ref)
        if not person:
            raise ValueError("That Company ID is not on your employee list. Add yourself on People first.")
        listed = str(person.get("email") or "").strip().lower()
        if listed and listed != g.user["email"].strip().lower():
            raise ValueError("The work email on that People row does not match your sign-in email, so this ID can't be linked to your account.")
        auth.link_employee_ref(g.user["id"], str(person.get("external_id")), data.get("password"))
        return jsonify(ok=True, employee_ref=str(person.get("external_id")))

    @app.get("/api/users")
    def users():
        require(("admin",))
        return jsonify(users=auth.users(g.user["company_id"]))

    @app.post("/api/users")
    def create_user():
        require(("admin",))
        data = json_body()
        confirm_admin(data, "add a team member")
        policy.email(data.get("email"), auth.company_domain(g.user["company_id"]))
        mailer.require_ready()
        auth.create_user(
            data.get("name"),
            data.get("email"),
            data.get("password"),
            data.get("role"),
            True,
            g.user["id"],
            company_id=g.user["company_id"],
            level=data.get("level") or None,
        )
        send_verification(data.get("email"))
        return (
            jsonify(
                users=auth.users(g.user["company_id"]), verification_required=not trial
            ),
            201,
        )

    @app.post("/api/users/access")
    def user_access():
        require(("admin",))
        data = json_body()
        confirm_admin(data, "change access")
        auth.access(
            g.user["id"],
            data.get("id"),
            data.get("role"),
            data.get("active"),
            g.user["company_id"],
            data.get("level") or None,
            data.get("all_branches") if isinstance(data.get("all_branches"), bool) else None,
        )
        return jsonify(users=auth.users(g.user["company_id"]))

    @app.get("/api/branches")
    def branches_list():
        return jsonify(branches=g.branches, current=g.branch["id"] if g.branch else None, all_branches=g.all_branches)

    @app.post("/api/branches")
    def branches_change():
        """Admins add, rename, remove a branch, or choose the headquarters."""
        require(("admin",))
        data = json_body()
        company = g.user["company_id"]
        if data.get("action") == "remove":
            auth.remove_branch(g.user["id"], company, str(data.get("id") or ""))
        elif data.get("action") == "save":
            first = not auth.branches(company)
            branch_id = auth.save_branch(g.user["id"], company, data.get("id") or None, data.get("name"),
                                         data.get("area"), hq=data.get("hq") is True)
            if not data.get("id") and not first:
                zone = tenant_store(company).read().get("timezone", "UTC")
                new = tenant_store(company, branch_id)
                state = new.read()
                if state.get("timezone") != zone:
                    new.update(state["version"], lambda s: s.update(timezone=zone))
        else:
            raise ValueError("Unknown branch action.")
        return jsonify(branches=auth.branches(company))

    @app.post("/api/users/branch")
    def user_branch():
        require(("admin",))
        data = json_body()
        confirm_admin(data, "move a person to another branch")
        auth.set_branch(g.user["id"], g.user["company_id"], str(data.get("id") or ""), data.get("branch") or None)
        return jsonify(users=auth.users(g.user["company_id"]))

    @app.post("/api/users/reset")
    def reset_password():
        require(("admin",))
        data = json_body()
        if data.get("id") == g.user["id"]:
            raise ValueError("Use Change password for your own account.")
        confirm_admin(data, "reset a password")
        auth.reset_password(
            data.get("id"), data.get("password"), g.user["id"], g.user["company_id"]
        )
        return jsonify(ok=True)

    def session_response(raw, csrf, user, status=200):
        response = jsonify(user=user, csrf=csrf)
        response.status_code = status
        response.set_cookie(
            cookie,
            raw,
            max_age=SESSION_SECONDS,
            httponly=True,
            secure=secure_cookie(),
            samesite="Lax",
            path="/",
        )
        return response

    def throttle(key, limit):
        now = time.time()
        with registry.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM login_attempts WHERE at<?", (now - 900,))
            if (
                db.execute(
                    "SELECT count(*) FROM login_attempts WHERE key=?", (key,)
                ).fetchone()[0]
                >= limit
            ):
                from werkzeug.exceptions import TooManyRequests

                raise TooManyRequests("Too many attempts. Try again in 15 minutes.")
            db.execute("INSERT INTO login_attempts VALUES (?,?)", (key, now))

    # Employee accounts --------------------------------------------------------

    def staff_companies(data):
        """Companies a new employee account may belong to: the join link's
        company, else the companies their work email can belong to."""
        join = str(data.get("join") or "").strip()
        if join:
            with registry.connect() as db:
                row = db.execute("SELECT id FROM companies WHERE id=?", (join,)).fetchone()
            if not row:
                raise ValueError("This sign-up link is not valid. Ask your lead for a new one.")
            return [row["id"]]
        email = str(data.get("email") or "").strip()
        if not email:
            return []
        try:
            return auth.companies_for(email)
        except ValueError:
            return []

    @app.post("/api/auth/staff-company")
    def staff_company():
        """Name the company on the sign-up form ("Transdev ID") once it is known."""
        data = json_body()
        throttle("staff-company:" + str(request.remote_addr), 60)
        companies = staff_companies(data)
        ref = str(data.get("ref") or "").strip()[:80]
        if ref:
            companies = [c for c in companies if find_employee(c, ref)[1]]
        if len(companies) != 1:
            return jsonify(company=None, found=False if ref else None)
        return jsonify(company=auth.company_name(companies[0]), found=True if ref else None)

    @app.post("/api/auth/staff-signup")
    def staff_signup():
        """An employee creates their own account: name, work email, Company ID and password."""
        data = json_body()
        throttle("staff-signup:" + str(request.remote_addr), 20)
        work_id = str(data.get("company_ref") or data.get("work_id") or "").strip()
        if not 1 <= len(work_id) <= 80:
            raise ValueError("Enter your Company ID.")
        first = str(data.get("first_name") or "").strip()
        last = str(data.get("last_name") or "").strip()
        if ("first_name" in data or "last_name" in data) and not (first and last):
            raise ValueError("Enter your first and last name.")
        if len(first) > 80 or len(last) > 80:
            raise ValueError("Names must be at most 80 characters.")
        email = policy.email(data.get("email"))
        from .auth import password_valid

        password_valid(data.get("password"))
        matches = []
        for company_id in staff_companies(dict(data, email=email)):
            branch_id, person = find_employee(company_id, work_id)
            if person and person.get("active", True):
                matches.append((company_id, person, branch_id))
        if len(matches) != 1:
            return error(
                "We couldn't find that Company ID on your company's list. Check it with your lead.",
                404,
            )
        company_id, person, branch_id = matches[0]
        # The work email must be the one on the employee list (People) for this Company ID.
        listed = str(person.get("email") or "").strip().lower()
        if not listed:
            return error("Your work email isn't on the employee list yet. Ask your lead to add it on People, then try again.", 404)
        if listed != email.strip().lower():
            return error("Email not found: this email doesn't match the employee list for that Company ID. Use your company email, or ask your lead to check People.", 404)
        level = timeclock.derived_level(person)
        if not trial:
            mailer.require_ready()
        # Access comes from the employee list: L1-L3 get the phone app; L4-L6 an administrator
        # added get manager access straight away (all branches only for an HQ leader marked so).
        # L4-L6 entered by anyone else still ask, and an administrator approves on Team access.
        manager = level in ("L4", "L5", "L6") and person.get("access_ok") is True
        auth.create_staff(
            company_id,
            (first + " " + last).strip() or person["name"],
            email,
            data.get("password"),
            person["external_id"],
            level if level in ("L1", "L2", "L3") else "L3",
            requested_level=level if level in ("L4", "L5", "L6") and not manager else None,
            branch=branch_id,
            manager_level=level if manager else None,
            all_branches=manager and branch_id is None and person.get("all_branches") is True,
        )
        send_verification(email)
        return jsonify(ok=True, name=person["name"], verification_required=not trial), 201

    # Passkeys: Face ID / fingerprint after the first password sign-in ----------

    rp_id = origin.hostname

    def new_challenge(kind, user_id=None):
        challenge = webauthn.b64url(secrets.token_bytes(32))
        now = time.time()
        with registry.connect() as db:
            db.execute("DELETE FROM passkey_challenges WHERE expires<?", (now,))
            db.execute(
                "INSERT INTO passkey_challenges VALUES (?,?,?,?)",
                (challenge, user_id, kind, now + 300),
            )
        return challenge

    def take_challenge(response, kind, user_id=None):
        try:
            raw = webauthn.unb64url(response.get("clientDataJSON"))
            challenge = json.loads(raw).get("challenge")
        except (ValueError, AttributeError):
            raise webauthn.PasskeyError("Invalid passkey data.") from None
        with registry.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM passkey_challenges WHERE challenge=? AND kind=? AND expires>?",
                (str(challenge), kind, time.time()),
            ).fetchone()
            db.execute("DELETE FROM passkey_challenges WHERE challenge=?", (str(challenge),))
        if not row or row["user_id"] != user_id:
            raise webauthn.PasskeyError("This request expired. Try again.")
        return row["challenge"]

    @app.post("/api/auth/passkey/options")
    def passkey_options():
        throttle("passkey-options:" + str(request.remote_addr), 60)
        return jsonify(
            challenge=new_challenge("login"),
            rpId=rp_id,
            timeout=60000,
            userVerification="required",
        )

    @app.post("/api/auth/passkey/login")
    def passkey_login():
        data = json_body()
        throttle("passkey-login:" + str(request.remote_addr), 50)
        challenge = take_challenge(data, "login")
        with registry.connect() as db:
            key = db.execute(
                "SELECT * FROM passkeys WHERE id=?", (str(data.get("id", ""))[:1400],)
            ).fetchone()
        if not key:
            return error("This Face ID or fingerprint sign-in isn't set up here. Sign in with your password.", 401)
        handle = data.get("userHandle")
        if handle and webauthn.unb64url(handle) != key["user_id"].encode():
            return error("Face ID or fingerprint sign-in could not be verified.", 401)
        count = webauthn.verify_assertion(
            data, challenge, cfg["ORIGIN"], rp_id, key["public_key"], key["sign_count"]
        )
        with registry.connect() as db:
            db.execute(
                "UPDATE passkeys SET sign_count=?,last_used=? WHERE id=?",
                (count, time.time(), key["id"]),
            )
        try:
            raw, csrf, user = auth.start_session(key["user_id"], "signed_in_with_passkey")
        except EmailVerificationRequired as exc:
            return jsonify(error=str(exc), code="email_verification_required"), 403
        except ValueError as exc:
            return error(str(exc), 401)
        return session_response(raw, csrf, user)

    @app.post("/api/auth/passkey/register-options")
    def passkey_register_options():
        with registry.connect() as db:
            existing = [r["id"] for r in db.execute("SELECT id FROM passkeys WHERE user_id=?", (g.user["id"],))]
        return jsonify(
            challenge=new_challenge("register", g.user["id"]),
            rp=dict(id=rp_id, name="Rosterly"),
            user=dict(
                id=webauthn.b64url(g.user["id"].encode()),
                name=g.user["email"],
                displayName=g.user["name"],
            ),
            pubKeyCredParams=[dict(type="public-key", alg=a) for a in webauthn.ALGORITHMS],
            authenticatorSelection=dict(
                authenticatorAttachment="platform",
                residentKey="required",
                requireResidentKey=True,
                userVerification="required",
            ),
            excludeCredentials=[dict(type="public-key", id=i) for i in existing],
            attestation="none",
            timeout=60000,
        )

    @app.post("/api/auth/passkey/register")
    def passkey_register():
        data = json_body()
        challenge = take_challenge(data, "register", g.user["id"])
        credential, cose, count = webauthn.verify_registration(data, challenge, cfg["ORIGIN"], rp_id)
        label = str(data.get("label") or "This device").strip()[:80] or "This device"
        with registry.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT count(*) FROM passkeys WHERE user_id=?", (g.user["id"],)).fetchone()[0] >= 10:
                raise ValueError("Remove an old device before adding another.")
            if db.execute("SELECT 1 FROM passkeys WHERE id=?", (credential,)).fetchone():
                raise ValueError("This device is already set up.")
            db.execute(
                "INSERT INTO passkeys(id,user_id,public_key,sign_count,label,created) VALUES (?,?,?,?,?,?)",
                (credential, g.user["id"], cose, count, label, time.time()),
            )
            registry.log(db, g.user["id"], "passkey_added", {})
        return jsonify(passkeys=passkey_list())

    def passkey_list():
        with registry.connect() as db:
            return [
                dict(id=r["id"], label=r["label"], created=r["created"], last_used=r["last_used"])
                for r in db.execute(
                    "SELECT * FROM passkeys WHERE user_id=? ORDER BY created", (g.user["id"],)
                )
            ]

    @app.get("/api/auth/passkeys")
    def passkeys():
        return jsonify(passkeys=passkey_list())

    @app.post("/api/auth/passkey/delete")
    def passkey_delete():
        with registry.connect() as db:
            db.execute(
                "DELETE FROM passkeys WHERE id=? AND user_id=?",
                (str(json_body().get("id", "")), g.user["id"]),
            )
            registry.log(db, g.user["id"], "passkey_removed", {})
        return jsonify(passkeys=passkey_list())

    # Staff app (L1-L3) --------------------------------------------------------

    def my_employee(state):
        person = timeclock.employee_by_ref(state, g.user.get("employee_ref"))
        if not person:
            raise ValueError(
                "Your work ID is not on today's roster. Ask your lead to check the roster upload."
            )
        return person

    @app.get("/api/me")
    def me():
        state = current_state()
        if not g.user.get("employee_ref"):
            return jsonify(user=public_user(g.user), linked=False)
        person = my_employee(state)
        now = timeclock.utc_now()
        work, upcoming = timeclock.current_work(state, person["id"], now)
        with g.store.connect() as db:
            last = timeclock.last_punch(db, person["id"], now)
            day = (work or {}).get("work_date") or (last or {}).get("work_date") or timeclock.local_today(state, now).isoformat()
            punches = timeclock.punch_rows(db, work_date=day, employee=person["id"])
        status = timeclock.status_of(last)
        team, leaders = timeclock.crew(state, work, person["id"], now)
        branch = next((b["name"] for b in auth.branches(g.user["company_id"]) if b["id"] == g.user.get("branch")), "")
        requests = sorted((r for r in state.get("time_off_requests", []) if r["employee"] == person["id"]),
                          key=lambda r: r["at"], reverse=True)[:20]
        approved = [dict(start=t["start"], end=t["end"], kind=t["kind"]) for t in state.get("time_off", [])
                    if t["employee"] == person["id"] and t["end"] >= timeclock.local_today(state, now).isoformat()]
        return jsonify(
            user=public_user(g.user),
            linked=True,
            company=state.get("company", ""),
            account=dict(name=person["name"], work_id=person.get("external_id", ""), level=timeclock.derived_level(person),
                         title=person.get("title", ""), branch=branch, email=g.user.get("email", "")),
            team=team,
            leaders=leaders,
            time_off=dict(
                requests=[dict(id=r["id"], start=r["start"], end=r["end"], kind=r["kind"], note=r.get("note", ""),
                               status=r["status"], by=r.get("by", ""), reply=r.get("reply", "")) for r in requests],
                approved=sorted(approved, key=lambda t: t["start"])[:20]),
            employee=dict(name=person["name"], work_id=person.get("external_id", ""), title=person.get("title", "")),
            now=timeclock.iso(now),
            work=work,
            upcoming=[
                dict(work_date=w["work_date"], start=w["start"], end=w["end"], location_name=w["location_name"],
                     zone=w["zone"], role=w["title"])
                for w in upcoming[:6]
            ],
            status=status,
            punches=[
                dict(kind=p["kind"], label=timeclock.KIND_LABEL[p["kind"]],
                     time=timeclock.clock(timeclock.minute_of(state, day, p["at"])), source=p["source"])
                for p in punches
            ],
            next_actions=list(timeclock.NEXT[None if status == "off" else last["kind"]]),
            reminders=timeclock.reminders(work, status, now),
            push_key=vapid.public,
        )

    def new_activity(state, marker):
        """The plain-English activity lines this change wrote (newest last)."""
        lines = []
        for entry in state.get("activity", [])[:30]:
            if marker is not None and entry == marker:
                break
            lines.append(entry.get("message", ""))
        return "; ".join(reversed([l for l in lines if l]))[:600]

    def staff_change(action, details):
        for _ in range(3):
            state = current_state()
            person = my_employee(state)
            data = dict(details, employee=person["id"], _by=person["name"])
            try:
                logged = {"employee": person["id"]}

                def apply(s):
                    marker = s["activity"][0] if s.get("activity") else None
                    change(s, action, data)
                    logged["summary"] = new_activity(s, marker)

                return g.store.update(state["version"], apply, g.user["id"], action, logged)
            except ConflictError:
                continue
        raise ValueError("Rosterly is busy. Try again in a moment.")

    @app.post("/api/me/time-off")
    def request_time_off():
        require(("staff",))
        data = json_body()
        throttle("time-off:" + g.user["id"], 30)
        staff_change("time_off_request", {k: data.get(k) for k in ("start", "end", "kind", "note")})
        return jsonify(ok=True), 201

    @app.post("/api/me/time-off/cancel")
    def cancel_time_off():
        require(("staff",))
        staff_change("time_off_cancel", {"id": json_body().get("id")})
        return jsonify(ok=True)

    def joined_refs():
        with registry.connect() as db:
            rows = db.execute(
                "SELECT employee_ref FROM users WHERE company_id=? AND employee_ref IS NOT NULL",
                (g.user["company_id"],)).fetchall()
        return {str(r[0]).casefold() for r in rows}

    @app.post("/api/people/add")
    def people_add():
        """Add a new employee straight into a chosen branch's People list."""
        require(("admin", "scheduler"))
        data = json_body()
        person = data.get("employee")
        if not isinstance(person, dict) or person.get("id"):
            raise ValueError("Send a new employee.")
        branch = next((b for b in g.branches if b["id"] == data.get("branch")), None) if g.branches else None
        if g.branches and not branch:
            raise ValueError("Choose a branch you have access to.")
        ref = str(person.get("external_id") or "").strip()
        if ref:
            _, found = find_employee(g.user["company_id"], ref)
            if found:
                raise ValueError(f"Company ID {ref} already belongs to {found['name']}.")
        person = onboarding_access(dict(person, **{k: data[k] for k in ("confirm_id", "confirm_password", "confirm_code") if k in data}),
                                   None, not branch or bool(branch["hq"]))
        store = tenant_store(g.user["company_id"], None if not branch or branch["hq"] else branch["id"])
        state = store.read()

        def apply(s):
            change(s, "employee", person)

        summary = None
        for _ in range(3):
            try:
                after = store.update(state["version"], apply, g.user["id"], "employee",
                                     {"branch": branch["id"] if branch else None,
                                      "summary": f"Employee added to {branch['name'] + ' branch' if branch else 'People'}: {person.get('name', '')}"})
                break
            except ConflictError:
                state = store.read()
        else:
            raise ConflictError("People changed at the same time. Try again.")
        added = next((e for e in after["employees"] if e["name"] == str(person.get("name", "")).strip()), None)
        return jsonify(ok=True, branch=branch["name"] if branch else "", employee=added and added["id"],
                       version=after["version"]), 201

    @app.post("/api/people/invite")
    def people_invite():
        """Send one employee a welcome invite (email, plus a text when an SMS service is set up)."""
        from urllib.parse import quote
        from . import second_factor as sf

        require(("admin", "scheduler"))
        throttle("invite:" + g.user["id"], 300)
        data = json_body()
        state = current_state()
        person = next((e for e in state["employees"] if e["id"] == str(data.get("id") or "")), None)
        if not person:
            return error("This employee no longer exists.", 404)
        ref, email = str(person.get("external_id") or ""), str(person.get("email") or "").strip()
        if not ref:
            raise ValueError("Add their Company ID first.")
        if not email:
            raise ValueError("Add their company email first.")
        if ref.casefold() in joined_refs():
            raise ValueError(f"{person['name']} has already signed up.")
        previous = (state.get("invites") or {}).get(person["id"])
        if previous and time.time() - previous.get("ts", 0) < 60:
            raise PermissionError("An invite was just sent. Wait a minute before sending it again.")
        company = state.get("company") or "your company"
        first = person["name"].split()[0]
        link = cfg["ORIGIN"].rstrip("/") + "/#join=" + quote(g.user["company_id"]) + "&id=" + quote(ref)
        subject = f"Welcome to the {company} team"
        body = (f"Hi {first},\n\nWelcome to the {company} team! Create your Rosterly account to see your upcoming "
                f"assignments, breaks and who you work with:\n\n{link}\n\nSign up with this email ({email}). "
                f"Your {company} ID is {ref}.\n\nIf you weren't expecting this, you can ignore this message.\n")
        text = (f"Welcome to the {company} team, {first}! Create your Rosterly account to see your upcoming "
                f"assignments: {link} (sign up with {email}, ID {ref})")
        channels = []
        if trial:
            channels = ["preview"]
        else:
            mailer.send_invite(email, subject, body)
            channels.append("email")
            if person.get("work_phone") and sf.sms_ready():
                try:
                    sf.send_sms(sf.normalize_phone(person["work_phone"]), text)
                    channels.append("text")
                except (RuntimeError, ValueError):
                    pass
        now = datetime.now(timezone.utc)
        record = dict(at=now.isoformat(), ts=now.timestamp(), by=g.user["name"], channels=channels)
        how = " and ".join({"email": "email", "text": "text message", "preview": "preview (local trial, not sent)"}[c] for c in channels)
        state = g.store.update(
            state["version"], lambda s: s.setdefault("invites", {}).update({person["id"]: record}),
            g.user["id"], "invite_sent",
            {"employee": person["name"], "summary": f"Welcome invite sent to {person['name']} by {how}"})
        return jsonify(invites=state.get("invites", {}), version=state["version"], trial=bool(trial),
                       sent_to=dict(email=email, text=sf.mask_phone(person.get("work_phone")) if "text" in channels else ""),
                       message=dict(subject=subject, body=body, link=link))

    @app.get("/api/people/accounts")
    def people_accounts():
        """Which employees already have the phone app (for invite status on People)."""
        require(("admin", "scheduler", "viewer"))
        _, current, _ = branch_access(g.user)
        with registry.connect() as db:
            rows = db.execute(
                "SELECT employee_ref,branch FROM users WHERE company_id=? AND active=1 AND employee_ref IS NOT NULL",
                (g.user["company_id"],)).fetchall()
        here = (current or {}).get("id")
        home = here is None or (current or {}).get("hq")
        refs = sorted({str(r[0]).casefold() for r in rows if r[1] == here or (home and not r[1])})
        return jsonify(joined=refs)

    @app.post("/api/me/punch")
    def punch():
        data = json_body()
        state = current_state()
        person = my_employee(state)
        result = timeclock.record_punch(
            g.store, state, person["id"], data.get("kind"), data, g.user["name"]
        )
        return jsonify(result)

    @app.post("/api/push/subscribe")
    def push_subscribe():
        if not g.user.get("employee_ref"):
            raise ValueError("Reminders are for employee accounts linked to a work ID.")
        person = my_employee(current_state())
        endpoint, keys = valid_subscription(json_body())
        with g.store.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO push_subscriptions VALUES (?,?,?,?,?)",
                (endpoint, g.user["id"], person["id"], json.dumps(keys), timeclock.iso(timeclock.utc_now())),
            )
        return jsonify(ok=True)

    @app.post("/api/push/unsubscribe")
    def push_unsubscribe():
        with g.store.connect() as db:
            db.execute(
                "DELETE FROM push_subscriptions WHERE endpoint=? AND user_id=?",
                (str(json_body().get("endpoint", "")), g.user["id"]),
            )
        return jsonify(ok=True)

    # Leads and managers (L4-L6) ----------------------------------------------

    def require_flags():
        if not sees_flags(g.user):
            from werkzeug.exceptions import Forbidden

            raise Forbidden("The live flags board is for L5 and L6 managers.")

    def day_arg():
        day = request.args.get("date") or ""
        if not day:
            return timeclock.local_today(g.store.read()).isoformat()
        return date.fromisoformat(day).isoformat()

    @app.get("/api/people/status")
    def people_status():
        """Live status for the People page: no flags, no punch details."""
        require(("admin", "scheduler", "viewer"))
        state = current_state()
        day = day_arg()
        report = timeclock.day_report(g.store, state, day)
        now_minute = timeclock.minute_of(state, day, timeclock.utc_now())
        people = {}
        plan = state.get("plans", {}).get(day) or {}
        # A shift is decided for today once its list is uploaded or it is generated;
        # people of a decided shift who are not on it have the day off.
        decided_shifts = set(state.get("rosters", {}).get(day, {})) | set(plan.get("generated_shifts") or [])
        usual = {e["id"]: f'{e.get("start", "")}-{e.get("end", "")}' for e in state["employees"]}
        for row in report["people"]:
            work = timeclock.work_for(state, row["employee"], day)
            away = service.on_vacation(state, row["employee"], day)
            if away and not row["punches"]:
                status = "vacation"
            elif row["status"] != "off":
                status = row["status"]
            elif row["punches"]:
                status = "done"
            elif work and now_minute < work["start_minute"]:
                status = "upcoming"
            elif work and now_minute > work["end_minute"]:
                status = "no_show"
            elif work:
                status = "not_in"
            elif usual.get(row["employee"]) in decided_shifts:
                status = "off"  # today's lists or schedule don't include them: day off
            else:
                status = "not_scheduled"
            people[row["employee"]] = dict(
                status=status,
                away=dict(kind=away["kind"], start=away["start"], end=away["end"]) if away else None,
                worked_minutes=row["worked_minutes"],
                planned=row["planned"],
                location=row["location_name"],
                zone=row["zone"],
            )
        for person in state["employees"]:  # People is everyone, scheduled or not
            if person["id"] in people:
                continue
            away = service.on_vacation(state, person["id"], day)
            people[person["id"]] = dict(
                status="vacation" if away else "off" if usual[person["id"]] in decided_shifts else "not_scheduled",
                away=dict(kind=away["kind"], start=away["start"], end=away["end"]) if away else None,
                worked_minutes=0, planned="", location="", zone="",
            )
        return jsonify(date=day, people=people)

    @app.get("/api/timeclock/board")
    def timeclock_board():
        require_flags()
        return jsonify(timeclock.day_report(g.store, current_state(), day_arg()))

    @app.post("/api/timeclock/review")
    def timeclock_review():
        require_flags()
        data = json_body()
        day = date.fromisoformat(str(data.get("date", ""))).isoformat()
        timeclock.review_flag(g.store, data.get("key"), day, g.user["name"], data.get("note", ""))
        return jsonify(ok=True)

    @app.get("/api/timecards")
    def timecards():
        require(("admin", "scheduler"))
        state = current_state()
        day = day_arg()
        report = timeclock.day_report(g.store, state, day)
        if not sees_flags(g.user):
            for row in report["people"]:
                row["flags"] = []
            report["summary"]["flags"] = report["summary"]["high"] = 0
        return jsonify(dict(report, history=timeclock.timecard_history(g.store, state, day)))

    @app.post("/api/timecards/edit")
    def timecard_edit():
        require(("admin", "scheduler"))
        data = json_body()
        state = current_state()
        edited = timeclock.edit_timecard(g.store, state, data, g.user["name"])
        with g.store.connect() as db:
            g.store.log(db, g.user["id"], "timecard_edit",
                        {"employee": edited["employee"], "date": edited["date"], "summary": edited["summary"]})
        report = timeclock.day_report(g.store, state, data["date"])
        return jsonify(dict(report, history=timeclock.timecard_history(g.store, state, data["date"])))

    # Reminder sender: one background thread for the whole server ---------------

    def send_due_reminders(now=None):
        now = now or timeclock.utc_now()
        sent = 0
        with registry.connect() as db:
            companies = [r["id"] for r in db.execute("SELECT id FROM companies")]
        for company_id, branch_id in [(c, b) for c in companies for b in branch_ids(c)]:
            store = tenant_store(company_id, branch_id)
            with store.connect() as db:
                subscriptions = [dict(r) for r in db.execute("SELECT * FROM push_subscriptions")]
            if not subscriptions:
                continue
            state = store.read()
            by_employee = {}
            for sub in subscriptions:
                by_employee.setdefault(sub["employee"], []).append(sub)
            for employee, subs in by_employee.items():
                work, _ = timeclock.current_work(state, employee, now)
                for reminder in timeclock.reminders(work, now=now):
                    at = datetime_from(reminder["remind_at"])
                    if not (now - timedelta(minutes=1) <= at <= now + timedelta(seconds=20)):
                        continue
                    with store.connect() as db:
                        db.execute("BEGIN IMMEDIATE")
                        if db.execute("SELECT 1 FROM reminders_sent WHERE key=?", (employee + "|" + reminder["key"],)).fetchone():
                            continue
                        db.execute("INSERT INTO reminders_sent VALUES (?,?)", (employee + "|" + reminder["key"], timeclock.iso(now)))
                        db.execute("DELETE FROM reminders_sent WHERE at<?", (timeclock.iso(now - timedelta(days=3)),))
                    for sub in subs:
                        status = push_send(
                            vapid,
                            dict(endpoint=sub["endpoint"], keys=json.loads(sub["keys"])),
                            dict(title=reminder["title"], body=reminder["body"], tag=reminder["key"]),
                            push_contact,
                        )
                        sent += status in (200, 201, 202)
                        if status in (404, 410):
                            with store.connect() as db:
                                db.execute("DELETE FROM push_subscriptions WHERE endpoint=?", (sub["endpoint"],))
        return sent

    def datetime_from(value):
        from datetime import datetime

        return datetime.fromisoformat(value)

    app.extensions["send_due_reminders"] = send_due_reminders

    def start_reminders():
        """Called by the server entry points (not tests): phone reminders every 20 s."""
        def reminder_loop():
            while True:
                try:
                    send_due_reminders()
                except Exception:
                    app.logger.exception("reminder sender failed")
                time.sleep(20)

        threading.Thread(target=reminder_loop, name="rosterly-reminders", daemon=True).start()

    app.extensions["start_reminders"] = start_reminders

    def audit_query(limit):
        from . import audit as audit_log

        require(("admin",))
        state = current_state()
        users = auth.users(g.user["company_id"])
        names = {u["id"]: u["name"] for u in users}
        branch_names = {b["id"]: b["name"] for b in auth.branches(g.user["company_id"])}
        zone = state.get("timezone") or "UTC"
        args = request.args

        def bound(day, end=False):
            if not day:
                return None
            start = date.fromisoformat(day) + (timedelta(days=1) if end else timedelta())
            try:
                tz = ZoneInfo(zone)
            except (ZoneInfoNotFoundError, ValueError):
                tz = ZoneInfo("UTC")
            return datetime.combine(start, datetime.min.time(), tz).astimezone(timezone.utc).isoformat()

        def named(events):
            for e in events:
                if e["details"].get("branch") in branch_names:
                    e["details"]["branch_name"] = branch_names[e["details"]["branch"]]
            return events

        company_people = list(names)
        sources = [lambda **f: named(registry.events(actors=company_people, **f))]
        # The admin sees every branch's records in one log.
        for bid in (branch_ids(g.user["company_id"]) if g.all_branches else [None]):
            store = tenant_store(g.user["company_id"], bid) if g.all_branches else g.store
            sources.append(lambda store=store, **f: named(store.events(**f)))
        kind = args.get("type") or None
        if kind and kind not in audit_log.CATEGORIES:
            raise ValueError("Choose a valid event type.")
        who = args.get("who") or None
        if who and who not in names and who != "system":
            raise ValueError("Choose a person from your team.")
        events, more = audit_log.page(sources, names, before=args.get("before") or None,
                                      since=bound(args.get("from")), until=bound(args.get("to"), True),
                                      actor=who, kind=kind, q=args.get("q", "")[:100], limit=limit)
        filters = {k: args.get(k, "") for k in ("from", "to", "type", "who", "q")}
        if filters["who"]:
            filters["who"] = names.get(filters["who"], "Rosterly (automatic)")
        return state, events, more, filters, zone

    @app.get("/api/audit")
    def audit():
        from . import audit as audit_log

        limit = max(1, min(int(request.args.get("limit", 100) or 100), 200))
        _, events, more, _, zone = audit_query(limit)
        return jsonify(events=events, next=more, timezone=zone,
                       types=[dict(id=k, label=v[0]) for k, v in audit_log.CATEGORIES.items()])

    @app.get("/api/audit/export")
    def audit_export():
        from . import audit as audit_log

        state, events, _, filters, zone = audit_query(50000)
        with g.store.connect() as db:
            g.store.log(db, g.user["id"], "audit_exported", {"rows": len(events)})
        return send_file(audit_log.workbook(events, state.get("company", "Rosterly"), zone, filters),
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                         as_attachment=True, download_name=f"rosterly-audit-log-{date.today().isoformat()}.xlsx")

    @app.get("/api/revisions")
    def revisions():
        return jsonify(revisions=g.store.revisions(request.args.get("date")))

    @app.get("/api/revisions/<int:revision_id>")
    def revision(revision_id):
        record = g.store.revision(revision_id)
        if not record:
            return error("Revision not found.", 404)
        return jsonify(record)

    @app.get("/api/snapshot")
    def snapshot():
        require(("admin",))
        response = make_response(
            json.dumps(g.store.read(), ensure_ascii=False, indent=2)
        )
        response.headers["Content-Disposition"] = (
            'attachment; filename="rosterly-workspace.json"'
        )
        response.mimetype = "application/json"
        return response

    @app.get("/api/backup")
    def backup():
        require(("admin",))
        descriptor, name = tempfile.mkstemp(suffix=".sqlite3")
        os.close(descriptor)
        try:
            g.store.backup(name)
            # Bytes are loaded before deleting the temporary file, also works on Windows.
            content = io.BytesIO(Path(name).read_bytes())
        finally:
            Path(name).unlink(missing_ok=True)
        with g.store.connect() as db:
            g.store.log(db, g.user["id"], "database_backup_downloaded", {})
        return send_file(
            content,
            mimetype="application/vnd.sqlite3",
            as_attachment=True,
            download_name="rosterly-backup.sqlite3",
        )

    @app.get("/api/template")
    def template():
        require(("admin", "scheduler"))
        kind = request.args.get("kind", "employees")
        if kind == "employees":
            rows = [
                [
                    "employee_id",
                    "name",
                    "role",
                    "skills",
                    "days",
                    "start",
                    "end",
                    "preferred_location_1",
                    "preferred_location_2",
                    "preferred_location_3",
                    "blocked",
                    "off",
                    "active",
                ],
                [
                    "EMP-001",
                    "Alex Morgan",
                    "L1",
                    "L1;First aid",
                    "Mon;Tue;Wed;Thu;Fri",
                    "09:00",
                    "17:00",
                    "Central Depot",
                    "Riverside Depot",
                    "North Depot",
                    "",
                    "",
                    "true",
                ],
                [
                    "EMP-002",
                    "Priya Shah",
                    "L2",
                    "L2",
                    "Mon;Tue;Wed;Thu;Fri",
                    "09:00",
                    "17:00",
                    "Riverside Depot",
                    "Central Depot",
                    "North Depot",
                    "",
                    "",
                    "true",
                ],
            ]
        elif kind in {"three-shifts", "three-shift-employees"}:
            from .depot_templates import three_shift_rows

            rows = three_shift_rows(kind == "three-shift-employees")
        elif kind in {"simple-depots", "simple-depot-employees"}:
            import csv as _csv

            name = "locations.csv" if kind == "simple-depots" else "employees.csv"
            with open(
                ROOT / "templates/simple-depot-example" / name, newline="", encoding="utf-8"
            ) as handle:
                rows = list(_csv.reader(handle))
        elif kind == "depots":
            from .depot_templates import DEPOT_ROWS

            rows = DEPOT_ROWS
        elif kind == "locations":
            rows = [
                ["Location", "Required L1", "Required L2"],
                ["Central Depot", "1", "0"],
                ["Riverside Depot", "0", "1"],
                ["North Depot", "0", "0"],
            ]
        else:
            raise ValueError(
                "Choose an employee, location, depot or three-shift template."
            )
        return csv_response(rows, kind + "-template.csv")

    def report_filters():
        """?depots=<id>,<id>&shifts=06:00-15:00,...&split=1 (all optional)."""
        def listed(name, pattern):
            raw = request.args.get(name, "")
            values = [v for v in raw.split(",") if v][:600]
            if any(not re.fullmatch(pattern, v) for v in values):
                raise ValueError(f"Choose valid {name}.")
            return values or None
        return dict(
            depots=listed("depots", r"[A-Za-z0-9_-]{1,80}"),
            shifts=listed("shifts", r"(?:[01]\d|2[0-3]):[0-5]\d-(?:[01]\d|2[0-3]):[0-5]\d"),
            split=request.args.get("split") == "1",
        )

    def report_for(start, end):
        """This branch's report, or with ?branch=all (headquarters) every branch together."""
        from .reports import build, combine

        if request.args.get("branch") != "all" or not g.all_branches or not g.branches:
            return build(current_state(), start, end, **report_filters())
        parts = []
        for b in g.branches:
            store = tenant_store(g.user["company_id"], b["id"])
            parts.append((b["name"], build(store.read(), start, end, **report_filters())))
        return combine(parts)

    @app.get("/api/reports")
    def reports():
        from .reports import build

        return jsonify(report_for(request.args.get("start", ""), request.args.get("end", "")))

    @app.get("/api/reports/export")
    def export_report():
        from .reports import build, workbook, rows_for, SECTIONS

        start, end = request.args.get("start", ""), request.args.get("end", "")
        state = current_state()
        report = report_for(start, end)
        section = request.args.get("section", "xlsx")
        if section == "xlsx":
            return send_file(
                workbook(report, state.get("company", "Rosterly")),
                mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                as_attachment=True,
                download_name=f"rosterly-report-{start}-to-{end}.xlsx",
            )
        if section not in SECTIONS:
            raise ValueError("Choose a report section.")
        return csv_response(rows_for(report, section), f"rosterly-{section}-{start}-to-{end}.csv")

    @app.get("/api/coverage/export")
    def export_coverage():
        day = request.args.get("date", "")
        state = current_state()
        plan = state["plans"].get(day)
        if not plan or not plan.get("coverage"):
            return error("Generate a schedule with coverage before exporting.", 404)
        people = {e["id"]: e["name"] for e in plan["employees"]}
        locations = {l["id"]: l["name"] for l in plan["locations"]}
        rows = [
            [
                "Date",
                "Start",
                "End",
                "Location",
                "Zone",
                "Role",
                "Task",
                "Employee",
                "Activity",
                "Status",
                "Start date",
                "End date",
                "Break type",
                "Covering for",
                "Concurrent zone responsibility",
            ]
        ]
        for kind in ("blocks", "gaps", "breaks"):
            for block in plan["coverage"][kind]:
                rows.append(
                    [
                        day,
                        block["start"],
                        block["end"],
                        locations.get(block.get("location"), ""),
                        block.get("zone") or "Depot-wide",
                        block.get("role", ""),
                        block.get("task", ""),
                        people.get(block.get("employee"), "UNFILLED"),
                        (
                            "break"
                            if kind == "breaks"
                            else "unfilled" if kind == "gaps" else block["kind"]
                        ),
                        plan["status"],
                        (
                            date.fromisoformat(day)
                            + timedelta(days=block.get("start_day", 0))
                        ).isoformat(),
                        (
                            date.fromisoformat(day)
                            + timedelta(days=block.get("end_day", 0))
                        ).isoformat(),
                        block.get("label", ""),
                        (
                            people.get(block.get("relief_for"), "")
                            if kind != "breaks"
                            else "; ".join(
                                sorted(
                                    {
                                        people.get(r["employee"], r["employee"])
                                        for r in block.get("relief", [])
                                    }
                                )
                            )
                        ),
                        "Yes" if block.get("concurrent") else "No",
                    ]
                )
        return csv_response(rows, f"depot-coverage-{day}.csv")

    @app.get("/api/export")
    def export():
        day = request.args.get("date", "")
        state = current_state()
        plan = state["plans"].get(day)
        if not plan:
            return error("Generate a schedule before exporting.", 404)
        people = {e["id"]: e["name"] for e in plan["employees"]}
        locations = {l["id"]: l["name"] for l in plan["locations"]}
        rows = [
            [
                "Date",
                "Location",
                "Shift",
                "Start",
                "End",
                "Role",
                "Employee",
                "Status",
                "Zone",
                "Task",
                "End date",
            ]
        ]
        for s in slots_for(plan["shifts"]):
            rows.append(
                [
                    day,
                    locations.get(s["location"], "Removed location"),
                    s["name"],
                    s["start"],
                    s["end"],
                    s["role"],
                    people.get(plan["assignments"].get(s["key"]), "UNFILLED"),
                    plan["status"],
                    s.get("zone", "") or "Depot-wide",
                    s.get("task", ""),
                    (
                        date.fromisoformat(day)
                        + timedelta(days=int(s["end"] < s["start"]))
                    ).isoformat(),
                ]
            )
        return csv_response(rows, f"schedule-{day}.csv")

    def csv_response(rows, filename):
        buffer = io.StringIO(newline="")

        def safe(value):
            text = str(value)
            return (
                "'" + text
                if text.lstrip().startswith(("=", "+", "-", "@"))
                or text.startswith(("\t", "\r", "\n"))
                else text
            )

        csv.writer(buffer).writerows([[safe(v) for v in row] for row in rows])
        return send_file(
            io.BytesIO(("\ufeff" + buffer.getvalue()).encode()),
            mimetype="text/csv",
            as_attachment=True,
            download_name=filename,
        )

    return app
