# Rosterly Local Trial 6.0

Double-click **Start-Rosterly-Trial.command**. Open http://localhost:8788/ (the old 127.0.0.1 address forwards there; Face ID and fingerprint sign-in need the name localhost).

Choose **Create a company workspace**, enter a name, company, any valid email address, and a password of at least 12 characters. Then sign in. No verification email or Google setup is needed.

Use sample data, or import the company depot format: templates/simple-depot-example has a locations file (Location, Depot Type, Number of Zones, Number of L1, Number L2, VC, Tech Runner, Vehicle Operators) and matching employees. See deploy/CSV-IMPORT.md.

**Daily upload:** re-upload the same two files whenever they change and keep "Daily update" selected. Matching employees (by employee_id) and depots (by name) are updated, new ones are added, and anything missing from the new files is removed from the current roster. Approved schedules are never changed. Each upload is one shift by default: "This upload is for" detects the shift from the employees' hours (or pick Morning, Afternoon, Night, Whole day or Custom). Only that shift's positions and staff are replaced; the other shifts stay. Then Generate schedule; the Shift picker next to the date shows that shift's cards, open positions and counts.

After **Generate schedule**, the Daily schedule opens on **Employee cards**: choose a location and every employee there gets one small card with their name, zone, break start times, and the zone and times they cover during colleagues' breaks. Many cards fit on one screen (two per row on a phone). **Print cards** prints one location per page.

**Install as an app:** open the site in Chrome, Edge or Safari on a phone, tablet or computer and choose *Install app* / *Add to Home Screen*. It runs full-screen from the home screen and uses the same server and data as the website. Installing needs HTTPS (or 127.0.0.1 on the same computer); see deploy/RUNBOOK.md for hosting.

Trial accounts and workspaces are stored in trial-data, separately from corporate data. Keep Terminal open; Control+C stops the server.

Python 3.11 or newer is required. The first launch installs dependencies if needed.

See deploy/LOCAL-TRIAL.md for the differences between Trial and Corporate editions.

**Staff app and time clock (5.0):** employees choose *Employee? Create your account with your work ID* on the sign-in page, then sign in on their phone. They see today's location, zone, work, breaks and who covers their zone, and clock in, start and end breaks and clock out — only inside the depot's clock-in area (set it per location under Locations & shifts → Edit → Clock-in area). Leads and managers (L4+) give work from the employee cards (tap a name) and fix time cards with a required reason. L5 and L6 see the Live time clock board with flags for late or early punches and off-time breaks (5-minute grace). Reminders arrive 2 minutes before clock-in, each break start and end, and clock-out. See deploy/STAFF-APP.md. Phones can only reach Rosterly once it is hosted on an https address.
