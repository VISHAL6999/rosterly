# Automatic breaks and nearby relief — 2.8

1. Import locations with their declared zones and ordered `Neighboring Zones`, or set these in Locations & shifts → Edit location.
2. Add staffing requirements for 06:00–15:00, 14:00–23:00 and/or 22:00–07:00. Enter employee availability and qualifications for the appropriate shift. Available weekdays refer to the shift's starting date. An unavailable date also blocks an overnight shift that would work into that date.
3. Leave employee **Recurring break windows** blank to use automatic scheduling. Supplied windows override automatic scheduling for that employee and require manager review; their meal/rest classification is not inferred.
4. Generate a schedule. Open **Zones & breaks**, select **Breaks and relief**, and optionally filter to one employee. Each break names its covering employee; relief rows name the colleague and zone being covered. `(+1 day)` marks times on the next calendar date.
5. Review gaps and warnings, approve, then download the coverage CSV. Approved revisions preserve breaks, named relief and the location layout. No email, push notification, or acknowledgment is sent.

## Starting targets

| Break | Morning | Afternoon | Night | Depot duration | VO duration |
|---|---|---|---|---|---|
| Rest 1 | 07:30 | 15:30 | 23:30 | 15 min | 15 min |
| Lunch 1 | 09:30 | 17:30 | 01:30 next day | 30 min | 60 min |
| Rest 2 | 11:15 | 19:15 | 03:15 next day | 15 min | 15 min |
| Lunch 2 | 12:30 | 20:30 | 04:30 next day | 30 min | — |

Depot duration applies to L1, L2 FDS, Tech Runners, Vehicle Cleaners, and other non-VO roles. The primary assigned role selects the profile, even for cross-qualified employees. Full-shift standby workers also receive breaks. The extra second depot lunch is the company's benefit on these 8/9-hour shifts.

The planner searches five-minute increments from the targets, seeking the fewest additional uncovered position-minutes, then distinct start times within each depot/break round, then the earliest time. If timing and coverage constraints force shared start times, a review warning is shown. It reserves breaks in rounds: first rests, first lunches, second rests, second lunches. Rest 1 may start up to elapsed hour 3; Lunch 1 no later than elapsed hour 5; Rest 2 up to elapsed 6:15 for depot staff or 6:45 for VO; Lunch 2 up to elapsed hour 8 and must finish by shift end. At least 15 minutes separates an employee's breaks. These are company scheduling windows, not all statutory rules. Breaks are never shortened to solve coverage problems. Rest breaks are marked paid; lunches are marked off duty. This is planning metadata, not payroll.

## Relief limits

**3.3 company rules:** L1 and L2 (FDS) staff may cover each other's zones during breaks. Only employees assigned to a zone need break cover; depot-wide roles (Vehicle Cleaners, Tech Runners, Vehicle Operators) take their breaks without a reliever, and those breaks are not coverage gaps. The rules below otherwise still apply.

- A worker keeps their own primary position and may temporarily accept **one extra zone responsibility**. This does not represent two physical people. Only duties the company permits to be covered this way should use this model.
- A relief worker must have the absent colleague's required skill, be available for the whole coverage interval, and not be on break, off, restricted, or reserved by a neighboring roster date.
- A worker may cover a colleague in the same zone or a zone whose ordered relief-neighbor list includes their home zone. Preferences are directional: `Zone 1 > Zone 2` allows Zone 2 staff to relieve Zone 1. No physical distance or travel time is inferred.
- Unassigned qualified standby workers can cover one position. Full-shift standby staff are reserved to one eligible depot, prioritizing location preferences. A partial-shift reliever is bound to one depot after first use; provide explicit breaks appropriate to their actual hours.
- A primary worker may provide relief only while also working their own assigned position. No chains through employees on breaks, cross-depot transfers, or multiple extra assignments are permitted. Depot-wide/roving tasks cannot be silently combined with another position; use a qualified standby worker for those breaks.
- Primary vacancies remain open. Relief covers temporary absences of assigned employees; it does not silently fill intentionally unassigned positions.
- Overlapping work in generated schedules on neighboring roster dates is blocked, including overnight tails and stored relief work. One primary assignment per employee per roster date remains the rule. No minimum turnaround-time or weekly-hour calculation is implemented.

If qualified nearby staff are insufficient, the full break is retained and uncovered periods are shown. Approval requires explicit acceptance of coverage gaps. Missing automatic break timing blocks approval. The heuristic does not promise a globally optimal break plan: adjust staffing, qualifications or neighboring-zone configuration and regenerate when necessary.

## California review boundaries

The automatic first-meal search is capped at the end of elapsed hour five. The requested standard shifts do not exceed ten elapsed hours. California generally requires a meal for work exceeding five hours and a second meal for work exceeding ten hours; paid rest-period rules and applicable wage orders/agreements also matter. Company rest periods here are 15 minutes. Employers must ensure off-duty breaks are actually provided; a planned schedule is not proof a break was taken or legal certification.

Sources checked 11 December 2026: [DLSE meal periods](https://www.dir.ca.gov/dlse/faq_mealperiods.htm), [DLSE rest periods](https://www.dir.ca.gov/dlse/faq_restperiods.htm).

This release uses local wall-clock planning times. It does not calculate actual elapsed paid hours across daylight-saving transitions, overtime, meal premiums, waivers, wage-order/CBA exceptions, or attendance. Review overnight schedules on clock-change dates. Other shift hours retain explicit-break support with a visible missing-profile warning when included in an automatic plan.

## Example and upgrade

The paired `templates/three-shift-example/locations.csv` and `employees.csv` contain 18 fictional employees, 18 positions, six zones, and all three shifts. L1, FDS and VO each have a qualified neighboring partner. Import both into an empty test company, generate, then inspect 66 breaks and zero gaps. Both files are also downloadable from the import dialog.

Stop the app before replacing code and take an administrator database backup. This release uses schema version 5 so older application versions cannot ignore the new overnight/dual-responsibility semantics. Preserve private `.env`, `data` and `secrets` when upgrading; archives intentionally exclude them. Existing approved schedules remain historical snapshots. Reopen and regenerate a draft to use automatic breaks. Do not restore a version-5 database into an older application; rollback requires matching pre-upgrade code and backup.
