from datetime import date

from sqlalchemy.orm import Session

from app.core.exceptions import DomainError
from app.models.wedding import WeddingEvent
from app.repositories.wedding_repository import (
    bump_event_version,
    create_event,
    get_event,
    get_event_summary,
    list_events,
    update_event,
)
from app.schemas.event import EventCreate, EventSummary, EventUpdate
from app.schemas.event import WeddingEvent as WeddingEventSchema


def _validate_name(name: str) -> str:
    trimmed = name.strip()
    if not trimmed:
        raise DomainError("Event name cannot be empty or whitespace", 422)
    return trimmed


def _validate_expected_guests(count: int | None) -> None:
    if count is not None and count < 0:
        raise DomainError("Expected guests cannot be negative", 422)


def _validate_wedding_date(wedding_date: date | None) -> None:
    if wedding_date is not None and not isinstance(wedding_date, date):
        raise DomainError("Invalid wedding date format", 422)


def create_event_service(db: Session, data: EventCreate) -> WeddingEventSchema:
    _validate_name(data.name)
    _validate_expected_guests(data.expected_guests)
    _validate_wedding_date(data.wedding_date)

    event = WeddingEvent(
        name=data.name.strip(),
        wedding_date=data.wedding_date,
        expected_guests=data.expected_guests,
    )
    created = create_event(db, event)
    db.commit()
    return WeddingEventSchema.model_validate(created)


def get_event_service(db: Session, event_id: str) -> WeddingEventSchema:
    event = get_event(db, event_id)
    if not event:
        raise DomainError("Event not found", 404)
    return WeddingEventSchema.model_validate(event)


def list_events_service(db: Session) -> list[WeddingEventSchema]:
    events = list_events(db)
    return [WeddingEventSchema.model_validate(e) for e in events]


def update_event_service(db: Session, event_id: str, data: EventUpdate) -> WeddingEventSchema:
    event = get_event(db, event_id)
    if not event:
        raise DomainError("Event not found", 404)

    update_data = data.model_dump(exclude_unset=True)

    if "name" in update_data:
        _validate_name(update_data["name"])
        update_data["name"] = update_data["name"].strip()

    if "expected_guests" in update_data:
        _validate_expected_guests(update_data["expected_guests"])

    if "wedding_date" in update_data:
        _validate_wedding_date(update_data["wedding_date"])

    updated = update_event(db, event_id, update_data)
    if not updated:
        raise DomainError("Event not found", 404)

    db.commit()
    return WeddingEventSchema.model_validate(updated)


def bump_event_version_service(db: Session, event_id: str) -> int:
    event = get_event(db, event_id)
    if not event:
        raise DomainError("Event not found", 404)
    new_version = bump_event_version(db, event_id)
    db.commit()
    return new_version


def get_event_summary_service(db: Session, event_id: str) -> EventSummary:
    event = get_event(db, event_id)
    if not event:
        raise DomainError("Event not found", 404)

    summary_data = get_event_summary(db, event_id)
    if summary_data is None:
        raise DomainError("Event not found", 404)

    return EventSummary(**summary_data)