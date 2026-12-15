"""Bounded, additive CSV batch imports with a shared preview/commit validator."""

import copy
import csv
import hashlib
import io
import json
import re
from uuid import uuid4
from .service import employee_record, shift_record, clock
from .depot_rules import COUNT_COLUMNS, SHIFT_LIMIT, EMPLOYEE_LIMIT, POSITION_LIMIT, LOCATION_LIMIT, DEFAULT_TASKS
from .depot_import import expand_depots

MAX_FILES = 8
MAX_FILE_BYTES = 2_500_000
MAX_BATCH_BYTES = 6_000_000
MAX_ROWS = 12_000


class ImportValidationError(ValueError):
    def __init__(self, errors):
        self.errors = errors[:50]
        super().__init__(
            "Fix the CSV errors before importing. No records have been saved."
        )


EMPLOYEE_COLUMNS = {
    "employee_id",
    "name",
    "title",
    "role",
    "skills",
    "days",
    "start",
    "end",
    "preferred_location_1",
    "preferred_location_2",
    "preferred_location_3",
    "prefs",
    "blocked",
    "off",
    "active",
    "breaks",
    "level",
    "work_phone",
    "email",
}
LOCATION_COLUMNS = {
    "name",
    "area",
    "color",
    "shift",
    "start",
    "end",
    "role",
    "need",
    "required_l1",
    "required_l2",
}
LOCATION_COLUMNS |= {
    "zone_count",
    "zone_neighbors",
    "zone_names",
    "depot_type",
    "zone",
    "scope",
    "task",
    *COUNT_COLUMNS,
}
# The company's simple depot format (3.2):
# Location | Depot Type | Number of Zones | Number of L1 | Number L2 | VC |
# Tech Runner | Vehicle Operators
SIMPLE_DEPOT_ALIASES = {
    "number_of_l1": "required_l1",
    "number_l1": "required_l1",
    "l1": "required_l1",
    "number_of_l2": "required_l2_fds",
    "number_l2": "required_l2_fds",
    "l2": "required_l2_fds",
    "vc": "required_vehicle_cleaners",
    "number_of_vc": "required_vehicle_cleaners",
    "vehicle_cleaners": "required_vehicle_cleaners",
    "vehicle_cleaner": "required_vehicle_cleaners",
    "tech_runner": "required_tech_runners",
    "tech_runners": "required_tech_runners",
    "number_of_tech_runners": "required_tech_runners",
    "vehicle_operators": "required_l2_vo",
    "vehicle_operator": "required_l2_vo",
    "number_of_vehicle_operators": "required_l2_vo",
}
STANDARD_SHIFTS = [
    ("Morning", "06:00", "15:00"),
    ("Afternoon", "14:00", "23:00"),
    ("Night", "22:00", "07:00"),
]
SHIFT_CHOICES = {
    "three": STANDARD_SHIFTS,
    "morning": STANDARD_SHIFTS[:1],
    "afternoon": STANDARD_SHIFTS[1:2],
    "overnight": STANDARD_SHIFTS[2:],
}
ALIASES = {
    "neighboring_zones": "zone_neighbors",
    "number_of_zones": "zone_count",
    "zones": "zone_count",
    "required_fds": "required_l2_fds",
    "required_vo": "required_l2_vo",
    "required_l2_fleet_deployment_specialist": "required_l2_fds",
    "required_l2_vehicle_operators": "required_l2_vo",
    "required_l2_vehicle_operator": "required_l2_vo",
    "required_l2_fleet_deployment_specialists": "required_l2_fds",
    "required_vehicle_cleaner": "required_vehicle_cleaners",
    "required_tech_runner": "required_tech_runners",
    "break_schedule": "breaks",
    "employee_level": "level",
    "phone": "work_phone",
    "phone_number": "work_phone",
    "work_phone_number": "work_phone",
    "mobile": "work_phone",
    "work_mobile": "work_phone",
    "work_email": "email",
    "email_address": "email",
    "job_level": "level",
    "employee_name": "name",
    "location_name": "name",
    "location": "name",
    "available_days": "days",
    "start_time": "start",
    "end_time": "end",
    "shift_name": "shift",
    "staffing_needed": "need",
}
DAYS = {
    "monday": "Mon",
    "tuesday": "Tue",
    "wednesday": "Wed",
    "thursday": "Thu",
    "friday": "Fri",
    "saturday": "Sat",
    "sunday": "Sun",
}


def fingerprint(files, version):
    return hashlib.sha256(
        json.dumps(
            {"files": files, "version": version},
            sort_keys=True,
            ensure_ascii=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def cells(value):
    return [x.strip() for x in value.split(";") if x.strip()]


def canonical_time(value):
    if not isinstance(value, str):
        raise ValueError("Use HH:MM text for staffing and availability times.")
    value = value.strip()
    if re.fullmatch(r"\d:\d{2}", value):
        value = "0" + value
    return value


def parse_file(file):
    name = file["name"]
    kind = file["kind"]
    content = file["content"]
    try:
        reader = csv.reader(
            io.StringIO(content.lstrip("\ufeff"), newline=""), strict=True
        )
        raw = next(reader, None)
        if not raw:
            raise ValueError("The CSV is empty.")
        normalized = [re.sub(r"[\s-]+", "_", x.strip().lower()) for x in raw]
        simple = kind == "locations" and any(
            x in SIMPLE_DEPOT_ALIASES for x in normalized
        )
        header = [
            (SIMPLE_DEPOT_ALIASES.get(x) if simple else None) or ALIASES.get(x, x)
            for x in normalized
        ]
        if any(not x for x in header) or len(set(header)) != len(header):
            raise ValueError(
                "Header names must be nonempty and unique after normalization."
            )
        allowed = EMPLOYEE_COLUMNS if kind == "employees" else LOCATION_COLUMNS
        unknown = set(header) - allowed
        if unknown:
            raise ValueError(
                "Unknown columns: "
                + ", ".join(sorted(unknown))
                + ". Use the matching CSV template."
            )
        required = {"name", "days", "start", "end"} if kind == "employees" else {"name"}
        if not required <= set(header):
            raise ValueError(
                "Missing required columns: "
                + ", ".join(sorted(required - set(header)))
                + "."
            )
        if simple:
            if "depot_type" not in header or "zone_count" not in header:
                raise ValueError(
                    "Depot files need Location, Depot Type, Number of Zones, Number of L1, Number L2, VC, Tech Runner and Vehicle Operators columns."
                )
        expand_to = SHIFT_CHOICES.get(file.get("staffing_shifts"))
        if kind == "employees" and not {"role", "skills"} & set(header):
            raise ValueError("Include a role or skills column.")
        modern = kind == "locations" and bool(
            set(header)
            & {
                "zone_count",
                "zone_neighbors",
                "zone_names",
                "zone",
                "scope",
                "depot_type",
                "required_l2_fds",
                "required_l2_vo",
                "required_tech_runners",
                "required_vehicle_cleaners",
            }
        )
        level_requirements = (
            not modern
            and kind == "locations"
            and bool({"required_l1", "required_l2"} & set(header))
        )
        if level_requirements:
            if not {"required_l1", "required_l2"} <= set(header):
                raise ValueError("Include both Required L1 and Required L2 columns.")
            if {"shift", "start", "end", "role", "need"} & set(header):
                raise ValueError(
                    "Use either Required L1/Required L2 or detailed shift columns, not both."
                )
            start = clock(file.get("staffing_start"))
            end = clock(file.get("staffing_end"))
            if end == start:
                raise ValueError("Staffing start and end must differ.")
        rows = []
        seen_locations = set()
        for values in reader:
            line = reader.line_num
            if not values or not any(v.strip() for v in values):
                continue
            if len(values) != len(header):
                raise ValueError(
                    f"Row {line}: column count differs from the header. Quote cells containing commas."
                )
            row = dict(zip(header, (v.strip() for v in values)))
            if simple:
                row["_simple_format"] = True
            if (
                modern
                and expand_to
                and any(k in header for k in COUNT_COLUMNS)
                and not row.get("start")
                and not row.get("end")
            ):
                for shift, start_at, end_at in expand_to:
                    rows.append(
                        (line, dict(row, shift=shift, start=start_at, end=end_at))
                    )
                if len(rows) > MAX_ROWS:
                    raise ValueError(f"More than {MAX_ROWS} rows in this file.")
                continue
            if modern and any(k in header for k in COUNT_COLUMNS):
                row["start"] = canonical_time(
                    row.get("start") or file.get("staffing_start") or ""
                )
                row["end"] = canonical_time(
                    row.get("end") or file.get("staffing_end") or ""
                )
            if level_requirements:
                row["_legacy_levels"] = True
                key = row["name"].casefold()
                if key in seen_locations:
                    raise ValueError(
                        f"Row {line}: duplicate location requirement. Use one row per location."
                    )
                seen_locations.add(key)
                expanded = []
                for level in ("L1", "L2"):
                    count = row["required_" + level.lower()]
                    if not re.fullmatch(r"\d{1,2}", count) or int(count) > 50:
                        raise ValueError(
                            f"Row {line}: Required {level} must be a whole number from 0 to 50. Use 0 when none are needed."
                        )
                    if int(count):
                        expanded.append(
                            (
                                line,
                                dict(
                                    row,
                                    shift="Daily staffing",
                                    start=start,
                                    end=end,
                                    role=level,
                                    need=count,
                                ),
                            )
                        )
                rows.extend(expanded or [(line, row)])
            else:
                rows.append((line, row))
            if len(rows) > MAX_ROWS:
                raise ValueError(f"More than {MAX_ROWS} rows in this file.")
        if not rows:
            raise ValueError("The CSV contains no data rows.")
        return rows
    except (csv.Error, ValueError) as error:
        raise ImportValidationError(
            [{"file": name, "row": None, "message": str(error)}]
        ) from None


def prepare_import(state, files):
    """Add the files' records, or with replace=True make them the current roster.

    Replace (the daily upload) treats each uploaded kind as complete: locations,
    their staffing and employees missing from the new files are removed from the
    current roster, matching ones are updated in place and keep their IDs (so
    preferences, workload history and approved schedules stay linked), and new
    ones are added. Kinds not uploaded are left alone.
    """
    files, scope = resolve_shift_choice(files)
    if not isinstance(files, list) or not any(
        isinstance(f, dict) and f.get("replace") is True for f in files
    ):
        result, summary = _prepare_import(state, files)
        summary["shift"] = scope and scope[0]
        return result, summary
    if scope:
        return replace_shift(state, files, scope)
    kinds = {f.get("kind") for f in files if isinstance(f, dict)}
    base = copy.deepcopy(state)
    old_locations = {l["name"].casefold(): l for l in state["locations"]}
    old_people = state["employees"]
    if "locations" in kinds:
        base["locations"], base["shifts"] = [], []
    if "employees" in kinds:
        base["employees"] = []
    result, summary = _prepare_import(base, files)
    if "locations" in kinds:
        remap = {}
        for location in result["locations"]:
            old = old_locations.get(location["name"].casefold())
            if old:
                remap[location["id"]] = old["id"]
                location["id"] = old["id"]
                ids = old.get("zone_ids", {})
                if "zone_ids" in location:
                    location["zone_ids"] = {
                        z: ids.get(z, v) for z, v in location["zone_ids"].items()
                    }
        for shift in result["shifts"]:
            shift["location"] = remap.get(shift["location"], shift["location"])
        valid = {l["id"] for l in result["locations"]}
        for person in result["employees"]:
            person["prefs"] = [
                i for i in (remap.get(x, x) for x in person.get("prefs", [])) if i in valid
            ]
            person["blocked"] = [
                i for i in (remap.get(x, x) for x in person.get("blocked", [])) if i in valid
            ]
        summary["locations_updated"] = len(remap)
        summary["locations_removed"] = len(old_locations) - len(remap)
        summary["shifts_replaced"] = len(state["shifts"])
    if "employees" in kinds:
        by_external = {e["external_id"]: e for e in old_people if e.get("external_id")}
        by_name = {}
        for e in old_people:
            by_name.setdefault(e["name"].casefold(), []).append(e)
        kept = set()
        for person in result["employees"]:
            old = by_external.get(person.get("external_id"))
            if not old and not person.get("external_id"):
                matches = [e for e in by_name.get(person["name"].casefold(), []) if not e.get("external_id")]
                old = matches[0] if len(matches) == 1 else None
            if old and old["id"] not in kept:
                person["id"] = old["id"]
                kept.add(old["id"])
                for key in ("work_phone", "email"):
                    if old.get(key) and not person.get(key):
                        person[key] = old[key]
        summary["employees_updated"] = len(kept)
        summary["employees_removed"] = len(old_people) - len(kept)
        if keeps_people(files):
            _keep_missing(result, old_people, kept, summary)
    summary["replace"] = True
    return result, summary


def keeps_people(files):
    """People is the permanent company record: keep=True never removes anyone."""
    return any(isinstance(f, dict) and f.get("keep") is True for f in files)


def _keep_missing(result, previous, kept, summary):
    """Put back people who are not in this upload (they are off that shift today)."""
    present = {e["id"] for e in result["employees"]}
    back = [copy.deepcopy(e) for e in previous if e["id"] not in kept and e["id"] not in present]
    valid = {l["id"] for l in result["locations"]}
    for person in back:
        person["prefs"] = [i for i in person.get("prefs", []) if i in valid]
        person["blocked"] = [i for i in person.get("blocked", []) if i in valid]
    result["employees"].extend(back)
    summary["employees_kept"] = len(back)
    summary["employees_removed"] = 0


def resolve_shift_choice(files):
    """Resolve staffing_shifts="auto" from the employees in the same upload.

    Returns (files, scope). scope is the one standard shift (name, start, end)
    this upload covers, or None for a whole day / custom hours.
    """
    if not isinstance(files, list):
        return files, None
    hours = set()
    for f in files:
        if isinstance(f, dict) and f.get("kind") == "employees":
            try:
                rows = parse_file(f)
            except ImportValidationError:
                return files, None  # The real validation reports the problem.
            for _, row in rows:
                hours.add((canonical_time(row.get("start", "")), canonical_time(row.get("end", ""))))
    standard = {(a, b): name for name, a, b in STANDARD_SHIFTS}
    detected = [standard[h] for h in hours if h in standard]
    auto = (
        next(k for k, v in SHIFT_CHOICES.items() if v[0][0] == detected[0] and len(v) == 1)
        if len(detected) == 1 and len(hours) == 1
        else "three"
    )
    out = []
    for f in files:
        if isinstance(f, dict) and f.get("kind") == "locations" and f.get("staffing_shifts") == "auto":
            f = dict(f, staffing_shifts=auto)
        out.append(f)
    choices = {
        f.get("staffing_shifts") for f in out if isinstance(f, dict) and f.get("kind") == "locations"
    }
    if choices:
        single = choices.pop() if len(choices) == 1 else None
        shift = SHIFT_CHOICES.get(single)
        return out, (shift[0] if shift and len(shift) == 1 else None)
    # Employees only: scoped when everyone works the same standard shift.
    if len(hours) == 1 and len(detected) == 1:
        return out, next(s for s in STANDARD_SHIFTS if s[0] == detected[0])
    return out, None


def replace_shift(state, files, scope):
    """Daily update for one shift: only that shift's staffing and staff change.

    Positions for the uploaded shift are replaced at every depot (depots missing
    from the file lose this shift's positions only). Employees who work this
    shift's hours are replaced by the file's employees; staff on other shifts,
    other shifts' positions and depots themselves are kept.
    """
    name, start, end = scope
    kinds = {f.get("kind") for f in files if isinstance(f, dict)}
    on_shift = lambda record: (record.get("start"), record.get("end")) == (start, end)
    base = copy.deepcopy(state)
    old_locations = {l["name"].casefold(): l for l in state["locations"]}
    if "locations" in kinds:
        # Depots in this upload are rebuilt from the file; others stay as they
        # are so employees can still name them as preferences.
        uploaded = {
            row.get("name", "").casefold()
            for f in files
            if isinstance(f, dict) and f.get("kind") == "locations"
            for _, row in parse_file(f)
        }
        base["locations"] = [l for l in base["locations"] if l["name"].casefold() not in uploaded]
        base["shifts"] = []
    incoming_ids, incoming_names = set(), set()
    if "employees" in kinds:
        for f in files:
            if isinstance(f, dict) and f.get("kind") == "employees":
                for _, row in parse_file(f):
                    if row.get("employee_id"):
                        incoming_ids.add(row["employee_id"])
                    else:
                        incoming_names.add(row.get("name", "").casefold())
        base["employees"] = [
            e
            for e in state["employees"]
            if not on_shift(e)
            and e.get("external_id") not in incoming_ids
            and not (not e.get("external_id") and e["name"].casefold() in incoming_names)
        ]
    replaced_people = [e for e in state["employees"] if e not in base["employees"]] if "employees" in kinds else []
    result, summary = _prepare_import(base, files)
    if "locations" in kinds:
        remap, merged = {}, []
        fresh = {l["name"].casefold(): l for l in result["locations"]}
        for key, old in old_locations.items():
            new = fresh.pop(key, None)
            if new is None:
                merged.append(old)
                continue
            remap[new["id"]] = old["id"]
            keep = dict(old)
            if len(new.get("zones", [])) > len(old.get("zones", [])):
                ids = old.get("zone_ids", {})
                keep.update(
                    zones=new["zones"],
                    zone_neighbors=new.get("zone_neighbors", {}),
                    zone_ids={z: ids.get(z, v) for z, v in new.get("zone_ids", {}).items()},
                )
            if new.get("depot_type"):
                keep["depot_type"] = new["depot_type"]
            merged.append(keep)
        merged.extend(fresh.values())
        result["locations"] = merged
        for shift in result["shifts"]:
            shift["location"] = remap.get(shift["location"], shift["location"])
        result["shifts"] = [s for s in state["shifts"] if not on_shift(s)] + result["shifts"]
        valid = {l["id"] for l in merged}
        for person in result["employees"]:
            person["prefs"] = [i for i in (remap.get(x, x) for x in person.get("prefs", [])) if i in valid]
            person["blocked"] = [i for i in (remap.get(x, x) for x in person.get("blocked", [])) if i in valid]
        summary["locations_updated"] = len(remap)
        summary["locations_removed"] = 0
    if "employees" in kinds:
        by_external = {e["external_id"]: e for e in replaced_people if e.get("external_id")}
        by_name = {}
        for e in replaced_people:
            by_name.setdefault(e["name"].casefold(), []).append(e)
        kept = set()
        incoming = {e["id"] for e in result["employees"]} - {e["id"] for e in base["employees"]}
        for person in result["employees"]:
            if person["id"] not in incoming:
                continue
            old = by_external.get(person.get("external_id"))
            if not old and not person.get("external_id"):
                matches = [e for e in by_name.get(person["name"].casefold(), []) if not e.get("external_id")]
                old = matches[0] if len(matches) == 1 else None
            if old and old["id"] not in kept:
                person["id"] = old["id"]
                kept.add(old["id"])
                for key in ("work_phone", "email"):
                    if old.get(key) and not person.get(key):
                        person[key] = old[key]
        summary["employees_updated"] = len(kept)
        summary["employees_removed"] = len(replaced_people) - len(kept)
        if keeps_people(files):
            _keep_missing(result, replaced_people, kept, summary)
    summary["replace"] = True
    summary["shift"] = name
    return result, summary


def _prepare_import(state, files):
    if not isinstance(files, list) or not 1 <= len(files) <= MAX_FILES:
        raise ImportValidationError(
            [
                {
                    "file": "Batch",
                    "row": None,
                    "message": f"Choose 1–{MAX_FILES} CSV files.",
                }
            ]
        )
    total = 0
    errors = []
    parsed = []
    seen_files = set()
    for file in files:
        if not isinstance(file, dict):
            raise ImportValidationError(
                [{"file": "Batch", "row": None, "message": "Invalid file entry."}]
            )
        name = file.get("name")
        kind = file.get("kind")
        content = file.get("content")
        if (
            not isinstance(name, str)
            or not 1 <= len(name) <= 180
            or not name.lower().endswith(".csv")
        ):
            errors.append(
                {
                    "file": "Batch",
                    "row": None,
                    "message": "Each file needs a CSV filename of at most 180 characters.",
                }
            )
            continue
        if kind not in ("employees", "locations") or not isinstance(content, str):
            errors.append(
                {
                    "file": name,
                    "row": None,
                    "message": "Choose Employees or Locations as the file type.",
                }
            )
            continue
        size = len(content.encode("utf-8"))
        total += size
        if size > MAX_FILE_BYTES:
            errors.append(
                {"file": name, "row": None, "message": "File exceeds 500 KB."}
            )
            continue
        signature = (kind, hashlib.sha256(content.encode()).hexdigest())
        if signature in seen_files:
            errors.append(
                {
                    "file": name,
                    "row": None,
                    "message": "The same CSV content was selected more than once.",
                }
            )
            continue
        seen_files.add(signature)
        try:
            parsed.append((name, kind, parse_file(file)))
        except ImportValidationError as error:
            errors.extend(error.errors)
    if total > MAX_BATCH_BYTES:
        errors.append(
            {"file": "Batch", "row": None, "message": "Combined files exceed 2 MB."}
        )
    if sum(len(rows) for _, _, rows in parsed) > MAX_ROWS:
        errors.append(
            {
                "file": "Batch",
                "row": None,
                "message": f"A batch can contain at most {MAX_ROWS:,} data rows.",
            }
        )
    if errors:
        raise ImportValidationError(errors)
    parsed, depot_errors = expand_depots(
        parsed, state["locations"], state.get("zone_roles", ["L1", "L2 FDS"])
    )
    if depot_errors:
        raise ImportValidationError(depot_errors)
    result = copy.deepcopy(state)
    locations = {l["name"].casefold(): l for l in result["locations"]}
    initial_locations = set(locations)
    new_locations = []
    reused = set()
    new_shifts = []
    new_employees = []
    signatures = {
        (
            s["location"],
            s["name"].casefold(),
            s["start"],
            s["end"],
            s["role"].casefold(),
            s.get("zone", "").casefold(),
        )
        for s in result["shifts"]
    }
    location_rows = set()
    # All location files are validated first, regardless of the selection order.
    for name, kind, rows in parsed:
        if kind != "locations":
            continue
        for line, row in rows:
            try:
                label = row["name"]
                if not label or len(label) > 180:
                    raise ValueError("Location name must contain 1–180 characters.")
                key = label.casefold()
                area = row.get("area", "")
                color = row.get("color", "")
                if len(area) > 180:
                    raise ValueError("Area must contain at most 180 characters.")
                if color and not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                    raise ValueError(
                        "Color must be a six-digit hex color, for example #6475d7."
                    )
                if key in locations:
                    location = locations[key]
                    if (area and area != location["area"]) or (
                        color and color.lower() != location["color"].lower()
                    ):
                        raise ValueError(
                            "Location already exists with different details. Edit it separately; CSV imports never overwrite locations."
                        )
                    if key in initial_locations:
                        reused.add(key)
                else:
                    if len(result["locations"]) >= LOCATION_LIMIT:
                        raise ValueError(f"A company can import at most {LOCATION_LIMIT} locations.")
                    location = dict(
                        id=str(uuid4()),
                        name=label,
                        area=area,
                        color=color or "#6475d7",
                        **row.get("_layout", {}),
                        zones=row.get("_zones", []),
                        depot_type=row.get("depot_type", ""),
                    )
                    result["locations"].append(location)
                    locations[key] = location
                    new_locations.append(location)
                staffing = [
                    row.get(k, "") for k in ("shift", "start", "end", "role", "need")
                ]
                row_signature = (key, row.get("zone", ""), tuple(staffing))
                if row_signature in location_rows:
                    raise ValueError("Duplicate location/shift row in this batch.")
                location_rows.add(row_signature)
                if any(staffing):
                    if not all(
                        row.get(k, "") for k in ("start", "end", "role", "need")
                    ):
                        raise ValueError(
                            "For staffing, provide start, end, role, and need together. shift is optional."
                        )
                    if not re.fullmatch(r"\d{1,2}", row["need"]):
                        raise ValueError(
                            "People needed must be a whole number from 0 to 50."
                        )
                    shift = shift_record(
                        dict(
                            location=location["id"],
                            name=row.get("shift") or "Day shift",
                            start=canonical_time(row["start"]),
                            end=canonical_time(row["end"]),
                            role=row["role"],
                            need=int(row["need"]),
                            zone=row.get("zone", ""),
                            task=row.get("task", ""),
                        ),
                        result,
                        str(uuid4()),
                    )
                    signature = (
                        shift["location"],
                        shift["name"].casefold(),
                        shift["start"],
                        shift["end"],
                        shift["role"].casefold(),
                        shift.get("zone", "").casefold(),
                    )
                    if signature in signatures:
                        raise ValueError(
                            "This shift already exists. Edit it separately rather than importing it twice."
                        )
                    if len(result["shifts"]) >= SHIFT_LIMIT:
                        raise ValueError(f"Import would exceed {SHIFT_LIMIT:,} shift templates.")
                    signatures.add(signature)
                    result["shifts"].append(shift)
                    new_shifts.append(shift)
            except (ValueError, KeyError) as error:
                errors.append({"file": name, "row": line, "message": str(error)})
            if len(errors) >= 50:
                break
    if sum(s["need"] for s in result["shifts"]) > POSITION_LIMIT:
        errors.append(
            {
                "file": "Locations",
                "row": None,
                "message": f"Combined recurring staffing exceeds the {POSITION_LIMIT:,} daily position limit.",
            }
        )
    existing_ids = {
        e.get("external_id") for e in result["employees"] if e.get("external_id")
    }
    people_by_name = {}
    for e in result["employees"]:
        people_by_name.setdefault(e["name"].casefold(), []).append(e)
    for name, kind, rows in parsed:
        if kind != "employees":
            continue
        for line, row in rows:
            try:
                if len(result["employees"]) >= EMPLOYEE_LIMIT:
                    raise ValueError(f"Import would exceed {EMPLOYEE_LIMIT:,} employees.")
                external = row.get("employee_id", "")
                if len(external) > 80:
                    raise ValueError("employee_id must contain at most 80 characters.")
                if external and external in existing_ids:
                    raise ValueError(
                        "employee_id already exists. Imports add employees; edit existing employees separately."
                    )
                name_matches = people_by_name.get(row["name"].casefold(), [])
                if name_matches and (
                    not external or any(not e.get("external_id") for e in name_matches)
                ):
                    raise ValueError(
                        "An employee with this name already exists. Use distinct employee_id values for different people with the same name; edit existing records separately."
                    )
                role = row.get("role", "")
                # The Role column is always one of the employee's skills.
                skills = list(dict.fromkeys(cells(role) + cells(row.get("skills", ""))))
                prefs = [row.get(f"preferred_location_{i}", "") for i in range(1, 4)]
                if any(prefs) and row.get("prefs"):
                    raise ValueError(
                        "Use either the three preferred_location columns or legacy prefs, not both."
                    )
                if row.get("prefs"):
                    prefs = cells(row["prefs"])
                else:
                    nonempty = [i for i, p in enumerate(prefs) if p]
                    if nonempty and nonempty != list(range(len(nonempty))):
                        raise ValueError(
                            "Fill location preferences in order, starting with preferred_location_1."
                        )
                    prefs = [p for p in prefs if p]
                if len(prefs) > 3 or len({p.casefold() for p in prefs}) != len(prefs):
                    raise ValueError(
                        "Provide up to three different locations in ranked order."
                    )

                def resolve(values):
                    out = []
                    for label in values:
                        location = locations.get(label.casefold())
                        if not location:
                            raise ValueError(
                                f"Unknown location: {label}. Include it in a Locations CSV or add it first."
                            )
                        out.append(location["id"])
                    return out

                raw_days = re.split(r"[;,]", row["days"])
                days = []
                for day in raw_days:
                    d = day.strip().lower()
                    if not d:
                        continue
                    canonical = DAYS.get(d) or next(
                        (short for full, short in DAYS.items() if short.lower() == d),
                        None,
                    )
                    if not canonical:
                        raise ValueError(
                            "Days must be Mon;Tue;Wed;Thu;Fri;Sat;Sun, or full day names."
                        )
                    days.append(canonical)
                active = row.get("active", "true").lower()
                if active not in ("", "true", "false", "yes", "no", "1", "0"):
                    raise ValueError("Active must be true or false.")
                employee = employee_record(
                    dict(
                        name=row["name"],
                        title=row.get("title") or role or "Team member",
                        skills=skills,
                        days=days,
                        start=canonical_time(row["start"]),
                        end=canonical_time(row["end"]),
                        prefs=resolve(prefs),
                        blocked=resolve(cells(row.get("blocked", ""))),
                        off=cells(row.get("off", "")),
                        breaks=cells(row.get("breaks", "")),
                        active=active not in ("false", "no", "0"),
                        level=row.get("level", ""),
                        work_phone=row.get("work_phone", ""),
                        email=row.get("email", ""),
                    ),
                    result,
                    str(uuid4()),
                )
                if external:
                    employee["external_id"] = external
                    existing_ids.add(external)
                result["employees"].append(employee)
                new_employees.append(employee)
                people_by_name.setdefault(employee["name"].casefold(), []).append(
                    employee
                )
            except (ValueError, KeyError) as error:
                errors.append({"file": name, "row": line, "message": str(error)})
            if len(errors) >= 50:
                break
    if errors:
        raise ImportValidationError(errors)
    labels = {l["id"]: l["name"] for l in result["locations"]}
    summary = dict(
        files=len(files),
        locations_added=len(new_locations),
        locations_reused=len(reused),
        shifts_added=len(new_shifts),
        employees_added=len(new_employees),
        locations=[
            {
                "name": l["name"],
                "area": l["area"],
                "zones": l.get("zones", []),
                "zone_neighbors": l.get("zone_neighbors", {}),
                "depot_type": l.get("depot_type", ""),
            }
            for l in new_locations
        ],
        shifts=[
            {
                "location": labels[s["location"]],
                "name": s["name"],
                "start": s["start"],
                "end": s["end"],
                "role": s["role"],
                "need": s["need"],
                "zone": s.get("zone", ""),
                "task": s.get("task")
                or result.get("task_defaults", {}).get(
                    s["role"],
                    DEFAULT_TASKS.get(
                        s["role"], "Perform assigned " + s["role"] + " duties"
                    ),
                ),
            }
            for s in new_shifts
        ],
        employees=[
            {
                "name": e["name"],
                "role": e["title"],
                "days": e["days"],
                "breaks": e.get("breaks", []),
                "start": e["start"],
                "end": e["end"],
                "preferences": [labels[p] for p in e["prefs"]],
            }
            for e in new_employees
        ],
    )
    return result, summary
