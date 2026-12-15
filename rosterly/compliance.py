"""Break and hours checks (California defaults) for planned schedules.

These are planning checks, not legal advice or payroll: they flag planned
meal and rest timing, daily and weekly overtime, seventh-day work and short
turnarounds so a manager can fix them before approval. Rules can be changed
per company in state["labor_rules"].
"""

from datetime import date, timedelta

from .scheduler import slots_for
from .time_windows import window, salaried

DEFAULT_RULES = dict(
    name="California (default)",
    first_meal_by_hours=5,      # meal must start before the end of the 5th hour worked
    second_meal_after_hours=10,  # second meal when work exceeds 10 hours
    second_meal_by_hours=10,
    meal_minutes=30,
    rest_minutes=10,             # 10 paid minutes per 4 hours or major fraction
    daily_overtime_hours=8,
    daily_double_time_hours=12,
    weekly_overtime_hours=40,
    max_consecutive_days=6,      # a 7th consecutive day in the workweek is flagged
    min_rest_between_shifts_hours=8,  # company turnaround rule
)


def rules_of(state):
    rules = dict(DEFAULT_RULES)
    custom = state.get("labor_rules")
    if isinstance(custom, dict):
        rules.update({k: v for k, v in custom.items() if k in DEFAULT_RULES})
    return rules


def required_rests(worked_minutes):
    """California: none under 3.5 hours, then one per 4 hours or major fraction."""
    # DLSE table: 3.5-6h one, over 6 up to 10h two, over 10 up to 14h three...
    if worked_minutes < 210:
        return 0
    if worked_minutes <= 360:
        return 1
    return 1 + -(-(worked_minutes - 360) // 240)


def timed(pauses):
    """Breaks with start_minute/end_minute, whatever coverage path made them."""
    result = []
    for p in pauses or []:
        if "start_minute" in p and "end_minute" in p:
            result.append(p)
        elif p.get("start") and p.get("end"):
            a, b = window(p)
            result.append(dict(p, start_minute=a, end_minute=b))
    return result


def by_person(pauses):
    grouped = {}
    for p in pauses:
        grouped.setdefault(p["employee"], []).append(p)
    return grouped


def is_meal(pause):
    if pause.get("paid") is False:
        return True
    if pause.get("paid") is True:
        return False
    label = pause.get("label", "").lower()
    return "lunch" in label or "meal" in label or (pause["end_minute"] - pause["start_minute"]) >= 30


def work_spans(plan):
    """Employee -> (start, end, slot) in minutes from the plan date's midnight."""
    positions = {s["key"]: s for s in slots_for(plan.get("shifts", []))}
    spans = {}
    for slot, person in plan.get("assignments", {}).items():
        row = positions.get(slot)
        if row:
            a, b = window(row)
            spans[person] = [a, b, row]
    for item in plan.get("unavailable", []):
        span = spans.get(item["employee"])
        if not span:
            continue
        if item.get("kind") == "late":
            span[0] = max(span[0], item["end_minute"])
        elif item.get("kind") == "left":
            span[1] = min(span[1], item["start_minute"])
    for item in plan.get("partial", []):
        row = positions.get(item["slot"])
        if row:
            a, _ = window(row)
            b = a + ((int(item["end"][:2]) * 60 + int(item["end"][3:])) - a) % 1440
            spans[item["employee"]] = [a, b, row]
    return spans


def day_hours(plan):
    """Employee -> worked minutes (unpaid meals removed) for one plan."""
    spans = work_spans(plan)
    breaks = by_person(timed(plan.get("coverage", {}).get("breaks", [])))
    result = {}
    for person, (a, b, _) in spans.items():
        meals = sum(
            max(0, min(b, p["end_minute"]) - max(a, p["start_minute"]))
            for p in breaks.get(person, ())
            if is_meal(p)
        )
        result[person] = max(0, b - a - meals)
    return result


def hours(minutes):
    h, m = divmod(int(minutes), 60)
    return f"{h}h{m:02d}" if m else f"{h}h"


def check_day(state, work_date, plan=None):
    """Issues for one schedule date, including weekly totals around it."""
    plan = plan or state["plans"].get(work_date)
    if not plan or not plan.get("shifts"):
        return []
    rules = rules_of(state)
    names = {e["id"]: e["name"] for e in plan.get("employees", []) + state.get("employees", [])}
    # Fixed salary (L4-L6 and others marked): exempt from meal, rest and overtime checks.
    exempt = {e["id"] for e in plan.get("employees", []) + state.get("employees", []) if salaried(e)}
    spans = {k: v for k, v in work_spans(plan).items() if k not in exempt}
    breaks = by_person(timed(plan.get("coverage", {}).get("breaks", [])))
    issues = []

    def add(person, row, severity, rule, message):
        issues.append(
            dict(
                employee=person,
                name=names.get(person, person),
                shift=f"{row['start']}-{row['end']}" if row else "",
                severity=severity,
                rule=rule,
                message=message,
            )
        )

    for person, (a, b, row) in sorted(spans.items(), key=lambda kv: names.get(kv[0], kv[0])):
        mine = sorted(
            (p for p in breaks.get(person, ()) if p["end_minute"] > a and p["start_minute"] < b),
            key=lambda p: p["start_minute"],
        )
        meals = [p for p in mine if is_meal(p)]
        rests = [p for p in mine if not is_meal(p)]
        unpaid = sum(min(b, p["end_minute"]) - max(a, p["start_minute"]) for p in meals)
        worked = max(0, b - a - unpaid)

        def worked_before(t):
            return (t - a) - sum(
                max(0, min(t, p["end_minute"]) - max(a, p["start_minute"])) for p in meals
            )

        if worked > rules["first_meal_by_hours"] * 60:
            first = next((p for p in meals if p["end_minute"] - p["start_minute"] >= rules["meal_minutes"]), None)
            if not first:
                add(person, row, "violation", "meal", f"No {rules['meal_minutes']}-minute meal planned for {hours(worked)} of work.")
            elif worked_before(first["start_minute"]) > rules["first_meal_by_hours"] * 60:
                add(person, row, "violation", "meal", f"First meal starts after {rules['first_meal_by_hours']} hours of work.")
        for p in meals:
            if p["end_minute"] - p["start_minute"] < rules["meal_minutes"]:
                add(person, row, "violation", "meal", f"{p.get('label', 'Meal')} is shorter than {rules['meal_minutes']} minutes.")
        if worked > rules["second_meal_after_hours"] * 60:
            long_meals = [p for p in meals if p["end_minute"] - p["start_minute"] >= rules["meal_minutes"]]
            if len(long_meals) < 2 or worked_before(long_meals[1]["start_minute"]) > rules["second_meal_by_hours"] * 60:
                add(person, row, "violation", "meal", f"Second meal needed before {rules['second_meal_by_hours']} hours of work.")
        need = required_rests(worked)
        good = [p for p in rests if p["end_minute"] - p["start_minute"] >= rules["rest_minutes"]]
        if len(good) < need:
            add(person, row, "violation", "rest", f"{need} rest breaks of {rules['rest_minutes']} minutes needed for {hours(worked)}; {len(good)} planned.")
        if worked > rules["daily_double_time_hours"] * 60:
            add(person, row, "warning", "overtime", f"Double time: {hours(worked)} worked in the day.")
        elif worked > rules["daily_overtime_hours"] * 60:
            add(person, row, "info", "overtime", f"Daily overtime: {hours(worked)} worked.")

    # Weekly totals and seventh day: workweek Monday to Sunday around this date.
    day = date.fromisoformat(work_date)
    monday = day - timedelta(days=day.weekday())
    week = [(monday + timedelta(days=i)).isoformat() for i in range(7)]
    totals, worked_days = {}, {}
    for d in week:
        other = plan if d == work_date else state["plans"].get(d)
        if not isinstance(other, dict) or not other.get("shifts"):
            continue
        for person, minutes in day_hours(other).items():
            totals[person] = totals.get(person, 0) + minutes
            worked_days.setdefault(person, set()).add(d)
    for person in spans:
        row = spans[person][2]
        if totals.get(person, 0) > rules["weekly_overtime_hours"] * 60:
            add(person, row, "warning", "weekly", f"Weekly overtime: {hours(totals[person])} planned this week (Mon–Sun).")
        days = sorted(worked_days.get(person, ()))
        if work_date in days and len(days) > rules["max_consecutive_days"]:
            streak = all(d in days for d in week[: week.index(work_date) + 1])
            if streak and week.index(work_date) >= rules["max_consecutive_days"]:
                add(person, row, "warning", "seventh_day", "Seventh consecutive day of work this week.")

    # Turnaround from the previous day's shift.
    previous = state["plans"].get((day - timedelta(days=1)).isoformat())
    if isinstance(previous, dict) and previous.get("shifts"):
        ends = {p: b - 1440 for p, (_, b, _) in work_spans(previous).items()}
        for person, (a, _, row) in spans.items():
            if person in ends and 0 <= a - ends[person] < rules["min_rest_between_shifts_hours"] * 60:
                add(person, row, "warning", "turnaround", f"Only {hours(a - ends[person])} off since yesterday's shift.")
    return issues
