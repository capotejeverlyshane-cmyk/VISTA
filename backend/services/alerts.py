import logging
import os
import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage
from uuid import uuid4

from supabase_client import supabase

logger = logging.getLogger(__name__)


def create_alert(category, title, message, status="completed", details=None):
    event_id = str(uuid4())
    users = supabase.table("admin_users").select("username").execute().data or []
    rows = [
        {
            "event_id": event_id,
            "username": user["username"],
            "category": category,
            "title": title,
            "message": message,
            "status": status,
            "details": details or {},
        }
        for user in users
    ]
    if rows:
        try:
            supabase.table("admin_alerts").insert(rows).execute()
        except Exception:
            logger.exception(
                "Unable to save %s alert; check the admin_alerts migration", category
            )
            raise
    return event_id


def update_alert(event_id, title, message, status, details):
    try:
        supabase.table("admin_alerts").update(
            {
                "title": title,
                "message": message,
                "status": status,
                "details": details,
                "is_read": False,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        ).eq("event_id", event_id).execute()
    except Exception:
        logger.exception("Unable to update training alert %s", event_id)
        raise


def email_resolved_query(query):
    """Emails the registered user who asked a resolved query; returns the delivery status."""
    if not query.get("user_email"):
        return "Not sent: no registered user email"
    try:
        host = os.environ.get("SMTP_HOST")
        if not host:
            raise RuntimeError("SMTP_HOST is not configured")
        username = os.environ.get("SMTP_USERNAME")
        message = EmailMessage()
        message["Subject"] = "Your VISTA question has been answered"
        message["From"] = os.environ.get("SMTP_FROM") or username
        message["To"] = query["user_email"]
        message.set_content(
            f"Hi {query.get('user_name') or 'there'},\n\n"
            f'Our team has reviewed the question you asked VISTA:\n\n"{query["question"]}"\n\n'
            "VISTA can now answer it. Please ask the VISTA assistant again.\n\n"
            "Thank you."
        )
        with smtplib.SMTP(
            host, int(os.environ.get("SMTP_PORT", "587")), timeout=15
        ) as smtp:
            smtp.starttls()
            if username:
                smtp.login(username, os.environ.get("SMTP_PASSWORD", ""))
            smtp.send_message(message)
        return f"Sent to {query['user_email']}"
    except Exception as e:
        logger.exception("Unable to email resolved query to %s", query["user_email"])
        return f"Failed: {e}"
