import base64
import json
import logging
import os
import smtplib
import ssl
from email import policy
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr
from html import escape

import httpx

logger = logging.getLogger(__name__)


class MailDeliveryError(Exception):
    """Safe to report without logging addresses, codes, tokens or provider responses."""


def mail_configured():
    return bool(os.getenv("VISTA_GMAIL_JSON") or os.getenv("SMTP_HOST"))


def _send_gmail(msg, config):
    # Use fixed Google endpoints. OAuth is granted once on the sender's computer.
    stage = "authorization"
    try:
        with httpx.Client(timeout=15, follow_redirects=False) as client:
            grant = client.post("https://oauth2.googleapis.com/token", data={
                "client_id": config["client_id"],
                "client_secret": config["client_secret"],
                "refresh_token": config["refresh_token"],
                "grant_type": "refresh_token",
            })
            grant.raise_for_status()
            token = grant.json()["access_token"]
            if not token:
                raise ValueError("Missing access token")
            stage = "send"
            raw = base64.urlsafe_b64encode(msg.as_bytes(policy=policy.SMTP)).decode("ascii")
            result = client.post(
                "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                headers={"Authorization": f"Bearer {token}"},
                json={"raw": raw},
            )
            result.raise_for_status()
            if not result.json()["id"]:
                raise ValueError("Missing message ID")
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
        logger.error("Gmail API %s failed (HTTP %s)", stage,
                     getattr(getattr(exc, "response", None), "status_code", "unavailable"))
        raise MailDeliveryError("Gmail delivery failed.") from None


def send_account_email(recipient, title, instruction, value, link=False):
    raw_config = os.getenv("VISTA_GMAIL_JSON")
    config = None
    if raw_config:
        try:
            config = json.loads(raw_config)
            if not isinstance(config, dict) or not all(
                isinstance(config.get(key), str) and config[key].strip()
                for key in ("client_id", "client_secret", "refresh_token", "sender")
            ):
                raise ValueError
        except ValueError:
            logger.error("Invalid VISTA_GMAIL_JSON configuration")
            raise MailDeliveryError("Gmail configuration is incomplete.") from None
    msg = EmailMessage()
    msg["From"] = config["sender"] if config else os.environ["SMTP_FROM"]
    msg["To"] = recipient
    msg["Date"] = formatdate(localtime=False)
    msg["Message-ID"] = make_msgid(domain=parseaddr(str(msg["From"]))[1].split("@")[-1])
    msg["Subject"] = f"VISTA · {title}"
    msg.set_content(f"VISTA\n\n{title}\n\n{instruction}\n\n{value}\n\nIf you did not request this, ignore this message.")
    safe = escape(value, quote=True)
    action = (f'<a href="{safe}" style="color:#2563eb">Verify my email</a>' if link
              else f'<strong style="overflow-wrap:anywhere">{safe}</strong>')
    msg.add_alternative(f"""<!doctype html><html><body style="font:16px Arial,sans-serif;color:#17243b">
      <div style="max-width:520px;margin:auto;padding:24px">
      <p><b style="background:#2563eb;color:white;padding:8px 12px;border-radius:8px">V</b> <b>VISTA</b></p>
      <h1 style="font-size:22px">{escape(title)}</h1><p>{escape(instruction)}</p><p>{action}</p>
      <p>If you did not request this, you can ignore this email.</p></div></body></html>""", subtype="html")
    if config:
        return _send_gmail(msg, config)
    host = os.environ["SMTP_HOST"]
    with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=15) as server:
        server.starttls(context=ssl.create_default_context())
        if os.getenv("SMTP_USERNAME"):
            password = os.environ["SMTP_PASSWORD"]
            if host.lower() == "smtp.gmail.com":
                # Google displays app passwords in groups of four characters.
                password = "".join(password.split())
            server.login(os.environ["SMTP_USERNAME"], password)
        server.send_message(msg)
