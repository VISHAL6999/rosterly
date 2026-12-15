# Local pilot acceptance — 9 December 2026

The release checks below used synthetic records in disposable databases. No company employee data was imported, no real user account was activated, and no real email was sent.

## Completed

| Check | Result |
|---|---|
| Browser document workflow | XLSX upload → detected Location / Required L1 / Required L2 → editable CSV → reviewed import. |
| Browser employee import | Imported ten fictional employees with L1/L2 roles, weekday availability, and ranked location preferences. |
| Browser scheduling and approval | Generated ten assignments across two locations/four role requirements, with zero vacancies and ten first-choice matches in this constructed example. Approval locked generation/editing. |
| Larger pilot | Sixty fictional employees, twelve locations, twenty-four role requirements, thirty-six daily positions. Five weekdays generated and approved with all eligibility checks; no person assigned twice. The weekend correctly left vacancies when nobody was available, and approval required explicit gap acceptance. |
| Company isolation | A second company remained empty and could not access the first company's records. Existing authorization, CSRF, domain verification and session tests also passed. |
| Full recovery drill | Ran the actual CLI platform backup, verified all three databases, changed the live test workspace, restored the registry and both workspaces, and checked the approved schedule/revision and full workspace contents. Old sessions were rejected after restore. |
| Real OCR | Installed Tesseract 5.5.5 in the app-local .ocr environment. A PNG and an image-only PDF were read with their location names and staffing counts preserved. The authenticated extraction API read a real scan through its disposable worker. |
| Python compatibility | All 93 backend tests passed on Python 3.11.18, 3.13.18, and 3.14. No OCR integration tests skipped in these local runs. |
| Frontend checks | Six rendering/workflow groups passed, including document mapping/review/staging/import and CSV quoting/download protections. |
| Dependencies | Audit of the twenty pinned Python runtime packages reported no known vulnerabilities at verification time. |
| Deployment configuration | Official Docker Compose v5.8.1 accepted compose.yaml with config --quiet. This validates configuration only. No container engine or public hosting was used. |
| Google transport | Connected to smtp.gmail.com:465, validated its TLS certificate using the packaged CA bundle, and received SMTP EHLO status 250. No authentication attempted and no mail sent. |

These are acceptance checks for the stated sample cases, not a promise of correctness for every roster, document, or workload. The 100% preference result in the small browser example was deliberately achievable.

## Finish privately before real users

1. Stop the regular Rosterly server and double-click **Configure-Google-Email.command**. Enter the Google sending address and an app password in Terminal. The password is hidden and saved in an owner-only secret file; the .env contains its path. The command checks TLS/authentication without sending a message. Google may require company IT to permit app passwords. Do not use a normal account password.
2. Start **Start-Rosterly.command**. Register or onboard the real administrator using an approved transdevus.com address. Open the actual verification email in the inbox/spam folder, verify, then sign in. Confirm an unverified account still cannot sign in. This actual inbox check remains incomplete until credentials and the mailbox are available.
3. Double-click **Check-Readiness.command** to see local dependency, OCR, email-configuration, and database checks. Presence of email settings is not proof of delivery. This report does not mark public deployment complete.
4. Run a small company acceptance pilot. Compare generated assignments with a manager's expected coverage, L1/L2 qualifications, availability, restricted sites, and preferred sites. The synthetic files in templates/pilot are for an empty test workspace only.
5. Before exposing the service to colleagues remotely, choose the host/domain and execute RUNBOOK.md, including container startup, HTTPS, durable volumes, operator alerts and encrypted offsite recovery. These host-specific checks remain incomplete because local testing was selected.

## Local OCR installation

The current source folder has a private .ocr/bin/tesseract installation from conda-forge. Rosterly detects that engine even if it is not on PATH. The environment is not included in the ZIP, Docker image build context, or source control. Moving this folder or extracting the ZIP elsewhere may require reinstalling OCR.

On another Mac, double-click **Install-OCR.command** to use an existing app-local engine, an installed Tesseract, or Homebrew installation. Linux deployment uses Tesseract from the Dockerfile. See DOCUMENTS.md for exact limits. Homebrew could not run its nested installer sandbox inside this agent session; an app-local conda-forge installation was used for the completed OCR tests. The attempted macOS Vision alternative was not shipped.

## Remaining release gates

Actual Google SMTP authentication and corporate inbox verification; acceptance with company-approved sample/real rules; chosen-host container/TLS/restart checks; encrypted offsite backup restore; customer retention/support and operational ownership. Public registration stays disabled in production. No public service was deployed.
