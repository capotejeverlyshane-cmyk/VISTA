# VISTA

**An NLP-Based Automated Response System for Citizen Inquiry and Local Government Services**

VISTA helps Panabo City residents find service requirements, procedures and office contacts in the Citizen’s Charter. Residents can ask questions in English, Tagalog or Bisaya. The assistant can clarify a broad request, such as a business permit inquiry, before giving the steps for a specific transaction.

**Web-based capstone · BSIT 4D · Davao del Norte State College**

Jeverly Shane B. Capote, Honey Mariel S. Corpuz and Axl Bien Meñoza

## Open VISTA

| Access | How to start | What to try |
| --- | --- | --- |
| [Guest](https://vista-production-fba94757.up.railway.app/portal/index.html) | Open the citizen portal without signing in. | Ask about a business permit, choose renewal, switch reply languages and check the Office Directory. |
| [Registered citizen](https://vista-production-fba94757.up.railway.app/portal/index.html) | Choose **Log In** and request an email link. Open it and confirm the receiving address if prompted. | Verify the account, search saved conversations, pin or archive a chat, then sign out. |
| [LGU administrator](https://vista-production-fba94757.up.railway.app/portal/admin.html) | Enter the administrator password supplied privately by the project team. The form has no username field. | Review analytics, alerts, unresolved inquiries, feedback and Activity Audit. |

The hosted application runs in a browser. For a local copy, follow the **[installation and startup instructions](INSTALLATION.md)**. A local installation needs an existing VISTA database or a provisioned test copy.

## Features and implementation

The [system demo](https://drive.google.com/file/d/1AXCIzuZhSlraluhZM1X0wNJzHQlacvyD/view?usp=drive_link), [user manual](https://drive.google.com/file/d/1CrKcA9f6ew9WnrXinlPlV9Frkgp5Yj8u/view?usp=drive_link) and [feature evidence](https://drive.google.com/file/d/1BKTlcpv6lq4eU4gu5kfaJNQDSetqQaip/view?usp=drive_link) cover the citizen portal and administrator dashboard. Times refer to the 10-minute, 39-second demo.

| Workflow | Implementation | Demo | Evidence pages |
| --- | --- | --- | --- |
| Multilingual chat, suggestions, context and answer controls | [Chat interface](frontend/js/chat.js) · [Chat processing](backend/routers/chat.py) | 00:08–02:41 | 8 |
| Service Guide, office contacts and mobile layout | [Government services](frontend/js/services.js) | 02:41–03:45 | 9 |
| Accessibility, voice and saved conversations | [Settings](frontend/js/ui.js) · [Voice](frontend/js/voice.js) · [History](frontend/js/history.js) | 03:45–04:19, 05:03–05:30 | 10 |
| Citizen feedback and administrator review | [Feedback](backend/routers/services.py) · [Interaction logs](backend/routers/admin.py) | 04:19–04:45, 08:18–08:39 | 11 |
| Registration, email verification and sign-in | [Citizen authentication](frontend/js/auth.js) · [Verification](backend/routers/accounts.py) | 04:45–05:30 | 4 |
| Forgot Password and Reset Password | [Recovery form](frontend/admin-accounts.js) · [Email delivery](backend/services/account_mail.py) · [Single-use codes](backend/migrations/002_accounts_and_audit.sql) | 05:30–06:10 | 5 |
| Query analytics and model training controls | [Dashboard](frontend/admin.js) · [Training](backend/train.py) | 06:10–06:34 | 12 |
| Scheduled reminders | [Supabase Cron rules](backend/migrations/004_admin_reminders.sql) | 06:34–07:14 | 3 |
| Real-time notifications, unread badge and read status | [Server-Sent Events](backend/routers/notifications.py) · [Alert inbox](frontend/admin-alerts.js) | 07:14–07:53 | 2 |
| Unmatched inquiries and chat logs | [Review queue and logs](backend/routers/admin.py) | 07:53–08:39 | 7 |
| Knowledge Base and office management | [Administrator controls](frontend/admin.js) · [Service records](backend/routers/admin.py) | 08:39–09:09 | 13–14 |
| Administrator settings and sign-out | [Account menu](frontend/admin.js) | 09:09–09:26, 10:20–10:29 | 15 |
| Activity Logs and Audit Trail | [Event recording](backend/services/activity.py) · [Search and filters](backend/routers/accounts.py) · [Database permissions](backend/migrations/002_accounts_and_audit.sql) | 09:26–10:29 | 6 |

Citizens register themselves. VISTA uses an existing administrator account. This version does not create accounts through the dashboard, issue temporary passwords or force a password change on first login. Administrator recovery uses a single-use code valid for 15 minutes.

The demo shows a delivered 24-hour reminder. It explains the weekly performance review and training threshold rules. It shows the training, export and editing controls without running a training job, exporting records or changing public service information.

## Repository guide

| Path | Purpose |
| --- | --- |
| [INSTALLATION.md](INSTALLATION.md) and [.env.example](.env.example) | Local startup commands, configuration template, verification and troubleshooting. |
| [frontend/](frontend/) | Citizen and administrator pages for local development. |
| [backend/](backend/) | FastAPI application, NLP model, service data, email and database access. |
| [backend/migrations/](backend/migrations/README.md) | Ordered Supabase upgrades, reminder configuration and account email setup. |
| [backend/tests/](backend/tests/) | Python tests for chat, account events, mail and notifications. |
| [outputs/vista-hosted/](outputs/vista-hosted/) | Railway deployment package. The Docker container serves the API and both portals on one origin. |

Keep credentials and recovery information private. Use a test environment for changes to passwords, office records, topic data or the trained model.
