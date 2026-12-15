"""Time-based zone/task coverage, fixed depot homes, and explicit break vacancies."""

import copy
from .scheduler import generate, slots_for, eligible


def coverage_plan(people, shifts, work_date, base, locations=(), busy=None):
    from .automatic_breaks import uses_automatic, build

    if uses_automatic(shifts) or busy:
        return build(people, shifts, work_date, base, locations, busy)
    if not shifts:
        return dict(blocks=[], gaps=[], breaks=[])
    points = {s[k] for s in shifts for k in ("start", "end")}
    for employee in people:
        points.update([employee["start"], employee["end"]])
        for pause in employee.get("breaks", []):
            points.update(pause.split("-"))
    if not points:
        return dict(blocks=[], gaps=[], breaks=[])
    start = min(s["start"] for s in shifts)
    end = max(s["end"] for s in shifts)
    points = sorted(p for p in points if start <= p <= end)
    if len(points) > 97:
        raise ValueError(
            "Coverage supports up to 96 time periods. Group break times or simplify shift/availability boundaries."
        )
    positions = {s["key"]: s for s in slots_for(shifts)}
    home = {
        person: positions[slot]["location"]
        for slot, person in base.items()
        if slot in positions
    }
    blocks = []
    gaps = []
    last = {}
    employed = set()
    for a, b in zip(points, points[1:]):
        active = [
            dict(s, start=a, end=b) for s in shifts if s["start"] <= a and s["end"] >= b
        ]
        if not active:
            continue
        available = []
        for original in people:
            if any(
                x < b and y > a
                for x, y in (pause.split("-") for pause in original.get("breaks", []))
            ):
                continue
            employee = copy.deepcopy(original)
            if employee["id"] in home:
                employee["blocked"] = list(
                    set(employee.get("blocked", []))
                    | {
                        s["location"]
                        for s in active
                        if s["location"] != home[employee["id"]]
                    }
                )
            available.append(employee)

        def cost(employee, slot):
            identity = employee["id"]
            prefs = employee.get("prefs", [])
            rank = (
                prefs.index(slot["location"])
                if slot["location"] in prefs
                else len(prefs) + 1
            )
            continuity = (
                0
                if base.get(slot["key"]) == identity
                else (
                    1
                    if last.get(slot["key"]) == identity
                    else 2 if identity in home else 3
                )
            )
            return continuity * 1000 + rank

        current = generate(
            available,
            active,
            work_date,
            assignment_cost=cost,
            position_cost=lambda slot: -100000 if slot.get("zone") else 0,
            assignment_allowed=lambda employee, slot: slot["key"] in base,
        )
        last = current
        for slot in slots_for(active):
            person = current.get(slot["key"])
            common = dict(
                slot=slot["key"],
                shift=slot["id"],
                location=slot["location"],
                zone=slot.get("zone", ""),
                role=slot["role"],
                task=slot.get("task", ""),
                start=a,
                end=b,
            )
            if person:
                home.setdefault(person, slot["location"])
                employed.add(person)
                blocks.append(
                    dict(
                        common,
                        employee=person,
                        kind="primary" if base.get(slot["key"]) == person else "relief",
                        relief_for=(
                            base.get(slot["key"])
                            if base.get(slot["key"]) != person
                            else None
                        ),
                    )
                )
            else:
                gaps.append(common)
    pauses = []
    by_id = {e["id"]: e for e in people}
    for identity in employed | set(base.values()):
        windows = [
            (positions[key]["start"], positions[key]["end"])
            for key, person in base.items()
            if person == identity and key in positions
        ] + [
            (block["start"], block["end"])
            for block in blocks
            if block["employee"] == identity
        ]
        first, last = min(a for a, _ in windows), max(b for _, b in windows)
        for pause in by_id[identity].get("breaks", []):
            a, b = pause.split("-")
            a = max(first, a)
            b = min(last, b)
            if a < b:
                pauses.append(
                    dict(
                        employee=identity,
                        location=home.get(identity, ""),
                        start=a,
                        end=b,
                    )
                )

    def merge(rows, fields):
        result = []
        for row in sorted(
            rows, key=lambda r: tuple(str(r.get(f, "")) for f in fields) + (r["start"],)
        ):
            if (
                result
                and all(row.get(f) == result[-1].get(f) for f in fields)
                and result[-1]["end"] == row["start"]
            ):
                result[-1]["end"] = row["end"]
            else:
                result.append(dict(row))
        return sorted(
            result,
            key=lambda r: (
                r["start"],
                r.get("location", ""),
                r.get("zone", ""),
                r.get("slot", ""),
            ),
        )

    return dict(
        blocks=merge(
            blocks,
            [
                "slot",
                "employee",
                "location",
                "zone",
                "role",
                "task",
                "kind",
                "relief_for",
            ],
        ),
        gaps=merge(gaps, ["slot", "location", "zone", "role", "task"]),
        breaks=sorted(pauses, key=lambda r: (r["start"], r["employee"])),
    )


def validate_coverage(
    coverage, people, shifts, work_date, locations=(), base=None, busy=None
):
    """Recheck serialized coverage before approval/export; no double counting or travel."""
    if coverage.get("automatic"):
        from .automatic_breaks import build

        if base is None or coverage != build(
            people, shifts, work_date, base, locations, busy
        ):
            raise ValueError(
                "Automatic breaks or zone coverage do not match the validated schedule."
            )
        return
    by_id = {e["id"]: e for e in people}
    positions = {s["key"]: s for s in slots_for(shifts)}
    homes = {}
    periods = {}
    occupied = {}
    for block in coverage["blocks"]:
        person = by_id.get(block["employee"])
        slot = positions.get(block["slot"])
        if (
            not person
            or not slot
            or not slot["start"] <= block["start"] < block["end"] <= slot["end"]
        ):
            raise ValueError(
                "Coverage references an invalid employee, position or time."
            )
        if any(
            block.get(k, "") != slot.get(k, "")
            for k in ("location", "zone", "role", "task")
        ):
            raise ValueError("Coverage does not match the required zone, role or task.")
        if not eligible(
            person, dict(slot, start=block["start"], end=block["end"]), work_date
        ):
            raise ValueError("Coverage conflicts with availability or qualifications.")
        if any(
            a < block["end"] and b > block["start"]
            for a, b in (v.split("-") for v in person.get("breaks", []))
        ):
            raise ValueError("An employee cannot work during a scheduled break.")
        identity = person["id"]
        home = homes.setdefault(identity, slot["location"])
        if home != slot["location"]:
            raise ValueError("Employees cannot move between depots during the day.")
        for collection, key in ((periods, identity), (occupied, block["slot"])):
            if any(
                a < block["end"] and b > block["start"]
                for a, b in collection.setdefault(key, [])
            ):
                raise ValueError("Overlapping employee or position coverage.")
            collection[key].append((block["start"], block["end"]))
