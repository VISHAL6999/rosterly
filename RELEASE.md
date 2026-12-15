# Company Edition 2.9 — verification record

Status: a locally verified managed-pilot release candidate. No public deployment or independent security audit has been completed.

## Changed in 6.0 (13 December 2026)

- Add employee has a Branch dropdown (from the workspace's branches, updated as branches are added): the new person is saved straight into that branch's People list. Company IDs must be unique across all branches. The admin's Audit log now includes every branch's records.
- Branch picker only for the admin and people the admin authorizes: leads and managers (L4-L6), even at headquarters, see just their own branch name under the company box. To let someone switch branches, tick "Can see all branches" in Team access > Edit access (confirmed with the admin's ID and password, and recorded in the Audit log).
- Access is decided when the admin adds the employee: the Level gives L1-L3 the phone app and L4-L6 lead or manager access as soon as they sign up, at the branch picked. For a headquarters L4-L6, "Oversees operations for all branches" gives them the Branch picker. The form shows "Access when they sign up" and asks for the admin's Company ID and password for L4-L6. L4-L6 entered by a lead, or by CSV upload, still ask and the admin approves on Team access. Later changes go through Team access.
- L5 and L6 are onboarded only by seniors: the admin, a senior manager (L6) at headquarters, or a branch's senior manager (L6, own branch only). Seniors' L4-L6 additions get manager access on sign-up without admin approval. Only the admin or a senior who oversees all branches can give "all branches". Everyone else adds L1-L4 (L4 still needs approval).
- Fixed salary / package: L4, L5 and L6 have no break schedule (on by default; any employee can be marked or unmarked in People). No breaks are planned for them, the Breaks & hours check skips them (meal, rest and overtime), and they get no break reminders or unplanned-break flags. Their schedule card says "Fixed salary · no break schedule".
- Add employee form trimmed to onboarding: Who they are (name, Company ID, email, phone, branch), Role (job title, skills, level, fixed salary, access on sign-up), Working days and Shift (Morning / Afternoon / Night, or Custom hours), location preferences. Recurring break windows and Unavailable dates are no longer on the form (existing values are kept; time off has its own requests).
- Welcome invites from People: each row's Invite button sends that one employee a welcome message ("Welcome to the <company> team") with their personal sign-up link, to the company email on People, plus a text to their work phone when an SMS service is set up. The row then shows Invitation sent (date, Resend) and Signed up once they join. No bulk sending from CSV uploads. Leads/managers and admins can send; viewers can't. Each invite is in the Audit log. Local trial shows the message instead of sending it. Add employee now starts with name, Company ID, company email and work phone.
- Employee sign-up checks People: the Company ID and the company email must both match the same People row. No email on file: "Your work email isn't on the employee list yet"; different email: "Email not found". People shows "Add email to invite" for anyone without a company email; the employee CSV's email column (aliases work_email, email address) fills it.
- Company ID link checks People: if the People row has a work email, it must match the admin's sign-in email. Text codes default to the work phone on the admin's People row (proved with a code, then saved, so later People edits can't redirect codes).
- Extra verification (Team access, Your admin ID, Advanced options): the admin can add a 6-digit code to every access change, by email, text message or authenticator app (Google/Microsoft Authenticator via QR code, RFC 6238). Codes last 10 minutes, work once, and a new one can be sent every 30 seconds; turning it off or switching needs the current code. In the local trial nothing is sent: the code is shown on screen. Text messages need Twilio settings (ROSTERLY_TWILIO_SID / _TOKEN / _FROM); email codes use the company email delivery.
- Confirm it's you: every access change, promotion, password reset, branch move and new team member asks for the admin's own Company ID and password, every time. The admin links their Company ID once on Team access (Your admin ID); it must be on the employee list. Five wrong tries lock access changes for 15 minutes. Passed and failed checks appear in the Audit log.
- Audit log (admin only) rebuilt: every event is one plain-English line with who did it and a coloured type (Sign-ins & security, Accounts & access, Schedules, People & depots, Time off, Time cards, Settings). It now also records time card edits (with the reason), time-off requests and decisions (who, whose, which dates), assignment moves, employee changes (which fields) and audit exports. Filters for date range (quick presets), type, person and free-text search; times in the company time zone, grouped by day; Load older events reaches the full history; Export to Excel downloads exactly what is filtered (up to 50,000 rows).
- Employee phone app: bottom tabs My day, Team, Time off, Account. Team shows leaders on duty (L4 Operation Site Lead, L5 Operation Supervisor, L6 Operations Manager) with Call and Text buttons from their work phone, and teammates on the same shift. Time off: staff request vacation/day off/sick; L5 and L6 (and the admin) approve or decline on Time cards; approved requests become time off. Phones open straight to Sign in (no company set-up on mobile). People: Phone app column with personal Invite links (copy, text or email), work phone and email fields (CSV columns work_phone / email).
- Public pages redesigned: a full welcome page (product preview, benefits, how it works, features, privacy & security, footer) with Set up my company / I'm an employee; a 3-step company sign-up (company name, industry, size, time zone; admin account with password strength; ready screen) that saves the time zone and profile to the new workspace; a matching sign-in page. Devices that signed in before go straight to Sign in.

- Locations & shifts: each location is entered once with its address (suggestions from OpenStreetMap also set the clock-in area), depot types (RO, Validation, Tech, any mix), number of zones, the shifts it runs (Morning, Afternoon, Night) and how many L1, L2, VO, Tech Runner, VC, L3, L4 and L5 each shift needs. It stays saved until changed. Recurring shift templates are gone.
- Daily schedule: Generate schedule asks for the day, the shift and that shift's employee CSV, then imports and generates in one step. Filters for Location, Shift and employee name work in every view. The Zones & breaks button and the staffing-rows count are removed.
- Top tiles are about coverage: positions filled, zones covered (hover lists uncovered times), break cover shared, breaks staggered. Schedule health checks zones, breaks, required roles and equal cover duty.
- Equal break cover: relievers are chosen so everyone at a depot covers about the same number of breaks (4-5 each in the sample, before 0-8).
- People is the permanent company record. A shift's upload adds new people and updates matching ones (by Company ID) but never removes anyone; it becomes that day's list for the shift, and only people on it are scheduled for that shift.
- People shows everyone's day with coloured status and summary tiles you can click to filter: Working now (with depot and zone), On break, Starts later today (time and location), Done for today (hours worked), Off today, On vacation or leave (with return date), Needs attention (not clocked in). Role filter and search stay.
- Approved time off (Vacation, Sick, Personal, Other) is recorded on Time cards with dates and a note. People on time off are never scheduled or offered as a call-out replacement.
- Employee sign-up: First name, Last name, Email, company-named ID (for example "Transdev ID"), Password, Confirm. Each company has a sign-up link in Team access. Face ID and fingerprint are offered on phones only; computers use the browser's saved password.
- Schedule history: Day, Week, Month or Year with a calendar; "View approved copy" replaces the separate Approval revisions page.
- Reports: tabs for Shift summary, Depot summary, Employee summary and Change log, and one filter bar: date range (with Today, Yesterday, This week, Last week, This month and Last 30 days), Depots and Shifts drop-downs, and a Break down by shift switch for depots. Tables have right-aligned numbers, fill-rate bars and a total row. Excel and CSV downloads use the same choices. Person search and a short explanation of each report. Time cards: shift filter and employee search.
- Branches: city or regional offices (for example Los Angeles, San Francisco, Arizona). Each branch has its own separate workspace: depots, people, schedules, time cards and reports. People in a branch only see their own branch. Only administrators, and people the admin authorizes, can switch branches from the sidebar or see Reports for All branches. Team access sets each lead's or manager's branch; staff accounts get the branch where their Company ID is listed. The first branch becomes headquarters and keeps the existing data.
- Get started: company information, branches, depots for the branch you are viewing, and employees. Team access: sign-up link, approval requests at the top, staff without an account, plain-language Audit log.
- The CSV upload now takes employee files only. Older location CSVs are still read by the server.

## Changed in 5.0 (12 December 2026)

Two kinds of users. Staff (L1–L3) get a phone app; leads and managers (L4–L6) keep the full planner.

- **Employee accounts.** Employees sign up with work email, password and work ID (the roster's `employee_id`); one account per work ID. Staff accounts open only the staff app and the staff API. A roster level of L4–L6 becomes a request an administrator approves in Team access. Existing account databases are migrated in place.
- **Face ID / fingerprint.** After the first password sign-in, staff (and managers, under Account) can add a passkey. Sign-in then uses the phone's Face ID, Touch ID, fingerprint or device PIN; the private key never leaves the phone. Needs https, or localhost on the same computer.
- **Staff app.** Today's (or the next) shift: location, zone, role, task, the lead's work note, each break with who covers their zone, zones they cover, and the coming week.
- **Time clock.** Clock in, start break, end break, clock out. Server time only. The phone's location must be inside the depot's clock-in circle (latitude, longitude, radius; set per location, or "Use my current location"). Imprecise locations are refused. Clock-in opens 3 hours before the shift.
- **Flags (5-minute grace).** Late or early clock-in, late clock-out, left early, not clocked in, still clocked in, break taken off schedule, long or short break, missed break, unplanned break, unscheduled clock-in. Shown on the Live time clock board for L5, L6 and administrators, refreshed every 30 seconds, with an optional computer alert for new high-priority flags and a "Mark seen" record.
- **Time cards (L4+).** Add, move or remove a punch with a required reason. Every edit records who, when, before and after. Paid hours subtract unpaid meal breaks.
- **Work notes.** Tap an employee's name on a card to give them work for the day or move them; the note shows in their app and in the shift change log.
- **Reminders.** 2 minutes before clock-in, each break start and end, each zone they cover, and clock-out: in the app while open, and as phone notifications when closed (standard Web Push; no extra packages, only official push services are contacted).
- The trial now runs at http://localhost:8788 (127.0.0.1 forwards there).

## Verified on 11 December 2026

- All 141 backend tests pass on Python 3.11.18, 3.13.18, and 3.14 on macOS, including real OCR integration tests.
- Nine frontend workflow/rendering check groups pass.
- The real browser completed XLSX upload, column matching, CSV review, location import, employee CSV import, scheduling and approval. Ten fictional people filled ten L1/L2 positions across two locations with no duplicate assignments; approval locked the schedule.
- A larger synthetic pilot with 60 employees, 12 locations and 36 daily positions passed role, availability, restrictions, time-off and one-assignment checks across five weekdays. Weekend gaps were preserved.
- The actual CLI full platform backup/restore recovered both companies, retained the approved schedule and revision, and revoked old sessions. Tenancy and role/CSRF gates pass.
- Tesseract 5.5.5 is installed privately in this local app folder. Real PNG and image-only PDF scans preserved the sample location names and counts. The authenticated extraction worker also read a real scan. OCR is still subject to manager review and document limits.
- The twenty pinned runtime Python packages have no known vulnerabilities reported by the local dependency audit at its 9 December 2026 check.
- Official Compose v5.8.1 validated compose.yaml with config --quiet. Docker execution and public TLS were not tested because no container engine/host was available.
- Google's SMTP server accepted a certificate-verified TLS connection on port 465 and returned EHLO 250. Authentication and inbox delivery require the operator's private credentials and are not marked complete.

## Changed in 2.7

Added variable depot zones and operations labels, inclusive depot/zone staffing CSVs, separate FDS/VO/Tech Runner/Cleaner qualifications, company task defaults and future-import zone-role policy. Employee records accept recurring break windows. Generation now includes a timed coverage plan with same-depot relief, explicit tasks/zones, no overlapping employee allocations, and visible gaps requiring manager acceptance. Added a coverage view/filter/CSV and Zone/Task fields in primary exports. The nominal roster retains one primary assignment per day; qualified timed relief is additional.

The database format is version 4 to stop old app versions from ignoring the new semantics. Legacy CSVs and approved snapshots remain supported. New quotas allow 200 staffing templates; employee and daily-position limits remain 250. No runtime dependencies were added.

Nineteen new depot tests cover totals/zone accounting, role normalization and separation, metadata/errors, task snapshots, actual break relief, sequential zones, depot boundaries, gap acceptance, admin access, imports and exports. The browser verified the three-depot example and a custom task after regeneration. See deploy/DEPOT-OPERATIONS.md for exact semantics, assumptions and limits. No real company data or messages were used.

Google credentials/inbox delivery and chosen-host deployment remain pending. Employee self-service, automatic notifications, company SSO and a general AI assistant are not included. The approved login domain remains transdevus.com. Private company data, credentials and the machine-specific OCR environment are excluded from the source archive.

## Before customer launch

Complete actual Google authentication and corporate inbox verification, company acceptance of staffing rules, chosen-host container startup/restart/HTTPS/volume checks, external monitoring, encrypted offsite recovery and operational ownership. One primary assignment per employee per day with same-depot timed relief, exact role/skill matching, and explicit manager approval are intentional product limits.

See deploy/LOCAL-PILOT.md for detailed evidence and the remaining private setup steps; deploy/EMAIL-SETUP.md for Google credentials; deploy/RUNBOOK.md for hosting/recovery; deploy/DOCUMENTS.md for extraction limits. Passing these checks does not certify an unrestricted production SaaS service.

## Changed in 2.7.1

Added ordered neighboring-zone configuration in location CSV imports and the location editor, validation and persistent zone IDs on save/import. No maps, automatic staggered break policy, notifications, or simultaneous multi-zone coverage were added. Verified 124 backend tests on the local Python runtime and all eight frontend check groups. Earlier multi-runtime results above apply to 2.7.


## Changed in 2.8

Implemented the requested three-shift break policy (06:00–15:00, 14:00–23:00 and 22:00–07:00). Depot staff receive 15/30/15/30-minute breaks; VO receive 15/60/15. Blank employee break windows enable automatic staggering; supplied windows retain precedence with review warnings. First-meal starts are bounded by elapsed hour five. Full-shift standby employees also receive breaks.

Qualified on-duty employees may retain their own zone and cover one extra same-depot neighboring zone, using ordered proximity preferences. The plan names absent and covering colleagues, identifies concurrent responsibility, preserves full breaks during shortages, and requires explicit gap acceptance. This represents zone responsibility and does not create a second physical person. No notifications are sent. Greedy break staggering is bounded and deterministic, not a guarantee of global optimality or legal compliance.

Overnight intervals carry explicit next-day dates; employee availability, time off, CSV imports, exports and UI support them. Overlapping primary and relief work on neighboring generated roster dates is reserved. Approved snapshots retain the break/coverage plan. Schema version 5 prevents downgrades that ignore these semantics; take a backup before upgrade. No runtime dependencies changed.

Verification: 141 backend tests pass on Python 3.11, 3.13 and 3.14; nine frontend check groups pass. New checks cover all roles/shifts, exact durations, staggered targets, qualified ordered neighbors, extra-zone capacity, standby breaks, explicit overrides, overnight time off, neighboring-date conflicts, tamper detection, approved snapshots and tenant-safe exports. The downloadable paired CSV example imports 18 employees into 18 positions and produces 66 breaks with zero gaps. A 30-person fixture also exercises 120 break allocations; dense layouts can take longer because the planner searches staggered times. Browser testing generated and approved a nine-person combined three-shift plan and verified the personal overnight break/relief view. The screenshot is `../rosterly-automatic-breaks.png`.

See deploy/AUTOMATIC-BREAKS.md for usage, policy windows, California review boundaries, daylight-saving limitations and upgrade instructions. Email credentials, public hosting and operational launch gates above remain pending.


## Changed in 2.8.1

Added a compact Breaks only filter in the coverage view so managers can see all breaks for a selected employee without interleaved work/relief rows. All nine frontend checks pass, including all four break labels in this filtered view. Backend behavior is unchanged from 2.8.


## Changed in 2.9

Added a separate local-only Trial launcher accepting any syntactically valid email address, including personal providers, without mailbox verification or outbound mail. The corporate launcher retains exact approved-domain checks and mandatory verification. Trial uses port 8788, its own cookie, a separate trial-data directory, an edition-marked registry, and schema version 6. Corporate and trial registries cannot be interchanged, including trial addresses resembling corporate addresses. The trial never loads the corporate .env file. Password, session, CSRF, host/origin, role and company-isolation checks remain enabled. UI labels trial identities as unverified.

149 backend tests pass on Python 3.11 and the local Python 3.14 runtime; ten frontend groups pass. Eight new backend tests cover any-email trial registration/login, malformed input, no-mail status, unchanged corporate policy/verification, database edition rejection, origin/CSRF controls, company isolation, and the actual CSV preview/import/generate flow with 66 automatic breaks. The actual browser confirmed the local trial signup screen. No real account was created and no email was sent.


## Changed in 3.0

**Employee cards by location.** The Daily schedule opens on a new *Employee cards* view. Choose one location (or all locations): each employee gets their own card showing name, ID, role, zone, shift, task, every break with time and paid/off-duty type, who covers their zone during each break (and which zone that colleague comes from), and whose zone they cover during other people's breaks. Open positions and uncovered windows get their own highlighted cards. A name/zone search and *Print cards* (one location per printed page) are included. The existing Board and List views and the Zones & breaks table are unchanged.

**Installable app (PWA).** Added a web app manifest, PNG icons and a service worker so the same site installs to phone, tablet or desktop home screens and runs full-screen. The service worker caches only the static app shell; `/api/` responses (employee data) are never cached by it. No separate native app or app-store build is included; the installed app and the website share one server and one database.

**Company scale.** Limits raised from 250 to 5,000 employees and daily positions, 200 to 5,000 shift templates, and 100 to 500 imported locations; CSV batches now accept 12,000 rows (2.5 MB per file, 6 MB per batch). Two algorithm changes make this practical without changing results:

- Primary matching now uses a primal-dual min-cost max-flow (Dijkstra with potentials plus blocking flow) with cached eligibility instead of one Bellman-Ford pass per position. It returns the same maximum coverage and the same optimal preference/workload cost; ties between equally good assignments may be broken differently.
- Automatic break and relief planning runs depot by depot, since relief never crosses depots. On the paired three-shift example replicated to 4 depots the output is identical to 2.9. Unassigned partial-shift relievers are now bound to their highest-ranked preferred depot needing their skill before planning (2.9 bound them on first use).

Measured on this build machine (synthetic replicas of the three-shift example, 18 employees per depot, all three shifts, zero gaps): 180 employees 98 s → under 2 s; 1,000 employees (56 depots, 3,696 breaks) about 7 s; 3,000 employees (167 depots, 11,022 breaks) about 25 s.

Verification: 152 backend tests pass (3 OCR tests skipped where Tesseract is absent) including three new scale tests: matching optimality against exhaustive search, depot-by-depot plans identical to single-depot plans, and a 600-employee company with full relief and no cross-depot cover. Eleven frontend check groups pass, including the new employee cards (one card per position, coverers, covered colleagues, escaping, search). A real headless Chrome run imported three depots (54 employees), generated, rendered the cards at desktop and 390 px phone widths with no console errors, and registered the service worker. Database schema is unchanged from 2.9.


## Changed in 3.1

Employee cards are now compact, following the manager's sample layout: name, zone, "Breaks:" with each break's start time (12-hour clock), then "Covers Zone N:" with each covered time range. The location/depot name heads each group of cards. ID, role, task, paid/off-duty labels and covering-colleague names were removed from the card face (hover a covered time to see whose break it is; the Zones & breaks table still has full detail). Cards use a dense grid and the side panel moves below them in this view: 18 cards fit on one 1440 px screen, two per row on a 390 px phone, four per row when printed. Breaks with an uncovered zone and open positions show in red. Backend unchanged: 152 backend tests and 11 frontend check groups pass.


## Changed in 3.2

Locations import now accepts the company depot format, one row per depot: Location | Depot Type | Number of Zones | Number of L1 | Number L2 | VC | Tech Runner | Vehicle Operators. Rules enforced on import: Depot Type is RO, Validation, Tech or a mix; Number of Zones = L1 + L2 (one L1 or L2 per zone); Tech Runners only at Tech depots; Vehicle Operators only at Validation depots; VC are depot-wide extra help. Number L2 maps to the L2 FDS role and Vehicle Operators to L2 VO. The import dialog now staffs files without Start/End for all three standard shifts by default (or one shift with entered hours). Since the format has no neighbor column, all zones at a depot can relieve each other, nearest first. New templates (Depot locations template, Matching depot employees) and templates/simple-depot-example (3 depots, 45 employees). Also fixed the import dialog's browser-side size check, which still enforced the old 500 KB / 2 MB limits. Older depot and Required L1/L2 files still import as before. 157 backend tests (5 new) and 11 frontend check groups pass.


## Changed in 3.3

Break coverage follows two company rules confirmed by the operations manager: (1) L1 and L2/L2 FDS employees can cover each other's zones during breaks (nearest zone first, same depot only); primary assignments still match roles exactly. (2) Tech Runner positions are filled by L1 employees chosen by the scheduler; employee files no longer need a Tech Runner role (one still works if present). The example employee file now lists the Tech Runners as extra L1s. (3) Only zone assignments need break cover. Vehicle Cleaner, Tech Runner and Vehicle Operator breaks no longer need a reliever and are no longer counted as gaps. Open (unassigned) positions are still shown. On templates/simple-depot-example this takes gaps from 74 to one 10-minute overnight window at the 3-zone depot, where four breaks for each of three people cannot all be staggered. 158 backend tests and 11 frontend check groups pass. Depot-wide cards now show the role (Vehicle Cleaner, Tech Runner, L2 VO) in place of a zone.


## Changed in 3.4

**Daily re-upload.** The import dialog has an Upload type: *Daily update* (default once data exists) makes the uploaded files the current roster. Matching employees (employee_id, else name) and depots (name) are updated in place and keep their IDs, new rows are added, and rows missing from the new files are removed from the current roster. Approved schedules are untouched. *Add only* keeps the previous behaviour. Re-uploading the same files no longer fails with "This shift already exists". After a daily update the app returns to the Daily schedule.

**Shift picker.** The employee cards have a Shift filter (All, Morning, Afternoon, Overnight) so each of the three daily schedules can be viewed and printed separately.

**Whole-break relief.** Break placement now also minimises overlap with colleagues' breaks at the same depot (after coverage gaps and distinct start times). On the 5-depot, 50-employee test file, coverage pieces per break fell from 2.8 (256 five-minute fragments) to 1.0 (no fragments): one colleague covers each whole break.

**Role always counts as a skill.** An employee with Role L1 and Skills "Tech Runner" can now fill L1 zones and Tech Runner positions.

Also fixed the stale "1,000 data rows" batch message. 161 backend tests (3 new daily-upload tests) and 11 frontend check groups pass. Generation for 1,000 employees now takes about 14 s on this machine because of the extra break-spacing search.


## Changed in 3.5

**One shift per upload.** The import option "This upload is for" defaults to detecting the shift from the employee file's hours, with Morning, Afternoon, Overnight, Whole day and Custom choices. A single-shift upload creates positions for that shift only. A single-shift Daily update replaces only that shift's positions and the employees who work those hours; other shifts' staff and positions, and depots missing from the file, are kept (employees may still prefer them). Depots keep the largest zone count needed by any shift. Whole-day and custom uploads keep the 3.4 whole-roster replace.

**Shift picker for the whole schedule page.** The Shift picker moved next to the date and now filters the statistics (assignments, active locations, open positions, first-choice matches), the coverage-gap notice, Board, List and Employee cards. After a shift upload the picker switches to that shift. "Whole day" shows everything.

Verified with the person's 5-depot, 50-employee afternoon files plus a derived 3-depot, 30-employee morning file in real Chrome: the afternoon upload creates 49 positions only; the morning upload adds 17 morning positions and 30 staff without touching the afternoon; re-uploading the afternoon updates all 50 in place; the morning view then shows 17/17 filled and 3 active locations. 163 backend tests (2 new) and 11 frontend check groups pass.


## Changed in 3.6

Vehicle Operators (L2 VO) can fill L2 FDS positions when no VO position needs them. Matching still maximises filled positions first, so VO positions at Validation depots keep their VOs; among equally full schedules a small cost prefers FDS staff in FDS positions. On the person's afternoon files (5 depots, 50 employees) open positions fall from 7 to 5; the rest are L1/Tech Runner/Vehicle Cleaner positions with more slots (35) than L1 staff (30). 165 backend tests (2 new) and 11 frontend check groups pass.


## Changed in 3.7

Vehicle Operators who are not needed for a VO position can also fill L1 Site Coordinator positions, and Tech Runner positions as a last resort. When a depot needs a Tech Runner, the scheduler moves an L1 Site Coordinator to Tech Runner and lets a spare VO take the Site Coordinator position; a VO works as Tech Runner only when there are not enough people otherwise. Substitutions now cost more than any location-preference difference, so staff who hold a skill are always used before substitutes. On the person's afternoon files open positions fall from 5 to 1 (one Vehicle Cleaner at Harbor Depot: 7 VC positions, 6 Vehicle Cleaners). 169 backend tests (4 new) and 11 frontend check groups pass.


## Changed in 3.8

When no Vehicle Cleaner is free, an L1 works as Vehicle Cleaner and an L2 takes the L1 position, a spare VO first and an FDS only when no VO is free. Matching now ranks schedules by filled positions, then fewest substitutions, then location preferences. On the person's afternoon files all 49 positions are filled. 172 backend tests (3 new) and 11 frontend check groups pass.


## Changed in 3.9

**Each shift is approved on its own.** Pick a shift next to the date and press Approve shift; Whole day approves every shift that is still open. An approved shift is locked (no moves, absences or regeneration) while the other shifts stay editable. Generate with a shift picked regenerates only that shift; approved shifts and other shifts keep their people, breaks and relief. Reopen shift unlocks one shift. Every approval is kept in Approval revisions.

**Automatic approval at the end of the shift.** A generated shift that nobody approved approves itself at its end time (Morning 3:00 PM, Afternoon 11:00 PM, Overnight 6:00 AM the next day), recorded as "Approved automatically" at that time with any open positions and gaps. It uses the company timezone in Workspace settings, or the computer's own clock when that is left at UTC. A schedule generated after its shift already ended waits for a manager.

**Shift change log.** Every move, assignment, removal, absence, generation, approval and reopen is saved with the time, the person who made it, and from/to depot, zone and role ("Nina Patel moved from Harbor Depot Zone 2 (L1) to Harbor Depot Zone 5 (L1), 7:42pm, by Dana"). Assigning someone who already has a position now moves them. The log shows beside the schedule, filtered by the shift picker.

**Uploads no longer wipe a running shift.** After a daily upload, a shift's draft is kept when its positions did not change and its people are still valid; only the changed shifts need generating again.

181 backend tests (9 new) and 12 frontend check groups pass.


## Changed in 4.0

**Call-outs and live replacements.** "Call-out / late" on the schedule records three live events: called out (not coming in), running late (arrival time) and left early (leaving time). Breaks and zone cover are re-planned for that shift right away. For call-outs and early departures Rosterly ranks who can cover (people who hold the skill first, then stand-ins, then location preference and fewer earlier assignments) and preselects the best match. A late arrival keeps the position and plans cover until they arrive. Every event goes into the shift change log, and cards show "Late, arriving 3:45pm" or "Left at 7:00pm".

**Breaks & hours check.** Each schedule is checked against California defaults: a 30-minute meal starting before the end of the 5th hour worked, a second meal past 10 hours, 10-minute rests per 4 hours or major fraction (3.5–6 h one, up to 10 h two, up to 14 h three), daily overtime past 8 h and double time past 12 h, weekly overtime past 40 h (Monday–Sunday), a seventh consecutive day, and fewer than 8 hours off between shifts. Results show beside the schedule and in the approval dialog. Admins can change the numbers under Workspace settings → Breaks & hours rules. This is a planning check, not legal advice or payroll.

**Fair duty rotation.** Stand-in duties (an L1 as Tech Runner or Vehicle Cleaner, a VO as SC or FDS, an FDS as L1) go first to people who did that duty least in the last 14 days. Rotation never outweighs who holds a skill.

**Reports.** A new Reports page shows a date range (up to 92 days): fill rate, open positions, uncovered zone minutes, moves, call-outs, late arrivals, early departures, break issues and auto-approved shifts, by shift, by depot and by person, plus the full change log. Download all of it as one Excel workbook (Summary, Shifts, Depots, People, Change log sheets) or each table as CSV; Print / save PDF uses the browser.

**Speed.** Live edits re-plan only the depot that changed (0.1 s instead of 11 s with 3,000 employees). Generating the day after an existing schedule no longer slows down from other depots' busy times (171 s to 20 s with 1,000 employees).

196 backend tests (15 new) and 13 frontend check groups pass.
