from datetime import date

from sqlalchemy.orm import Session

from app.core.exceptions import DomainError
from app.models.wedding import WeddingEvent
from app.repositories.wedding_repository import (
    bump_event_version,
    create_event,
    get_event,
    get_event_summary,
    get_optimization_input,
    list_events,
    update_event,
)
from app.schemas.constraint import Constraint as ConstraintSchema
from app.schemas.event import EventCreate, EventSummary, EventUpdate
from app.schemas.event import WeddingEvent as WeddingEventSchema
from app.schemas.guest import Guest as GuestSchema
from app.schemas.seating import OptimizationInput, OptimizationMode
from app.schemas.venue import VenueTable as VenueTableSchema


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


def get_optimization_input_service(
    db: Session,
    event_id: str,
    event_version: int,
    mode: OptimizationMode = OptimizationMode.GENERATE,
    previous_plan_id: str | None = None,
) -> OptimizationInput:
    """
    Get a consistent snapshot of all solver-relevant data for an event.
    Validates event existence and version match.
    Reads event version, guests, venue tables, and constraints in a single transaction.
    Returns OptimizationInput ready for the solver.
    
    This function runs within a database transaction to ensure a consistent snapshot.
    The caller provides the session; this function uses db.begin() to ensure
    all reads execute within a single SQLite transaction.
    """
    # Ensure we run within a transaction for consistent snapshot
    with db.begin():
        snapshot = get_optimization_input(db, event_id)
    
    if snapshot is None:
        raise DomainError("Event not found", 404)

    event = snapshot["event"]
    if event.version != event_version:
        raise DomainError(f"Event version mismatch: expected {event_version}, current {event.version}", 409)

    # Convert ORM objects to Pydantic schemas
    guests = [GuestSchema.model_validate(g) for g in snapshot["guests"]]
    tables = [VenueTableSchema.model_validate(t) for t in snapshot["tables"]]
    constraints = [ConstraintSchema.model_validate(c) for c in snapshot["constraints"]]

    return OptimizationInput(
        event_id=event_id,
        event_version=event_version,
        mode=mode,
        guests=guests,
        tables=tables,
        constraints=constraints,
        # previous_assignments and locked_assignments are empty for GENERATE mode
        # For REFLOW mode, they would be populated from the previous plan
    )