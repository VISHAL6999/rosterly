# Rosterly

**Every shift covered. Every break fair.**

Rosterly is a workforce scheduling, break-cover and time-clock app for operations that run many depots, shifts and hundreds to thousands of frontline employees. It has a web app for managers and a phone app for employees.

I designed it from real multi-depot transit operations and built it hands-on with Claude (AI). The screenshots use a sample company, "Veydapure", and all people in them are made up.

![Daily schedule](docs/screens/daily-schedule.jpg)

## The problem

In multi-depot operations, shift schedules are often planned by hand:

- **Time:** planning takes **1–2 hours per shift**, and the result is cluttered and hard to read.
- **Breaks:** they tend to bunch at the **start of the shift** instead of being spread across it.
- **Late notice:** assignments can go out late in the day, which is hard on people who commute from far away.

Rosterly is designed to fix all three:

- **Under 10 minutes:** generating a shift takes about a minute, plus a quick review.
- **Breaks spread across the shift:** within California meal and rest rules, and every zone stays covered while someone is on break.
- **Earlier notice:** a schedule can be published as early as the day before, and each person sees their assignment on their phone.

*Rosterly is a personal project and is not in use at any employer. The figures are estimates based on typical manual planning.*

## What it does

**For managers (web)**
- **Daily schedule in one click:** fills every position at every depot and shift, plans staggered breaks, and shares break-cover duty equally.
- **Compact employee cards:** zone, break start times, and the zones each person covers while others are on break.
- **Role rules:** L1 and L2 zone cover, plus substitutions when Vehicle Cleaners, Tech Runners or Vehicle Operators are short. Real skills always come before substitutes.
- **Call-outs and late arrivals:** ranked replacements and a full change log. Each shift is approved on its own, or approves itself at shift end.
- **Live time clock:** late and early punches and off-time break flags for supervisors.
- **Time cards:** edits with a required reason. Time-off requests and approvals.
- **Reports:** by shift, depot or employee, with Excel export.
- **Branches:** each city office sees only its own data. Only the admin, and people they authorize, can switch branches.

**For employees (phone)**
- **My day:** shift, zone, work, next break and who covers their zone.
- **Clock in and out:** only inside the depot's area, with reminders before each break.
- **Team:** leaders on duty with Call buttons, and coworkers on the same shift.
- **Time off:** requests, plus account details.

**Security and access**
- **Onboarding decides access:** level L1–L3 gets the phone app and L4–L6 gets lead or manager access. Only senior managers can onboard L5 and L6.
- **Confirm it's you:** the admin's Company ID and password are required for every access change. An optional 2-step code can come by email, text or authenticator app.
- **Employee sign-up:** works only when the Company ID and company email match the employee list.
- **Plain-English audit log:** covers sign-ins, access changes, schedule moves and time card edits, with Excel export.

| Add employee (access decided at onboarding) | Phone: My day | Phone: Team |
|---|---|---|
| ![Add employee](docs/screens/add-employee.jpg) | ![My day](docs/screens/phone-my-day.jpg) | ![Team](docs/screens/phone-team.jpg) |

## Tech

- **Backend:** Python 3.11+ with Flask and waitress. Each company and branch gets its own SQLite workspace store.
- **Frontend:** a vanilla JavaScript single-page app that installs as a PWA on phones and computers.
- **Sign-in and alerts:** passkeys (Face ID or fingerprint) on phones, and Web Push reminders.
- **Scheduling:** depot-by-depot planning, with min-cost-flow matching for break relief.
- **Tests:** 250+ automated tests (`python -m unittest discover -s tests`) plus a browser smoke test (`node tests/frontend-smoke.cjs`), run on every push by GitHub Actions.

## Run it locally

Requires Python 3.11 or newer.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python trial.py            # opens http://localhost:8788
```

On a Mac you can instead double-click `Start-Rosterly-Trial.command`. See [deploy/TRIAL-GUIDE.md](deploy/TRIAL-GUIDE.md) for the full walkthrough, and the `deploy/` folder for hosting, email and staff-app setup.

## Status

This is a working prototype, not yet in production. To run it for real it still needs hosting on HTTPS, real email and text delivery, a security review and a pilot.
