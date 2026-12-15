"""Staffing entered once per location (6.0) and the positions it creates.

A location keeps its depot types, which shifts it runs and how many people
of each role it needs on each shift. Saving the location rebuilds that
location's positions, so the daily upload only needs the employee file.
"""

import re

SHIFTS = {
    "Morning": ("06:00", "15:00"),
    "Afternoon": ("14:00", "23:00"),
    "Night": ("22:00", "07:00"),
}
TYPES = ("RO", "Validation", "Tech")
# (form key, scheduler role, label). L1 and L2 FDS hold the zones.
ROLES = (
    ("l1", "L1", "L1 Site Coordinator"),
    ("l2", "L2 FDS", "L2 FDS"),
    ("vo", "L2 VO", "L2 Vehicle Operator"),
    ("tr", "Tech Runner", "Tech Runner"),
    ("vc", "Vehicle Cleaner", "Vehicle Cleaner"),
    ("l3", "L3", "L3"),
    ("l4", "L4", "L4"),
    ("l5", "L5", "L5"),
)
ROLE_OF = {key: role for key, role, _ in ROLES}


def shift_name(start, end):
    return next((n for n, (a, b) in SHIFTS.items() if (a, b) == (start, end)), None)


def clean(data, zones):
    """Validate a staffing form: {types, shifts: {Morning: {l1: 3, ...}}}."""
    if not isinstance(data, dict):
        raise ValueError("Staffing must list depot types and shift counts.")
    types = data.get("types")
    if not isinstance(types, list) or not types or any(t not in TYPES for t in types):
        raise ValueError("Choose at least one depot type: RO, Validation or Tech.")
    types = [t for t in TYPES if t in types]
    shifts = data.get("shifts")
    if not isinstance(shifts, dict) or not shifts or any(s not in SHIFTS for s in shifts):
        raise ValueError("Choose at least one shift: Morning, Afternoon or Night.")
    out = {}
    for name in SHIFTS:
        if name not in shifts:
            continue
        counts = shifts[name]
        if not isinstance(counts, dict) or any(k not in ROLE_OF for k in counts):
            raise ValueError(f"{name}: unknown role count.")
        row = {}
        for key in ROLE_OF:
            value = counts.get(key, 0)
            if isinstance(value, str) and re.fullmatch(r"\d{1,3}", value.strip()):
                value = int(value)
            if type(value) is not int or not 0 <= value <= 200:
                raise ValueError(f"{name}: counts must be whole numbers from 0 to 200.")
            row[key] = value
        if row["l1"] + row["l2"] != len(zones):
            raise ValueError(
                f"{name}: zones ({len(zones)}) must equal L1 + L2 "
                f"({row['l1']} + {row['l2']} = {row['l1'] + row['l2']}). One L1 or L2 holds each zone."
            )
        if row["tr"] and "Tech" not in types:
            raise ValueError(f"{name}: Tech Runners are only for Tech depots. Tick Tech or set Tech Runner to 0.")
        if row["vo"] and "Validation" not in types:
            raise ValueError(f"{name}: Vehicle Operators are only for Validation depots. Tick Validation or set VO to 0.")
        out[name] = row
    return dict(types=types, shifts=out)


def nearest(zones):
    """Every zone may relieve every other, nearest zone number first."""
    return {
        zone: sorted((z for z in zones if z != zone), key=lambda z: (abs(zones.index(z) - i), zones.index(z)))
        for i, zone in enumerate(zones)
    }


def rows(location, staffing):
    """Positions for one location: one zone holder per zone, the rest depot-wide."""
    zones = location.get("zones", [])
    short = re.sub(r"[^a-zA-Z0-9]", "", location["id"])[:24]
    result = []
    for name, counts in staffing.get("shifts", {}).items():
        start, end = SHIFTS[name]
        base = dict(location=location["id"], name=name, start=start, end=end, task="")
        cursor = 0
        for key in ("l1", "l2"):
            for _ in range(counts.get(key, 0)):
                zone = zones[cursor]
                cursor += 1
                result.append(dict(base, id=f"st-{short}-{name}-{key}-{cursor}", role=ROLE_OF[key], zone=zone, need=1))
        for key, role, _ in ROLES[2:]:
            if counts.get(key):
                result.append(dict(base, id=f"st-{short}-{name}-{key}", role=role, zone="", need=counts[key]))
    return result


def apply(state, location):
    """Replace a location's positions with the ones its staffing creates."""
    staffing = location.get("staffing")
    if not staffing:
        return
    state["shifts"] = [s for s in state["shifts"] if s["location"] != location["id"]] + rows(location, staffing)


def from_rows(location, shifts):
    """Best-effort staffing form from a location's existing positions."""
    form = {}
    reverse = {role: key for key, role, _ in ROLES}
    reverse["L2"] = "l2"
    for s in shifts:
        if s["location"] != location["id"]:
            continue
        name = shift_name(s["start"], s["end"])
        key = reverse.get(s["role"])
        if not name or not key:
            continue
        row = form.setdefault(name, {k: 0 for k in ROLE_OF})
        row[key] += s["need"]
    kinds = [t for t in TYPES if t.lower() in str(location.get("depot_type", "")).lower()]
    return dict(types=kinds or ["RO"], shifts=form)
