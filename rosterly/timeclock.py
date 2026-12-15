"""Staff time clock: assignments, geofenced punches, flags, time cards, reminders.

Punches live in their own SQLite tables beside the workspace so thousands of
phones can clock in without rewriting the schedule. Every time is server time.
Minutes are counted from midnight of the plan's work date (so an overnight
shift ends after 1440), the same way the schedule counts them.
"""

import json
import math
from datetime import date, datetime, time, timedelta, timezone

from .scheduler import slots_for
from .shift_approval import shift_key, zone_of
from .time_windows import salaried

KINDS = ("in", "break_start", "break_end", "out")
KIND_LABEL = {"in": "Clock in", "break_start": "Break start", "break_end": "Break end", "out": "Clock out"}
NEXT = {None: ("in",), "out": ("in",), "in": ("break_start", "out"),
        "break_start": ("break_end",), "break_end": ("break_start", "out")}
DEFAULT_RADIUS = 150
REMIND_BEFORE = 2  # minutes
SCHEMA = """
CREATE TABLE IF NOT EXISTS punches(id INTEGER PRIMARY KEY AUTOINCREMENT,employee TEXT NOT NULL,work_date TEXT NOT NULL,
  kind TEXT NOT NULL,at TEXT NOT NULL,lat REAL,lon REAL,accuracy REAL,distance REAL,location TEXT,
  source TEXT NOT NULL,by TEXT NOT NULL,reason TEXT,created TEXT NOT NULL,voided_at TEXT,voided_by TEXT,void_reason TEXT);
CREATE INDEX IF NOT EXISTS punches_day ON punches(work_date,employee);
CREATE INDEX IF NOT EXISTS punches_employee ON punches(employee,at);
CREATE TABLE IF NOT EXISTS timecard_edits(id INTEGER PRIMARY KEY AUTOINCREMENT,at TEXT NOT NULL,by TEXT NOT NULL,
  employee TEXT NOT NULL,work_date TEXT NOT NULL,change TEXT NOT NULL,reason TEXT NOT NULL,before TEXT,after TEXT);
CREATE INDEX IF NOT EXISTS timecard_edits_day ON timecard_edits(work_date,employee);
CREATE TABLE IF NOT EXISTS flag_reviews(key TEXT PRIMARY KEY,work_date TEXT NOT NULL,by TEXT NOT NULL,at TEXT NOT NULL,note TEXT);
CREATE TABLE IF NOT EXISTS push_subscriptions(endpoint TEXT PRIMARY KEY,user_id TEXT NOT NULL,employee TEXT NOT NULL,
  keys TEXT NOT NULL,created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reminders_sent(key TEXT PRIMARY KEY,at TEXT NOT NULL);
"""


def ensure(store):
    with store.connect() as db:
        db.executescript(SCHEMA)


def utc_now():
    return datetime.now(timezone.utc)


def iso(moment):
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def settings(state):
    raw = state.get("timeclock") or {}
    grace = raw.get("grace", 5)
    return dict(grace=grace if isinstance(grace, int) and 0 <= grace <= 60 else 5)


# Time conversion -------------------------------------------------------------

def moment(state, work_date, minute):
    """Aware UTC datetime for a minute counted from the work date's midnight."""
    local = datetime.combine(date.fromisoformat(work_date), time()) + timedelta(minutes=minute)
    return local.replace(tzinfo=zone_of(state)).astimezone(timezone.utc)


def minute_of(state, work_date, when):
    if isinstance(when, str):
        when = datetime.fromisoformat(when)
    local = when.astimezone(zone_of(state)).replace(tzinfo=None)
    return (local - datetime.combine(date.fromisoformat(work_date), time())).total_seconds() / 60


def local_today(state, now=None):
    return (now or utc_now()).astimezone(zone_of(state)).date()


def clock(minute):
    minute = int(round(minute)) % 1440
    hour, rest = divmod(minute, 60)
    return f"{hour % 12 or 12}:{rest:02d}{'am' if hour < 12 else 'pm'}"


def window(row):
    def m(value):
        hour, minute = (int(x) for x in value.split(":"))
        return hour * 60 + minute
    start = row.get("start_minute", m(row["start"]) + 1440 * row.get("start_day", 0))
    end = row.get("end_minute", m(row["end"]) + 1440 * row.get("end_day", 0))
    if end <= start:
        end += 1440
    return start, end


# Geofence --------------------------------------------------------------------

def distance_m(lat1, lon1, lat2, lon2):
    radius = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.asin(min(1, math.sqrt(a)))


def geofence(location):
    lat, lon = (location or {}).get("lat"), (location or {}).get("lon")
    if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
        return None
    radius = location.get("radius") or DEFAULT_RADIUS
    return dict(lat=lat, lon=lon, radius=radius)


def coordinates(data):
    try:
        lat, lon = float(data.get("lat")), float(data.get("lon"))
        accuracy = float(data.get("accuracy") or 0)
    except (TypeError, ValueError):
        raise ValueError("Turn on location for Rosterly so it can confirm you are at your depot.") from None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or not 0 <= accuracy <= 100_000:
        raise ValueError("Your phone sent an invalid location. Try again.")
    return lat, lon, accuracy


def check_place(location, lat, lon, accuracy):
    """Return the distance if the phone is inside the depot area, else raise."""
    fence = geofence(location)
    name = (location or {}).get("name", "your depot")
    if not fence:
        raise ValueError(f"The clock-in area for {name} is not set up yet. Ask your lead to set it.")
    gap = distance_m(lat, lon, fence["lat"], fence["lon"])
    if accuracy > max(100, fence["radius"]):
        raise ValueError(
            f"Your phone's location is not precise enough ({round(accuracy)} m). Step outside or turn on precise location, then try again."
        )
    if gap > fence["radius"]:
        far = f"{gap / 1000:.1f} km" if gap >= 1000 else f"{round(gap)} m"
        raise ValueError(f"You are {far} from {name}. Clock in and out inside the depot area.")
    return gap


# Assignments -----------------------------------------------------------------

def employee_by_ref(state, ref):
    ref = str(ref or "").strip().casefold()
    if not ref:
        return None
    return next((e for e in state.get("employees", []) if str(e.get("external_id", "")).casefold() == ref), None)


def derived_level(employee):
    level = str(employee.get("level", "")).upper()
    if level in ("L1", "L2", "L3", "L4", "L5", "L6"):
        return level
    skills = set(employee.get("skills", [])) | {employee.get("title", "")}
    if skills & {"L1", "Tech Runner", "Vehicle Cleaner"} or any(str(s).startswith("L1") for s in skills):
        return "L1"
    if any(str(s).startswith("L2") for s in skills):
        return "L2"
    return "L3"


def work_for(state, employee_id, work_date):
    """This employee's shift on one work date: place, zone, work, breaks, relief."""
    plan = state.get("plans", {}).get(work_date)
    if not isinstance(plan, dict) or not plan.get("shifts"):
        return None
    people = {e["id"]: e for e in state.get("employees", []) + plan.get("employees", [])}
    locations = {l["id"]: l for l in plan.get("locations", [])}
    locations.update({l["id"]: l for l in state.get("locations", [])})  # live geofence settings
    assignments = plan.get("assignments", {})
    coverage = plan.get("coverage") or {}
    slot = next((s for s in slots_for(plan["shifts"]) if assignments.get(s["key"]) == employee_id), None)
    relief = [b for b in coverage.get("blocks", []) if b.get("kind") == "relief" and b.get("employee") == employee_id]
    breaks = sorted((b for b in coverage.get("breaks", []) if b.get("employee") == employee_id), key=lambda b: window(b)[0])
    if slot:
        start, end = window(slot)
        location_id, zone, role, task = slot["location"], slot.get("zone", ""), slot["role"], slot.get("task", "")
        key = shift_key(slot)
    elif relief:
        person = people.get(employee_id, {})
        start, end = window(person) if person.get("start") else (window(relief[0])[0], window(relief[-1])[1])
        location_id, zone, role, task = relief[0]["location"], "", person.get("title", "Standby"), "Standby: cover breaks"
        key = f"{person.get('start', '')}-{person.get('end', '')}"
    else:
        return None
    zone_names = {}
    for s in slots_for(plan["shifts"]):
        if assignments.get(s["key"]):
            zone_names[assignments[s["key"]]] = s.get("zone") or s["role"]
    name = lambda pid: people.get(pid, {}).get("name", "Unknown")
    location = locations.get(location_id, {})
    return dict(
        work_date=work_date,
        shift=key,
        start_minute=start,
        end_minute=end,
        start=clock(start),
        end=clock(end),
        starts_at=iso(moment(state, work_date, start)),
        ends_at=iso(moment(state, work_date, end)),
        location=location_id,
        location_name=location.get("name", "Depot"),
        geofence=geofence(location),
        zone=zone or "Depot-wide",
        role=role,
        title=people.get(employee_id, {}).get("title", role),
        task=task,
        mission=(plan.get("missions") or {}).get(employee_id, ""),
        approved=plan.get("status") == "approved" or (plan.get("shift_status", {}).get(key, {}).get("status") == "approved"),
        breaks=[
            dict(
                label=b.get("label") or "Break",
                paid=bool(b.get("paid", True)),
                start_minute=window(b)[0],
                end_minute=window(b)[1],
                start=clock(window(b)[0]),
                end=clock(window(b)[1]),
                starts_at=iso(moment(state, work_date, window(b)[0])),
                ends_at=iso(moment(state, work_date, window(b)[1])),
                covered_by=[dict(name=name(r["employee"]), zone=zone_names.get(r["employee"], "Standby")) for r in b.get("relief", [])],
            )
            for b in breaks
        ],
        covering=[
            dict(
                zone=r.get("zone") or "Depot-wide",
                for_name=name(r.get("relief_for")),
                start=clock(window(r)[0]),
                end=clock(window(r)[1]),
                start_minute=window(r)[0],
                end_minute=window(r)[1],
            )
            for r in sorted(relief, key=lambda r: window(r)[0])
        ],
    )


def current_work(state, employee_id, now=None):
    """The shift happening now (or about to), else the next one within a week."""
    now = now or utc_now()
    today = local_today(state, now)
    found = []
    for offset in range(-1, 8):
        day = (today + timedelta(days=offset)).isoformat()
        work = work_for(state, employee_id, day)
        if work:
            found.append(work)
    for work in found:
        start = moment(state, work["work_date"], work["start_minute"] - 180)
        end = moment(state, work["work_date"], work["end_minute"] + 240)
        if start <= now <= end:
            return work, [w for w in found if w is not work and w["starts_at"] > iso(now)]
    upcoming = [w for w in found if w["starts_at"] > iso(now)]
    return (upcoming[0] if upcoming else None), upcoming[1:]


# Punches ---------------------------------------------------------------------

def punch_rows(db, work_date=None, employee=None, since=None, include_void=False):
    query, args = "SELECT * FROM punches WHERE 1=1", []
    if work_date:
        query += " AND work_date=?"
        args.append(work_date)
    if employee:
        query += " AND employee=?"
        args.append(employee)
    if since:
        query += " AND at>=?"
        args.append(since)
    if not include_void:
        query += " AND voided_at IS NULL"
    return [dict(r) for r in db.execute(query + " ORDER BY at,id", args)]


def last_punch(db, employee, now):
    rows = punch_rows(db, employee=employee, since=iso(now - timedelta(hours=30)))
    return rows[-1] if rows else None


def status_of(last):
    kind = (last or {}).get("kind")
    return {None: "off", "out": "off", "in": "working", "break_end": "working", "break_start": "on_break"}[kind]


def record_punch(store, state, employee_id, kind, data, by, now=None):
    """Clock in/out or start/end a break from the employee's phone."""
    if kind not in KINDS:
        raise ValueError("Unknown time clock action.")
    now = now or utc_now()
    lat, lon, accuracy = coordinates(data)
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        last = last_punch(db, employee_id, now)
        previous = None if not last or last["kind"] == "out" else last["kind"]
        if kind not in NEXT[previous]:
            raise ValueError({
                "in": "You are already clocked in.",
                "out": "End your break before you clock out." if previous == "break_start" else "You are not clocked in.",
                "break_start": "You are already on a break." if previous == "break_start" else "Clock in before starting a break.",
                "break_end": "You are not on a break.",
            }[kind])
        if kind == "in":
            work, _ = current_work(state, employee_id, now)
            near = work and moment(state, work["work_date"], work["start_minute"] - 180) <= now
            if work and near:
                work_date, location_id = work["work_date"], work["location"]
            elif work and datetime.fromisoformat(work["starts_at"]) - now < timedelta(hours=20):
                raise ValueError(
                    f"Your shift starts at {work['start']}. Clock-in opens 3 hours before your shift."
                )
            else:
                work_date, location_id = local_today(state, now).isoformat(), None
        else:
            work_date = last["work_date"]
            work = work_for(state, employee_id, work_date)
            location_id = (work or {}).get("location") or last.get("location")
        locations = {l["id"]: l for l in state.get("locations", [])}
        if location_id:
            gap = check_place(locations.get(location_id), lat, lon, accuracy)
        else:
            # Not scheduled now: allow any depot whose area contains the phone; flagged as unscheduled.
            inside = []
            for loc in state.get("locations", []):
                fence = geofence(loc)
                if fence and distance_m(lat, lon, fence["lat"], fence["lon"]) <= fence["radius"]:
                    inside.append(loc)
            if not inside:
                raise ValueError("You are not scheduled right now and you are not inside a depot area.")
            location_id = inside[0]["id"]
            gap = check_place(inside[0], lat, lon, accuracy)
        db.execute(
            "INSERT INTO punches(employee,work_date,kind,at,lat,lon,accuracy,distance,location,source,by,created) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (employee_id, work_date, kind, iso(now), round(lat, 6), round(lon, 6), accuracy, round(gap, 1),
             location_id, "phone", by, iso(now)),
        )
    return dict(kind=kind, at=iso(now), work_date=work_date, distance=round(gap))


# Flags -----------------------------------------------------------------------

def pair_breaks(punches):
    """Actual breaks as (start_minute, end_minute or None) from break punches."""
    pairs, open_start = [], None
    for p in punches:
        if p["kind"] == "break_start":
            open_start = p
        elif p["kind"] == "break_end" and open_start:
            pairs.append((open_start, p))
            open_start = None
    if open_start:
        pairs.append((open_start, None))
    return pairs


def scheduled_people(state, work_date):
    plan = state.get("plans", {}).get(work_date) or {}
    ids = {pid for pid in (plan.get("assignments") or {}).values() if pid}
    ids |= {b["employee"] for b in (plan.get("coverage") or {}).get("blocks", []) if b.get("kind") == "relief"}
    return ids


def day_report(store, state, work_date, now=None):
    """Live status and flags for every scheduled or punched employee on a date."""
    now = now or utc_now()
    grace = settings(state)["grace"]
    now_minute = minute_of(state, work_date, now)
    with store.connect() as db:
        rows = punch_rows(db, work_date=work_date)
        reviews = {r["key"]: dict(r) for r in db.execute("SELECT * FROM flag_reviews WHERE work_date=?", (work_date,))}
        edits = {}
        for r in db.execute("SELECT employee,count(*) AS n FROM timecard_edits WHERE work_date=? GROUP BY employee", (work_date,)):
            edits[r["employee"]] = r["n"]
    by_person = {}
    for row in rows:
        by_person.setdefault(row["employee"], []).append(row)
    people = {e["id"]: e for e in (state.get("plans", {}).get(work_date) or {}).get("employees", []) + state.get("employees", [])}
    locations = {l["id"]: l["name"] for l in state.get("locations", [])}
    report = []
    for pid in sorted(scheduled_people(state, work_date) | set(by_person), key=lambda p: people.get(p, {}).get("name", p)):
        punches = [dict(p, minute=minute_of(state, work_date, p["at"])) for p in by_person.get(pid, [])]
        work = work_for(state, pid, work_date)
        flags = []

        def flag(kind, severity, message, minute=None, index=0):
            key = f"{work_date}|{pid}|{kind}|{index}"
            flags.append(dict(key=key, kind=kind, severity=severity, message=message,
                              time=clock(minute) if minute is not None else "", review=reviews.get(key)))

        ins = [p for p in punches if p["kind"] == "in"]
        outs = [p for p in punches if p["kind"] == "out"]
        if not work and punches:
            flag("unscheduled", "medium", "Clocked in without a scheduled shift", ins[0]["minute"] if ins else None)
        if work:
            start, end = work["start_minute"], work["end_minute"]
            if ins:
                late = ins[0]["minute"] - start
                if late > grace:
                    flag("late_in", "high", f"Late clock-in: {round(late)} min after {clock(start)}", ins[0]["minute"])
                elif -late > grace:
                    flag("early_in", "low", f"Early clock-in: {round(-late)} min before {clock(start)}", ins[0]["minute"])
            elif now_minute > start + grace:
                flag("missed_in", "high", f"Not clocked in: shift started {clock(start)}", start)
            if outs and (not ins or outs[-1]["minute"] >= ins[-1]["minute"]):
                over = outs[-1]["minute"] - end
                if over > grace:
                    flag("late_out", "medium", f"Late clock-out: {round(over)} min after {clock(end)}", outs[-1]["minute"])
                elif -over > grace:
                    flag("early_out", "high", f"Left early: clocked out {round(-over)} min before {clock(end)}", outs[-1]["minute"])
            elif ins and now_minute > end + grace:
                flag("missed_out", "high", f"Still clocked in: shift ended {clock(end)}", end)
            actual = pair_breaks(punches)
            used = set()
            for index, planned in enumerate(work["breaks"]):
                best = min(
                    (i for i in range(len(actual)) if i not in used),
                    key=lambda i: abs(actual[i][0]["minute"] - planned["start_minute"]),
                    default=None,
                )
                if best is not None and abs(actual[best][0]["minute"] - planned["start_minute"]) > 120:
                    best = None
                label = planned["label"]
                if best is None:
                    if ins and now_minute > planned["end_minute"] + grace and not (outs and outs[-1]["minute"] < planned["start_minute"]):
                        flag("missed_break", "high", f"{label} not taken (planned {planned['start']})", planned["start_minute"], index)
                    continue
                used.add(best)
                begin, finish = actual[best]
                shift = begin["minute"] - planned["start_minute"]
                if abs(shift) > grace:
                    flag("break_time", "medium",
                         f"{label} taken at {clock(begin['minute'])}, planned {planned['start']} ({'+' if shift > 0 else '-'}{round(abs(shift))} min)",
                         begin["minute"], index)
                length = planned["end_minute"] - planned["start_minute"]
                if finish is None:
                    if now_minute > begin["minute"] + length + grace:
                        flag("break_open", "high", f"{label} still running: started {clock(begin['minute'])}", begin["minute"], index)
                    continue
                taken = finish["minute"] - begin["minute"]
                if taken - length > grace:
                    flag("break_long", "medium", f"{label} ran {round(taken)} min (planned {round(length)})", finish["minute"], index)
                elif length - taken > grace:
                    flag("break_short", "low", f"{label} cut short: {round(taken)} min of {round(length)}", finish["minute"], index)
            for extra, (begin, _) in enumerate(a for i, a in enumerate(actual) if i not in used and not salaried(people.get(pid))):
                flag("extra_break", "low", f"Unplanned break at {clock(begin['minute'])}", begin["minute"], 100 + extra)
        worked = worked_minutes(punches, work)
        report.append(dict(
            employee=pid,
            name=people.get(pid, {}).get("name", "Unknown"),
            employee_ref=people.get(pid, {}).get("external_id", ""),
            location=(work or {}).get("location") or (punches[0].get("location") if punches else ""),
            location_name=locations.get((work or {}).get("location") or (punches[0].get("location") if punches else ""), "—"),
            zone=(work or {}).get("zone", ""),
            role=(work or {}).get("title", ""),
            planned=f"{work['start']} - {work['end']}" if work else "Not scheduled",
            breaks=[dict(label=b["label"], start=b["start"], end=b["end"]) for b in (work or {}).get("breaks", [])],
            status=status_of(punches[-1] if punches else None),
            punches=[dict(id=p["id"], kind=p["kind"], label=KIND_LABEL[p["kind"]], time=clock(p["minute"]), at=p["at"],
                          source=p["source"], by=p["by"], reason=p.get("reason") or "",
                          distance=p.get("distance")) for p in punches],
            worked_minutes=worked,
            edits=edits.get(pid, 0),
            flags=flags,
        ))
    open_flags = [f for r in report for f in r["flags"] if not f["review"]]
    return dict(
        date=work_date,
        grace=grace,
        now=iso(now),
        summary=dict(
            scheduled=sum(1 for r in report if r["planned"] != "Not scheduled"),
            working=sum(1 for r in report if r["status"] == "working"),
            on_break=sum(1 for r in report if r["status"] == "on_break"),
            not_in=sum(1 for r in report if r["status"] == "off" and not r["punches"] and r["planned"] != "Not scheduled"),
            done=sum(1 for r in report if r["status"] == "off" and r["punches"]),
            flags=len(open_flags),
            high=sum(1 for f in open_flags if f["severity"] == "high"),
        ),
        people=report,
    )


def worked_minutes(punches, work):
    """Paid minutes: clocked time minus breaks that were planned as unpaid meals."""
    total, start = 0, None
    for p in punches:
        if p["kind"] == "in":
            start = p["minute"]
        elif p["kind"] == "out" and start is not None:
            total += p["minute"] - start
            start = None
    planned = (work or {}).get("breaks", [])
    for begin, finish in pair_breaks(punches):
        if finish is None:
            continue
        near = min(planned, key=lambda b: abs(b["start_minute"] - begin["minute"]), default=None)
        if near is None or abs(near["start_minute"] - begin["minute"]) > 120 or not near["paid"]:
            total -= finish["minute"] - begin["minute"]
    return max(0, round(total))


def review_flag(store, key, work_date, by, note=""):
    if not isinstance(key, str) or not key.startswith(work_date + "|") or len(key) > 300:
        raise ValueError("Unknown flag.")
    with store.connect() as db:
        db.execute("INSERT OR REPLACE INTO flag_reviews VALUES (?,?,?,?,?)",
                   (key, work_date, by, iso(utc_now()), str(note or "")[:500]))


# Time card edits (L4 and up) ------------------------------------------------

def parse_clock(value, next_day=False):
    try:
        hour, minute = (int(x) for x in str(value).split(":"))
    except ValueError:
        raise ValueError("Enter the time as HH:MM.") from None
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError("Enter the time as HH:MM.")
    return hour * 60 + minute + (1440 if next_day else 0)


def edit_timecard(store, state, data, by):
    """Add, move or remove one punch. A reason is required and every edit is logged."""
    action = data.get("change")
    reason = str(data.get("reason") or "").strip()
    if not 3 <= len(reason) <= 500:
        raise ValueError("Enter a reason for this time card change (3 to 500 characters).")
    work_date = str(data.get("date") or "")
    date.fromisoformat(work_date)
    now = iso(utc_now())
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if action == "add":
            employee, kind = data.get("employee"), data.get("kind")
            if kind not in KINDS or not any(e["id"] == employee for e in state.get("employees", [])):
                raise ValueError("Choose an employee and a punch type.")
            at = iso(moment(state, work_date, parse_clock(data.get("time"), bool(data.get("next_day")))))
            work = work_for(state, employee, work_date)
            cursor = db.execute(
                "INSERT INTO punches(employee,work_date,kind,at,location,source,by,reason,created) VALUES (?,?,?,?,?,?,?,?,?)",
                (employee, work_date, kind, at, (work or {}).get("location"), "manager", by, reason, now),
            )
            before, after = None, dict(id=cursor.lastrowid, kind=kind, at=at)
        elif action in ("move", "remove"):
            row = db.execute("SELECT * FROM punches WHERE id=? AND work_date=? AND voided_at IS NULL",
                             (data.get("id"), work_date)).fetchone()
            if not row:
                raise ValueError("This punch no longer exists. Reload the time card.")
            employee, before = row["employee"], dict(id=row["id"], kind=row["kind"], at=row["at"])
            db.execute("UPDATE punches SET voided_at=?,voided_by=?,void_reason=? WHERE id=?", (now, by, reason, row["id"]))
            after = None
            if action == "move":
                at = iso(moment(state, work_date, parse_clock(data.get("time"), bool(data.get("next_day")))))
                cursor = db.execute(
                    "INSERT INTO punches(employee,work_date,kind,at,lat,lon,accuracy,distance,location,source,by,reason,created) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (employee, work_date, row["kind"], at, row["lat"], row["lon"], row["accuracy"], row["distance"],
                     row["location"], "manager", by, reason, now),
                )
                after = dict(id=cursor.lastrowid, kind=row["kind"], at=at)
        else:
            raise ValueError("Unknown time card change.")
        db.execute(
            "INSERT INTO timecard_edits(at,by,employee,work_date,change,reason,before,after) VALUES (?,?,?,?,?,?,?,?)",
            (now, by, employee, work_date, action, reason, json.dumps(before), json.dumps(after)),
        )
    name = next((e["name"] for e in state.get("employees", []) if e["id"] == employee), "an employee")
    at_text = lambda p: clock(minute_of(state, work_date, p["at"]))
    punch = KIND_LABEL.get((after or before)["kind"], "punch")
    if action == "add":
        summary = f"added {punch} {at_text(after)} for {name} on {work_date}"
    elif action == "move":
        summary = f"moved {name}'s {punch} on {work_date} from {at_text(before)} to {at_text(after)}"
    else:
        summary = f"removed {name}'s {punch} {at_text(before)} on {work_date}"
    return dict(ok=True, summary=f"{summary}. Reason: {reason}", employee=employee, date=work_date)


def timecard_history(store, state, work_date, employee=None):
    names = {e["id"]: e["name"] for e in state.get("employees", [])}
    query, args = "SELECT * FROM timecard_edits WHERE work_date=?", [work_date]
    if employee:
        query += " AND employee=?"
        args.append(employee)
    with store.connect() as db:
        rows = [dict(r) for r in db.execute(query + " ORDER BY id DESC LIMIT 500", args)]
    for r in rows:
        r["name"] = names.get(r["employee"], "Unknown")
        for side in ("before", "after"):
            value = json.loads(r[side]) if r[side] else None
            if value:
                value["label"] = KIND_LABEL.get(value["kind"], value["kind"])
                value["time"] = clock(minute_of(state, work_date, value["at"]))
            r[side] = value
    return rows


# Reminders -------------------------------------------------------------------

def reminders(work, status="off", now=None):
    """Events to remind about 2 minutes before: clock-in, each break start/end, clock-out."""
    if not work:
        return []
    events = [("in", work["starts_at"], "Clock in", f"Your shift at {work['location_name']} ({work['zone']}) starts at {work['start']}.")]
    for index, b in enumerate(work["breaks"]):
        cover = ", ".join(c["name"] for c in b["covered_by"])
        events.append((f"b{index}s", b["starts_at"], f"{b['label']} starts",
                       f"{b['label']} at {b['start']}." + (f" {cover} covers your zone." if cover else "")))
        events.append((f"b{index}e", b["ends_at"], f"{b['label']} ends", f"Back to {work['zone']} at {b['end']}."))
    for c in work["covering"]:
        start_at = datetime.fromisoformat(work["starts_at"]) + timedelta(minutes=c["start_minute"] - work["start_minute"])
        events.append((f"c{c['start_minute']}", iso(start_at), f"Cover {c['zone']}",
                       f"Cover {c['zone']} for {c['for_name']} at {c['start']} - {c['end']}."))
    events.append(("out", work["ends_at"], "Clock out", f"Your shift ends at {work['end']}. Remember to clock out."))
    result = []
    for key, at, title, body in events:
        remind = datetime.fromisoformat(at) - timedelta(minutes=REMIND_BEFORE)
        if now and remind < now - timedelta(minutes=1):
            continue
        result.append(dict(key=f"{work['work_date']}|{work['shift']}|{key}", event_at=at, remind_at=iso(remind),
                           title=title, body=body))
    return result


# Crew and leaders ------------------------------------------------------------

LEADER_TITLES = {"L4": "Operation Site Lead", "L5": "Operation Supervisor", "L6": "Operations Manager"}


WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def leader_windows(state, person, work_date):
    """A leader's own hours on this work date (and last night's overnight hours spilling in),
    from the People record. Skipped on their days off and approved time off."""
    if not person.get("start") or not person.get("end") or not person.get("active", True):
        return []
    out = []
    day = date.fromisoformat(work_date)
    for shift_back in (0, 1):
        on = day - timedelta(days=shift_back)
        if WEEKDAYS[on.weekday()] not in person.get("days", WEEKDAYS) or on.isoformat() in person.get("off", []):
            continue
        if any(t["employee"] == person["id"] and t["start"] <= on.isoformat() <= t["end"] for t in state.get("time_off", [])):
            continue
        start, end = window(person)
        if shift_back:
            if end <= 1440:
                continue
            start, end = start - 1440, end - 1440
        out.append((start, end))
    return out


def crew(state, work, employee_id, now=None):
    """Who works with this employee: teammates at the same depot whose shift overlaps theirs,
    and the L4-L6 leaders on duty by their OWN hours (a 6pm supervisor hand-off shows the new one).
    L4 site leads come from the same depot; L5 supervisors and L6 managers work from an office depot
    and coordinate every depot in the branch, so they are listed wherever they are based."""
    if not work:
        return [], []
    plan = state.get("plans", {}).get(work["work_date"]) or {}
    people = {e["id"]: e for e in plan.get("employees", []) + state.get("employees", [])}
    assignments = plan.get("assignments", {})
    names = {l["id"]: l["name"] for l in plan.get("locations", []) + state.get("locations", [])}
    now_minute = minute_of(state, work["work_date"], now or utc_now())
    mine = (work["start_minute"], work["end_minute"])
    team, seen, placed = [], set(), {}
    for slot in slots_for(plan.get("shifts", [])):
        who = assignments.get(slot["key"])
        if not who:
            continue
        placed.setdefault(who, slot)
        if who == employee_id or who in seen:
            continue
        person = people.get(who, {})
        if slot["role"] in LEADER_TITLES or derived_level(person) in LEADER_TITLES:
            continue
        start, end = window(slot)
        if slot["location"] != work["location"] or not (start < mine[1] and mine[0] < end):
            continue
        seen.add(who)
        team.append(dict(name=person.get("name", "Team member"), start=clock(start), end=clock(end),
                         on_now=start <= now_minute < end, location_name=names.get(slot["location"], "Depot"),
                         zone=slot.get("zone") or slot["role"], role=person.get("title") or slot["role"]))
    leaders = []
    for person in {**{e["id"]: e for e in state.get("employees", [])}}.values():
        slot = placed.get(person["id"])
        level = slot["role"] if slot and slot["role"] in LEADER_TITLES else derived_level(person)
        if level not in LEADER_TITLES or person["id"] == employee_id:
            continue
        home = slot["location"] if slot else (person.get("prefs") or [None])[0]
        if level == "L4" and home != work["location"]:
            continue  # Site leads work at their depot; supervisors and managers coordinate every depot.
        hours = leader_windows(state, person, work["work_date"]) or ([window(slot)] if slot else [])
        if not hours and level == "L6":
            hours = [None]  # A branch manager with no set hours is still listed, without "on duty".
        for span in hours:
            if span and not (span[0] < mine[1] and mine[0] < span[1]):
                continue
            if span and span[1] <= now_minute and now_minute < mine[1]:
                continue  # Their shift already ended: the next leader takes over.
            leaders.append(dict(name=person["name"], level=level, title=LEADER_TITLES[level],
                                start=clock(span[0]) if span else "", end=clock(span[1]) if span else "",
                                on_now=bool(span) and span[0] <= now_minute < span[1],
                                upcoming=bool(span) and now_minute < span[0],
                                location_name=names.get(home, "") if home else "",
                                phone=person.get("work_phone", "")))
            break
    leaders.sort(key=lambda l: ({"L4": 0, "L5": 1, "L6": 2}[l["level"]], not l["on_now"], l["name"]))
    team.sort(key=lambda t: (not t["on_now"], t["name"]))
    return team[:60], leaders[:20]
