# Depot roles, zones, tasks and break coverage

This release supports the three operating patterns described for RO, Tech + RO, and RO + Validation depots. Operations labels are configurable descriptions; the company's staffing rows and employee qualifications decide the assignments.

## Try the supplied example

In an **empty test company**, upload both files in `templates/depot-example/` through Import CSV files. The example is fictional and additive imports do not overwrite existing records.

- Location 1: RO, four zones, two L1s, two L2 FDSs and one roving cleaner.
- Location 2: Tech + RO, four zones, one L1, two L2 FDSs, one Tech Runner and one roving cleaner.
- Location 3: RO + Validation, three zones, one L1, one L2 FDS, two Vehicle Operators together in the validation zone and one roving cleaner.
- Two additional qualified employees have partial availability to cover Location 1's breaks. They are not counted as two extra full-day primary positions.

The result has 15 primary allocations and timed work for two relief employees. Use **Zones & breaks → Breaks and relief** to see the L1 and FDS coverage from 12:00 to 12:30. Use **All work assignments** for each person's depot, zone, role, task and time. **Download coverage CSV** includes all work, relief, breaks and uncovered periods.

## Location CSV

Download **Depot & zone template** from the import dialog, or use the example file.

| Column | Meaning |
|---|---|
| Location | Depot name, matched without case differences. |
| Depot Type | Optional operations description, such as RO, Tech + RO, RO + Validation. |
| Number of Zones | Whole number 0–50. By default creates Zone 1, Zone 2, etc. |
| Zone Names | Optional semicolon-separated custom names, matching the zone count. |
| Scope | `total` or `zone`. If omitted, a nonempty Zone implies `zone`; otherwise `total`. |
| Zone | Declared zone name, or a number such as 1. Leave blank for a depot total. |
| Required L1 | Site Coordinator positions. |
| Required L2 FDS | Fleet Deployment Specialist positions. |
| Required L2 VO | Vehicle Operator positions. |
| Required Tech Runners | Tech Runner positions. |
| Required Vehicle Cleaners | Vehicle Cleaner positions. |
| Start / End | Optional on count-format rows; otherwise use the import dialog's staffing hours. Use HH:MM, same-day only. |
| Shift | Optional shift name; defaults to Day shift. |
| Task | Optional task override for the roles represented by that row. Otherwise company role defaults are used. |

Include Number of Zones (0 is allowed) or Depot Type to identify the new count format, plus the required-role columns you need. Every cell in an included count column must contain a whole number 0–50; enter 0 explicitly. Metadata can be supplied once or repeated consistently across a depot's rows/files. Different shifts can have different requirements.

### Depot totals include the zone requirements

```csv
Location,Number of Zones,Scope,Zone,Required L1,Required L2 FDS
Central,3,total,,4,1
Central,3,zone,Zone 1,1,1
Central,3,zone,Zone 2,2,0
```

This means four L1 positions in total: three allocated into zones and one remaining depot-wide. It also means one FDS in Zone 1. It does not mean seven L1s. Zone sums above a supplied total, duplicate totals/zone rows and inconsistent metadata are rejected. Without a total, explicit zone counts are summed.

When a role has a total but no explicit zone rows, the importer can propose a round-robin distribution across declared zones. By default it does this for L1 and L2 FDS; VO, Tech Runner and Cleaner remain depot-wide. Administrators configure the roles under **Workspace settings → Configure role tasks**. This policy affects future imports, not already saved staffing requirements. Explicit zone requirements take precedence. Review proposed zones before committing; adjust requirements to match actual areas and tasks. Declaring a zone alone does not create a staffed position for it.

The detailed format `Location,Zone,Start,End,Role,Need,Task` is also accepted, with Number of Zones/Zone Names declared in the same batch or existing location. Use separate rows for specific role/task pairs. Do not mix detailed rows with count-format rows for the same depot, shift and hours.

Legacy `Location,Required L1,Required L2` files still work. Generic L2 stays generic: it is not silently interpreted as FDS or Vehicle Operator. Use the specialized columns for the new operating model.

## Employee CSV and qualifications

Existing name/ID, availability days/hours, preferences, restrictions and unavailable dates remain supported. Use Role and/or semicolon-separated Skills to supply qualifications. Recognized names/abbreviations normalize as follows:

| Input examples | Scheduling qualification |
|---|---|
| L1, L1 Site Coordinator, L1 - Site Co-ordinators | L1 |
| FDS, L2 FDS, L2-Fleet Deployment Specialist | L2 FDS |
| VO, L2 VO, L2 Vehicle Operator | L2 VO |
| TR, Tech Runner | Tech Runner |
| VC, Vehicle Cleaner | Vehicle Cleaner |

FDS and VO are separate. Generic L2 does not qualify for either. A person can perform multiple types of work only when the corresponding skills are explicitly listed. A cleaner is not assumed qualified to repair or validate vehicles. Location preferences are soft priorities; restricted locations are hard constraints.

Add an optional **Breaks** column, for example `12:00-12:30;15:00-15:15`. The same recurring windows apply to the employee's listed workdays. Windows must fit within availability and must not overlap. Breaks can also be edited in the People form. Blank means no breaks have been supplied; the program does not invent a break schedule.

## Tasks and zone responsibilities

Administrators set company-wide role tasks under Workspace settings. Defaults describe site coordination, minor-issue/deployment work, road validation, technical support and cleaning/roving support. Change these to company-approved task descriptions. A requirement's Task field can override its role default. Defaults are copied into a generated plan; updating them clears drafts and retains approved snapshots.

The normal board shows primary zone/role/task allocations. The timed coverage view shows transfers and relief. A zone can contain multiple people and qualifications. A person can work different zones sequentially, including covering colleagues' breaks. For the three standard shifts, a qualified employee can retain their primary zone and take one extra nearby responsibility during a break. This is responsibility coverage, not two physically present workers. See AUTOMATIC-BREAKS.md.

Cleaners can be depot-wide/roving, without a fixed zone. VOs and Tech Runners can be assigned explicit zones when required. Each employee keeps one depot for the day. Staff without a full-day primary allocation may cover a shorter relief interval if their availability, qualifications and restrictions permit it; their depot is fixed when first used.

Counts are treated as positions to cover during their requested hours. A break does not silently reduce those requirements. Zone-specific positions receive priority over depot-wide positions when staff are short; moving a qualified roving person into a zone can still leave their original requirement uncovered. All such gaps are shown. Remove the two relief workers from the example and two break-period gaps appear; approval requires explicit acceptance.

Relief is planned chronologically with primary/previous-position continuity and location preferences. It is not a globally optimal multi-day or travel planner. Managers must review the operational result. One primary assignment per person per day remains the nominal roster rule, with additional timed relief within the same depot.

## Approval, history and limits

- Open primary positions and uncovered time windows require explicit gap acceptance. Approval preserves zones, tasks, timed coverage, breaks and the roster snapshot.
- Admins/schedulers can plan and approve. Only admins change company task defaults and future-import zone policy. Verified viewers can inspect/export only their company's data.
- Staffing/zone/break edits clear drafts. Approved history stays unchanged. Reopen and regenerate an approved day before editing it.
- 5,000 employees, 500 imported depots, 5,000 recurring staffing templates, 5,000 requested primary positions (raised in 3.0; see RELEASE.md), 50 zones per depot, six breaks per employee and at most 96 distinct coverage time periods. Group times if boundary limits are exceeded.
- The detailed coverage screen displays up to 250 rows; the CSV includes all rows. Primary CSV export now also includes Zone and Task.
- Existing approved schedules without coverage remain readable in their original form; generate a new draft to use the new fields.
- Database format version is now 4 to prevent an older app from ignoring zone/break semantics. Back up before upgrading. Roll back using a matching older source/data backup.

## Verification

The 121-test backend suite includes inclusive totals, zone-only counts, named zones, cross-file metadata, totals-only zone proposals and opt-out, FDS/VO separation, recurring break validation, actual relief in two zones, sequential multi-zone relief, no depot switching or double counting, honest missing-relief gaps, task snapshots, tenant/access controls, template/preview validation and coverage CSV/revision retention. Frontend checks cover the new board, role defaults and real generated coverage data.

A browser test generated the three-depot example, inspected all role/task/zone rows, filtered breaks/relief and saved a custom L1 task that appeared after regeneration. Records were synthetic. Public hosting, real Google inbox verification and company operating acceptance remain separate pilot gates.
