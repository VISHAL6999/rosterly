"""Staggered company breaks and bounded adjacent-zone relief.

A reliever retains their primary zone and may cover one extra zone, never a
second depot. Relief is a responsibility assignment, not two physical workers.
All minutes are local wall-clock minutes from the roster's shift-start date.
"""

from .scheduler import slots_for, generate, eligible
from .time_windows import window, stamp, overlaps, pause_windows, off_during, salaried

# L1 and L2 staff do nearly the same zone work, so either may cover the
# other's zone during a break (company rule, 3.3).
ZONE_ROLES = ("L1", "L2", "L2 FDS")
STANDARD = {("06:00", "15:00"), ("14:00", "23:00"), ("22:00", "07:00")}


def uses_automatic(shifts):
    return any(
        (s["start"], s["end"]) in STANDARD or s["end"] < s["start"] for s in shifts
    )


def build(people, shifts, work_date, base, locations=(), busy=None, only=None):
    """Plan each depot independently, then merge.

    Relief never crosses depots, so a depot's breaks only affect that depot's
    coverage. Planning depot by depot keeps generation roughly linear in the
    number of depots instead of quadratic, which is what makes company-wide
    schedules with thousands of employees practical.
    """
    depots = sorted({s["location"] for s in shifts})
    if len(depots) <= 1 and only is None:
        return _build_location(people, shifts, work_date, base, locations, busy)
    positions = {s["key"]: s for s in slots_for(shifts)}
    home = {
        person: positions[key]["location"]
        for key, person in base.items()
        if key in positions
    }
    groups = {depot: [] for depot in depots}
    for person in people:
        depot = home.get(person["id"]) or standby_depot(
            person, shifts, work_date, depots
        )
        if depot:
            groups[depot].append(person)
    parts = []
    # `only`: rebuild just these depots (a live edit); the result then holds
    # only their rows, plus `people_by_depot` so the caller can merge it.
    for depot in depots if only is None else [d for d in depots if d in only]:
        local = [s for s in shifts if s["location"] == depot]
        keys = {s["key"] for s in slots_for(local)}
        parts.append(
            _build_location(
                groups[depot],
                local,
                work_date,
                {k: v for k, v in base.items() if k in keys},
                locations,
                # Only this depot's people matter here; other depots' busy
                # periods would only add needless interval boundaries.
                {
                    p["id"]: busy[p["id"]]
                    for p in groups[depot]
                    if busy and p["id"] in busy
                },
            )
        )
    order = lambda r: (r["start_minute"], r.get("slot", ""))
    extra = (
        dict(people_by_depot={d: [p["id"] for p in groups[d]] for d in depots if d in only})
        if only is not None
        else {}
    )
    return dict(
        **extra,
        automatic=True,
        policy="depot-breaks-v1",
        blocks=sorted((r for p in parts for r in p["blocks"]), key=order),
        gaps=sorted((r for p in parts for r in p["gaps"]), key=order),
        breaks=sorted(
            (r for p in parts for r in p["breaks"]),
            key=lambda p: (p["start_minute"], p["employee"]),
        ),
        warnings=[w for p in parts for w in p["warnings"]],
    )


def standby_depot(person, shifts, work_date, depots):
    """The one depot an unassigned employee may relieve in.

    Full-shift standby staff go to their best eligible depot (ranked
    preference, then a stable ID order). Partial-shift relievers are bound to
    their highest-ranked preferred depot that needs their skills.
    """
    prefs = person.get("prefs", [])
    rank = lambda depot: (
        prefs.index(depot) if depot in prefs else len(prefs),
        depot,
    )
    full = {
        s["location"]
        for s in slots_for(shifts)
        if eligible(person, s, work_date)
        and (s["start"], s["end"]) == (person["start"], person["end"])
    }
    if full:
        return min(full, key=rank)
    skills = set(person.get("skills", []))
    blocked = set(person.get("blocked", []))
    usable = {
        s["location"]
        for s in shifts
        if s["role"] in skills and s["location"] not in blocked
    }
    return min(usable, key=rank) if usable else None


def _build_location(people, shifts, work_date, base, locations=(), busy=None):
    by_id = {e["id"]: e for e in people}
    positions = {s["key"]: s for s in slots_for(shifts)}
    home_slots = {
        person: positions[key] for key, person in base.items() if key in positions
    }
    homes = {person: slot["location"] for person, slot in home_slots.items()}
    places = {l["id"]: l for l in locations}
    busy = busy or {}
    pauses = []
    warnings = []

    def unavailable(identity, a, b):
        return any(overlaps(a, b, x, y) for x, y in busy.get(identity, []))

    # Reserve breaks for full-shift standby staff too; they cannot be used as
    # continuous relief simply because they have no primary staffed position.
    profiles = dict(home_slots)
    for person in people:
        identity = person["id"]
        if identity in profiles or (person["start"], person["end"]) not in STANDARD:
            continue
        choices = [
            slot
            for slot in positions.values()
            if eligible(person, slot, work_date)
            and (slot["start"], slot["end"]) == (person["start"], person["end"])
            and not unavailable(identity, *window(slot))
        ]
        if choices:
            prefs = person.get("prefs", [])
            slot = min(
                choices,
                key=lambda r: (
                    (
                        prefs.index(r["location"])
                        if r["location"] in prefs
                        else len(prefs)
                    ),
                    r["location"],
                    r["key"],
                ),
            )
            profiles[identity] = dict(slot, zone="")
            homes[identity] = slot["location"]

    # Explicit employee breaks take precedence; generated breaks live only in the plan.
    automatic = []
    for identity, slot in sorted(
        profiles.items(),
        key=lambda item: (
            window(item[1])[0],
            item[1]["location"],
            item[1].get("zone", ""),
            item[0],
        ),
    ):
        person = by_id[identity]
        if salaried(person):
            continue  # fixed salary: no break schedule
        a, b = window(slot)
        explicit = pause_windows(person)
        if explicit:
            for x, y in explicit:
                if a < y and x < b:
                    pauses.append(
                        dict(
                            employee=identity,
                            location=slot["location"],
                            label="Employee break",
                            source="manual",
                            paid=None,
                            **stamp(max(a, x), min(b, y)),
                        )
                    )
            warnings.append(
                dict(
                    employee=identity,
                    message="Explicit breaks retained; meal/rest classification requires manager review.",
                )
            )
        elif (slot["start"], slot["end"]) in STANDARD:
            automatic.append((identity, slot))
        else:
            warnings.append(
                dict(
                    employee=identity,
                    message="No automatic break profile for these shift hours; enter employee breaks.",
                )
            )

    slot_windows = {key: window(slot) for key, slot in positions.items()}
    relief_view = {
        e["id"]: (
            dict(e, skills=list(dict.fromkeys(list(e["skills"]) + list(ZONE_ROLES))))
            if set(e.get("skills", [])) & set(ZONE_ROLES)
            else e
        )
        for e in people
    }
    person_windows = {e["id"]: window(e) for e in people}
    person_pauses = {e["id"]: pause_windows(e) for e in people}

    def on_break(identity, a, b, schedule):
        return any(
            overlaps(a, b, x, y) for x, y in schedule.get(identity, ())
        )

    def by_employee(schedule):
        grouped = {}
        for p in schedule:
            grouped.setdefault(p["employee"], []).append(
                (p["start_minute"], p["end_minute"])
            )
        return grouped

    def interval(a, b, schedule, previous=None, load=None):
        schedule = by_employee(schedule)
        active = {
            key: slot
            for key, slot in positions.items()
            if slot_windows[key][0] <= a and b <= slot_windows[key][1]
        }
        primary = {
            key: base[key]
            for key in active
            if key in base
            and not on_break(base[key], a, b, schedule)
            and not unavailable(base[key], a, b)
        }
        # Only zone positions need relief. Depot-wide work (Vehicle Cleaners,
        # Tech Runners, Vehicle Operators) simply pauses during a break.
        away = {
            key: slot
            for key, slot in active.items()
            if key in base and key not in primary
        }
        absent = {key: slot for key, slot in away.items() if slot.get("zone")}
        exempt = set(away) - set(absent)
        candidates = []
        working = {identity: active[key] for key, identity in primary.items()}
        for original in people:
            identity = original["id"]
            if on_break(identity, a, b, schedule) or unavailable(identity, a, b):
                continue
            if any(overlaps(a, b, x, y) for x, y in person_pauses[identity]):
                continue
            # A primary employee is available for extra responsibility only while
            # actually working their own staffed position.
            if identity in home_slots and identity not in working:
                continue
            candidates.append(relief_view[identity])

        def permitted(person, slot):
            identity = person["id"]
            if identity == base.get(slot["key"]):
                return False
            if identity in homes and homes[identity] != slot["location"]:
                return False
            own = working.get(identity)
            if own is None:
                return True  # Unassigned qualified standby: one position only.
            source, target = slot.get("zone"), own.get("zone")
            if not source or not target:
                return False  # Roving work cannot be silently combined with a position.
            neighbors = (
                places.get(slot["location"], {})
                .get("zone_neighbors", {})
                .get(source, [])
            )
            return target == source or target in neighbors

        def cost(person, slot):
            own = working.get(person["id"])
            neighbors = (
                places.get(slot["location"], {})
                .get("zone_neighbors", {})
                .get(slot.get("zone"), [])
            )
            rank = (
                0
                if own is None
                else (
                    1
                    if own.get("zone") == slot.get("zone")
                    else 2 + neighbors.index(own["zone"])
                )
            )
            continuity = 0 if (previous or {}).get(slot["key"]) == person["id"] else 1
            # Keep the same reliever for a whole break where possible, so a
            # break is covered by one person instead of 5-minute pieces. Then
            # share cover duty equally: whoever has covered the fewest breaks
            # so far this shift goes first; the nearest zone only breaks ties.
            covered = (load or {}).get(person["id"], 0)
            return continuity * 1000000 + covered * 10000 + rank * 100

        requirements = [dict(slot, need=1, **stamp(a, b)) for slot in absent.values()]
        # generate() builds keys from IDs. Preserve original position keys when a
        # multi-person requirement contributes only one absent position.
        for requirement, key in zip(requirements, absent):
            requirement["id"] = key
        matched = (
            generate(
                candidates,
                requirements,
                work_date,
                assignment_allowed=lambda person, slot: permitted(
                    person, dict(slot, key=slot["id"])
                ),
                position_cost=lambda slot: -100000 if slot.get("zone") else 0,
                assignment_cost=lambda person, slot: cost(
                    person, dict(slot, key=slot["id"])
                ),
            )
            if requirements
            else {}
        )
        relief = {key.rsplit(":", 1)[0]: identity for key, identity in matched.items()}
        return active, primary, relief, exempt

    def gap_minutes(a, b, schedule):
        points = {a, b}
        for span in slot_windows.values():
            points.update(t for t in span if a < t < b)
        for identity, span in person_windows.items():
            points.update(t for t in span if a < t < b)
            for x, y in person_pauses[identity]:
                points.update(t for t in (x, y) if a < t < b)
        for pause in schedule:
            points.update(
                t for t in (pause["start_minute"], pause["end_minute"]) if a < t < b
            )
        for periods in busy.values():
            for x, y in periods:
                points.update(t for t in (x, y) if a < t < b)
        total = 0
        points = sorted(points)
        for x, y in zip(points, points[1:]):
            active, primary, relief, exempt = interval(x, y, schedule)
            total += (len(active) - len(primary) - len(relief) - len(exempt)) * (
                y - x
            )
        return total

    # Schedule by break round so all first breaks are reserved before lunches.
    # Search 5-minute steps, bounded to keep rest periods in their work periods
    # and the first meal at/before elapsed hour five. Never shrink a break.
    for round_index in range(4):
        for identity, slot in automatic:
            vo = slot["role"] == "L2 VO"
            if vo and round_index == 3:
                continue
            offset, duration, label, paid, latest = [
                (90, 15, "Rest 1", True, 180),
                (210, 60 if vo else 30, "Lunch 1", False, 300),
                (315, 15, "Rest 2", True, 405 if vo else 375),
                (390, 30, "Lunch 2", False, 480),
            ][round_index]
            start, end = window(slot)
            prior = [p["end_minute"] for p in pauses if p["employee"] == identity]
            earliest = max(start + offset, max(prior, default=start) + 15)
            latest = min(
                start + latest, end - duration - (0 if round_index == 3 else 15)
            )
            choices = []
            for a in range(earliest, latest + 1, 5):
                pause = dict(
                    employee=identity,
                    location=slot["location"],
                    label=label,
                    source="automatic",
                    paid=paid,
                    **stamp(a, a + duration),
                )
                if unavailable(identity, a, a + duration):
                    continue
                before = gap_minutes(a, a + duration, pauses)
                after = gap_minutes(a, a + duration, pauses + [pause])
                duplicate = sum(
                    p["start_minute"] == a
                    and p["location"] == slot["location"]
                    and p["label"] == label
                    for p in pauses
                )
                # Minutes this break overlaps colleagues' breaks at the depot.
                # Spreading breaks out lets one reliever cover a whole break
                # instead of handing over when the reliever's own break starts.
                overlap = sum(
                    max(0, min(a + duration, p["end_minute"]) - max(a, p["start_minute"]))
                    for p in pauses
                    if p["location"] == slot["location"] and p["employee"] != identity
                )
                choices.append((after - before, duplicate, overlap, a, pause))
                if after == before and overlap == 0 and duplicate == 0:
                    break
            if choices:
                chosen = min(choices, key=lambda item: item[:4])
                pauses.append(chosen[4])
                if chosen[1]:
                    warnings.append(
                        dict(
                            employee=identity,
                            message=f"{label} shares a start time; distinct starts could not be preferred without increasing coverage gaps within the timing window.",
                        )
                    )
            else:
                warnings.append(
                    dict(
                        employee=identity,
                        message=f"{label} could not be scheduled within its timing window.",
                    )
                )

    start = min((window(s)[0] for s in shifts), default=0)
    end = max((window(s)[1] for s in shifts), default=0)
    points = {start, end}
    for record in list(shifts) + list(people):
        points.update(t for t in window(record) if start < t < end)
    for person in people:
        for x, y in pause_windows(person):
            points.update(t for t in (x, y) if start < t < end)
    for pause in pauses:
        points.update((pause["start_minute"], pause["end_minute"]))
    for periods in busy.values():
        for x, y in periods:
            points.update(t for t in (x, y) if start < t < end)
    points = sorted(points)
    blocks, gaps, previous, load = [], [], {}, {}
    for a, b in zip(points, points[1:]):
        active, primary, relief, exempt = interval(a, b, pauses, previous, load)
        for key, identity in relief.items():
            if previous.get(key) != identity:
                load[identity] = load.get(identity, 0) + 1
        previous = relief
        for key, slot in active.items():
            common = dict(
                slot=key,
                shift=slot["id"],
                location=slot["location"],
                zone=slot.get("zone", ""),
                role=slot["role"],
                task=slot.get("task", ""),
                **stamp(a, b),
            )
            if key in primary:
                blocks.append(
                    dict(common, employee=primary[key], kind="primary", relief_for=None)
                )
            elif key in relief:
                identity = relief[key]
                homes.setdefault(identity, slot["location"])
                blocks.append(
                    dict(
                        common,
                        employee=identity,
                        kind="relief",
                        relief_for=base[key],
                        concurrent=identity in primary.values(),
                    )
                )
            elif key not in exempt:
                gaps.append(common)

    def merge(rows):
        grouped = {}
        for row in rows:
            key = tuple(
                sorted(
                    (k, str(v))
                    for k, v in row.items()
                    if k
                    not in {
                        "start",
                        "end",
                        "start_day",
                        "end_day",
                        "start_minute",
                        "end_minute",
                    }
                )
            )
            group = grouped.setdefault(key, [])
            if group and group[-1]["end_minute"] == row["start_minute"]:
                group[-1].update(
                    end=row["end"], end_day=row["end_day"], end_minute=row["end_minute"]
                )
            else:
                group.append(dict(row))
        return sorted(
            [r for group in grouped.values() for r in group],
            key=lambda r: (r["start_minute"], r.get("slot", "")),
        )

    employed = set(base.values()) | {r["employee"] for r in blocks}
    # Include supplied breaks for partial-shift relief workers as well.
    for identity in employed - set(profiles):
        person = by_id[identity]
        for a, b in pause_windows(person):
            if overlaps(start, end, a, b):
                pauses.append(
                    dict(
                        employee=identity,
                        location=homes.get(identity, ""),
                        label="Employee break",
                        source="manual",
                        paid=None,
                        **stamp(max(start, a), min(end, b)),
                    )
                )
    pauses = [p for p in pauses if p["employee"] in employed]
    warnings = [w for w in warnings if w["employee"] in employed]
    merged_blocks = merge(blocks)
    for pause in pauses:
        pause["relief"] = [
            dict(
                employee=r["employee"],
                zone=r["zone"],
                start=r["start"],
                end=r["end"],
                start_day=r["start_day"],
                end_day=r["end_day"],
            )
            for r in merged_blocks
            if r.get("relief_for") == pause["employee"]
            and overlaps(
                r["start_minute"],
                r["end_minute"],
                pause["start_minute"],
                pause["end_minute"],
            )
        ]
    return dict(
        automatic=True,
        policy="depot-breaks-v1",
        blocks=merged_blocks,
        gaps=merge(gaps),
        breaks=sorted(pauses, key=lambda p: (p["start_minute"], p["employee"])),
        warnings=warnings,
    )
