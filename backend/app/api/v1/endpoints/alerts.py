"""
Phase 4 Alerts REST API endpoints.
"""
from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.db.database import get_db
from backend.app.schemas.alerts import (
    AlertCheckNowRequest,
    AlertCheckNowResponse,
    AlertCreateRequest,
    AlertEventListResponse,
    AlertEventResponse,
    AlertResponse,
    AlertSchedulerStatusResponse,
    AlertUpdateRequest,
)
from backend.app.services.alert_service import alert_service

router = APIRouter()


@router.get("/status", response_model=AlertSchedulerStatusResponse)
async def get_alerts_status(db: AsyncSession = Depends(get_db)):
    """Returns scheduler state, last/next cycle times, active/unread counts, and delivery channel config."""
    return await alert_service.get_status(db)


@router.post("/check-now", response_model=AlertCheckNowResponse)
async def check_alerts_now(req: Optional[AlertCheckNowRequest] = None):
    """Triggers an immediate evaluation cycle for active alerts (defaults to bypassing market-hours gating)."""
    ignore_hours = req.ignore_market_hours if req is not None else True
    return await alert_service.run_check_cycle(ignore_market_hours=ignore_hours)


@router.get("/events", response_model=AlertEventListResponse)
async def list_alert_events(
    unread_only: bool = Query(False, description="Return only unread events"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """Returns paginated triggered alert events with total unread count."""
    return await alert_service.list_events(db, unread_only=unread_only, page=page, page_size=page_size)


@router.post("/events/read-all")
async def mark_all_events_read(db: AsyncSession = Depends(get_db)):
    """Marks all unread alert events as read."""
    count = await alert_service.mark_all_events_read(db)
    return {"marked_read": count}


@router.post("/events/{event_id}/read", response_model=AlertEventResponse)
async def mark_event_read(event_id: int, db: AsyncSession = Depends(get_db)):
    """Marks a single alert event as read."""
    ev = await alert_service.mark_event_read(event_id, db)
    if not ev:
        raise HTTPException(status_code=404, detail=f"Alert event {event_id} not found.")
    return ev


@router.get("", response_model=List[AlertResponse])
async def list_alerts(
    status: Optional[str] = Query(None, description="Optional filter: active | paused | triggered"),
    db: AsyncSession = Depends(get_db),
):
    """Lists configured alerts."""
    if status and status not in ("active", "paused", "triggered"):
        raise HTTPException(status_code=400, detail="status must be 'active', 'paused', or 'triggered'.")
    return await alert_service.list_alerts(db, status=status)


@router.post("", response_model=AlertResponse, status_code=201)
async def create_alert(req: AlertCreateRequest, db: AsyncSession = Depends(get_db)):
    """Creates a new single-user alert after strictly validating ticker, type, and params."""
    return await alert_service.create_alert(req, db)


@router.patch("/{alert_id}", response_model=AlertResponse)
async def update_alert(alert_id: int, req: AlertUpdateRequest, db: AsyncSession = Depends(get_db)):
    """Updates an alert's status (pause/resume), parameters, cooldown, or one-shot setting."""
    try:
        updated = await alert_service.update_alert(alert_id, req, db)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if not updated:
        raise HTTPException(status_code=404, detail=f"Alert {alert_id} not found.")
    return updated


@router.delete("/{alert_id}")
async def delete_alert(alert_id: int, db: AsyncSession = Depends(get_db)):
    """Deletes an alert."""
    deleted = await alert_service.delete_alert(alert_id, db)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Alert {alert_id} not found.")
    return {"deleted": True, "id": alert_id}
