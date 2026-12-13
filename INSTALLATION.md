# Installing and running VISTA

For a browser-only evaluation, open the [citizen portal](https://vista-production-fba94757.up.railway.app/portal/index.html) or [administrator dashboard](https://vista-production-fba94757.up.railway.app/portal/admin.html). See the [README](README.md) for roles and demo timestamps. The steps below are for a developer running a separate copy.

## 1. Prepare the workstation

Use Git, an internet connection, a modern browser and Python 3.12. The repository runtime files specify Python 3.12.8. The Windows commands use PowerShell and the Python launcher. The frontend consists of static HTML, CSS and JavaScript.

Start in a folder where you want a new copy of the project. If you already have a checkout, open its root directory and skip the clone commands.

```powershell
git clone https://github.com/capotejeverlyshane-cmyk/VISTA.git
Set-Location VISTA
```

Create the environment inside `backend` so the Windows launcher can find it. Run these commands from the repository root.

```powershell
py -3.12 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\backend\.venv\Scripts\python.exe -m nltk.downloader punkt punkt_tab
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
```

The saved model, label encoder and local intent data are included under `backend`. Initial startup does not require retraining.

## 2. Connect a VISTA test database

**A fresh Supabase project needs the base VISTA schema and data first.** The supplied migrations upgrade an existing installation. The repository does not contain a complete initial database restore or a ready-made administrator login.

1. Obtain a provisioned VISTA test database or an authorized, sanitized backup from the project maintainer. Use a separate test administrator. Existing tables include `admin_users`, `chat_logs`, `unresolved_queries`, `feedback`, `intents`, `training_phrases` and `office_directory`.
2. Check which upgrades the database already has. For missing upgrades, use the Supabase SQL Editor and follow the [migration order](backend/migrations/README.md#database). The two `admin_alerts` scripts go between 001 and 002. Skip upgrades already applied.
3. Check that the scheduled job `vista-admin-reminders` is active if using reminders. The [scheduled reminder guide](backend/migrations/README.md#scheduled-administrator-reminders) includes a query for recent runs.
4. In the root `.env`, fill in `SUPABASE_URL` and `SUPABASE_KEY` for the test database. Supply `SUPABASE_SERVICE_ROLE_KEY` if the primary backend key lacks service-role permissions. Use the administrator’s existing `PASSWORD_PEPPER` for that environment and set a private `JWT_SECRET_KEY` for the test server.

Keep private settings in the backend environment. Never put service credentials, administrator passwords or OAuth tokens in the frontend, a commit or an LMS screenshot.

## 3. Configure sign-in and email

1. Use the same Firebase project in [frontend/js/config.js](frontend/js/config.js) and `FIREBASE_PROJECT_ID`. For a separate test project, replace the web app configuration with that project’s public web settings. Configure the matching backend identity using either `GOOGLE_APPLICATION_CREDENTIALS` pointing to a private service account file outside the web directory or `FIREBASE_SERVICE_ACCOUNT_JSON`.
2. In Firebase Authentication, enable Email/Password and email-link sign-in. Authorize the host used by the browser, such as `127.0.0.1`. Enable Google and Phone if testing those options.
3. Keep `FRONTEND_URL=http://127.0.0.1:8085` and `CITIZEN_PORTAL_URL=http://127.0.0.1:8085/index.html` for this local setup. Open local email links on the computer running VISTA. For phone testing, use the hosted portal and request a fresh link there.
4. Set `ADMIN_RECOVERY_EMAIL` to the configured test administrator mailbox. For branded mail, use the Gmail API configuration in `VISTA_GMAIL_JSON` or a local STARTTLS mail provider with `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM` and the provider’s login settings. See [account email setup](backend/migrations/README.md#account-email). Without a mail provider, the citizen flow can use Firebase delivery, but administrator recovery is unavailable.
5. Save `.env` and restart the backend after configuration changes.

## 4. Start the local application

On Windows, if `python` is on PATH, run the [launcher](start_vista.bat) from the project root.

```powershell
.\start_vista.bat
```

Alternatively, open two PowerShell terminals at the project root. Run the backend in the first terminal.

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8001
```

Run the frontend in the second terminal.

```powershell
.\backend\.venv\Scripts\python.exe -m http.server 8085 --bind 127.0.0.1 --directory frontend
```

Keep both servers running. Use Ctrl+C in each server terminal to stop them.

| Local address | Expected result |
| --- | --- |
| [API](http://127.0.0.1:8001/) | JSON containing `VISTA Backend API is running.` |
| [Model health](http://127.0.0.1:8001/api/admin/health) | JSON reporting model availability and metrics |
| [Citizen portal](http://127.0.0.1:8085/index.html) | VISTA chat and suggested questions |
| [Administrator dashboard](http://127.0.0.1:8085/admin.html) | Password prompt for the existing administrator |

## 5. Verify the installation

Use the test database for these checks. Submitting a question or feedback creates records. Requesting another recovery code replaces the previous one.

1. Ask a question about a business permit and choose renewal. Check the response and the linked service information.
2. Keep the signed-in administrator dashboard open. In a separate window, ask a question outside the service guide. When the inquiry is marked unanswered, confirm an alert appears without refreshing. Change its read status and check the badge and Activity Audit.
3. Use a test inbox to verify a citizen account. Sign out and confirm that the administrator can filter the registration, login and logout events.
4. If authorized to change the test account password, use **Forgot password** on the administrator sign-in page. Enter the emailed code within 15 minutes and choose a password with at least 12 characters. Check that the new password works.

Run the Python tests from the repository root in a separate terminal with the test environment configured.

```powershell
Push-Location backend
try { .\.venv\Scripts\python.exe -m unittest discover -s tests }
finally { Pop-Location }
```

### Known test results for revision 84f2e27

An isolated run with Python 3.14 and a local database substitute ran 36 tests and reported four failures. The saved model contains labels missing from the local answer data, including `hi`. Two unresolved-chat cases also return a `review_queued` field that the older response checks do not expect. These checks cover the local files. Test the configured database and email delivery separately.

## Hosted package

The [Railway package](outputs/vista-hosted/) has its own frontend and backend copies. Changes to the root development folders do not automatically update this package. Its [Dockerfile](outputs/vista-hosted/Dockerfile) uses `outputs/vista-hosted` as the build context. The entry point `hosted:app` serves the API and both portals on one port.

For a separate deployment, use that directory as the service root. Set backend variables privately on the service. Match the Firebase web configuration in the packaged frontend, authorize the public host, set `FRONTEND_URL` to the HTTPS origin and set `CITIZEN_PORTAL_URL` to that origin followed by `/portal/index.html`. The existing Railway setup uses Gmail over HTTPS. After deployment, check `/`, `/portal/index.html` and `/portal/admin.html`.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Python cannot find a package | Run pip and Uvicorn through the same virtual environment. Check that the dependency installation finished successfully. |
| Startup reports missing Supabase credentials | Confirm the filename is `.env` in the project root, the two required fields have values and the backend was restarted. |
| The portal opens but requests fail | Check the API address first. For local development, open the frontend at port 8085 and run the API at port 8001. |
| Email links open on the wrong device | Check the return URL, then request a new link. A loopback address points to the device that opens it. |
| Alerts or audit rows are missing | Check that the backend uses the intended database, the ordered upgrades have succeeded and the administrator is signed in. |
| The dashboard does not accept the test password | Confirm that the test database has an administrator and its matching pepper. Contact the maintainer if you need access. |
