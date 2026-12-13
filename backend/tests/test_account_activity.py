import unittest
from unittest.mock import patch

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from routers import accounts, admin


class AccountActivityTests(unittest.TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(accounts.router)
        self.app.include_router(admin.router)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)

    def test_citizen_session_actions_use_verified_identity(self):
        with patch.object(accounts, "citizen_claims") as identity, patch.object(accounts, "record") as record:
            identity.return_value = {"uid": "citizen-one", "email_verified": True}
            for event in ("login", "logout"):
                result = self.client.post("/api/user/" + event, json={"uid": "ignored"})
                self.assertEqual(result.status_code, 200)
                self.assertEqual(record.call_args.args[:4],
                                 ("citizen-one", "citizen", "Accounts", "citizen_" + event))
            self.assertEqual(record.call_count, 2)

    def test_signed_out_and_unverified_sessions_are_not_logged(self):
        with patch.object(accounts, "record") as record:
            for event in ("login", "logout"):
                path = "/api/user/" + event
                self.assertEqual(self.client.post(path).status_code, 401)
                with patch.object(accounts, "citizen_claims", return_value={"email_verified": False}):
                    self.assertEqual(self.client.post(path).status_code, 403)
            record.assert_not_called()

    def test_admin_logout_uses_existing_audit_route(self):
        def signed_in(request: Request):
            request.state.admin_user = "reviewer"
            return {"sub": "reviewer"}

        with patch("services.activity.record") as record:
            self.assertEqual(self.client.post("/api/admin/logout").status_code, 401)
            record.assert_not_called()
            self.app.dependency_overrides[admin.verify_admin_token] = signed_in
            self.assertEqual(self.client.post("/api/admin/logout").status_code, 200)
            record.assert_called_once()
            self.assertEqual(record.call_args.args[:4],
                             ("reviewer", "administrator", "logout", "admin_logout"))
            self.assertEqual(record.call_args.args[-1], "completed")
