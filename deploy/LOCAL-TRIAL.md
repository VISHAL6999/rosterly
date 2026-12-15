# Corporate and Local Trial versions

## Corporate

Run **Start-Rosterly.command** and open http://127.0.0.1:8787/.
The default approved domain is **transdevus.com**. A registered account must
verify mailbox ownership through an emailed link before signing in. Configure
Google/SMTP privately using Configure-Google-Email.command. Corporate accounts,
workspaces and private configuration remain under `data` and `.env`.

## Local Trial

Run **Start-Rosterly-Trial.command** and open http://127.0.0.1:8788/.
Choose **Create a company workspace**. Enter a company name, your name, any
valid email address and a password of at least 12 characters. For example,
`demo@example.com` works. After account creation, sign in using those details.
No email is sent and mailbox ownership is not checked. Use sample data and
a password you do not use elsewhere. This is a separate local trial account,
not a verified corporate identity.

The trial offers the same CSV imports, roles, locations, schedule generation,
automatic breaks, nearby relief, approval and exports. Start with the two
sample CSVs in Desktop → Rosterly Sample CSVs. Existing trial data persists
when the trial is restarted.

Trial stores identities and workspaces under **trial-data**, uses its own
session cookie and service lock, and binds only to **127.0.0.1:8788**. It never
loads the corporate `.env` file or creates an SMTP transport. The corporate
version can stay running on port 8787 alongside it. Keep the Terminal window
open while using either version; Control+C stops that window's service.

The trial is not a public hosting configuration. Domain restrictions and
verification remain required in the corporate application. Trial and corporate
registries are edition-marked and rejected if opened in the wrong mode. Schema
version 6 also prevents an older application from treating trial activation
timestamps as corporate verification. Do not copy databases or credentials
between editions. Corporate upgrades should begin with a database backup and
a stopped service. Extract the trial ZIP into its own folder for easy use.

Both download archives omit private databases, `.env`, secrets, virtual
environments and machine-specific OCR files. Trial does not modify the current
corporate workspace.
