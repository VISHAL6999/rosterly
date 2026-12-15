"""Translate depot totals and per-zone role counts without counting staff twice."""

import re
from .depot_rules import zone_layout
from .depot_rules import COUNT_COLUMNS, zones_from, resolve_zone


DEPOT_KINDS = {"ro": "RO", "validation": "Validation", "tech": "Tech"}


def depot_kinds(depot_type):
    """'RO', 'Validation', 'Tech' or a mix such as 'RO + Tech' or 'Validation/Tech'."""
    parts = [
        p
        for p in re.split(r"\s*(?:\+|/|&|,|\||\band\b|\bmix\b|\bof\b)\s*", depot_type.lower())
        if p.strip()
    ]
    kinds = set()
    for part in parts:
        key = part.strip()
        if key not in DEPOT_KINDS:
            raise ValueError(
                "Depot Type must be RO, Validation, Tech, or a mix such as RO + Tech. Found: "
                + depot_type
            )
        kinds.add(DEPOT_KINDS[key])
    if not kinds:
        raise ValueError("Depot Type is required: RO, Validation, Tech, or a mix.")
    return kinds


def check_simple_depot(row, depot_type, zones):
    """Company rules for the simple depot format.

    Zones = L1 + L2 (one L1 or L2 per zone). Vehicle Cleaners are extra depot
    help. Tech Runners only at Tech depots; Vehicle Operators only at
    Validation depots.
    """
    kinds = depot_kinds(depot_type)

    def count(column):
        value = row.get(column, "") or "0"
        if not re.fullmatch(r"\d{1,2}", value):
            raise ValueError("Counts must be whole numbers from 0 to 50.")
        return int(value)

    l1, l2 = count("required_l1"), count("required_l2_fds")
    if l1 + l2 != len(zones):
        raise ValueError(
            f"Number of Zones ({len(zones)}) must equal Number of L1 + Number L2 ({l1} + {l2} = {l1 + l2})."
        )
    if count("required_tech_runners") and "Tech" not in kinds:
        raise ValueError("Tech Runners are only allowed at a Tech depot. Set Tech Runner to 0 or add Tech to Depot Type.")
    if count("required_l2_vo") and "Validation" not in kinds:
        raise ValueError("Vehicle Operators are only allowed at a Validation depot. Set Vehicle Operators to 0 or add Validation to Depot Type.")


def expand_depots(parsed, existing, auto_zone_roles=("L1", "L2 FDS")):
    errors = []
    meta = {}
    entries = []
    passthrough = []
    existing = {loc["name"].casefold(): loc for loc in existing}

    def error(name, line, message):
        errors.append(dict(file=name, row=line, message=str(message)))

    for name, kind, rows in parsed:
        if kind != "locations":
            passthrough.append((name, kind, rows))
            continue
        for line, row in rows:
            entries.append((name, line, dict(row)))
            key = row["name"].casefold()
            data = meta.setdefault(key, {})
            for field in ("zone_count", "zone_names", "depot_type", "zone_neighbors"):
                value = row.get(field, "")
                if value:
                    if field in data and data[field] != value:
                        error(
                            name,
                            line,
                            "Conflicting depot metadata across location rows: " + field,
                        )
                    data[field] = value
    for name, line, row in entries:
        key = row["name"].casefold()
        data = meta[key]
        old = existing.get(key, {})
        try:
            if "zone_count" in data or "zone_names" in data:
                zones = zones_from(data.get("zone_count"), data.get("zone_names", ""))
                if key in existing and zones != old.get("zones", []):
                    raise ValueError(
                        "Existing zone metadata differs. Edit the location separately before importing."
                    )
            else:
                zones = old.get("zones", [])
            depot_type = data.get("depot_type", old.get("depot_type", ""))
            if len(depot_type) > 80:
                raise ValueError("Depot type must be at most 80 characters.")
            if (
                key in existing
                and data.get("depot_type")
                and depot_type != old.get("depot_type", "")
            ):
                raise ValueError(
                    "Existing depot type differs. Edit it separately before importing."
                )
            neighbors = data.get("zone_neighbors", old.get("zone_neighbors", {}))
            if row.get("_simple_format") and not neighbors:
                # No neighbor column in the simple format: every zone at the
                # depot may relieve every other, nearest zone number first.
                neighbors = {
                    zone: sorted(
                        (z for z in zones if z != zone),
                        key=lambda z: (abs(zones.index(z) - i), zones.index(z)),
                    )
                    for i, zone in enumerate(zones)
                }
            layout = zone_layout(zones, neighbors, old)
            if (
                key in existing
                and "zone_neighbors" in data
                and layout["zone_neighbors"] != old.get("zone_neighbors", {})
            ):
                raise ValueError(
                    "Existing neighboring zones differ. Edit the location separately before importing."
                )
            if row.get("_simple_format"):
                check_simple_depot(row, depot_type, zones)
            row["_layout"] = layout
            row["_zones"] = zones
            row["depot_type"] = depot_type
            row["zone"] = resolve_zone(row.get("zone", ""), zones)
        except ValueError as exc:
            error(name, line, exc)
    if errors:
        return parsed, errors
    formats = {}
    for name, line, row in entries:
        key = (
            row["name"].casefold(),
            row.get("shift") or "Day shift",
            row.get("start", ""),
            row.get("end", ""),
        )
        form = (
            "counts"
            if any(k in row for k in COUNT_COLUMNS) and not row.get("_legacy_levels")
            else "detailed" if row.get("role") or row.get("need") else None
        )
        if form:
            if key in formats and formats[key] != form:
                error(
                    name,
                    line,
                    "Do not mix depot count rows with detailed role/need rows for the same location and shift.",
                )
            formats[key] = form
    if errors:
        return parsed, errors
    groups = {}
    out = {}
    for name, line, row in entries:
        if not any(k in row for k in COUNT_COLUMNS):
            out.setdefault(name, []).append((line, row))
            continue
        # Legacy expanded three-column rows already have explicit staffing fields.
        if row.get("_legacy_levels"):
            out.setdefault(name, []).append((line, row))
            continue
        try:
            if row.get("role") or row.get("need"):
                raise ValueError("Use role count columns or role/need rows, not both.")
            start = row.get("start", "")
            end = row.get("end", "")
            if (
                not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", start)
                or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", end)
                or end == start
            ):
                raise ValueError(
                    "Set staffing hours in the import dialog or provide Start and End."
                )
            scope = row.get("scope", "").lower() or ("zone" if row["zone"] else "total")
            if scope not in ("total", "zone") or (scope == "zone") != bool(row["zone"]):
                raise ValueError(
                    "Scope must be total with no zone, or zone with a declared zone."
                )
            output = False
            for column, role in COUNT_COLUMNS.items():
                if column not in row:
                    continue
                count = row[column]
                if not re.fullmatch(r"\d{1,2}", count) or int(count) > 50:
                    raise ValueError(
                        column
                        + " must be a whole number from 0 to 50. Enter 0 explicitly."
                    )
                key = (
                    row["name"].casefold(),
                    row.get("shift") or "Day shift",
                    start,
                    end,
                    role,
                )
                group = groups.setdefault(
                    key, dict(total=None, zones={}, row=row, name=name, line=line)
                )
                if scope == "total":
                    if group["total"] is not None:
                        raise ValueError(
                            "Duplicate depot total for this role and shift."
                        )
                    group["total"] = int(count)
                    group["total_row"] = (name, line, row)
                else:
                    if row["zone"] in group["zones"]:
                        raise ValueError(
                            "Duplicate zone requirement for this role and shift."
                        )
                    group["zones"][row["zone"]] = (int(count), name, line, row)
                output = True
            if not output:
                raise ValueError("Include at least one required-role count column.")
            out.setdefault(name, []).append(
                (
                    line,
                    {
                        k: v
                        for k, v in row.items()
                        if k not in ("shift", "start", "end", "role", "need")
                    },
                )
            )
        except ValueError as exc:
            error(name, line, exc)
    zone_cursors = {}
    for key, g in sorted(groups.items()):
        zoned = sum(v[0] for v in g["zones"].values())
        if g["total"] is not None and zoned > g["total"]:
            error(
                g["name"],
                g["line"],
                "Zone counts exceed the depot total for "
                + key[-1]
                + ". Totals include zone staff.",
            )
            continue
        for zone, (count, name, line, row) in g["zones"].items():
            if count:
                out.setdefault(name, []).append(
                    (line, dict(row, role=key[-1], need=str(count), shift=key[1]))
                )
        floating = (g["total"] - zoned) if g["total"] is not None else 0
        if floating:
            name, line, row = g["total_row"]
            if not g["zones"] and key[-1] in auto_zone_roles and row.get("_zones"):
                cursor = zone_cursors.get(key[:4], 0)
                distribution = {}
                for n in range(floating):
                    zone = row["_zones"][(cursor + n) % len(row["_zones"])]
                    distribution[zone] = distribution.get(zone, 0) + 1
                zone_cursors[key[:4]] = cursor + floating
                for zone, count in distribution.items():
                    out.setdefault(name, []).append(
                        (
                            line,
                            dict(
                                row,
                                zone=zone,
                                role=key[-1],
                                need=str(count),
                                shift=key[1],
                            ),
                        )
                    )
            else:
                out.setdefault(name, []).append(
                    (
                        line,
                        dict(
                            row, zone="", role=key[-1], need=str(floating), shift=key[1]
                        ),
                    )
                )
    # Metadata-only placeholders are deduplicated; actual requirements retain source rows.
    result = passthrough
    for name, rows in out.items():
        seen = set()
        unique = []
        for line, row in rows:
            if not row.get("role") and not row.get("need"):
                identity = row["name"].casefold()
                if identity in seen:
                    continue
                seen.add(identity)
                row = {
                    k: v for k, v in row.items() if k not in ("start", "end", "shift")
                }
            unique.append((line, row))
        result.append((name, "locations", unique))
    return result, errors
