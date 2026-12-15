# Staff app, time clock and flags (Rosterly 5.0)

## Who sees what

| Level | Access |
|---|---|
| L1, L2, L3 (SC, FDS, VO, VC, Tech Runner …) | Staff app only: own assignment, breaks, cover duties, clock in/out and breaks, reminders. |
| L4 (lead) | Planner: schedules, employee cards (tap a name to give work or move someone), time cards. |
| L5, L6 (supervisor, manager) | Everything L4 has, plus the **Live time clock** board with flags. |
| Administrator | Everything, plus Team access, where L4–L6 requests are approved. |

## Employee sign-up

1. The employee opens Rosterly on their work phone and chooses **Employee? Create your account with your work ID**.
2. They enter work email, work ID (the `employee_id` in the roster CSV) and a password of 12+ characters.
3. In the company edition the work email must be on the approved domain and is verified by email first. The local trial skips that.
4. After signing in they can choose **Use Face ID or fingerprint to sign in** and **Turn on reminders**.

One account per work ID. If someone signs up with the wrong ID, an administrator disables that account in Team access and the right person signs up.

## Clock-in area (geofence)

Edit each location and fill **Clock-in area**: latitude, longitude and radius in metres (100–300 m suits most depots). Standing at the depot, **Use my current location** fills it in. Without an area, staff at that depot cannot clock in.

A punch is accepted when the phone reports a position inside the circle with an accuracy no worse than 100 m (or the radius, if larger). Times are always the server's time. Phone locations can be faked with special tools; the board shows the distance recorded with each punch.

## Flags

Grace is 5 minutes. A flag appears when someone clocks in more than 5 minutes late or early, clocks out more than 5 minutes late or early, has not clocked in 5 minutes after their start, is still clocked in 5 minutes after their end, starts a break more than 5 minutes from the plan, takes a break more than 5 minutes longer or shorter than planned, misses a planned break, takes an unplanned break, or clocks in without a shift. **Mark seen** records who reviewed it.

## Reminders

Two minutes before clock-in, each break start and end, each zone they cover, and clock-out. While the app is open the reminder shows in the app. When it is closed, the server sends a phone notification through the phone's official push service (Apple, Google, Mozilla or Microsoft). iPhones need iOS 16.4+ and Rosterly added to the Home Screen.

## Phones need an https address

Phones cannot open the trial on your Mac (it only listens to that computer). For real use, host the company edition on an https address (deploy/RUNBOOK.md). Face ID / fingerprint sign-in, location and notifications all require https (or localhost on the same computer).

## Testing on a phone before hosting (trial only)

Double-click **Start-Phone-Test.command** (needs `brew install cloudflared`). It opens a temporary Cloudflare https link, like `https://name.trycloudflare.com`, and runs the trial behind it. Open that link on the phone. While the link is on, creating a new company is turned off; employees can sign up with a work ID, and managers sign in as usual. The link changes every time it restarts, and Face ID / fingerprint must then be set up again. Control+C stops it; then start the normal trial again.
