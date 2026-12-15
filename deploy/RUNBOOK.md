# Rosterly operator runbook

## Deployment model

One Linux host, one application instance, one persistent local-disk volume, Caddy terminating HTTPS. Separate company SQLite databases provide company workspace isolation in the application. The shared registry contains identities and memberships. This is not a multi-region or horizontally scalable deployment. Do not scale the Compose app service above one replica. Backups include sensitive company records and must be encrypted and access-controlled outside the service.

Production startup requires `ROSTERLY_MODE=production`, an HTTPS `ROSTERLY_ORIGIN`, and at least one registered company. The server rejects unexpected Host and Origin headers, does not trust arbitrary forwarded headers, and marks session cookies Secure/HttpOnly/SameSite=Lax. Keep the app port private; expose only the HTTPS proxy. Shared proxy IP throttling is intentionally conservative; do not add ProxyFix without an explicit trusted-proxy configuration and tests.

## First deployment

1. Provision a supported Linux host with Docker Engine / Compose, durable local storage, and a domain pointing to the host. Permit TCP 80/443 for Caddy's certificate issuance and HTTPS. Do not publish app port 8787.
2. Configure SMTP and corporate-domain approval using `EMAIL-SETUP.md`. The initial allowed domain is `transdevus.com`. Mail delivery is required even for the initial company administrator. Store SMTP credentials privately using the supplied Docker secret. Then copy this source folder to the host. Copy `.env.example` to `.env`; set `ROSTERLY_DOMAIN` to the real hostname. Protect this file and the data volume.
3. Build and create the first company before starting the service:

   ```sh
   docker compose build
   docker compose run --rm app python manage.py create-company
   ```

   Enter administrator credentials in the prompts; never put passwords in shell arguments or source control. The operator should arrange for the company administrator to enter their own password or deliver credentials through an approved secure channel.

4. Start:

   ```sh
   docker compose up -d
   docker compose ps
   docker compose logs --tail=50 app proxy
   ```

5. Check the real HTTPS origin in a browser. Confirm the certificate, sign in, create sample data in a test company, generate and approve a schedule, export CSV, and verify that a different company's account has no access. Then replace samples with real company data only after acceptance.
6. Add an external uptime monitor for `/api/health`, disk-space monitoring, and alert delivery to the actual operator. Health checks only verify service/database reachability; they do not prove scheduling correctness or recovery readiness.
7. Complete a restore drill from an offsite backup before accepting customer records. Confirm acceptable recovery time and recovery point with customers.

Docker is not installed in the delivery environment. Compose configuration has passed `config --quiet` with the official CLI. Stack execution, Caddy certificate issuance, volume ownership, restart recovery, and public TLS remain unverified until these steps run on the host. Review and pin container images by digest as part of the actual release pipeline.

## Onboard another company

Keep self-registration disabled in production (`ROSTERLY_SIGNUP=0` in Compose). Stop the app, create a company, then start it again:

```sh
docker compose stop app
docker compose run --rm app python manage.py create-company
docker compose up -d app
```

Each company administrator adds colleagues on the same approved corporate domain from Team access. A real mailbox-verification link is sent; verification is mandatory before sign-in. Automated password-reset email is not included. If enabling public registration later, complete abuse handling, terms/privacy acceptance, and a support process first. Billing and subscriptions are outside this release.

## Full platform backup

The most consistent platform backup is offline and includes the registry plus every company database. The command refuses to run while the service holds its lock.

```sh
docker compose stop app
docker compose run --rm app python manage.py backup-all --output /data/operator-backups/release-backup-001
docker compose up -d app
```

Use a new output directory for each run. Export the completed directory off the host, encrypt it, and test its readability. A backup on the same volume cannot survive losing that volume. Arrange an operator-owned schedule; the application does not configure cron, external storage, retention, or notifications.

For native local use:

```sh
.venv/bin/python manage.py backup-all --output /absolute/path/to/new-backup-directory
```

Use `manage.py verify-backup /absolute/path/to/file.sqlite3` to verify a backup's integrity. This verifies structure and SQLite integrity, not the operator's business acceptance.

## Restore

Stop the app first. Restore the registry and company databases from the **same full backup set**, preserving their company IDs. Restore commands keep a before-restore backup of existing data. Registry restores revoke all login sessions.

```sh
docker compose stop app
docker compose run --rm app python manage.py restore --backup /data/operator-backups/release-backup-001/registry.sqlite3 --confirm
docker compose run --rm app python manage.py restore --backup /data/operator-backups/release-backup-001/companies/COMPANY_ID/workspace.sqlite3 --company-id COMPANY_ID --confirm
# Repeat the company command for every company in the backup set.
docker compose up -d app
```

Replace `COMPANY_ID` with the generated 32-character identifier. Registry and company backups cannot be interchanged. For a single-company data incident, restore only its workspace backup with `--company-id`; this does not alter platform identities. Stop the service even for a single-company restore.

Restoring an older registry may leave newer company database directories orphaned; they are inaccessible without registry membership. Retain them for investigation and apply an explicit retention decision rather than deleting them automatically. After restoring, verify company access, roster counts, schedules, revisions, and administrator sign-in before reopening access.

## Recover an administrator

```sh
docker compose stop app
docker compose run --rm app python manage.py reset-password --email admin@example.com
docker compose up -d app
```

The new temporary password is entered through a non-echoing prompt. An unverified account remains locked until its corporate mailbox is verified; password reset never bypasses verification. The account must change it at next sign-in; sessions are revoked. Do not send credentials through logs or issue trackers.

## Upgrade and rollback

1. Stop the application and create a verified full backup.
2. Run tests and dependency audit for the new source; rebuild the image.
3. Start the new release and run acceptance checks in test companies.
4. For rollback, stop the app, restore the prior source/image **and matching data backup**, then verify. Database version checks refuse newer schemas; never casually downgrade a database.

## Security and privacy operations

- Keep a supported host OS and Docker runtime patched. Refresh and audit pinned Python packages and container images in the release process.
- Maintain encrypted offsite backups and limit shell/volume access to authorized operators. SQLite files are not encrypted by this application.
- Audit events record actor IDs, operation names, dates, and record references, not passwords or CSV contents. Application requests have IDs for correlation; the app logs method/path/status/duration without request bodies or cookies.
- Watch disk use: audit events, approval revisions, daily backups, and historical workspace snapshots grow. No automatic retention purge exists. Agree retention and deletion behavior with customers before live operation; deleting a roster record does not erase its historical approval snapshots.
- Application audit records are durable through app resets, not protected against a privileged host/database administrator.
- Dependency checks do not replace independent application security testing. Conduct a threat review and deployment review before opening the service to customer data.

## Current local acceptance

See LOCAL-PILOT.md for the completed local browser, OCR, multi-company, and CLI recovery checks. Google SMTP private setup is available through Configure-Google-Email.command or manage.py configure-google-mail. The local doctor reports prerequisites without displaying credentials. These checks do not replace the host-specific gates above.
