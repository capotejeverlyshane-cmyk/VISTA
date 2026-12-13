import asyncio
import json
import time
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from routers import notifications
from routers.chat import log_chat, router as chat_router
from services.notification_events import listeners, notify_dashboards


class AdminNotificationTests(unittest.IsolatedAsyncioTestCase):
    def test_failed_audit_transaction_reports_unsent_review_without_waking_inbox(self):
        app = FastAPI()
        app.include_router(chat_router)
        with (
            TestClient(app) as client,
            patch("routers.chat.TRAINING_PHRASES", {}),
            patch("routers.chat.predict_intent", return_value=None),
            patch("routers.chat.get_confidence", return_value=0.1),
            patch("routers.chat.supabase") as db,
            patch("routers.chat.notify_dashboards") as wake,
        ):
            save = db.table.return_value.insert.return_value.execute
            save.side_effect = RuntimeError("audit_logs_user_role_check")
            with self.assertLogs("routers.chat", level="ERROR"):
                result = client.post("/chat", json={"message": "Telescope rentals?", "language": "en"})
            self.assertFalse(result.json()["review_queued"])
            wake.assert_not_called()
            save.side_effect = None
            result = client.post("/chat", json={"message": "Telescope rentals?", "language": "en"})
            self.assertTrue(result.json()["review_queued"])
            wake.assert_called_once()

    async def test_open_stream_receives_committed_change_and_cleans_up(self):
        empty = {"items": [], "unread": 0, "total": 0}
        updated = {"items": [{"query_id": 1}], "unread": 1, "total": 1}
        claims = {"sub": "reviewer", "exp": time.time() + 60}
        with patch.object(notifications, "inbox_page", side_effect=[empty, updated]) as page:
            response = await notifications.stream_notifications(0, claims)
            stream = response.body_iterator
            try:
                self.assertEqual(json.loads((await anext(stream))[6:]), empty)
                next_event = asyncio.create_task(anext(stream))
                notify_dashboards()
                message = await asyncio.wait_for(next_event, timeout=1)
                self.assertEqual(json.loads(message[6:]), updated)
                page.assert_called_with("reviewer", 0)
            finally:
                await stream.aclose()
        self.assertFalse(listeners)

    def test_only_unanswered_chat_activity_requests_review(self):
        with patch("routers.chat.supabase") as db, patch("routers.chat.notify_dashboards") as wake:
            insert = db.table.return_value.insert
            log_chat("Hello", "greetings", None, True)
            self.assertNotIn("needs_review", insert.call_args.args[0])
            wake.assert_not_called()
            log_chat("Where can I apply?", "unresolved", None, False)
            self.assertTrue(insert.call_args.args[0]["needs_review"])
            db.table.assert_called_with("chat_logs")
            wake.assert_called_once()

    def test_signed_out_visitors_cannot_receive_or_change_alerts(self):
        app = FastAPI()
        app.include_router(notifications.router)
        with TestClient(app) as client:
            self.assertEqual(client.get("/api/admin/notifications/stream").status_code, 401)
            response = client.put("/api/admin/notifications/1", json={"is_read": True})
            self.assertEqual(response.status_code, 401)
