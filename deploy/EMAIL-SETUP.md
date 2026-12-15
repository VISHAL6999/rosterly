# Verified corporate email setup

The initial approved domain is **transdevus.com**. This setting is configurable through `ROSTERLY_CORPORATE_DOMAINS`, a comma-separated list of exact, operator-approved domains. Do not add personal providers or approve a domain merely because someone requested it; corporate onboarding remains an operator responsibility.

## Google setup for the local pilot

Double-click **Configure-Google-Email.command** with the regular Rosterly service stopped. It installs missing Python prerequisites if needed, asks for the Google sending mailbox and a hidden 16-character app password, saves private files, and checks SMTP authentication without sending any email. `.env` and the generated secret are owner-readable only; the secret directory is private. Existing unrelated company settings are retained. Environment variables still override `.env`.

The preset is `smtp.gmail.com`, port `465`, implicit TLS, and the sending account as both username and From address. SMTP uses a packaged trusted CA bundle with certificate/hostname verification enabled. The sending account may be Gmail or Google Workspace; corporate sign-in still requires an approved transdevus.com address. Google delivery is separate from "Sign in with Google"; OAuth/Google SSO is not implemented.

Create the app password through [Google's app-password settings](https://myaccount.google.com/apppasswords). Google requires 2-Step Verification for app passwords and may restrict availability for managed accounts; see [Google's official instructions](https://support.google.com/accounts/answer/185833). If company policy disallows app passwords, ask IT for an approved authenticated SMTP service rather than changing security policy. Use an authorized dedicated sending mailbox, not a normal Google account password.

After setup, restart Rosterly and verify a real corporate administrator mailbox through the actual email link. Local SMTP transport was checked successfully, but authentication and inbox delivery remain unverified until credentials are configured. No real email was sent during release testing.

Terminal alternatives:

```sh
.venv/bin/python manage.py configure-google-mail
.venv/bin/python manage.py check-mail
.venv/bin/python manage.py doctor
```

`check-mail` authenticates and sends NOOP only. It does not prove message acceptance, inbox delivery, SPF/DKIM configuration, or corporate-account verification. The configuration wizard retains older secret files when rotating settings; manage those according to the operator's secret-retention policy. Never copy `.env` or `secrets/` into the release ZIP.

## Rules now enforced

- New company administrators must use an approved corporate domain. Gmail, Outlook.com, Yahoo, iCloud, Proton and other included personal/disposable providers are blocked even if accidentally allowlisted.
- Reserved example domains, display-name addresses, malformed addresses, lookalike domains, and unapproved subdomains are rejected. Mailbox syntax deliberately supports conventional ASCII local parts. Domains are normalized using IDNA; email local parts are normalized to lowercase consistently with this application's existing account model.
- Each company's corporate domain is bound to its initial administrator's domain. Colleagues must use that exact domain. Adding another company domain globally does not permit cross-domain invitations to an existing company.
- All accounts start unverified. A correct password alone cannot create a login session until the mailbox is verified.
- Verification links expire in 30 minutes, work once, and bind to the exact email/account. Only token hashes are stored. A new link invalidates the previous link. Token values are carried in URL fragments, removed from the address bar, and submitted only after the user chooses Verify email; GET requests and mail scanners cannot activate accounts.
- Verification does not sign the user in or remove the temporary-password change requirement. Verification requests are rate limited. Password reset, email verification and account authorization remain separate.
- Existing accounts are **not grandfathered**. On upgrade, old sessions are revoked and existing accounts must verify. Accounts on personal/unapproved domains remain locked.
- There is no production or local switch to skip verification, mark an email verified from the UI, log links to the terminal, or save links in a public development inbox. Automated tests inject an in-memory mailer only under `TESTING=True`.

An exact allowlist is intentional: there is no reliable way to distinguish every corporate domain from every personally owned custom domain using a provider blacklist. The operator approves company domains; verification proves access to a mailbox, not employment, corporate ownership, or authorization to represent the company.

## Configure live mail delivery privately

The application supports any authenticated SMTP provider offering STARTTLS or implicit TLS. You need a sending address verified/authorized by that provider. Do not enter an employee's mailbox password; use the provider's SMTP credential or application-specific password. Do not paste credentials into chat, commit them to Git, or put them in command-line arguments.

For local use, copy `.env.example` to `.env` in the application folder. The launcher and management commands read this as data (never execute shell statements). Set:

```dotenv
ROSTERLY_CORPORATE_DOMAINS=transdevus.com
ROSTERLY_ORIGIN=http://127.0.0.1:8787
ROSTERLY_SMTP_HOST=smtp.your-approved-provider.com
ROSTERLY_SMTP_PORT=587
ROSTERLY_SMTP_TLS=starttls
ROSTERLY_SMTP_USER=your-provider-smtp-username
ROSTERLY_SMTP_PASSWORD_FILE=/absolute/private/path/to/smtp-password
ROSTERLY_MAIL_FROM=verified-sender@your-sending-domain.com
```

The password file contains only the credential. Protect `.env` and the password file with owner-only read permissions. Environment variables override `.env`. Alternatively set `ROSTERLY_SMTP_PASSWORD` through the runtime's secret environment mechanism; prefer the password file in deployment.

For implicit TLS use `ROSTERLY_SMTP_TLS=ssl` and the provider's port, commonly 465. Plaintext SMTP and disabled certificate verification are not supported. Configure SPF/DKIM and other provider-required sending-domain settings, then check actual inbox and spam delivery. Google SMTP TLS reachability has been checked; live authentication and actual corporate inbox delivery still need an end-to-end check.

If mail is not configured, account creation returns a clear service error and creates no account. If delivery fails after the account is created, the account remains unverified, the failed link is invalidated, and the user can request a new link after delivery is fixed. Resends return a generic response for eligible unknown/already verified addresses to avoid exposing account existence. SMTP acceptance is not proof of delivery; the user must open the actual link.

Local verification links can be opened on the computer running the app. For colleagues on other machines, use the deployed HTTPS origin; a localhost address on another device will not reach this app.

## Docker deployment

Compose uses its HTTPS origin and mounts the SMTP password through a Docker secret. Create the secret file privately and set `ROSTERLY_SMTP_PASSWORD_FILE` in the Compose `.env` to that host file. Set the remaining SMTP fields there. The secret inside the app is always `/run/secrets/smtp_password`. Do not place secret files in the source archive or image. HTTPS verification links must point to the real application domain.

Mail configuration must be ready before `manage.py create-company` or browser signup. Setup/account creation sends a verification email. Operator commands cannot skip verification.

## Existing accounts and domain changes

First back up and stop the service. The upgrade adds email-verification and corporate-domain columns, retains company/roster data, and revokes legacy sessions. For a company whose old primary account already uses transdevus.com, the user selects **Verify email / resend verification** on the sign-in screen.

For an old company using a fictional or personal account:

```sh
.venv/bin/python manage.py list-companies
.venv/bin/python manage.py set-company-domain --company-id COMPANY_ID --domain transdevus.com --confirm
.venv/bin/python manage.py add-admin --company-id COMPANY_ID
```

Use the existing company's generated ID. Enter the replacement administrator's real corporate email and temporary password at the prompts. An email is sent; the replacement administrator must verify and change the temporary password before access. Existing legacy records remain available to the replacement administrator after sign-in. Do not create a second company to recover an existing company.

Changing a company's domain resets verification for its users and revokes sessions and outstanding links. Accounts whose addresses do not match the new domain remain locked. This release supports one corporate domain per company. Approving multiple domains company-wide or changing account email addresses is not yet an end-user feature.

For an operator-assisted resend:

```sh
.venv/bin/python manage.py resend-verification --email name@transdevus.com
```

These commands use the service lock and require the application to be stopped. SMTP failures do not unlock accounts.
