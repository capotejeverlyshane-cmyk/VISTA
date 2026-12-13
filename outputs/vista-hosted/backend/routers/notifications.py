import asyncio
import json
import time

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from routers.admin import verify_admin_token, session_is_current
from services.notification_events import listeners, notify_dashboards
from supabase_client import notification_db

router = APIRouter(prefix="/api/admin/notifications")
alerts_router = APIRouter(prefix="/api/admin/alerts")


def inbox_page(recipient, page):
    return notification_db.rpc(
        "admin_notification_page", {"p_recipient": recipient, "p_page": page}
    ).execute().data


@router.get("/stream")
async def stream_notifications(
    page: int = Query(0, ge=0, le=1000000), claims=Depends(verify_admin_token)
):
    return stream_page(inbox_page, page, claims)


def stream_page(fetch_page, page, claims):
    async def events():
        wake = asyncio.Event()
        listeners.add(wake)
        previous = None
        try:
            while time.time() < claims["exp"]:
                wake.clear()
                if "ver" in claims and not await run_in_threadpool(session_is_current, claims):
                    break
                snapshot = await run_in_threadpool(fetch_page, claims["sub"], page)
                if time.time() >= claims["exp"]:
                    break
                if snapshot != previous:
                    yield f"data: {json.dumps(snapshot)}\n\n"
                    previous = snapshot
                else:
                    yield ": keepalive\n\n"
                try:
                    await asyncio.wait_for(wake.wait(), timeout=5)
                except asyncio.TimeoutError:
                    pass
        finally:
            listeners.discard(wake)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"},
    )


class ReadState(BaseModel):
    is_read: bool


@router.put("/{query_id}")
async def set_read_state(query_id: int, state: ReadState, claims=Depends(verify_admin_token)):
    def update():
        return (
            notification_db.table("admin_notifications")
            .update({"is_read": state.is_read})
            .eq("recipient", claims["sub"])
            .eq("query_id", query_id)
            .execute()
        )

    result = await run_in_threadpool(update)
    if not result.data:
        raise HTTPException(status_code=404, detail="Notification not found")
    notify_dashboards()
    return {"is_read": state.is_read}


def alerts_page(username, offset):
    return notification_db.rpc("vista_alert_page", {"p_username": username, "p_offset": offset}).execute().data


@alerts_router.get("")
def get_alerts(offset: int = Query(0, ge=0), claims=Depends(verify_admin_token)):
    return alerts_page(claims["sub"], offset)


@alerts_router.get("/stream")
async def alert_stream(offset: int = Query(0, ge=0), claims=Depends(verify_admin_token)):
    return stream_page(alerts_page, offset, claims)


@alerts_router.patch("/{alert_id}")
async def update_alert(alert_id: int, state: ReadState, claims=Depends(verify_admin_token)):
    def update():
        return notification_db.table("admin_alerts").update({"is_read": state.is_read}).eq(
            "username", claims["sub"]).eq("id", alert_id).execute()
    if not (await run_in_threadpool(update)).data:
        raise HTTPException(404, "Notification not found.")
    notify_dashboards()
    return {"is_read": state.is_read}
