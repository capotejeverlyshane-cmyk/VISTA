import hashlib
import os
import re
import secrets
import smtplib
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator

from routers.admin import verify_admin_token
from services.account_mail import MailDeliveryError, mail_configured, send_account_email as deliver_email
from services.activity import record
from services.citizen_identity import citizen_claims, firebase_app
from supabase_client import notification_db as db
from utils.security import get_password_hash

router = APIRouter(prefix="/api")


def send_account_email(recipient, title, instruction, value, link=False):
    try:
        deliver_email(recipient, title, instruction, value, link)
    except (KeyError, OSError, smtplib.SMTPException, MailDeliveryError) as error:
        raise HTTPException(503, "Email delivery is unavailable. Please try again later.") from error


class EmailRequest(BaseModel):
    email: str = Field(max_length=254)

    @field_validator("email")
    @classmethod
    def normalize(cls, value):
        value = value.strip().lower()
        if not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", value):
            raise ValueError("Enter a valid email address.")
        return value


class VerificationRequest(EmailRequest):
    verify_existing: bool = False


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def throttle(request, email, purpose):
    for key, seconds in [(request.client.host if request.client else "local", 5), (email, 60)]:
        if not db.rpc("vista_mail_slot", {"p_key": digest(f"{purpose}:{seconds}:{key}"), "p_seconds": seconds}).execute().data:
            raise HTTPException(429, "Please wait before requesting another email.")


def citizen_portal_url():
    url = os.getenv("CITIZEN_PORTAL_URL", "").strip()
    domain = os.getenv("RAILWAY_PUBLIC_DOMAIN", "").strip()
    if domain and (not url or urlsplit(url).hostname in {"localhost", "127.0.0.1", "::1"}):
        return f"https://{domain}/portal/index.html"
    return url


@router.post("/accounts/verification")
def verification(body: VerificationRequest, request: Request):
    if not mail_configured():
        return {"delivery": "firebase"}
    from firebase_admin import auth
    throttle(request, body.email, "verify")
    claims = citizen_claims(request, required=False)
    url = citizen_portal_url()
    if not url:
        raise HTTPException(503, "Citizen email verification is unavailable.")
    if body.verify_existing:
        if claims.get("email", "").lower() != body.email:
            raise HTTPException(400, "Use the email associated with this account.")
        link = auth.generate_email_verification_link(body.email, auth.ActionCodeSettings(url=url), app=firebase_app())
    else:
        if claims and not claims.get("email_verified"):
            url += "?" + urlencode({"verifyPhoneAccount": claims["uid"]})
        settings = auth.ActionCodeSettings(url=url, handle_code_in_app=True)
        link = auth.generate_sign_in_with_email_link(body.email, settings, app=firebase_app())
    send_account_email(body.email, "Verify your email", "Open the verification link to continue to your VISTA citizen account.", link, True)
    return {"delivery": "sent"}


def verified_citizen(request: Request):
    claims = citizen_claims(request)
    if not claims.get("email_verified"):
        raise HTTPException(403, "Verify your email first.")
    return claims["uid"]


@router.post("/user/registered")
def registered(request: Request):
    db.rpc("vista_register_citizen", {"p_uid": verified_citizen(request)}).execute()
    return {"status": "success"}


@router.post("/user/login")
def citizen_login(request: Request):
    record(verified_citizen(request), "citizen", "Accounts", "citizen_login", "Citizen signed in.")
    return {"status": "success"}


@router.post("/user/logout")
def citizen_logout(request: Request):
    record(verified_citizen(request), "citizen", "Accounts", "citizen_logout", "Citizen signed out.")
    return {"status": "success"}


class HistoryEvent(BaseModel):
    conversations: int = Field(ge=0)


@router.post("/user/history_cleared")
def history_cleared(body: HistoryEvent, request: Request):
    record(verified_citizen(request), "citizen", "Chat history", "history_cleared",
           f"Citizen cleared {body.conversations} saved conversations on their device.")
    return {"status": "success"}


@router.post("/accounts/forgot-password")
def forgot_password(body: EmailRequest, request: Request):
    mailbox = os.getenv("ADMIN_RECOVERY_EMAIL", "").strip().lower()
    if not mailbox or not mail_configured():
        raise HTTPException(503, "Recovery email is unavailable. Please try again later.")
    throttle(request, body.email, "recovery")
    if secrets.compare_digest(body.email.encode(), mailbox.encode()):
        code = secrets.token_urlsafe(24)
        db.rpc("vista_issue_reset", {"p_digest": digest(code)}).execute()
        send_account_email(mailbox, "Reset your administrator password",
                           "Enter this single-use code in the VISTA administrator sign-in screen within 15 minutes.", code)
    return {"message": "If this email is registered, a reset code will arrive shortly."}


class ResetRequest(BaseModel):
    code: str = Field(min_length=32, max_length=32)
    password: str = Field(min_length=12, max_length=128)


@router.post("/accounts/reset-password")
def reset_password(body: ResetRequest, request: Request):
    # Bound password-hashing work even when a submitted code does not exist.
    key = digest("reset:" + (request.client.host if request.client else "local"))
    if not db.rpc("vista_mail_slot", {"p_key": key, "p_seconds": 2}).execute().data:
        raise HTTPException(429, "Wait a moment and try again.")
    ok = db.rpc("vista_reset_password", {"p_digest": digest(body.code), "p_hash": get_password_hash(body.password)}).execute().data
    if not ok:
        raise HTTPException(400, "This code is invalid, expired, or already used.")
    return {"message": "Password updated. Sign in with your new password."}


@router.get("/admin/activity")
def activity(q: str = Query("", max_length=160), role: str = "", status: str = "",
             page: int = Query(0, ge=0, le=1000000), claims=Depends(verify_admin_token)):
    query = db.table("activity_log").select("created_at,actor,role,module,action,description,status", count="exact")
    if q.strip():
        query = query.ilike("search_text", "%" + q.strip() + "%")
    normalized_role = role.strip().casefold()
    if normalized_role in {"admin", "administrator"}:
        # Legacy audit rows use "Admin" and newer rows use "administrator".
        query = query.or_("role.ilike.admin,role.ilike.administrator")
    elif normalized_role in {"citizen", "guest"}:
        query = query.ilike("role", normalized_role)
    elif normalized_role:
        query = query.eq("role", role.strip())
    if status:
        query = query.eq("status", status)
    result = query.order("created_at", desc=True).order("id", desc=True).range(page*50, page*50+49).execute()
    return {"items": result.data, "total": result.count}
