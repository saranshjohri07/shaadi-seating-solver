from sqlalchemy.orm import Session

from app.models.wedding import WeddingEvent


def create_event(db: Session, event: WeddingEvent) -> WeddingEvent:
    db.add(event)
    db.flush()
    return event


def get_event(db: Session, event_id: str) -> WeddingEvent | None:
    return db.query(WeddingEvent).filter(WeddingEvent.event_id == event_id).first()


def list_events(db: Session) -> list[WeddingEvent]:
    return db.query(WeddingEvent).all()


def update_event(db: Session, event_id: str, data: dict) -> WeddingEvent | None:
    event = get_event(db, event_id)
    if not event:
        return None
    for key, value in data.items():
        setattr(event, key, value)
    db.flush()
    return event


def bump_event_version(db: Session, event_id: str) -> int:
    event = get_event(db, event_id)
    if not event:
        raise ValueError(f"Event {event_id} not found")
    event.version += 1
    db.flush()
    return event.version