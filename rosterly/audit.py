"""Audit log: plain-English lines, categories, filters, paging and Excel export.

Events live in two places: the company registry (accounts, sign-ins, access) and each
workspace store (schedule, people, time off, time cards, settings). Both are append-only.
"""
import io
import json
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

CATEGORIES = {
    "signin": ("Sign-ins & security", {"signed_in", "signed_out", "password_changed", "password_reset", "passkey_added",
                                        "passkey_removed", "verification_requested", "corporate_email_verified",
                                        "passkey_signed_in", "quick_unlock", "identity_confirmed",
                                        "identity_check_failed", "company_id_linked", "second_factor_on",
                                        "second_factor_off"}),
    "access": ("Accounts & access", {"user_created", "user_access_changed", "access_changed", "staff_account_created",
                                     "user_branch_changed", "branch_saved", "branch_removed", "company_registered",
                                     "corporate_domain_changed", "database_backup_downloaded", "audit_exported"}),
    "schedule": ("Schedules", {"generate", "needs", "assign", "absence", "approve", "reopen", "auto_approve", "mission",
                               "import", "import_batch"}),
    "people": ("People & depots", {"employee", "location", "shift", "delete", "invite_sent"}),
    "timeoff": ("Time off", {"time_off", "time_off_remove", "time_off_request", "time_off_cancel", "time_off_decide"}),
    "timecards": ("Time cards", {"timecard_edit"}),
    "settings": ("Settings", {"company", "labor_rules", "task_defaults", "reset", "update"}),
}
CATEGORY_OF = {action: key for key, (_, actions) in CATEGORIES.items() for action in actions}

LABELS = {
    "signed_in": "signed in", "signed_out": "signed out", "password_changed": "changed their password",
    "password_reset": "reset a password", "passkey_added": "turned on Face ID / fingerprint sign-in",
    "passkey_removed": "removed a Face ID / fingerprint device", "verification_requested": "asked for an email verification link",
    "corporate_email_verified": "verified their work email", "user_created": "added a team member",
    "user_access_changed": "changed access", "access_changed": "changed access",
    "staff_account_created": "created their employee account", "user_branch_changed": "changed a person's branch",
    "branch_saved": "saved a branch", "branch_removed": "removed a branch", "company_registered": "created the company workspace",
    "corporate_domain_changed": "changed the company email domain", "database_backup_downloaded": "downloaded a database backup", "audit_exported": "exported the audit log",
    "generate": "generated a schedule", "needs": "updated daily requirements", "assign": "changed an assignment",
    "absence": "recorded an absence", "approve": "approved a schedule", "reopen": "reopened a schedule",
    "auto_approve": "auto-approved shifts that ended", "mission": "gave an employee a work note",
    "import": "imported a file", "import_batch": "uploaded employee / depot files", "employee": "saved an employee",
    "location": "saved a depot", "shift": "saved a shift", "delete": "removed a record", "time_off": "added time off",
    "time_off_remove": "removed time off", "time_off_request": "requested time off", "time_off_cancel": "cancelled a time-off request",
    "time_off_decide": "decided a time-off request", "timecard_edit": "edited a time card", "company": "updated company details",
    "labor_rules": "changed break & hours rules", "task_defaults": "changed default role tasks", "reset": "reset the workspace",
    "update": "changed workspace data directly", "company_id_linked": "linked their Company ID", "invite_sent": "sent a welcome invite", "second_factor_off": "turned off their extra verification code",
}


def category(action):
    return CATEGORY_OF.get(action, "schedule" if action not in LABELS else "settings")


def describe(event, names):
    """One plain-English line of what happened. The person is shown separately (who)."""
    d = event.get("details") or {}
    action = event["action"]
    text = LABELS.get(action, action.replace("_", " "))
    summary = d.get("summary")
    person = lambda: names.get(d.get("user_id"), "a team member")
    if action in ("user_access_changed", "access_changed"):
        role = {"admin": "Administrator", "scheduler": "Manager", "viewer": "Viewer", "staff": "Employee app"}.get(d.get("role"), d.get("role") or "")
        bits = [role] + ([d["level"]] if d.get("level") else []) + ([] if d.get("active", True) else ["account disabled"]) + (["sees all branches"] if d.get("all_branches") else [])
        line = f"changed {person()}'s access to {' · '.join(b for b in bits if b)}"
    elif action == "user_created":
        role = {"admin": "Administrator", "scheduler": "Manager", "viewer": "Viewer", "staff": "Employee app"}.get(d.get("role"), d.get("role") or "a team member")
        line = f"added {person()} as {role}{' ' + d['level'] if d.get('level') else ''}"
    elif action == "staff_account_created":
        line = "created their employee account" + (
            f" with {d['level']} manager access from the employee list" + (", all branches" if d.get("all_branches") else "")
            if d.get("manager_access") else f" and asked for {d['requested_level']} manager access" if d.get("requested_level") else "")
    elif action == "user_branch_changed":
        line = f"moved {person()} to {d.get('branch_name') or ('another branch' if d.get('branch') else 'headquarters')}"
    elif action in ("branch_saved", "branch_removed") and d.get("name"):
        line = f"{'saved' if action == 'branch_saved' else 'removed'} the {d['name']} branch"
    elif action == "password_reset":
        line = f"reset the password for {person()}"
    elif action == "second_factor_on":
        line = "turned on extra verification: " + {"email": "email code", "sms": "text message code", "totp": "authenticator app"}.get(d.get("method"), "code")
    elif action == "identity_confirmed":
        line = f"confirmed their Company ID and password to {d.get('for', 'change access')}"
    elif action == "identity_check_failed":
        line = f"failed the Company ID and password check (tried to {d.get('for', 'change access')})"
    elif action == "audit_exported":
        line = f"exported the audit log ({d.get('rows', 0)} rows)"
    elif summary:
        return summary[:1].upper() + summary[1:]
    else:
        detail = d.get("date") or d.get("kind") or ""
        line = text + (f" ({detail})" if detail else "")
    return line[:1].upper() + line[1:]


def actor_name(actor, names):
    if actor == "system":
        return "Rosterly (automatic)"
    if actor == "operator":
        return "Rosterly support"
    if actor == "local":
        return "Rosterly setup"
    return names.get(actor, "Someone no longer on the team")


def page(sources, names, *, before=None, since=None, until=None, actor=None, kind=None, q=None, limit=100):
    """Newest-first events across stores, filtered; returns (events, next_before)."""
    actions = sorted(CATEGORIES[kind][1]) if kind in CATEGORIES else None
    needle = (q or "").strip().casefold()
    cursor, out, last = before, [], None
    while len(out) < limit:
        batch = []
        for fetch in sources:
            batch += fetch(before=cursor, since=since, until=until, actor=actor, actions=actions, limit=400)
        if not batch:
            return out, None
        batch.sort(key=lambda e: e["at"], reverse=True)
        batch = batch[:400]
        for event in batch:
            last = event["at"]
            row = dict(event, who=actor_name(event["actor"], names), category=category(event["action"]),
                       category_label=CATEGORIES.get(category(event["action"]), ("Other",))[0],
                       text=describe(event, names))
            if needle and needle not in " ".join((row["text"], row["who"], row["category_label"])).casefold():
                continue
            out.append(row)
            if len(out) >= limit:
                return out, event["at"]
        cursor = last
    return out, cursor


def local_time(at, timezone):
    try:
        zone = ZoneInfo(timezone or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo("UTC")
    return datetime.fromisoformat(at).astimezone(zone).strftime("%Y-%m-%d %I:%M:%S %p")


def workbook(events, company, timezone, filters):
    from openpyxl import Workbook
    from openpyxl.styles import Font

    def safe(value):
        value = "" if value is None else str(value)
        return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value

    book = Workbook()
    sheet = book.active
    sheet.title = "Audit log"
    sheet.append([safe(f"{company} · Rosterly audit log")])
    sheet["A1"].font = Font(bold=True, size=13)
    sheet.append([safe("Filters: " + (", ".join(f"{k}={v}" for k, v in filters.items() if v) or "none"))])
    sheet.append([safe(f"Times in {timezone or 'UTC'}")])
    sheet.append([])
    sheet.append(["When", "Who", "Type", "What happened", "Event", "Details"])
    for cell in sheet[5]:
        cell.font = Font(bold=True)
    for e in events:
        details = {k: v for k, v in (e.get("details") or {}).items() if k != "summary"}
        sheet.append([safe(local_time(e["at"], timezone)), safe(e["who"]), safe(e["category_label"]), safe(e["text"]),
                      safe(e["action"]), safe(json.dumps(details, ensure_ascii=False) if details else "")])
    sheet.freeze_panes = "A6"
    for column, width in zip("ABCDEF", (24, 24, 20, 90, 22, 40)):
        sheet.column_dimensions[column].width = width
    out = io.BytesIO()
    book.save(out)
    out.seek(0)
    return out
