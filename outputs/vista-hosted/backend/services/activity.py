import json
import logging
from fastapi.routing import APIRoute
from starlette.concurrency import run_in_threadpool
from supabase_client import notification_db


def record(actor, role, module, action, description, status="completed"):
    notification_db.table("activity_log").insert({
        "actor": actor, "role": role, "module": module, "action": action,
        "description": description, "status": status,
    }).execute()


class AdminActivityRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        action = self.endpoint.__name__
        if self.methods <= {"GET", "HEAD"} or action in {"translate_text", "suggest_topics"}:
            return handler

        async def audited(request):
            status = "failed"
            try:
                response = await handler(request)
                result = json.loads(response.body)
                if response.status_code < 400 and result.get("status") not in {"error", "failed", "busy"}:
                    status = "accepted" if action == "retrain" else "completed"
                return response
            finally:
                actor = getattr(request.state, "admin_user", None)
                if actor or action == "admin_login":
                    try:
                        await run_in_threadpool(
                            record, actor or "Unverified visitor",
                            "administrator" if actor else "guest", self.path.split("/")[3], action,
                            f"{action.replace('_', ' ').capitalize()} ({request.method} {self.path}).", status,
                        )
                    except Exception:
                        # Do not present an already committed operation as retryable.
                        logging.exception("Unable to record administrator action %s", action)
        return audited
