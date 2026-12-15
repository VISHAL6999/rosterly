"""Company depot vocabulary, declared zones, tasks and recurring break windows."""

import re

SHIFT_LIMIT = 5000
EMPLOYEE_LIMIT = 5000
POSITION_LIMIT = 5000
LOCATION_LIMIT = 500
DEFAULT_TASKS = {
    "L1": "Coordinate site operations and monitor assigned charging/RO area",
    "L2 FDS": "Inspect minor vehicle issues and prepare vehicles for deployment",
    "L2 VO": "Drive and validate vehicles before autonomous deployment",
    "Tech Runner": "Move vehicles and support technical depot operations",
    "Vehicle Cleaner": "Clean vehicles for customer service and provide roving support",
}
COUNT_COLUMNS = {
    "required_l1": "L1",
    "required_l2": "L2",
    "required_l2_fds": "L2 FDS",
    "required_l2_vo": "L2 VO",
    "required_tech_runners": "Tech Runner",
    "required_vehicle_cleaners": "Vehicle Cleaner",
}


def canonical_role(value):
    key = re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()
    return {
        "l1 site co ordinators": "L1",
        "l1 site coordinators": "L1",
        "l2 vehicle operators": "L2 VO",
        "vehicle operators": "L2 VO",
        "l2 fleet deployment specialists": "L2 FDS",
        "l1": "L1",
        "l1 site coordinator": "L1",
        "l1 site co ordinator": "L1",
        "site coordinator": "L1",
        "l2": "L2",
        "fds": "L2 FDS",
        "l2 fds": "L2 FDS",
        "fleet deployment specialist": "L2 FDS",
        "l2 fleet deployment specialist": "L2 FDS",
        "vo": "L2 VO",
        "l2 vo": "L2 VO",
        "vehicle operator": "L2 VO",
        "l2 vehicle operator": "L2 VO",
        "tr": "Tech Runner",
        "tech runner": "Tech Runner",
        "tech runners": "Tech Runner",
        "vc": "Vehicle Cleaner",
        "vehicle cleaner": "Vehicle Cleaner",
        "vehicle cleaners": "Vehicle Cleaner",
    }.get(key, value.strip())


def break_windows(values, start, end):
    if not isinstance(values, list) or len(values) > 6:
        raise ValueError("Provide at most six break windows.")
    output = []
    for value in values:
        if not isinstance(value, str) or not re.fullmatch(
            r"(?:[01]\d|2[0-3]):[0-5]\d-(?:[01]\d|2[0-3]):[0-5]\d", value
        ):
            raise ValueError(
                "Breaks must use HH:MM-HH:MM, separated by semicolons in CSV."
            )
        a, b = value.split("-")
        from .time_windows import window, pause_windows

        x, y = window(dict(start=start, end=end))
        p, q = pause_windows(dict(start=start, end=end, breaks=[value]))[0]
        if not x <= p < q <= y:
            raise ValueError("Each break must be within employee availability.")
        output.append(value)
    from .time_windows import pause_windows

    ordered = sorted(pause_windows(dict(start=start, end=end, breaks=output)))
    if any(a[1] > b[0] for a, b in zip(ordered, ordered[1:])):
        raise ValueError("Employee breaks cannot overlap.")
    output.sort(
        key=lambda v: pause_windows(dict(start=start, end=end, breaks=[v]))[0][0]
    )
    return output


def zones_from(count, names=""):
    labels = (
        [v.strip() for v in names.split(";") if v.strip()]
        if isinstance(names, str)
        else names
    )
    if labels:
        if not isinstance(labels, list) or any(
            not isinstance(v, str) or not 1 <= len(v.strip()) <= 80 for v in labels
        ):
            raise ValueError("Use zone names of 1–80 characters.")
        labels = [v.strip() for v in labels]
    if count in ("", None):
        count = len(labels or [])
    if (
        isinstance(count, bool)
        or not re.fullmatch(r"\d{1,2}", str(count))
        or not 0 <= int(count) <= 50
    ):
        raise ValueError("Number of zones must be a whole number from 0 to 50.")
    count = int(count)
    if labels and (
        len(labels) != count or len(set(x.casefold() for x in labels)) != count
    ):
        raise ValueError("Zone names must be unique and match the number of zones.")
    return labels or [f"Zone {i+1}" for i in range(count)]


def resolve_zone(value, zones):
    if not isinstance(value, str):
        raise ValueError(
            "Choose a declared zone or leave it blank for depot-wide work."
        )
    value = value.strip()
    if not value:
        return ""
    exact = next((z for z in zones if z.casefold() == value.casefold()), None)
    if exact:
        return exact
    key = value.casefold()
    if re.fullmatch(r"(zone\s*)?\d+", key):
        key = "zone " + re.search(r"\d+", key).group().lstrip("0")
    found = next(
        (z for z in zones if z.casefold() == key or z.casefold() == value.casefold()),
        None,
    )
    if not found:
        raise ValueError(f"Unknown zone: {value}. Declare the zone count/names first.")
    return found


def zone_layout(zones, neighbors="", old=None):
    """Ordered, directed relief preferences; IDs survive layout edits."""
    from uuid import uuid4

    old = old or {}
    if isinstance(neighbors, str):
        mapping = {}
        for entry in neighbors.split("|"):
            if not entry.strip():
                continue
            if ">" not in entry:
                raise ValueError("Use Zone 1 > Zone 2, Zone 3 | Zone 2 > Zone 1.")
            source, targets = entry.split(">", 1)
            source = source.strip()
            if source in mapping:
                raise ValueError("Each source zone must appear only once.")
            mapping[source] = [v.strip() for v in targets.split(",") if v.strip()]
    elif isinstance(neighbors, dict):
        mapping = neighbors
    else:
        raise ValueError("Neighboring zones must be text or a zone mapping.")
    clean = {}
    for source, targets in mapping.items():
        if source not in zones or not isinstance(targets, list):
            raise ValueError("Neighboring zones must reference declared zones.")
        if any(
            not isinstance(t, str) or t not in zones or t == source for t in targets
        ):
            raise ValueError("Neighbors must be other declared zones at this location.")
        if len(set(targets)) != len(targets):
            raise ValueError("A neighboring zone cannot be repeated.")
        clean[source] = list(targets)
    ids = old.get("zone_ids", {})
    return dict(
        zone_ids={z: ids.get(z) or str(uuid4()) for z in zones}, zone_neighbors=clean
    )
