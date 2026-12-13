"""Account delivery tests. No network requests or messages leave this process."""
import base64
import json
import os
import unittest
from email import policy
from email.parser import BytesParser
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from routers import accounts
from services import account_mail, citizen_identity


CONFIG = {
    "sender": "VISTA <sender@example.org>",
    "client_id": "example-client",
    "client_secret": "example-secret",
    "refresh_token": "example-refresh",
}


class AccountEmailTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {
            "VISTA_GMAIL_JSON": json.dumps(CONFIG),
            "ADMIN_RECOVERY_EMAIL": "admin@example.org",
            "RAILWAY_PUBLIC_DOMAIN": "vista.example.org",
            "CITIZEN_PORTAL_URL": "http://127.0.0.1:8085/index.html",
            "SMTP_HOST": "",
        })
        env.start()
        self.addCleanup(env.stop)
        app = FastAPI()
        app.include_router(accounts.router)
        self.api = TestClient(app)
        self.addCleanup(self.api.close)
        self.db = self.enterContext(patch.object(accounts, "db"))
        self.db.rpc.return_value.execute.return_value.data = True
        self.smtp = self.enterContext(patch.object(account_mail.smtplib, "SMTP"))
        self.requests = []
        self.responses = [{"access_token": "test-access"}, {"id": "submitted"}]
        def respond(request):
            self.requests.append(request)
            value = self.responses.pop(0)
            return httpx.Response(400 if "error" in value else 200, json=value)
        transport = httpx.MockTransport(respond)
        mock_client = httpx.Client(transport=transport)
        self.enterContext(patch.object(account_mail.httpx, "Client", return_value=mock_client))

    def submitted(self):
        self.smtp.assert_not_called()
        grant, send = self.requests
        self.assertEqual(str(grant.url), "https://oauth2.googleapis.com/token")
        self.assertIn(b"grant_type=refresh_token", grant.content)
        self.assertEqual(str(send.url), "https://gmail.googleapis.com/gmail/v1/users/me/messages/send")
        self.assertEqual(send.headers["Authorization"], "Bearer test-access")
        encoded = json.loads(send.content)["raw"]
        msg = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(encoded))
        self.assertEqual(str(msg["From"]), CONFIG["sender"])
        self.assertIn("VISTA", str(msg["Subject"]))
        return msg

    def test_verification_link_returns_to_railway_without_smtp(self):
        link = "https://example.org/verify?a=1&b=2"
        with patch.object(accounts, "firebase_app"), patch(
            "firebase_admin.auth.generate_sign_in_with_email_link", return_value=link
        ) as create_link:
            result = self.api.post("/api/accounts/verification", json={"email": "citizen@example.org"})
        self.assertEqual(result.json(), {"delivery": "sent"})
        settings = create_link.call_args.args[1]
        self.assertEqual(settings.url, "https://vista.example.org/portal/index.html")
        self.assertTrue(settings.handle_code_in_app)
        msg = self.submitted()
        self.assertEqual(str(msg["To"]), "citizen@example.org")
        self.assertIn(link, msg.get_body(preferencelist=("plain",)).get_content())
        self.assertIn("a=1&amp;b=2", msg.get_body().get_content())

    def test_recovery_code_uses_gmail_even_with_smtp_set(self):
        os.environ["SMTP_HOST"] = "smtp.example.org"
        result = self.api.post("/api/accounts/forgot-password", json={"email": "admin@example.org"})
        self.assertEqual(result.status_code, 200)
        msg = self.submitted()
        self.assertEqual(str(msg["To"]), "admin@example.org")
        code = msg.get_body(preferencelist=("plain",)).get_content().splitlines()[6]
        self.assertEqual(len(code), 32)
        self.assertNotIn(code, result.text)
        self.db.rpc.assert_called_with("vista_issue_reset", {"p_digest": accounts.digest(code)})

    def test_provider_failure_reports_error_without_retry_or_private_details(self):
        self.responses[1] = {"error": "private provider response"}
        with self.assertLogs("services.account_mail", level="ERROR") as logs:
            result = self.api.post("/api/accounts/forgot-password", json={"email": "admin@example.org"})
        self.assertEqual(result.status_code, 503)
        self.assertEqual(len(self.requests), 2)
        self.smtp.assert_not_called()
        self.assertNotIn("private provider response", result.text + str(logs.output))

    def test_local_smtp_and_firebase_fallback(self):
        os.environ.pop("VISTA_GMAIL_JSON")
        self.assertEqual(self.api.post("/api/accounts/verification", json={"email": "test@example.org"}).json(),
                         {"delivery": "firebase"})
        os.environ.update(SMTP_HOST="smtp.example.org", SMTP_FROM="sender@example.org", SMTP_USERNAME="")
        account_mail.send_account_email("test@example.org", "Test", "Instructions", "code")
        self.smtp.return_value.__enter__.return_value.send_message.assert_called_once()
        self.assertFalse(self.requests)

    def test_railway_firebase_configuration(self):
        os.environ.update(FIREBASE_PROJECT_ID="example", FIREBASE_SERVICE_ACCOUNT_JSON=json.dumps(
            {"type": "service_account", "project_id": "example"}))
        with patch("firebase_admin.get_app", side_effect=ValueError), patch(
            "firebase_admin.credentials.Certificate"
        ) as certificate, patch("firebase_admin.initialize_app") as init:
            citizen_identity.firebase_app.__wrapped__()
            init.assert_called_once_with(certificate.return_value, options={"projectId": "example"})
