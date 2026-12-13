# VISTA accounts, activity and notifications

## Database

Use the Supabase SQL Editor for the database used by VISTA. Apply missing scripts once in this order before the updated backend starts.

1. `001_adm_in_notifications.sql` queues unanswered chat messages and creates the original inbox.
2. `admin_alerts.sql` creates the general administrator inbox.
3. `admin_alerts_user_events.sql` adds registration and history event support.
4. `002_accounts_and_audit.sql` adds activity logging, links the inbox to activity, and installs the recovery functions. This script also imports existing unanswered notifications.
5. `003_audit_compatibility.sql` extends the legacy audit role and status checks to accept VISTA events. Existing rows and permitted values are preserved.
6. `004_admin_reminders.sql` schedules reminders, adds the system audit role and starts tracking new training examples.

If 003 already succeeded, run only 004. For projects with an existing `audit_logs` table and no physical `activity_log`, 002 uses `audit_logs` for both historical and new entries. It exposes `activity_log` as a view for the backend. The script restricts audit access to the backend service role for reading and inserting. Its final result shows the selected audit table.

The last migration can be rerun. Run earlier scripts only when first installing their schema. The backend uses `SUPABASE_URL` and `SUPABASE_KEY`. Set `SUPABASE_SERVICE_ROLE_KEY` for the private database operations if the existing backend key lacks service-role access. Keep server credentials out of frontend files.

## Scheduled administrator reminders

Run 004 in the project's Supabase SQL Editor. Check for the job `vista-admin-reminders` with `active = true`. The migration uses [Supabase Cron](https://supabase.com/docs/guides/cron/quickstart). Reapplying 004 preserves the reminder history.

The job checks every five minutes, even when the dashboard is closed. Each reminder appears in the administrator bell and in **Activity audit** under the **system** role.

| Reminder | When it arrives | What the button opens |
| --- | --- | --- |
| 24-hour inquiry | Once per open inquiry after 24 hours. Inquiries due in the same check share one alert, including the initial backlog. | Unmatched Queries |
| Performance review | Monday at 9 AM Manila time, starting with the first scheduled review after installation. A missed review is picked up on the next check for that week. | Overview analytics |
| Retraining | Once 10 distinct new training phrase and intent pairs are available. Case, whitespace and duplicate entries are ignored. | The retraining control on Overview. The administrator chooses when to start training. |

Existing database phrases form the baseline. Successful VISTA training starts a new count from the run's start time, so additions during training remain eligible. Failed training keeps the current cycle. The threshold is stored in `vista_private.reminder_settings.training_threshold`. CSV edits alone do not trigger reminders.

To check the last five scheduled runs, use this read-only query in the SQL Editor.

```sql
select d.start_time, d.end_time, d.status, d.return_message
from cron.job_run_details d join cron.job j on d.jobid = j.jobid
where j.jobname = 'vista-admin-reminders'
order by d.start_time desc limit 5;
```

## Account email

Install the dependencies from `backend/requirements.txt` in the backend environment. Configure these server settings in the project-level `.env` or the hosting service.

| Setting | Value |
| --- | --- |
| `ADMIN_RECOVERY_EMAIL` | The existing administrator's registered mailbox for username `admin` |
| `VISTA_GMAIL_JSON` | Private Railway variable supplied by the local Gmail setup tool. When present, VISTA sends through the Gmail API over HTTPS. |
| `FIREBASE_SERVICE_ACCOUNT_JSON` | Private Firebase Admin service account for the Railway backend. The project ID must match the citizen app. |
| `SMTP_HOST`, `SMTP_PORT` | Outgoing mail host with STARTTLS, default port 587 |
| `SMTP_FROM` | Approved sender address |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | Mail provider credentials when authentication is required |
| `CITIZEN_PORTAL_URL` | Full return URL, e.g. `http://127.0.0.1:8085/index.html` locally or the hosted `/portal/index.html` URL |
| `FIREBASE_PROJECT_ID` | Firebase project used by the citizen portal, default `vista-845b5` |
| `GOOGLE_APPLICATION_CREDENTIALS` | Path to the Firebase service account file mounted outside the public web directory, or use application default credentials |
| `FRONTEND_URL` | Frontend origin when the frontend is hosted separately |

Enable Firebase email-link sign-in and authorize the return domain. Restart the backend after configuration. The Gmail API takes precedence over SMTP. Local installations can keep using SMTP if the Gmail variable is absent. With neither provider configured, citizen links use Firebase's standard delivery and administrator recovery reports that email is unavailable.

### Connect Gmail to the VISTA Railway service

The [Railway networking guide](https://docs.railway.com/networking/outbound-networking) describes plan restrictions on SMTP. This setup uses HTTPS and the [Gmail send endpoint](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/send). It authorizes the VISTA sender once. Citizens do not need to authorize access to their mailboxes.

1. In the VISTA Google Cloud project, [enable Gmail API](https://console.cloud.google.com/apis/library/gmail.googleapis.com). Open **Google Auth Platform**. If a consent screen is required, configure the app name and contact details under **Branding**. For personal Gmail, select **External**. If the app is in **Testing**, add the sending Gmail account under **Audience → Test users**. Under **Data Access**, include `https://www.googleapis.com/auth/gmail.send`.
2. Under [Clients](https://console.cloud.google.com/auth/clients), create a **Desktop app** client named **VISTA Mail Setup**. Download the JSON to Downloads. Keep it outside the repository and separate from the Firebase service account file.
3. On the Windows computer signed into the Railway CLI, double-click **Setup VISTA Gmail.cmd** in the project folder. Confirm the sender, select the downloaded JSON and approve sending with the same Google account. The helper uses a local browser callback. If working on a new computer, install the local helper dependency with `backend\Scripts\python.exe -m pip install "google-auth-oauthlib>=1.2,<2"` first. The helper uses the Railway CLI or the locally cached npm CLI.
4. Confirm the Railway prompt to update only `VISTA_GMAIL_JSON` on **VISTA / production / vista**. Wait for the new deployment to be **Active**. The helper passes the value via standard input. It does not save a local refresh token file. Never put the JSON or the Gmail app password into frontend code or a screenshot.
5. Use the [hosted citizen portal](https://vista-production-fba94757.up.railway.app/portal/index.html) to request a new verification link. Verify that the message opens the hosted portal, then check the registration record. Use [the hosted administrator page](https://vista-production-fba94757.up.railway.app/portal/admin.html) to test recovery when ready. A new recovery request replaces any pending code.

For an external OAuth project in **Testing**, [Google's OAuth limits](https://developers.google.com/identity/protocols/oauth2#expiration) can expire this authorization after seven days. Reconnect before the demo if necessary. For ongoing use, review Google's production publishing and verification requirements. If Gmail authorization fails, VISTA reports a delivery error. Check Railway logs for the Gmail authorization or send stage and HTTP status.

Citizens self-register. The dashboard has one existing administrator. Administrator-created accounts and temporary credentials are outside the selected project scope.

## Check the live installation

1. Leave the administrator dashboard open. Submit an unanswered question in a separate citizen window. Check the toast and unread badge without refreshing. Mark the notification read, then unread. The stream reconciles changes from other workers every five seconds.
2. Register a citizen and open the verification email. Confirm that saved conversations become available after verification. Check the logo, instructions and return URL in the delivered message.
3. On the administrator sign-in screen, choose **Forgot password?**. Enter the registered email and use the emailed code within 15 minutes. Sign in with the new password. Confirm a reused or expired code is rejected.
4. Open **Activity audit**. Search by user or action and filter by role and status. Verify that registration, unanswered questions and administrator transactions show the correct user, role, module, description, time and outcome. The first verified session observed for each citizen is recorded once. Device-local history clearing is reported by the signed-in browser.
5. Sign in as a verified citizen, refresh, then sign out. Expect one `citizen_login` and one `citizen_logout`. Signing out of the administrator dashboard records `admin_logout`. Restoring a session, closing a tab or letting a session expire does not count as an explicit sign-in or sign-out. If the API is unavailable, local sign-out still completes and the audit event can be missed.
