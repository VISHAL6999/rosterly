"""Per-shift approval, automatic approval at shift end, and the shift change log.

A day's plan holds several shifts (rows that share start/end hours, for example
Morning 06:00-15:00). Each shift is generated, edited, approved and locked on
its own. Coverage (breaks and relief) is stored per shift so that changing one
shift never moves the breaks of another shift.
"""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .scheduler import slots_for
from .time_windows import window

AUTO_BY = "Automatic (shift ended)"
LOG_LIMIT = 2000


def shift_key(row):
    return f"{row['start']}-{row['end']}"


def groups(plan):
    keys = []
    for row in plan.get("shifts", []):
        key = shift_key(row)
        if key not in keys:
            keys.append(key)
    return keys


def slot_groups(plan):
    """Slot key -> shift key."""
    return {s["key"]: shift_key(s) for s in slots_for(plan.get("shifts", []))}


def approvals(plan):
    """Writable map of shift approvals (creates it)."""
    return plan.setdefault("shift_status", {})


def approval(plan, key):
    return plan.get("shift_status", {}).get(key, {})


def is_approved(plan, key):
    return approval(plan, key).get("status") == "approved"


def approved_keys(plan):
    return {k for k in groups(plan) if is_approved(plan, k)}


def generated_keys(plan):
    if "generated_shifts" not in plan:
        return set(groups(plan)) if plan.get("generated") else set()
    return set(plan["generated_shifts"])


def set_generated(plan, keys):
    order = groups(plan)
    plan["generated_shifts"] = [k for k in order if k in set(keys)]
    plan["generated"] = bool(plan["generated_shifts"])


def refresh_status(plan):
    keys = groups(plan)
    done = bool(keys) and all(is_approved(plan, k) for k in keys)
    plan["status"] = "approved" if done else "draft"
    if done:
        plan["approved_at"] = max(
            approval(plan, k).get("approved_at", "") for k in keys
        )
    else:
        plan.pop("approved_at", None)


# Coverage parts -----------------------------------------------------------

def empty_coverage():
    return dict(automatic=True, policy="depot-breaks-v1", blocks=[], gaps=[], breaks=[], warnings=[])


def split_coverage(plan, coverage, keys):
    """Cut a coverage result into per-shift parts for the given shift keys."""
    owner = slot_groups(plan)
    members = {}
    for slot, person in plan.get("assignments", {}).items():
        if slot in owner:
            members.setdefault(owner[slot], set()).add(person)
    # Unassigned standby staff belong to the shift that matches their hours.
    assigned = set(plan.get("assignments", {}).values())
    for person in plan.get("employees", []):
        if person["id"] not in assigned and person.get("start") and person.get("end"):
            members.setdefault(shift_key(person), set()).add(person["id"])
    parts = {}
    for key in keys:
        people = members.get(key, set())
        parts[key] = dict(
            automatic=coverage.get("automatic", True),
            policy=coverage.get("policy", "depot-breaks-v1"),
            blocks=[b for b in coverage.get("blocks", []) if owner.get(b.get("slot")) == key],
            gaps=[g for g in coverage.get("gaps", []) if owner.get(g.get("slot")) == key],
            breaks=[b for b in coverage.get("breaks", []) if b.get("employee") in people],
            warnings=[w for w in coverage.get("warnings", []) if w.get("employee") in people],
        )
    return parts


def merge_parts(parts, order):
    merged = empty_coverage()
    for key in order:
        part = parts.get(key)
        if not part:
            continue
        for name in ("blocks", "gaps", "breaks", "warnings"):
            merged[name].extend(part.get(name, []))
        if part.get("automatic") is False:
            merged["automatic"] = False
            merged["policy"] = part.get("policy")
    merged["blocks"].sort(key=lambda r: (r.get("start_minute", 0), r.get("slot", "")))
    merged["gaps"].sort(key=lambda r: (r.get("start_minute", 0), r.get("slot", "")))
    merged["breaks"].sort(key=lambda r: (r.get("start_minute", 0), r.get("employee", "")))
    return merged


def frozen_context(plan, targets):
    """People and busy periods taken by shifts that are not being recomputed."""
    owner = slot_groups(plan)
    taken = {
        person
        for slot, person in plan.get("assignments", {}).items()
        if owner.get(slot) not in targets
    }
    busy = {}
    for key, part in plan.get("shift_coverage", {}).items():
        if key in targets:
            continue
        for block in part.get("blocks", []):
            if block["employee"] not in taken:
                a, b = window(block)
                busy.setdefault(block["employee"], []).append((a, b))
    return taken, busy


# Shift end times and automatic approval ------------------------------------

def zone_of(state):
    name = state.get("timezone")
    if name and name != "UTC":
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    # Trial installs default to UTC; use the computer's own clock zone then.
    return datetime.now().astimezone().tzinfo


def shift_end(state, work_date, key):
    start, end = key.split("-")
    day = date.fromisoformat(work_date)
    if end <= start:
        day += timedelta(days=1)
    hour, minute = (int(x) for x in end.split(":"))
    if hour == 24:
        day, hour = day + timedelta(days=1), 0
    return datetime.combine(day, time(hour, minute), tzinfo=zone_of(state)).astimezone(timezone.utc)


def due_shifts(state, now=None):
    now = now or datetime.now(timezone.utc)
    due = []
    for day, plan in state.get("plans", {}).items():
        if not isinstance(plan, dict) or not plan.get("shifts") or plan.get("status") == "approved":
            continue
        made = generated_keys(plan)
        for key in groups(plan):
            # Only shifts generated before they ended approve themselves; a
            # schedule made afterwards for a past shift waits for a manager.
            made_at = plan.get("generated_at", {}).get(key)
            if key not in made or is_approved(plan, key) or not made_at:
                continue
            end = shift_end(state, day, key)
            if end <= now and datetime.fromisoformat(made_at) < end:
                due.append((day, key))
    return due


# Change log -----------------------------------------------------------------

def stamp_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def place(state, plan, slot):
    row = {s["key"]: s for s in slots_for(plan.get("shifts", []))}.get(slot)
    if not row:
        return None
    names = {l["id"]: l["name"] for l in plan.get("locations", []) + state.get("locations", [])}
    return dict(
        slot=slot,
        location=names.get(row["location"], row["location"]),
        zone=row.get("zone", ""),
        role=row["role"],
        shift=shift_key(row),
    )


def log(plan, entry):
    changes = plan.setdefault("changes", [])
    changes.append(dict(entry, at=entry.get("at") or stamp_now()))
    del changes[:-LOG_LIMIT]


def log_moves(state, plan, before, after, by, note=""):
    """Record who moved from which position to which, from two assignment maps."""
    names = {e["id"]: e["name"] for e in plan.get("employees", []) + state.get("employees", [])}
    old = {person: slot for slot, person in before.items()}
    new = {person: slot for slot, person in after.items()}
    at = stamp_now()
    for person in sorted(set(old) | set(new), key=lambda p: names.get(p, p)):
        a, b = old.get(person), new.get(person)
        if a == b:
            continue
        source, target = place(state, plan, a) if a else None, place(state, plan, b) if b else None
        kind = "moved" if a and b else "assigned" if b else "removed"
        log(
            plan,
            dict(
                at=at,
                kind=kind,
                by=by,
                employee=person,
                name=names.get(person, person),
                shift=(target or source or {}).get("shift", ""),
                source=source,
                target=target,
                note=note,
            ),
        )
