from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.event import EventCreate, EventSummary, EventUpdate, WeddingEvent
from app.services.event_service import (
    create_event_service,
    get_event_service,
    get_event_summary_service,
    list_events_service,
    update_event_service,
)

router = APIRouter(prefix="/api/events", tags=["events"])

DbSession = Annotated[Session, Depends(get_db)]


@router.post("", response_model=WeddingEvent, status_code=status.HTTP_201_CREATED)
def create_event(event: EventCreate, db: DbSession) -> WeddingEvent:
    return create_event_service(db, event)


@router.get("", response_model=list[WeddingEvent])
def list_events(db: DbSession) -> list[WeddingEvent]:
    return list_events_service(db)


@router.get("/{event_id}", response_model=WeddingEvent)
def get_event(event_id: str, db: DbSession) -> WeddingEvent:
    return get_event_service(db, event_id)


@router.get("/{event_id}/summary", response_model=EventSummary)
def get_event_summary(event_id: str, db: DbSession) -> EventSummary:
    return get_event_summary_service(db, event_id)


@router.patch("/{event_id}", response_model=WeddingEvent)
def update_event(event_id: str, event: EventUpdate, db: DbSession) -> WeddingEvent:
    return update_event_service(db, event_id, event)