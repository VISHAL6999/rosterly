from .depot_rules import zone_layout
import re
import copy
from datetime import date, datetime, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from .scheduler import DAYS, generate, slots_for, validate_assignments, recent_duties
from .coverage import coverage_plan, validate_coverage
from . import shift_approval as sa
from . import staffing
from .sample import workspace
from .depot_rules import (
    canonical_role,
    break_windows,
    zones_from,
    resolve_zone,
    DEFAULT_TASKS,
    SHIFT_LIMIT,
    EMPLOYEE_LIMIT,
    POSITION_LIMIT,
)


def text(value, label, maximum=180):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError(f"{label} is required (maximum {maximum} characters).")
    return value.strip()


def strings(value, label):
    if not isinstance(value, list) or any(not isinstance(x, str) for x in value):
        raise ValueError(f"{label} must be a list of text values.")
    if len(value) > 100 or any(len(x) > 180 for x in value):
        raise ValueError(f"{label} exceeds the supported limit.")
    return list(dict.fromkeys(x.strip() for x in value if x.strip()))


def clock(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"(?:[01]\d|2[0-3]):[0-5]\d", value
    ):
        raise ValueError("Enter valid shift times.")
    return value


def dates(value):
    items = strings(value, "Unavailable dates")
    for item in items:
        date.fromisoformat(item)
    return items


def employee_record(data, state, record_id):
    if type(data.get("active", True)) is not bool:
        raise ValueError("Active status must be true or false.")
    skills = list(
        dict.fromkeys(
            canonical_role(skill) for skill in strings(data.get("skills"), "Skills")
        )
    )
    days = strings(data.get("days"), "Available days")
    if not skills or not days or set(days) - set(DAYS):
        raise ValueError("Choose at least one skill and a valid available day.")
    start, end = clock(data.get("start")), clock(data.get("end"))
    if end == start:
        raise ValueError("Start and end must differ; 24-hour shifts are not supported.")
    prefs = strings(data.get("prefs", []), "Preferences")
    blocked = strings(data.get("blocked", []), "Restrictions")
    location_ids = {l["id"] for l in state["locations"]}
    if (set(prefs) | set(blocked)) - location_ids:
        raise ValueError("Choose existing locations for preferences and restrictions.")
    if set(prefs) & set(blocked):
        raise ValueError("A restricted location cannot also be a preference.")
    return dict(
        id=record_id,
        name=text(data.get("name"), "Employee name"),
        title=text(data.get("title", "Team member"), "Job title"),
        skills=skills,
        days=days,
        start=start,
        end=end,
        prefs=prefs,
        blocked=blocked,
        off=dates(data.get("off", [])),
        active=bool(data.get("active", True)),
        breaks=break_windows(data.get("breaks", []), start, end),
    ) | level_field(data.get("level")) | contact_fields(data)


def contact_fields(data):
    """Optional work phone (shown to staff as a Call button for leaders) and email (for invites)."""
    out = {}
    phone = str(data.get("work_phone") or "").strip()
    if phone:
        digits = re.sub(r"\D", "", phone)
        if not re.fullmatch(r"[0-9 +().-]{7,25}", phone) or not 7 <= len(digits) <= 15:
            raise ValueError("Enter a work phone like (555) 010-2030 or +1 555 010 2030.")
        out["work_phone"] = phone
    email = str(data.get("email") or "").strip().lower()
    if email:
        if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise ValueError("Enter a valid email address.")
        out["email"] = email
    return out


def geofence_fields(data, old):
    """Clock-in area: centre latitude/longitude and radius in metres."""
    lat = data.get("lat", old.get("lat"))
    lon = data.get("lon", old.get("lon"))
    radius = data.get("radius", old.get("radius", 150))
    if lat in (None, "") and lon in (None, ""):
        return {}
    try:
        lat, lon, radius = float(lat), float(lon), int(float(radius or 150))
    except (TypeError, ValueError):
        raise ValueError("Enter the depot area as latitude, longitude and radius.") from None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Latitude must be -90 to 90 and longitude -180 to 180.")
    if not 25 <= radius <= 5000:
        raise ValueError("The clock-in radius must be 25 to 5,000 metres.")
    return dict(lat=round(lat, 6), lon=round(lon, 6), radius=radius)


def level_field(value):
    """Optional L1-L6 job level (L4-L6 are leads and managers)."""
    level = str(value or "").strip().upper().replace(" ", "")
    if not level:
        return {}
    if level not in ("L1", "L2", "L3", "L4", "L5", "L6"):
        raise ValueError("Level must be L1, L2, L3, L4, L5 or L6.")
    return {"level": level}


def shift_record(data, state, record_id):
    if not isinstance(record_id, str) or not re.fullmatch(
        r"[a-zA-Z0-9_-]{1,80}", record_id
    ):
        raise ValueError("Invalid shift identity.")
    location = data.get("location")
    if location not in {l["id"] for l in state["locations"]}:
        raise ValueError("Choose a location first.")
    start, end = clock(data.get("start")), clock(data.get("end"))
    if end == start:
        raise ValueError("Start and end must differ; 24-hour shifts are not supported.")
    need = data.get("need")
    if type(need) is not int or not 0 <= need <= 50:
        raise ValueError("Staffing count must be a whole number between 0 and 50.")
    return dict(
        id=record_id,
        location=location,
        name=text(data.get("name"), "Shift name"),
        start=start,
        end=end,
        role=canonical_role(text(data.get("role"), "Required skill")),
        zone=resolve_zone(
            data.get("zone", ""),
            next(l for l in state["locations"] if l["id"] == location).get("zones", []),
        ),
        task=text(data["task"], "Task", 500) if data.get("task") else "",
        need=need,
    )


def invalidate_drafts(state):
    """After a roster change, keep approved shifts and untouched generated shifts.

    A shift's draft survives only when its positions are unchanged and every
    assigned person is still valid; other unapproved shifts take the current
    positions and must be generated again. Plans with nothing kept are removed.
    """
    plans = {}
    for day, plan in state["plans"].items():
        if not isinstance(plan, dict) or plan.get("status") == "approved":
            plans[day] = plan
            continue
        if not plan.get("shifts"):
            continue
        kept = keep_shifts(state, day, plan)
        if kept is not None:
            plans[day] = kept
    state["plans"] = plans


def row_signature(rows):
    return sorted(
        (r["id"], r["location"], r["role"], r.get("zone", ""), r["need"], r["start"], r["end"])
        for r in rows
    )


def keep_shifts(state, day, plan):
    locked = sa.approved_keys(plan)
    made = sa.generated_keys(plan)
    current = {}
    for row in state["shifts"]:
        current.setdefault(sa.shift_key(row), []).append(row)
    mine = {}
    for row in plan["shifts"]:
        mine.setdefault(sa.shift_key(row), []).append(row)
    owner = sa.slot_groups(plan)
    keep = set()
    for key in made - locked:
        rows = mine.get(key, [])
        if row_signature(rows) != row_signature(current.get(key, [])):
            continue
        assigned = {s: p for s, p in plan["assignments"].items() if owner.get(s) == key}
        try:
            validate_assignments(state["employees"], rows, day, assigned)
        except ValueError:
            continue
        keep.add(key)
    if not locked and not keep:
        return None
    order = list(mine) + [k for k in current if k not in mine]
    shifts = []
    for key in order:
        if key in locked or key in keep:
            shifts.extend(mine.get(key, []))
        else:
            shifts.extend(copy.deepcopy(current.get(key, [])))
    stay = locked | keep
    plan = dict(plan, shifts=shifts)
    plan["assignments"] = {
        s: p for s, p in plan["assignments"].items() if owner.get(s) in stay
    }
    plan["shift_coverage"] = {
        k: v for k, v in plan.get("shift_coverage", {}).items() if k in stay
    }
    if keep and not plan["shift_coverage"].keys() >= keep and plan.get("coverage"):
        # Older plans hold one whole-day coverage; cut it into shift parts.
        parts = sa.split_coverage(dict(plan, shifts=mine_rows(mine)), plan["coverage"], keep)
        plan["shift_coverage"].update(parts)
    plan["employees"] = plan_people(state, plan, plan)
    plan["locations"] = plan_places(state, plan)
    sa.set_generated(plan, stay)
    plan["coverage"] = sa.merge_parts(plan["shift_coverage"], sa.groups(plan))
    plan["coverage_joint"] = False
    sa.refresh_status(plan)
    return plan


def mine_rows(mine):
    return [row for rows in mine.values() for row in rows]


FIELD_NAMES = {"name": "name", "title": "job title", "level": "level", "skills": "skills", "days": "days",
               "start": "start time", "end": "end time", "prefs": "preferred depots", "blocked": "restricted depots",
               "active": "active", "work_phone": "work phone", "email": "email", "breaks": "break windows",
               "off": "unavailable dates", "zone_count": "zones", "depot_type": "depot type", "area": "address",
               "lat": "clock-in area", "radius": "clock-in radius", "need": "people needed", "role": "role", "staffing": "staffing",
               "access_ok": "manager access on sign-up", "all_branches": "all-branches access", "salaried": "fixed salary (no breaks)"}


def changed_fields(old, new):
    """'level L2 → L5, work phone' for the audit log."""
    out = []
    for key, label in FIELD_NAMES.items():
        a, b = old.get(key), new.get(key)
        if a == b or (not a and not b):
            continue
        if key in ("level", "title", "name", "start", "end", "role", "need", "zone_count", "depot_type") and not isinstance(b, (list, dict)):
            out.append(f"{label} {a or '—'} → {b or '—'}")
        elif key == "active":
            out.append("made active" if b else "made inactive")
        else:
            out.append(label)
    return ", ".join(out[:8])


def activity(state, message):
    state["activity"].insert(
        0,
        dict(
            message=message, at=datetime.now(timezone.utc).isoformat(timespec="seconds")
        ),
    )
    del state["activity"][30:]


def change(state, action, data):
    _change(state, action, data)
    if action not in ("company", "task_defaults", "reset"):
        around = data.get("date") if isinstance(data, dict) else None
        refresh_compliance(state, around if isinstance(around, str) else None)


def refresh_compliance(state, around=None):
    """Recheck breaks and hours on schedules that are not fully approved.

    Only days near the changed date (the same and neighbouring workweeks) are
    rechecked; a roster-wide change rechecks days from a week ago onward.
    """
    from datetime import timedelta
    from .compliance import check_day

    try:
        centre = date.fromisoformat(around) if around else None
    except ValueError:
        centre = None
    if centre:
        low, high = (centre - timedelta(days=8)).isoformat(), (centre + timedelta(days=8)).isoformat()
    else:
        low, high = (date.today() - timedelta(days=8)).isoformat(), "9999-12-31"
    for day, plan in state.get("plans", {}).items():
        if (
            low <= day <= high
            and isinstance(plan, dict)
            and plan.get("shifts")
            and plan.get("status") != "approved"
        ):
            plan["compliance"] = check_day(state, day, plan)


def _change(state, action, data):
    if action == "company":
        state["company"] = text(data.get("company"), "Company name")
        zone = data.get("timezone", state.get("timezone", "UTC"))
        if not isinstance(zone, str):
            raise ValueError("Choose a valid timezone.")
        try:
            ZoneInfo(zone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Choose a valid IANA timezone.") from None
        state["timezone"] = zone
        for key, limit in (("industry", 80), ("size", 40)):
            if key in data:
                value = data.get(key) or ""
                if not isinstance(value, str) or len(value.strip()) > limit:
                    raise ValueError(f"Choose a valid company {key}.")
                state.setdefault("profile", {})[key] = value.strip()
        activity(state, "Workspace details updated")
    elif action == "labor_rules":
        from .compliance import DEFAULT_RULES

        rules = data.get("rules")
        if not isinstance(rules, dict):
            raise ValueError("Provide the break and hours rules.")
        clean = {}
        for key, default in DEFAULT_RULES.items():
            if key == "name":
                continue
            value = rules.get(key, default)
            if type(value) not in (int, float) or not 0 <= value <= 24 * 7:
                raise ValueError("Break and hours rules must be numbers.")
            clean[key] = value
        state["labor_rules"] = clean
        activity(state, "Break and hours rules updated")
    elif action == "task_defaults":
        tasks = data.get("tasks")
        if not isinstance(tasks, dict) or len(tasks) > 50:
            raise ValueError("Provide up to 50 role task defaults.")
        normalized = {
            canonical_role(text(role, "Role")): text(task, "Default task", 500)
            for role, task in tasks.items()
        }
        if len(normalized) != len(tasks):
            raise ValueError("Duplicate normalized roles in task defaults.")
        zone_roles = strings(
            data.get("zone_roles", state.get("zone_roles", ["L1", "L2 FDS"])),
            "Automatic zone roles",
        )
        state["zone_roles"] = list(
            dict.fromkeys(canonical_role(role) for role in zone_roles)
        )
        state["task_defaults"] = normalized
        invalidate_drafts(state)
        activity(state, "Default role tasks updated; approved snapshots retained")
    elif action in ("employee", "location", "shift"):
        kind = action + "s" if action != "employee" else "employees"
        records = state[kind]
        old = next((r for r in records if r["id"] == data.get("id")), None)
        if data.get("id") and old is None:
            raise ValueError("This record no longer exists.")
        record_id = old["id"] if old else str(uuid4())
        if action == "employee":
            if not old and len(records) >= EMPLOYEE_LIMIT:
                raise ValueError(f"This edition supports up to {EMPLOYEE_LIMIT:,} employees.")
            result = employee_record(data, state, record_id)
            if old and old.get("external_id"):
                result["external_id"] = old["external_id"]
            elif str(data.get("external_id") or "").strip():
                ref = str(data["external_id"]).strip()
                if len(ref) > 80:
                    raise ValueError("Company ID must be at most 80 characters.")
                if any(str(e.get("external_id", "")).casefold() == ref.casefold() and e["id"] != record_id
                       for e in records):
                    raise ValueError(f"Company ID {ref} already belongs to another employee.")
                result["external_id"] = ref
            if old and old.get("level") and "level" not in data:
                result["level"] = old["level"]
            for key in ("work_phone", "email"):
                if old and old.get(key) and key not in data:
                    result[key] = old[key]
            # Fixed salary: no break schedule. Stored only when set; otherwise L4-L6 count as salaried.
            if isinstance(data.get("salaried"), bool):
                result["salaried"] = data["salaried"]
            elif old and isinstance(old.get("salaried"), bool) and "salaried" not in data:
                result["salaried"] = old["salaried"]
            # Access decided at onboarding: L4-L6 set by an administrator get manager access
            # on sign-up (access_ok); all_branches = HQ leader over every branch's operations.
            # The web layer only lets an administrator send these keys.
            manager = result.get("level") in ("L4", "L5", "L6")
            same_level = bool(old) and old.get("level") == result.get("level")
            for key in ("access_ok", "all_branches"):
                value = data[key] if key in data else (old.get(key) if same_level else False)
                if manager and value is True:
                    result[key] = True
        elif action == "shift":
            if not old and len(records) >= SHIFT_LIMIT:
                raise ValueError(f"This edition supports up to {SHIFT_LIMIT:,} shift templates.")
            result = shift_record(data, state, record_id)
        else:
            name = text(data.get("name"), "Location name")
            if any(
                l["name"].casefold() == name.casefold() and l["id"] != record_id
                for l in records
            ):
                raise ValueError("Location names must be unique.")
            result = dict(
                id=record_id,
                name=name,
                area=str(data.get("area", (old or {}).get("area", "")))[:180],
                color=data.get("color", (old or {}).get("color", "#6475d7")),
                zones=zones_from(
                    data.get("zone_count", len((old or {}).get("zones", []))),
                    data["zone_names"] if "zone_names" in data
                    else (old or {}).get("zones", [])
                    if "staffing" not in data
                    or str(data.get("zone_count")) == str(len((old or {}).get("zones", [])))
                    else [],
                ),
                depot_type=str(
                    data.get("depot_type", (old or {}).get("depot_type", ""))
                ).strip()[:80],
            )
            result.update(geofence_fields(data, old or {}))
            address = data.get("address", (old or {}).get("address", ""))
            if address:
                result["address"] = text(address, "Address", 300)
            if "staffing" in data:
                result["staffing"] = staffing.clean(data["staffing"], result["zones"])
                result["depot_type"] = " + ".join(result["staffing"]["types"])
            elif old and old.get("staffing"):
                result["staffing"] = staffing.clean(old["staffing"], result["zones"])
            result.update(
                zone_layout(
                    result["zones"],
                    data["zone_neighbors"] if "zone_neighbors" in data
                    else staffing.nearest(result["zones"])
                    if result["zones"] != (old or {}).get("zones")
                    and ("staffing" in data or not old)
                    else (old or {}).get("zone_neighbors", {}),
                    old,
                )
            )
            if not re.fullmatch("#[0-9a-fA-F]{6}", result["color"]):
                raise ValueError("Choose a valid location color.")
        if action == "location" and not result.get("staffing") and any(
            s.get("zone") and s["zone"] not in result["zones"]
            for s in state["shifts"]
            if s["location"] == record_id
        ):
            raise ValueError(
                "Remove or edit zone requirements before removing their zones."
            )
        if old:
            records[records.index(old)] = result
        else:
            records.append(result)
        if action == "location":
            staffing.apply(state, result)
        invalidate_drafts(state)
        state["sample"] = False
        label = {"employee": "Employee", "location": "Depot", "shift": "Shift"}[action]
        what = result.get('name', result.get('title', 'Shift'))
        changed = changed_fields(old, result) if old else ""
        activity(state, f"{label} {'updated' if old else 'added'}: {what}{' (' + changed + ')' if changed else ''}")
    elif action == "delete":
        kind = data.get("kind")
        if kind not in ("employees", "locations", "shifts"):
            raise ValueError("Invalid record type.")
        record_id = data.get("id")
        gone = next((r.get("name") or r.get("title") or "" for r in state[kind] if r["id"] == record_id), "")
        if kind == "locations":
            state["shifts"] = [s for s in state["shifts"] if s["location"] != record_id]
            for e in state["employees"]:
                for key in ("prefs", "blocked"):
                    e[key] = [x for x in e[key] if x != record_id]
        state[kind] = [r for r in state[kind] if r["id"] != record_id]
        invalidate_drafts(state)
        label = {"employees": "Employee", "locations": "Depot", "shifts": "Shift"}[kind]
        activity(state, f"{label} removed: {gone or 'record'}; approved schedules retained")
    elif action in ("generate", "needs"):
        work_date = date.fromisoformat(data.get("date", "")).isoformat()
        by = actor(data)
        old = state["plans"].get(work_date)
        if old and old.get("status") == "approved":
            raise ValueError("Reopen the approved schedule before changing it.")
        old = old if old and old.get("shifts") else None
        locked = sa.approved_keys(old) if old else set()
        raw_shifts = (
            data.get("shifts")
            if action == "needs"
            else old["shifts"] if old else state["shifts"]
        )
        if not isinstance(raw_shifts, list) or not raw_shifts:
            raise ValueError(
                "Add at least one location and shift before generating a schedule."
            )
        if len(raw_shifts) > SHIFT_LIMIT:
            raise ValueError(f"Maximum {SHIFT_LIMIT:,} shifts per schedule.")
        kept_rows = [s for s in old["shifts"] if sa.shift_key(s) in locked] if old else []
        shifts = kept_rows + [
            shift_record(s, state, str(s.get("id", "")))
            for s in raw_shifts
            if not isinstance(s, dict)
            or not isinstance(s.get("start"), str)
            or not isinstance(s.get("end"), str)
            or f"{s['start']}-{s['end']}" not in locked
        ]
        if any(not s["id"] for s in shifts) or len({s["id"] for s in shifts}) != len(
            shifts
        ):
            raise ValueError("Shift IDs must be unique.")
        if sum(s["need"] for s in shifts) > POSITION_LIMIT:
            raise ValueError(f"This edition supports up to {POSITION_LIMIT:,} daily positions.")
        for shift in shifts:
            shift["task"] = shift.get("task") or state.get("task_defaults", {}).get(
                shift["role"],
                DEFAULT_TASKS.get(
                    shift["role"], "Perform assigned " + shift["role"] + " duties"
                ),
            )
        plan = dict(
            status="draft",
            shifts=shifts,
            assignments={},
            employees=[],
            locations=[],
            generated=False,
            shift_status=copy.deepcopy(old.get("shift_status", {})) if old else {},
            shift_coverage=copy.deepcopy(old.get("shift_coverage", {})) if old else {},
            changes=list(old.get("changes", [])) if old else [],
            generated_at=dict(old.get("generated_at", {})) if old else {},
            unavailable=list(old.get("unavailable", [])) if old else [],
            partial=list(old.get("partial", [])) if old else [],
        )
        keys = sa.groups(plan)
        open_keys = [k for k in keys if k not in locked]
        requested = data.get("shift")
        if action == "generate" and requested not in (None, "", "all"):
            if requested not in keys:
                raise ValueError("That shift is not part of this day's schedule.")
            if requested in locked:
                raise ValueError("This shift is approved and locked. Reopen it to change it.")
            targets = {requested}
        else:
            targets = set(open_keys)
        if not targets:
            raise ValueError("Every shift of this day is approved. Reopen a shift to change it.")
        positions = {s["key"]: sa.shift_key(s) for s in slots_for(shifts)}
        previous = old.get("assignments", {}) if old else {}
        made = sa.generated_keys(old) if old else set()
        kept = {
            slot: person
            for slot, person in previous.items()
            if slot in positions
            and positions[slot] not in targets
            and (positions[slot] in locked or positions[slot] in made)
        }
        plan["generated_shifts"] = [
            k for k in keys if k not in targets and (k in locked or k in made)
        ]
        for key in list(plan["shift_coverage"]):
            if key in targets or key not in keys:
                plan["shift_coverage"].pop(key)
        if action == "generate":
            history = [
                dict(p, date=d)
                for d, p in state["plans"].items()
                if p["status"] == "approved"
            ]
            taken = set(kept.values())
            fresh = generate(
                [e for e in available(state, work_date, targets) if e["id"] not in taken],
                [s for s in shifts if sa.shift_key(s) in targets],
                work_date,
                history,
                assignment_allowed=adjacent_filter(state, work_date),
                duty_counts=recent_duties(state["plans"], work_date),
            )
            plan["assignments"] = dict(kept, **fresh)
            plan["generated_at"] = {
                k: v
                for k, v in (old or {}).get("generated_at", {}).items()
                if k in keys and k not in targets
            }
            plan["generated_at"].update({k: sa.stamp_now() for k in targets})
            plan["generated_shifts"] = [
                k for k in keys if k in targets or k in plan["generated_shifts"]
            ]
        else:
            plan["assignments"] = kept
        plan["employees"] = plan_people(state, old, plan)
        plan["locations"] = plan_places(state, old)
        sa.set_generated(plan, plan["generated_shifts"])
        state["plans"][work_date] = plan
        if action == "generate":
            recompute(state, plan, work_date, targets)
            filled = sum(1 for s, k in positions.items() if k in targets and s in plan["assignments"])
            wanted = sum(1 for k in positions.values() if k in targets)
            sa.log(
                plan,
                dict(
                    kind="generated",
                    by=by,
                    shift=next(iter(targets)) if len(targets) == 1 else "",
                    note=f"{'Regenerated' if targets & made else 'Generated'}: {filled} of {wanted} positions filled",
                ),
            )
        else:
            plan["coverage"] = sa.merge_parts(plan["shift_coverage"], keys)
        refresh_plan(plan)
        activity(
            state,
            f"{'Schedule generated' if action == 'generate' else 'Daily requirements updated'} for {work_date}",
        )
    elif action == "time_off":
        # Approved vacation / time off: never scheduled, People shows it.
        person = data.get("employee")
        if person not in {e["id"] for e in state["employees"]}:
            raise ValueError("Choose an employee.")
        start = date.fromisoformat(str(data.get("start", ""))).isoformat()
        end = date.fromisoformat(str(data.get("end", "") or start)).isoformat()
        if end < start:
            raise ValueError("The last day must be on or after the first day.")
        if (date.fromisoformat(end) - date.fromisoformat(start)).days > 365:
            raise ValueError("Time off can be at most one year at a time.")
        kind = data.get("kind", "Vacation")
        if kind not in ("Vacation", "Sick", "Personal", "Other"):
            raise ValueError("Choose Vacation, Sick, Personal or Other.")
        note = str(data.get("note", "")).strip()[:200]
        entries = state.setdefault("time_off", [])
        if any(t["employee"] == person and t["start"] <= end and start <= t["end"] for t in entries):
            raise ValueError("This person already has time off in those dates.")
        if len(entries) >= 20000:
            raise ValueError("Too many time-off records.")
        entries.append(dict(id=str(uuid4()), employee=person, start=start, end=end, kind=kind, note=note,
                            by=actor(data), at=datetime.now(timezone.utc).isoformat(timespec="seconds")))
        name = next(e["name"] for e in state["employees"] if e["id"] == person)
        activity(state, f"{kind} approved for {name}: {start} to {end}")
    elif action == "time_off_request":
        # An employee asks for time off from the phone app; an L5 or L6 decides.
        person = data.get("employee")
        if person not in {e["id"] for e in state["employees"]}:
            raise ValueError("Your profile was not found. Ask your lead.")
        start = date.fromisoformat(str(data.get("start", ""))).isoformat()
        end = date.fromisoformat(str(data.get("end", "") or start)).isoformat()
        if end < start:
            raise ValueError("The last day must be on or after the first day.")
        if (date.fromisoformat(end) - date.fromisoformat(start)).days > 365:
            raise ValueError("Time off can be at most one year at a time.")
        kind = data.get("kind", "Vacation")
        if kind not in ("Vacation", "Sick", "Personal", "Other"):
            raise ValueError("Choose Vacation, Sick, Personal or Other.")
        requests = state.setdefault("time_off_requests", [])
        if any(t["employee"] == person and t["start"] <= end and start <= t["end"] for t in state.get("time_off", [])):
            raise ValueError("You already have approved time off in those dates.")
        if any(r["employee"] == person and r["status"] == "pending" and r["start"] <= end and start <= r["end"] for r in requests):
            raise ValueError("You already asked for time off in those dates.")
        if sum(r["employee"] == person and r["status"] == "pending" for r in requests) >= 10:
            raise ValueError("You have 10 requests waiting. Wait for a decision first.")
        if len(requests) >= 20000:
            del requests[: len(requests) - 19999]
        requests.append(dict(id=str(uuid4()), employee=person, start=start, end=end, kind=kind,
                             note=str(data.get("note", "")).strip()[:200], status="pending",
                             at=datetime.now(timezone.utc).isoformat(timespec="seconds")))
        name = next(e["name"] for e in state["employees"] if e["id"] == person)
        activity(state, f"{name} requested {kind.lower()} time off: {start} to {end}")
    elif action == "time_off_cancel":
        found = next((r for r in state.get("time_off_requests", []) if r["id"] == data.get("id")), None)
        if not found or found["employee"] != data.get("employee") or found["status"] != "pending":
            raise ValueError("This request can no longer be cancelled.")
        found.update(status="cancelled", decided_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    elif action == "time_off_decide":
        found = next((r for r in state.get("time_off_requests", []) if r["id"] == data.get("id")), None)
        if not found or found["status"] != "pending":
            raise ValueError("This request was already decided or cancelled.")
        decision = data.get("decision")
        if decision not in ("approve", "decline"):
            raise ValueError("Choose approve or decline.")
        if decision == "approve":
            change(state, "time_off", dict(employee=found["employee"], start=found["start"], end=found["end"],
                                           kind=found["kind"], note=found.get("note", ""), _by=data.get("_by")))
        found.update(status="approved" if decision == "approve" else "declined", by=actor(data),
                     reply=str(data.get("reply", "")).strip()[:200],
                     decided_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        if decision == "decline":
            name = next((e["name"] for e in state["employees"] if e["id"] == found["employee"]), "Employee")
            activity(state, f"Time off declined for {name}: {found['start']} to {found['end']}")
    elif action == "time_off_remove":
        entries = state.get("time_off", [])
        found = next((t for t in entries if t["id"] == data.get("id")), None)
        if not found:
            raise ValueError("This time off no longer exists.")
        entries.remove(found)
        activity(state, f"Time off removed ({found['start']} to {found['end']}) by {actor(data)}")
    elif action == "mission":
        # The work a lead gives one employee for the day, shown in their staff app.
        work_date = date.fromisoformat(data.get("date", "")).isoformat()
        plan = state["plans"].get(work_date)
        person = data.get("employee")
        if not plan or person not in set(plan.get("assignments", {}).values()) | {
            b["employee"] for b in (plan.get("coverage") or {}).get("blocks", []) if b.get("kind") == "relief"
        }:
            raise ValueError("Choose an employee who works this day.")
        note = str(data.get("text") or "").strip()
        if len(note) > 500:
            raise ValueError("Keep the work note under 500 characters.")
        missions = plan.setdefault("missions", {})
        before = missions.get(person, "")
        if note:
            missions[person] = note
        else:
            missions.pop(person, None)
        if note != before:
            names = {e["id"]: e["name"] for e in plan.get("employees", []) + state["employees"]}
            sa.log(plan, dict(kind="mission", by=actor(data), employee=person, name=names.get(person, person),
                              shift="", note=note or "Work note cleared"))
            activity(state, f"Work note for {names.get(person, person)} on {work_date}: {note[:120] if note else 'cleared'}")
    elif action == "absence":
        work_date = date.fromisoformat(data.get("date", "")).isoformat()
        plan = state["plans"].get(work_date)
        if not plan or not plan.get("generated"):
            raise ValueError("Generate a schedule before recording an absence.")
        if plan["status"] == "approved":
            raise ValueError(
                "Approved schedules are locked. Reopen and regenerate before recording an absence."
            )
        slot, person_id, replacement = (
            data.get("slot"),
            data.get("employee"),
            data.get("replacement"),
        )
        if (
            not isinstance(slot, str)
            or not isinstance(person_id, str)
            or plan["assignments"].get(slot) != person_id
        ):
            raise ValueError(
                "This employee is no longer assigned to that position. Refresh and try again."
            )
        owner = sa.slot_groups(plan)
        if sa.is_approved(plan, owner.get(slot)):
            raise ValueError("This shift is approved and locked. Reopen it to change it.")
        if replacement is not None and not isinstance(replacement, str):
            raise ValueError("Choose a valid replacement or leave the position open.")
        kind = data.get("kind") or "callout"
        if kind not in ("callout", "late", "left"):
            raise ValueError("Choose called out, running late or left early.")
        if kind != "callout":
            live_change(state, plan, work_date, slot, person_id, kind, data, replacement)
            return
        index = next(
            (i for i, e in enumerate(state["employees"]) if e["id"] == person_id), None
        )
        if index is None:
            raise ValueError("Employee no longer exists.")
        people = copy.deepcopy(state["employees"])
        if work_date not in people[index].get("off", []):
            people[index].setdefault("off", []).append(work_date)
        before = dict(plan["assignments"])
        assignments = dict(plan["assignments"])
        assignments.pop(slot)
        if replacement:
            assignments[slot] = replacement
        check_open_shifts(state, plan, work_date, assignments, people)
        state["employees"] = people
        plan["assignments"] = assignments
        plan["employees"] = plan_people(state, plan, plan)
        affected = {owner[slot]} | {
            owner[s] for s, p in before.items() if p == replacement and s in owner
        }
        recompute(state, plan, work_date, affected, depots_of(plan, [slot], before, replacement))
        sa.log_moves(state, plan, before, assignments, actor(data), "Called out")
        activity(
            state,
            f"Absence recorded for {work_date}; "
            + ("replacement assigned" if replacement else "position left open"),
        )
    elif action in ("assign", "approve", "reopen"):
        work_date = date.fromisoformat(data.get("date", "")).isoformat()
        plan = state["plans"].get(work_date)
        if not plan:
            raise ValueError("Generate a schedule first.")
        by = actor(data)
        requested = data.get("shift")
        requested = None if requested in (None, "", "all") else requested
        keys = sa.groups(plan)
        if requested is not None and requested not in keys:
            raise ValueError("That shift is not part of this day's schedule.")
        if action == "reopen":
            if requested is not None:
                if not sa.is_approved(plan, requested):
                    raise ValueError("Only an approved shift can be reopened.")
                sa.approvals(plan).pop(requested)
                owner = sa.slot_groups(plan)
                plan["assignments"] = {
                    s: p for s, p in plan["assignments"].items() if owner.get(s) != requested
                }
                plan.setdefault("shift_coverage", {}).pop(requested, None)
                sa.set_generated(plan, sa.generated_keys(plan) - {requested})
                plan["coverage"] = sa.merge_parts(plan["shift_coverage"], keys)
                refresh_plan(plan)
                sa.log(plan, dict(kind="reopened", by=by, shift=requested, note="Shift reopened; regenerate it"))
                activity(state, f"Shift {requested} reopened for {work_date}; regenerate assignments")
                return
            # Retain snapshot staffing while revalidating against the current roster.
            if plan["status"] != "approved" and not sa.approved_keys(plan):
                raise ValueError("Only an approved schedule can be reopened.")
            valid_locations = {l["id"] for l in state["locations"]}
            plan["shifts"] = [
                s for s in plan["shifts"] if s["location"] in valid_locations
            ]
            if not plan["shifts"]:
                plan["shifts"] = state["shifts"].copy()
            plan["status"] = "draft"
            plan["employees"] = state["employees"].copy()
            plan["locations"] = state["locations"].copy()
            plan["assignments"] = {}
            plan.pop("coverage", None)
            plan.pop("approved_at", None)
            plan["generated"] = False
            plan["generated_shifts"] = []
            plan["shift_status"] = {}
            plan["shift_coverage"] = {}
            sa.log(plan, dict(kind="reopened", by=by, shift="", note="Whole day reopened; regenerate it"))
            activity(
                state, f"Schedule reopened for {work_date}; regenerate assignments"
            )
            return
        if plan["status"] == "approved":
            raise ValueError("Approved schedules are locked. Reopen to edit.")
        if action == "assign":
            owner = sa.slot_groups(plan)
            slot = data.get("slot")
            if not isinstance(slot, str) or slot not in owner:
                raise ValueError("Choose a valid position.")
            if sa.is_approved(plan, owner[slot]):
                raise ValueError("This shift is approved and locked. Reopen it to change it.")
            before = dict(plan["assignments"])
            assignments = dict(plan["assignments"])
            person = data.get("employee")
            if person:
                elsewhere = [s for s, p in assignments.items() if p == person and s != slot]
                if any(sa.is_approved(plan, owner.get(s)) for s in elsewhere):
                    raise ValueError("This employee works an approved shift today.")
                # Assigning someone who already has a position moves them; the
                # old position becomes open and the move is logged.
                for s in elsewhere:
                    assignments.pop(s)
                assignments[slot] = person
            else:
                assignments.pop(slot, None)
            check_open_shifts(state, plan, work_date, assignments, state["employees"])
            plan["assignments"] = assignments
            affected = {owner[slot]} | {
                owner[s] for s, p in before.items() if p == person and s in owner
            }
            sa.set_generated(plan, sa.generated_keys(plan) | affected)
            recompute(state, plan, work_date, affected, depots_of(plan, [slot], before, person))
            logged = len(plan.get("changes", []))
            sa.log_moves(state, plan, before, assignments, by)
            where = lambda p: f"{p['location']} {p['zone'] or p['role']}" if p else "open"
            for c in plan.get("changes", [])[logged:]:
                activity(state, f"{c['name']} {c['kind']} on {work_date}: {where(c.get('source'))} → {where(c.get('target'))}")
        else:
            open_keys = [k for k in keys if not sa.is_approved(plan, k)]
            targets = [requested] if requested is not None else open_keys
            if requested is not None and sa.is_approved(plan, requested):
                raise ValueError("This shift is already approved.")
            if not targets:
                raise ValueError("Every shift of this day is already approved.")
            made = sa.generated_keys(plan)
            if not plan.get("generated") or any(k not in made for k in targets):
                raise ValueError("Generate assignments before approving.")
            if type(data.get("accept_gaps", False)) is not bool:
                raise ValueError("Gap acceptance must be true or false.")
            approve_shifts(state, plan, work_date, targets, by, data.get("accept_gaps"))
            activity(
                state,
                f"Schedule approved for {work_date}"
                if plan["status"] == "approved"
                else f"Shift {', '.join(targets)} approved for {work_date}",
            )
    elif action == "import_batch":
        from .imports import prepare_import, fingerprint

        if (
            type(data.get("preview_version")) is not int
            or data["preview_version"] != state["version"]
        ):
            raise ValueError(
                "The import preview is out of date. Preview these files again before saving."
            )
        if not isinstance(data.get("fingerprint"), str) or data[
            "fingerprint"
        ] != fingerprint(data.get("files"), state["version"]):
            raise ValueError(
                "The selected files changed. Preview these files again before saving."
            )
        imported, summary = prepare_import(state, data.get("files"))
        imported["sample"] = False
        roster = data.get("roster")
        if roster is not None:
            if not isinstance(roster, dict):
                raise ValueError("Choose the day and shift for this list.")
            day = date.fromisoformat(str(roster.get("date", ""))).isoformat()
            key = str(roster.get("shift", ""))
            if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d-(?:[01]\d|2[0-3]):[0-5]\d", key):
                raise ValueError("Choose the shift for this list.")
            summary["roster"] = len(set_roster(imported, day, key, data.get("files")))
        invalidate_drafts(imported)
        activity(
            imported,
            (f"Daily roster upload: {summary['employees_added']} employees, {summary['locations_added']} locations, {summary['shifts_added']} shifts now current" if summary.get('replace') else f"CSV batch imported: {summary['employees_added']} employees, {summary['locations_added']} locations, {summary['shifts_added']} shifts"),
        )
        state.clear()
        state.update(imported)
    elif action == "import":
        # Preserve the old API shape, using the same validator as CSV batches.
        from .imports import prepare_import

        imported, summary = prepare_import(
            state,
            [
                {
                    "name": "employees.csv",
                    "kind": "employees",
                    "content": data.get("csv"),
                }
            ],
        )
        imported["sample"] = False
        invalidate_drafts(imported)
        activity(imported, f"{summary['employees_added']} employees imported from CSV")
        state.clear()
        state.update(imported)
    elif action == "reset":
        if type(data.get("sample", False)) is not bool:
            raise ValueError("Sample selection must be true or false.")
        fresh = (
            workspace()
            if data.get("sample")
            else dict(
                company=text(data.get("company"), "Company name"),
                sample=False,
                locations=[],
                employees=[],
                shifts=[],
                plans={},
                activity=[],
            )
        )
        fresh["version"] = state["version"]
        state.clear()
        state.update(fresh)
    else:
        raise ValueError("Unknown action.")


def on_vacation(state, employee_id, day):
    """Approved time off (vacation) covering this date."""
    return next(
        (t for t in state.get("time_off", []) if t["employee"] == employee_id and t["start"] <= day <= t["end"]),
        None,
    )


def available(state, work_date, targets):
    """People who may be scheduled for these shifts on this date.

    People is the permanent company record. A shift's daily upload is that
    day's list for the shift: only those people are scheduled for it. Shifts
    without an uploaded list use everyone. Nobody on approved vacation is used.
    """
    rosters = state.get("rosters", {}).get(work_date, {})
    allowed = None
    if targets and all(k in rosters for k in targets):
        allowed = {i for k in targets for i in rosters[k]}
    return [
        e for e in state["employees"]
        if (allowed is None or e["id"] in allowed) and not on_vacation(state, e["id"], work_date)
    ]


def set_roster(state, work_date, key, files):
    """Remember who is on this day's list for one shift (from its upload)."""
    from .imports import parse_file

    refs, names = set(), set()
    for f in files:
        if isinstance(f, dict) and f.get("kind") == "employees":
            for _, row in parse_file(f):
                if row.get("employee_id"):
                    refs.add(row["employee_id"].strip().casefold())
                else:
                    names.add(row.get("name", "").strip().casefold())
    ids = sorted(
        e["id"] for e in state["employees"]
        if (e.get("external_id") or "").casefold() in refs
        or (not e.get("external_id") and e["name"].casefold() in names)
    )
    rosters = state.setdefault("rosters", {})
    rosters.setdefault(work_date, {})[key] = ids
    for old in sorted(rosters)[:-90]:  # keep about three months
        rosters.pop(old)
    return ids


def adjacent_busy(state, work_date):
    """Reserve neighboring roster dates, including overnight tails and relief."""
    from .time_windows import window

    result = {}
    current = date.fromisoformat(work_date)
    for day, plan in state["plans"].items():
        delta = (date.fromisoformat(day) - current).days
        if delta == 0 or abs(delta) > 1 or not plan.get("generated"):
            continue
        positions = {s["key"]: s for s in slots_for(plan["shifts"])}
        for key, identity in plan.get("assignments", {}).items():
            if key in positions:
                a, b = window(positions[key])
                result.setdefault(identity, []).append(
                    (a + delta * 1440, b + delta * 1440)
                )
        for block in plan.get("coverage", {}).get("blocks", []):
            a, b = window(block)
            result.setdefault(block["employee"], []).append(
                (a + delta * 1440, b + delta * 1440)
            )
    return result


def adjacent_filter(state, work_date):
    """conflicts_adjacent for many pairs, computing the busy map once."""
    from .time_windows import overlaps, window

    busy = adjacent_busy(state, work_date)

    def allowed(person, slot):
        periods = busy.get(person["id"])
        if not periods:
            return True
        a, b = window(slot)
        return not any(overlaps(a, b, x, y) for x, y in periods)

    return allowed


def conflicts_adjacent(state, work_date, identity, slot):
    from .time_windows import overlaps, window

    a, b = window(slot)
    return any(
        overlaps(a, b, x, y)
        for x, y in adjacent_busy(state, work_date).get(identity, [])
    )


def validate_adjacent(state, work_date, shifts, assignments):
    positions = {s["key"]: s for s in slots_for(shifts)}
    for key, identity in assignments.items():
        if key in positions and conflicts_adjacent(
            state, work_date, identity, positions[key]
        ):
            raise ValueError(
                "Employee already works an overlapping shift on the neighboring roster date."
            )


def actor(data):
    name = data.get("_by")
    return name if isinstance(name, str) and name.strip() else "Manager"


def plan_people(state, old, plan):
    """Current roster plus anyone still assigned in a locked shift who left it."""
    people = copy.deepcopy(state["employees"])
    known = {e["id"] for e in people}
    used = set(plan.get("assignments", {}).values())
    for person in (old or {}).get("employees", []):
        if person["id"] in used and person["id"] not in known:
            people.append(person)
            known.add(person["id"])
    return people


def plan_places(state, old):
    places = copy.deepcopy(state["locations"])
    known = {l["id"] for l in places}
    for place in (old or {}).get("locations", []):
        if place["id"] not in known:
            places.append(place)
    return places


def refresh_plan(plan):
    sa.refresh_status(plan)


def check_open_shifts(state, plan, work_date, assignments, people):
    """Validate the editable (unapproved) shifts of a plan."""
    owner = sa.slot_groups(plan)
    locked = sa.approved_keys(plan)
    rows = [s for s in plan["shifts"] if sa.shift_key(s) not in locked]
    live = {s: p for s, p in assignments.items() if owner.get(s) not in locked}
    validate_adjacent(state, work_date, rows, live)
    validate_assignments(people, rows, work_date, live)
    fixed = {p for s, p in assignments.items() if owner.get(s) in locked}
    if fixed & set(live.values()):
        raise ValueError("This employee works an approved shift today.")


def recompute(state, plan, work_date, targets, depots=None):
    """Recompute breaks and relief for some shifts; other shifts keep theirs.

    With `depots`, only those depots of the target shifts are re-planned (a
    live edit); relief never crosses depots, so the others are unchanged.
    """
    from .automatic_breaks import uses_automatic, build

    keys = sa.groups(plan)
    targets = {k for k in targets if k in keys and not sa.is_approved(plan, k)}
    parts = plan.setdefault("shift_coverage", {})
    rows = [s for s in plan["shifts"] if sa.shift_key(s) in targets]
    if (
        targets
        and depots
        and all(k in parts for k in targets)
        and (uses_automatic(rows) or plan_busy(state, plan, work_date))
    ):
        taken, frozen_busy = sa.frozen_context(plan, targets)
        busy = plan_busy(state, plan, work_date)
        for person, periods in frozen_busy.items():
            busy.setdefault(person, []).extend(periods)
        owner = sa.slot_groups(plan)
        base = {s: p for s, p in plan["assignments"].items() if owner.get(s) in targets}
        fresh = build(
            [e for e in available(state, work_date, targets) if e["id"] not in taken],
            rows, work_date, base, state["locations"], busy, only=set(depots),
        )
        local_people = {p for ids in fresh.pop("people_by_depot").values() for p in ids}
        new_parts = sa.split_coverage(plan, fresh, targets)
        for key in targets:
            old = parts[key]
            merged = dict(old)
            for name in ("blocks", "gaps"):
                merged[name] = [r for r in old.get(name, []) if r.get("location") not in depots] + new_parts[key][name]
            for name in ("breaks", "warnings"):
                merged[name] = [r for r in old.get(name, []) if r.get("employee") not in local_people] + new_parts[key][name]
            parts[key] = merged
        plan["coverage_joint"] = False
        plan["coverage"] = sa.merge_parts(parts, keys)
        return
    if targets:
        taken, frozen_busy = sa.frozen_context(plan, targets)
        busy = plan_busy(state, plan, work_date)
        for person, periods in frozen_busy.items():
            busy.setdefault(person, []).extend(periods)
        owner = sa.slot_groups(plan)
        base = {s: p for s, p in plan["assignments"].items() if owner.get(s) in targets}
        coverage = coverage_plan(
            [e for e in available(state, work_date, targets) if e["id"] not in taken],
            rows,
            work_date,
            base,
            state["locations"],
            busy,
        )
        parts.update(sa.split_coverage(plan, coverage, targets))
        joint = targets == set(keys) and not taken
        plan["coverage_joint"] = joint
        if joint:
            plan["coverage"] = coverage
            return
    plan["coverage"] = sa.merge_parts(parts, keys)


def approve_shifts(state, plan, work_date, targets, by, accept_gaps, when=None, auto=False):
    owner = sa.slot_groups(plan)
    keys = sa.groups(plan)
    whole = set(targets) == set(keys) and not sa.approved_keys(plan)
    if not auto:
        if whole and plan.get("coverage_joint", True):
            validate_adjacent(state, work_date, plan["shifts"], plan["assignments"])
            validate_assignments(
                state["employees"], plan["shifts"], work_date, plan["assignments"]
            )
            coverage = coverage_plan(
                state["employees"],
                plan["shifts"],
                work_date,
                plan["assignments"],
                state["locations"],
                plan_busy(state, plan, work_date),
            )
            validate_coverage(
                coverage,
                state["employees"],
                plan["shifts"],
                work_date,
                state["locations"],
                plan["assignments"],
                plan_busy(state, plan, work_date),
            )
            plan["coverage"] = coverage
            plan["shift_coverage"] = sa.split_coverage(plan, coverage, keys)
        else:
            check_open_shifts(state, plan, work_date, plan["assignments"], state["employees"])
        parts = plan.get("shift_coverage", {})
        warnings = [w for k in targets for w in parts.get(k, {}).get("warnings", [])]
        if any("could not be scheduled" in w["message"] for w in warnings):
            raise ValueError(
                "Required breaks could not be scheduled. Adjust staffing or shift requirements before approval."
            )
    parts = plan.get("shift_coverage", {})
    missing = {
        k: sum(1 for s, g in owner.items() if g == k and s not in plan["assignments"])
        for k in targets
    }
    gaps = {k: len(parts.get(k, {}).get("gaps", [])) for k in targets}
    if not auto and sum(missing.values()) and not accept_gaps:
        raise ValueError(
            f"{sum(missing.values())} positions remain open. Explicitly accept these gaps before approval."
        )
    if not auto and sum(gaps.values()) and not accept_gaps:
        raise ValueError(
            f"{sum(gaps.values())} timed coverage gaps remain, including breaks. Explicitly accept these gaps before approval."
        )
    when = when or sa.stamp_now()
    plan["employees"] = plan_people(state, plan, plan)
    plan["locations"] = plan_places(state, plan)
    for key in targets:
        sa.approvals(plan)[key] = dict(
            status="approved",
            approved_at=when,
            by=by,
            automatic=auto,
            open_positions=missing[key],
            gaps=gaps[key],
        )
        sa.log(
            plan,
            dict(
                at=when,
                kind="approved",
                by=by,
                shift=key,
                note=("Approved automatically at the end of the shift" if auto else "Approved")
                + (f"; {missing[key]} open positions" if missing[key] else "")
                + (f"; {gaps[key]} coverage gaps" if gaps[key] else ""),
            ),
        )
    from .compliance import check_day

    plan["compliance"] = check_day(state, work_date, plan)
    refresh_plan(plan)
    state.setdefault("_revisions", []).append(work_date)


def auto_approve(state, now=None):
    """Approve every generated shift whose end time has passed."""
    due = sa.due_shifts(state, now)
    for day, key in due:
        plan = state["plans"][day]
        if sa.is_approved(plan, key):
            continue
        approve_shifts(
            state,
            plan,
            day,
            [key],
            sa.AUTO_BY,
            True,
            when=sa.shift_end(state, day, key).isoformat(timespec="seconds"),
            auto=True,
        )
        activity(state, f"Shift {key} approved automatically for {day}")
    return bool(due)


def plan_busy(state, plan, work_date):
    """Neighbouring-day work plus late arrivals and early departures this day."""
    busy = adjacent_busy(state, work_date)
    for item in plan.get("unavailable", []):
        busy.setdefault(item["employee"], []).append(
            (item["start_minute"], item["end_minute"])
        )
    return busy


def live_change(state, plan, work_date, slot, person, kind, data, replacement):
    """Running late or leaving early during a shift; breaks and relief follow."""
    from .time_windows import window, minute, clock_at

    positions = {s["key"]: s for s in slots_for(plan["shifts"])}
    row = positions[slot]
    a, b = window(row)
    value = data.get("time")
    if not isinstance(value, str) or not re.fullmatch(r"\d{2}:\d{2}", value):
        raise ValueError("Enter the time as HH:MM.")
    at = minute(clock(value)) + (a // 1440) * 1440
    if at < a:
        at += 1440
    if not a < at < b:
        raise ValueError("Choose a time during the shift.")
    owner = sa.slot_groups(plan)
    before = dict(plan["assignments"])
    names = {e["id"]: e["name"] for e in state["employees"]}
    when = clock_label(at)
    if kind == "late":
        plan.setdefault("unavailable", []).append(
            dict(employee=person, slot=slot, kind="late", start_minute=a, end_minute=at)
        )
        note = f"Running late, arriving {when}"
        affected = {owner[slot]}
    else:
        if replacement:
            assignments = dict(plan["assignments"])
            assignments[slot] = replacement
            check_open_shifts(state, plan, work_date, assignments, state["employees"])
            plan["assignments"] = assignments
            plan.setdefault("partial", []).append(
                dict(employee=person, slot=slot, start=row["start"], end=clock_at(at))
            )
            plan["employees"] = plan_people(state, plan, plan)
        else:
            plan.setdefault("unavailable", []).append(
                dict(employee=person, slot=slot, kind="left", start_minute=at, end_minute=b)
            )
        note = f"Left early at {when}"
        affected = {owner[slot]} | {
            owner[s] for s, p in before.items() if p == replacement and s in owner
        }
    recompute(state, plan, work_date, affected, depots_of(plan, [slot], before, replacement))
    by = actor(data)
    sa.log(
        plan,
        dict(
            kind=kind,
            by=by,
            employee=person,
            name=names.get(person, person),
            shift=owner[slot],
            source=sa.place(state, plan, slot),
            target=None,
            note=note,
        ),
    )
    if replacement:
        sa.log_moves(
            state,
            plan,
            {s: p for s, p in before.items() if s != slot},
            plan["assignments"],
            by,
            f"Covering for {names.get(person, person)} from {when}",
        )
    activity(state, f"{names.get(person, person)}: {note.lower()} ({work_date})")


def clock_label(value):
    hour, minute_ = value % 1440 // 60, value % 60
    suffix = "am" if hour < 12 else "pm"
    return f"{hour % 12 or 12}:{minute_:02d}{suffix}"


def depots_of(plan, slots, before, person=None):
    """Depots touched by an edit: the edited positions and where the person was."""
    rows = {s["key"]: s for s in slots_for(plan["shifts"])}
    touched = [s for s in slots if s in rows]
    if person:
        touched += [s for s, p in before.items() if p == person and s in rows]
    return {rows[s]["location"] for s in touched}
