# One shift per upload (3.5)

**This upload is for** defaults to *The shift the employees work*: if every employee in the uploaded employee file works 06:00–15:00, 14:00–23:00 or 22:00–07:00, the location counts are used for that shift only. You can also choose Morning, Afternoon, Night, Whole day (all three) or Custom hours.

With Daily update and a single shift, only that shift is replaced: its positions at every depot, and the employees who work that shift's hours. Staff and positions of the other shifts, and depots themselves, are kept. Depots keep the largest zone count any shift has needed. After the upload the schedule page switches its Shift picker to the uploaded shift, so open positions, counts and cards show only that shift. Choose "Whole day" in the picker to see everything.

# Daily upload (3.4)

The import dialog's **Upload type** defaults to **Daily update** once a workspace has data. The uploaded files then become the current roster for the kinds you upload:

- Employees are matched by employee_id (or by name when there is no employee_id) and depots by name. Matches are updated in place and keep their history (workload tie-breaks, preferences, approved schedules).
- New rows are added. Employees, depots and their staffing that are missing from the new files are removed from the current roster.
- Upload only an employee file to replace only employees (depots stay), or only a locations file to replace only depots and staffing.
- Approved schedules and revisions are never changed. Draft schedules are cleared so you generate against the new roster.

Choose **Add only** to keep the older behaviour, which refuses records that already exist.

The Role column is always counted as one of an employee's skills, in addition to the Skills column.

# Company depot format (3.2)

Use one row per depot with exactly these columns:

| Location | Depot Type | Number of Zones | Number of L1 | Number L2 | VC | Tech Runner | Vehicle Operators |
|---|---|---|---|---|---|---|---|
| Depot A | RO | 4 | 2 | 2 | 1 | 0 | 0 |
| Depot B | RO + Tech | 3 | 1 | 2 | 1 | 1 | 0 |
| Depot C | Validation | 3 | 1 | 2 | 0 | 0 | 2 |

- **Location** is the depot address or area name.
- **Depot Type** is RO, Validation, Tech, or a mix of two or three (for example `RO + Tech`, `Validation/Tech`, `RO, Validation and Tech`). Anything else is rejected.
- **Number of Zones** must equal Number of L1 + Number L2. Each L1 and each L2 gets one zone: L1s take the first zones, then L2s.
- **Number L2** means L2 FDS employees. Employee files should use the role `L2 FDS` for them.
- **VC** (Vehicle Cleaners) are extra hands at the depot and have no zone.
- **Tech Runner** must be 0 unless Depot Type includes Tech. Tech Runner work is done by L1s: employee files do not need a Tech Runner role, and the scheduler chooses which available L1s fill the Tech Runner positions. Include enough L1s at a Tech depot for its zones plus its Tech Runners.
- **Vehicle Operators** (role `L2 VO`) must be 0 unless Depot Type includes Validation. Vehicle Operators not needed for a VO position can also fill L2 (FDS) and L1 Site Coordinator positions, and Tech Runner as a last resort; VO positions at Validation depots are filled by VOs first. When a Tech Runner is needed, an L1 moves to Tech Runner and a spare VO takes the L1 position. When no Vehicle Cleaner is free, an L1 works as Vehicle Cleaner and an L2 (a spare VO first, otherwise an FDS) takes the L1 position.
- Counts are per shift. In the import dialog choose **All three shifts** (06:00–15:00, 14:00–23:00, 22:00–07:00, the default) or **One shift** with the hours you enter.
- There is no neighboring-zone column, so any zone at a depot may relieve any other during breaks, nearest zone number first. Edit a location to change this.

Download **Depot locations template** and **Matching depot employees** from the import dialog, or use templates/simple-depot-example.

# Multiple CSV imports

Use **People → Import CSV files** or **Locations & shifts → Import CSV files**.

1. Download the Employee and Locations templates. Matching examples are also in `templates/`.
2. Choose one or more employee CSVs and/or one or more location CSVs in their respective sections. You can upload either kind by itself.
3. Select **Validate & preview files**. The server processes all Locations files first, then resolves employee preferences and restrictions against existing locations and the locations in this batch.
4. Review counts, new locations, shift templates, and employee availability/preference previews. Large previews show the first 10 employees/shifts; all rows have been validated.
5. Select **Import all files** to commit the batch. No data is saved during preview. Canceling leaves the workspace unchanged.

If anything is invalid, the batch is rejected, with the filename and row number where possible. Fix the files and preview again. All records save together; a bad employee row never leaves half the locations imported. If another manager changes the workspace after preview, preview the files again before committing.

## Employee CSV

| Column | Meaning |
|---|---|
| `employee_id` | Optional stable company employee ID. Strongly recommended. Duplicate IDs are rejected; importing does not update an existing employee. |
| `name` | Required full name. Different people with the same name need distinct `employee_id` values. |
| `role` | Job title and default skill. Provide `role` or `skills`. |
| `skills` | Optional semicolon-separated skills, such as `Driver;First aid`. If supplied, these determine shift eligibility. Otherwise `role` supplies the skills. |
| `days` | Required available days, such as `Mon;Tue;Wed;Thu;Fri`. Full names like `Monday` are also accepted. |
| `start`, `end` | Required available hours in 24-hour format, such as `09:00`, `17:00`. `9:00` is normalized to `09:00`. The same availability window applies to all selected days. An end time earlier than the start means the next day; equal times are rejected. Available weekdays refer to the shift start date. |
| `preferred_location_1` | First-choice location name, optional. |
| `preferred_location_2` | Second choice; requires the first choice. |
| `preferred_location_3` | Third choice; requires the first two choices. |
| `blocked` | Optional restricted location names, separated by semicolons. A restricted location cannot also be preferred. |
| `off` | Optional unavailable dates, such as `2026-12-24;2026-12-25`. |
| `active` | Optional `true` or `false`, default `true`. `yes/no` and `1/0` are also accepted. |
| `title` | Optional title override if the displayed job title should differ from the role/skills. |
| `level` | Optional `L1`–`L6`. Blank means automatic: L1 for SC, VC and Tech Runner skills, L2 for FDS and VO. L4–L6 are leads and managers: when they sign up, an administrator approves their manager access in Team access. |

Three ranked preferences are supported. Leave all preferences blank for no preference. Do not repeat a location across ranks. Names are matched against company locations without case differences; surrounding spaces are trimmed.

Legacy employee CSVs with `name,skills,days,start,end,prefs,blocked,off` are accepted in the batch flow. Use up to three semicolon-separated names in `prefs`; do not mix legacy `prefs` with the three ranked columns. Common header spellings such as `Employee Name`, `Available Days`, `Start Time`, and `End Time` are supported and normalized. Unknown or duplicate headers are reported instead of silently ignored.

CSV imports are for roster employees. They do **not** create application user accounts, send email, or bypass corporate-email verification. In 5.0 each employee creates their own staff-app account with their work email, password and the `employee_id` from this file (their work ID). Keep work IDs stable across daily uploads so accounts stay linked.

## Locations CSV

The standard template uses exactly three columns:

```csv
Location,Required L1,Required L2
Central Depot,4,2
Riverside Depot,3,1
```

Set **Staffing starts** and **Staffing ends** in the import dialog. These hours apply to all three-column files in that upload and are shown in the preview. Each positive count creates a separate daily recurring requirement for skill `L1` or `L2` at that location. Use whole numbers 0–50, explicitly entering 0 for none. Both requirement columns are mandatory; duplicate location rows are rejected. A zero/zero row adds the location without shifts.

Employees need `L1` or `L2` in their role/skills. No hierarchy is assumed: an L2 employee can fill L1 only if their skills explicitly include both, for example `L1;L2`. Availability and restrictions still apply. Insufficient eligible employees leave visible vacancies. Select a date and generate after importing. These requirements recur on each generated date; use the daily need controls for date-specific changes.

API clients must include `staffing_start` and `staffing_end` in each three-column location file object. Preview fingerprints include these hours, preventing changes between preview and commit.

For different hours per location or multiple shifts, the detailed format below remains supported. Do not mix its staffing columns with Required L1/Required L2 in the same file.


| Column | Meaning |
|---|---|
| `name` | Required location name. `location_name` or `Location Name` is also accepted. |
| `area` | Optional district or description. |
| `color` | Optional six-digit hex board accent, for example `#6475d7`. |
| `shift` | Optional recurring shift name. Defaults to `Day shift` when staffing is supplied. |
| `start`, `end` | Shift hours. Required together with `role` and `need` if any staffing fields are filled. |
| `role` | Required employee skill for this shift. Match a skill in the employee CSV. |
| `need` | Number of employees required, a whole number from 0 to 50. |

A file containing only `name` and optionally `area,color` adds locations without shifts. Add shifts later in the app. Repeat a location on separate rows to define distinct shifts or required roles. Area/color details must agree across rows.

Existing locations may be reused by name if their supplied metadata matches. Imports never overwrite existing location metadata or shift templates. Duplicate shift rows are rejected; edit an existing shift in the app to change it.

## Limits and duplicate protection

- 1–8 CSV files per batch; 2.5 MB per file; 6 MB combined; at most 12,000 nonempty data rows in a batch.
- UTF-8 CSV, with or without a UTF-8 BOM. In Excel choose **CSV UTF-8**. Quote names or cells that contain commas.
- At most 5,000 employees, 500 imported locations, 5,000 shift templates, and 5,000 recurring daily positions in the resulting workspace.
- The same file content cannot be selected twice under the same type. Duplicate IDs, duplicate unnamed identities, duplicate location rows, and duplicate shifts are rejected.
- This is an additive import, not an update/upsert. Re-importing the same employee ID does not overwrite the record. Edit existing records separately.
- Approved schedule snapshots and approval revisions remain intact. Unapproved drafts are invalidated after a successful import, so regenerate against the new data.
- Error output is capped at 50 entries. Fix these and validate again to find any remaining errors.

## Example demo

Upload `templates/employees-template.csv` and `templates/locations-template.csv` together into an empty company workspace. The preview shows two employees, three locations, and two shift templates. Generate a weekday schedule to assign the L1 employee to Central Depot and the L2 employee to Riverside Depot. North Depot has no requested shift until you add one.

## Other documents

Use **Upload documents** in the import dialog to convert Excel, Word, PDFs, text, or scans into reviewed CSVs before this flow. See [formats, review steps, and OCR setup](DOCUMENTS.md).

## Depot zones, specialized roles and breaks

Use the **Depot & zone template** for the new operating model. Counts may be depot totals, zone counts, or both; totals include the zone counts. Employee CSVs can include Breaks. See [depot operations](DEPOT-OPERATIONS.md) for exact columns, inclusive totals, tasks and break-relief behavior.


## Approving shifts (3.9)

Each upload is one shift, and each shift is approved on its own. Pick the shift next to the date, then Approve shift. If nobody approves it, the shift approves itself at its end time. Changes made during the shift (moves, absences, replacements) are saved in the Shift change log with the time and who made them. Uploading the next shift's file keeps the shifts that are already generated or approved.
