"""Coverage, staffing, live-change and break-check reports over a date range."""

import io
from datetime import date, timedelta

from .compliance import day_hours
from .scheduler import slots_for, substitute
from .shift_approval import shift_key
from .time_windows import window

MAX_DAYS = 92
SHIFT_NAMES = {"06:00-15:00": "Morning", "14:00-23:00": "Afternoon", "22:00-07:00": "Night"}


def label(key):
    return SHIFT_NAMES.get(key, key)


def date_range(start, end):
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    if b < a:
        raise ValueError("The end date must be on or after the start date.")
    if (b - a).days >= MAX_DAYS:
        raise ValueError(f"Choose up to {MAX_DAYS} days.")
    return [(a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]


def build(state, start, end, depots=None, shifts=None, split=False):
    """Report over a date range, optionally only some depots (location ids) and
    shifts ("HH:MM-HH:MM" keys). split=True gives one depot row per shift so
    shifts can be compared side by side."""
    days = date_range(start, end)
    depots = set(depots) if depots else None
    shifts = set(shifts) if shifts else None
    names = {e["id"]: e["name"] for e in state.get("employees", [])}
    places = {l["id"]: l["name"] for l in state.get("locations", [])}
    day_rows, depot, people, changes = [], {}, {}, []

    order = {k: i for i, k in enumerate(SHIFT_NAMES)}

    def group(name, slot):
        return (name, order.get(shift_key(slot), 9), shift_key(slot)) if split else (name, 0, "")

    def person(identity):
        return people.setdefault(
            identity,
            dict(employee=identity, name=names.get(identity, identity), shifts=0, minutes=0,
                 stand_in={}, moved=0, called_out=0, late=0, left_early=0, issues=0),
        )

    for day in days:
        plan = state.get("plans", {}).get(day)
        if not isinstance(plan, dict) or not plan.get("shifts"):
            continue
        names.update({e["id"]: e["name"] for e in plan.get("employees", []) if e["id"] not in names})
        places.update({l["id"]: l["name"] for l in plan.get("locations", []) if l["id"] not in places})
        rows = {
            s["key"]: s for s in slots_for(plan["shifts"])
            if (depots is None or s["location"] in depots) and (shifts is None or shift_key(s) in shifts)
        }
        if not rows:
            continue
        wanted_places = {places.get(r["location"], r["location"]) for r in rows.values()}
        staff = {e["id"]: e for e in plan.get("employees", [])}
        coverage = plan.get("coverage") or {}
        gaps = coverage.get("gaps", [])
        log = [
            c for c in plan.get("changes", [])
            if (shifts is None or c.get("shift") in shifts)
            and (depots is None or any((c.get(side) or {}).get("location") in wanted_places for side in ("source", "target")))
        ]
        working = {plan.get("assignments", {}).get(k) for k in rows} - {None}
        issues = [
            i for i in plan.get("compliance", [])
            if (shifts is None or i.get("shift") in shifts) and (depots is None or i.get("employee") in working)
        ]
        status = plan.get("shift_status", {})
        hours = day_hours(plan)
        for key in dict.fromkeys(shift_key(s) for s in rows.values()):
            slots = [k for k, r in rows.items() if shift_key(r) == key]
            filled = [k for k in slots if k in plan.get("assignments", {})]
            mine = [g for g in gaps if rows.get(g.get("slot")) and shift_key(rows[g["slot"]]) == key]
            gap_minutes = sum(window(g)[1] - window(g)[0] for g in mine)
            entries = [c for c in log if c.get("shift") == key]
            record = status.get(key, {})
            approval = (
                "Approved automatically" if record.get("automatic")
                else f"Approved by {record.get('by', 'manager')}" if record.get("status") == "approved"
                else "Approved" if plan.get("status") == "approved"
                else "Draft"
            )
            day_rows.append(dict(
                date=day, shift=label(key), positions=len(slots), filled=len(filled),
                open=len(slots) - len(filled), fill_rate=round(100 * len(filled) / len(slots), 1) if slots else 100.0,
                gaps=len(mine), gap_minutes=gap_minutes,
                moves=sum(1 for c in entries if c.get("kind") == "moved"),
                call_outs=sum(1 for c in entries if c.get("note") == "Called out" and c.get("kind") == "removed"),
                late=sum(1 for c in entries if c.get("kind") == "late"),
                left_early=sum(1 for c in entries if c.get("kind") == "left"),
                break_issues=sum(1 for i in issues if i.get("shift") == key and i.get("severity") == "violation"),
                hours_warnings=sum(1 for i in issues if i.get("shift") == key and i.get("severity") == "warning"),
                status=approval,
            ))
        for k, r in rows.items():
            name = places.get(r["location"], r["location"])
            d = depot.setdefault(group(name, r), dict(depot=name, shift=label(shift_key(r)) if split else "All shifts",
                                                       positions=0, filled=0, open=0, gap_minutes=0, stand_ins=0))
            d["positions"] += 1
            who = plan.get("assignments", {}).get(k)
            if who:
                d["filled"] += 1
                if staff.get(who) and substitute(staff[who], r["role"]):
                    d["stand_ins"] += 1
            else:
                d["open"] += 1
        for g in gaps:
            r = rows.get(g.get("slot"))
            if r:
                name = places.get(r["location"], r["location"])
                depot[group(name, r)]["gap_minutes"] += window(g)[1] - window(g)[0]
        for k, who in plan.get("assignments", {}).items():
            r = rows.get(k)
            if not r:
                continue
            p = person(who)
            p["shifts"] += 1
            p["minutes"] += hours.get(who, 0)
            if staff.get(who) and substitute(staff[who], r["role"]):
                p["stand_in"][r["role"]] = p["stand_in"].get(r["role"], 0) + 1
        for c in log:
            if c.get("employee"):
                p = person(c["employee"])
                if c.get("kind") == "moved":
                    p["moved"] += 1
                elif c.get("kind") == "late":
                    p["late"] += 1
                elif c.get("kind") == "left":
                    p["left_early"] += 1
                elif c.get("kind") == "removed" and c.get("note") == "Called out":
                    p["called_out"] += 1
            changes.append(dict(
                date=day, at=c.get("at", ""), shift=label(c.get("shift", "")) if c.get("shift") else "Whole day",
                kind=c.get("kind", ""), employee=c.get("name", ""),
                source=place_text(c.get("source")), target=place_text(c.get("target")),
                note=c.get("note", ""), by=c.get("by", ""),
            ))
        for i in issues:
            if i.get("severity") == "violation":
                person(i["employee"])["issues"] += 1

    for d in depot.values():
        d["fill_rate"] = round(100 * d["filled"] / d["positions"], 1) if d["positions"] else 100.0
    people_rows = []
    for p in sorted(people.values(), key=lambda p: p["name"].casefold()):
        people_rows.append(dict(
            employee=p["name"], shifts=p["shifts"], hours=round(p["minutes"] / 60, 2),
            stand_in=", ".join(f"{role} ×{n}" for role, n in sorted(p["stand_in"].items())),
            moved=p["moved"], called_out=p["called_out"], late=p["late"],
            left_early=p["left_early"], break_issues=p["issues"],
        ))
    positions = sum(r["positions"] for r in day_rows)
    filled = sum(r["filled"] for r in day_rows)
    summary = dict(
        start=days[0], end=days[-1], scheduled_days=len({r["date"] for r in day_rows}),
        shifts=len(day_rows), positions=positions, filled=filled, open=positions - filled,
        fill_rate=round(100 * filled / positions, 1) if positions else 100.0,
        gap_minutes=sum(r["gap_minutes"] for r in day_rows),
        moves=sum(r["moves"] for r in day_rows), call_outs=sum(r["call_outs"] for r in day_rows),
        late=sum(r["late"] for r in day_rows), left_early=sum(r["left_early"] for r in day_rows),
        break_issues=sum(r["break_issues"] for r in day_rows),
        auto_approved=sum(1 for r in day_rows if r["status"] == "Approved automatically"),
    )
    summary["depots_shown"] = sorted({places.get(i, i) for i in depots}) if depots else "All depots"
    summary["shifts_shown"] = [label(k) for k in sorted(shifts, key=lambda k: order.get(k, 9))] if shifts else "All shifts"
    return dict(summary=summary, days=day_rows, depots=[depot[k] for k in sorted(depot, key=lambda k: (k[0].casefold(), k[1], k[2]))],
                people=people_rows, changes=changes)


def combine(parts):
    """Several branches' reports as one, each row labelled with its branch."""
    out = dict(days=[], depots=[], people=[], changes=[])
    for name, report in parts:
        for section in out:
            out[section].extend(dict(row, branch=name) for row in report[section])
    summaries = [r["summary"] for _, r in parts]
    first = summaries[0] if summaries else {}
    summary = {k: sum(s.get(k, 0) for s in summaries) for k in (
        "shifts", "positions", "filled", "open", "gap_minutes", "moves", "call_outs", "late",
        "left_early", "break_issues", "auto_approved")}
    summary.update(
        start=first.get("start", ""), end=first.get("end", ""),
        scheduled_days=len({r["date"] for r in out["days"]}),
        fill_rate=round(100 * summary["filled"] / summary["positions"], 1) if summary["positions"] else 100.0,
        depots_shown=first.get("depots_shown", "All depots"), shifts_shown=first.get("shifts_shown", "All shifts"),
        branches_shown=[name for name, _ in parts],
    )
    out["days"].sort(key=lambda r: (r["date"], r["branch"].casefold()))
    out["summary"] = summary
    return out


def place_text(place):
    if not place:
        return ""
    return " ".join(x for x in (place.get("location"), place.get("zone"), f"({place.get('role')})") if x)


SECTIONS = {
    "days": ("Shifts", ["branch", "date", "shift", "positions", "filled", "open", "fill_rate", "gaps", "gap_minutes", "moves",
                        "call_outs", "late", "left_early", "break_issues", "hours_warnings", "status"]),
    "depots": ("Depots", ["branch", "depot", "shift", "positions", "filled", "open", "fill_rate", "gap_minutes", "stand_ins"]),
    "people": ("People", ["branch", "employee", "shifts", "hours", "stand_in", "moved", "called_out", "late", "left_early",
                          "break_issues"]),
    "changes": ("Change log", ["branch", "date", "at", "shift", "kind", "employee", "source", "target", "note", "by"]),
}


def heading(column):
    return column.replace("_", " ").capitalize()


def rows_for(report, section):
    title, columns = SECTIONS[section]
    if not any("branch" in r for r in report[section]):
        columns = [c for c in columns if c != "branch"]
    return [[heading(c) for c in columns]] + [[r.get(c, "") for c in columns] for r in report[section]]


def safe(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def workbook(report, company):
    """An .xlsx with a summary sheet and one sheet per section."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    book = Workbook()
    sheet = book.active
    sheet.title = "Summary"
    sheet.append([safe(f"{company} · Rosterly report {report['summary']['start']} to {report['summary']['end']}")])
    sheet["A1"].font = Font(bold=True, size=13)
    for key, value in report["summary"].items():
        sheet.append([heading(key), safe(", ".join(value) if isinstance(value, list) else value)])
    sheet.column_dimensions["A"].width = 26
    for section in ("days", "depots", "people", "changes"):
        page = book.create_sheet(SECTIONS[section][0])
        for i, row in enumerate(rows_for(report, section)):
            page.append([safe(v) for v in row])
            if i == 0:
                for cell in page[1]:
                    cell.font = Font(bold=True)
        page.freeze_panes = "A2"
        for column in page.columns:
            width = max(len(str(c.value or "")) for c in column)
            page.column_dimensions[column[0].column_letter].width = min(max(10, width + 2), 60)
    out = io.BytesIO()
    book.save(out)
    out.seek(0)
    return out
