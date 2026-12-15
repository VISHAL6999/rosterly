"""Local wall-clock planning intervals, anchored to the shift-start date."""

from datetime import date, timedelta


def minute(value):
    h, m = map(int, value.split(":"))
    return h * 60 + m


def window(record):
    a = minute(record["start"]) + record.get("start_day", 0) * 1440
    b = minute(record["end"]) + record.get("end_day", 0) * 1440
    if b <= a:
        b += 1440
    return a, b


def clock_at(value):
    return f"{value % 1440 // 60:02d}:{value % 60:02d}"


def stamp(a, b):
    return dict(
        start=clock_at(a),
        end=clock_at(b),
        start_day=a // 1440,
        end_day=b // 1440,
        start_minute=a,
        end_minute=b,
    )


def overlaps(a, b, c, d):
    return a < d and c < b


def available_window(employee, a, b):
    x, y = window(employee)
    return x <= a < b <= y


def off_during(employee, work_date, a, b):
    day = date.fromisoformat(work_date)
    return any(
        (day + timedelta(days=i)).isoformat() in employee.get("off", [])
        for i in range(a // 1440, (b - 1) // 1440 + 1)
    )


def salaried(employee):
    """Fixed salary / package (user decision): no break schedule, break checks or break flags.
    L4-L6 are salaried unless the employee record says otherwise; anyone else can be marked."""
    value = (employee or {}).get("salaried")
    if isinstance(value, bool):
        return value
    return str((employee or {}).get("level", "")).upper() in ("L4", "L5", "L6")


def pause_windows(employee):
    start, end = window(employee)
    result = []
    for value in employee.get("breaks", []):
        a, b = map(minute, value.split("-"))
        if a < start:
            a += 1440
        if b <= a:
            b += 1440
        result.append((a, b))
    return result
