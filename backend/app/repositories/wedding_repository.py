from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.models.wedding import FamilyGroup, Guest, VenueTable, WeddingEvent
from app.repositories import constraint_repository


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
    """
    Atomically increment event version at database level.
    Uses UPDATE with RETURNING to get the new version without ORM read-modify-write.
    Does not commit; caller owns the transaction.
    Raises ValueError if event not found (no row updated).
    """
    result = db.execute(
        text("UPDATE events SET version = version + 1 WHERE event_id = :eid RETURNING version"),
        {"eid": event_id},
    )
    row = result.fetchone()
    if row is None:
        raise ValueError(f"Event {event_id} not found")
    return row[0]


# Family Group operations
def create_family_group(db: Session, family: FamilyGroup) -> FamilyGroup:
    db.add(family)
    db.flush()
    return family


def get_family_group(db: Session, family_group_id: str) -> FamilyGroup | None:
    return db.query(FamilyGroup).filter(FamilyGroup.family_group_id == family_group_id).first()


def get_family_group_by_name(db: Session, event_id: str, name: str) -> FamilyGroup | None:
    """Get family group by name within an event. Returns None if not found or ambiguous."""
    families = db.query(FamilyGroup).filter(
        FamilyGroup.event_id == event_id,
        FamilyGroup.name == name
    ).all()
    if len(families) == 1:
        return families[0]
    return None  # Not found or ambiguous


def list_family_groups(db: Session, event_id: str) -> list[FamilyGroup]:
    return db.query(FamilyGroup).filter(FamilyGroup.event_id == event_id).all()


# Guest operations
def create_guest(db: Session, guest: Guest) -> Guest:
    db.add(guest)
    db.flush()
    return guest


def create_guests_bulk(db: Session, guests: list[Guest]) -> list[Guest]:
    """Create multiple guests in a single transaction. All or nothing."""
    for guest in guests:
        db.add(guest)
    db.flush()
    return guests


def get_guest(db: Session, guest_id: str) -> Guest | None:
    return db.query(Guest).filter(Guest.guest_id == guest_id).first()


def list_guests(
    db: Session,
    event_id: str,
    search: str | None = None,
    rsvp_status: str | None = None,
    family_group_id: str | None = None,
) -> list[Guest]:
    query = db.query(Guest).filter(Guest.event_id == event_id)

    if search:
        query = query.filter(Guest.name.ilike(f"%{search}%"))

    if rsvp_status:
        query = query.filter(Guest.rsvp_status == rsvp_status)

    if family_group_id:
        query = query.filter(Guest.family_group_id == family_group_id)

    return query.all()


def update_guest(db: Session, guest_id: str, data: dict) -> Guest | None:
    guest = get_guest(db, guest_id)
    if not guest:
        return None
    for key, value in data.items():
        setattr(guest, key, value)
    db.flush()
    return guest


def delete_guest(db: Session, guest_id: str) -> bool:
    guest = get_guest(db, guest_id)
    if not guest:
        return False
    db.delete(guest)
    db.flush()
    return True


def guest_exists_in_constraints(db: Session, guest_id: str) -> bool:
    """
    Check if a guest is referenced by any constraint in the same event.
    Uses JSON_EXTRACT to properly check array membership in SQLite.
    """
    # Query constraints and check if guest_id exists in the guest_ids JSON array
    # Using json_each for proper array membership testing
    from sqlalchemy import text
    result = db.execute(
        text("""
            SELECT 1 FROM constraints 
            WHERE event_id = (SELECT event_id FROM guests WHERE guest_id = :gid)
            AND EXISTS (
                SELECT 1 FROM json_each(guest_ids) 
                WHERE value = :gid
            )
            LIMIT 1
        """),
        {"gid": guest_id},
    )
    return result.fetchone() is not None


# Venue operations
def list_venue_tables(db: Session, event_id: str) -> list[VenueTable]:
    return db.query(VenueTable).filter(VenueTable.event_id == event_id).all()


def get_venue_table(db: Session, table_id: str) -> VenueTable | None:
    return db.query(VenueTable).filter(VenueTable.table_id == table_id).first()


def create_venue_table(db: Session, table: VenueTable) -> VenueTable:
    db.add(table)
    db.flush()
    return table


def update_venue_table(db: Session, table_id: str, data: dict) -> VenueTable | None:
    table = get_venue_table(db, table_id)
    if not table:
        return None
    for key, value in data.items():
        setattr(table, key, value)
    db.flush()
    return table


def delete_venue_table(db: Session, table_id: str) -> bool:
    table = get_venue_table(db, table_id)
    if not table:
        return False
    db.delete(table)
    db.flush()
    return True


def replace_venue_tables(db: Session, event_id: str, tables_data: list[dict]) -> list[VenueTable]:
    """
    Replace all venue tables for an event atomically.
    Preserves existing table IDs when supplied; generates new IDs for new tables.
    Removes tables not present in the new list.
    Returns the final list of tables.
    """
    from uuid import uuid4

    # Get existing tables
    existing_tables = {t.table_id: t for t in list_venue_tables(db, event_id)}
    new_table_ids = set()
    result_tables = []

    for table_data in tables_data:
        table_id = table_data.get("table_id")

        if table_id and table_id in existing_tables:
            # Update existing table
            table = existing_tables[table_id]
            for key, value in table_data.items():
                if key != "table_id":  # Don't update the ID itself
                    setattr(table, key, value)
            new_table_ids.add(table_id)
            result_tables.append(table)
        else:
            # Create new table
            if table_id:
                # Client-provided ID for new table - validate it doesn't exist
                if get_venue_table(db, table_id):
                    raise ValueError(f"Table ID {table_id} already exists")
            else:
                table_id = str(uuid4())

            table = VenueTable(
                table_id=table_id,
                event_id=event_id,
                name=table_data["name"],
                capacity=table_data["capacity"],
                zone=table_data.get("zone", "normal"),
                wheelchair_spaces=table_data.get("wheelchair_spaces", 0),
                position=table_data.get("position", {"x": 0, "y": 0}),
                available=table_data.get("available", True),
            )
            created = create_venue_table(db, table)
            new_table_ids.add(table_id)
            result_tables.append(created)

    # Delete tables not in the new list
    for existing_id in existing_tables:
        if existing_id not in new_table_ids:
            delete_venue_table(db, existing_id)

    return result_tables


# Dashboard Summary operations
def get_event_summary(db: Session, event_id: str) -> dict | None:
    """Get dashboard summary for an event. Returns None if event not found."""
    event = get_event(db, event_id)
    if not event:
        return None

    # Count guests by RSVP status
    rsvp_counts = db.query(
        Guest.rsvp_status,
        func.count(Guest.guest_id)
    ).filter(Guest.event_id == event_id).group_by(Guest.rsvp_status).all()

    confirmed = 0
    pending = 0
    declined = 0
    for status, count in rsvp_counts:
        if status == "confirmed":
            confirmed = count
        elif status == "pending":
            pending = count
        elif status == "declined":
            declined = count

    total_guests = confirmed + pending + declined

    # Count tables and calculate seating capacity
    tables = list_venue_tables(db, event_id)
    table_count = len(tables)
    
    available_seats = sum(t.capacity for t in tables if t.available)
    warm_seats = sum(t.capacity for t in tables if t.available and t.zone == "warm")
    wheelchair_spaces = sum(t.wheelchair_spaces for t in tables if t.available)

    return {
        "event_id": event.event_id,
        "version": event.version,
        "total_guests": total_guests,
        "confirmed_guests": confirmed,
        "pending_guests": pending,
        "declined_guests": declined,
        "table_count": table_count,
        "available_seats": available_seats,
        "warm_seats": warm_seats,
        "wheelchair_spaces": wheelchair_spaces,
    }


def get_optimization_input(db: Session, event_id: str) -> dict | None:
    """
    Get a consistent snapshot of all solver-relevant data for an event.
    Reads event version, guests, venue tables, and constraints in a single transaction.
    Returns None if event not found.
    
    Caller owns the transaction: this function runs within the caller's transaction.
    For a consistent snapshot, the caller should ensure a transaction is active
    (e.g., by calling db.begin() before calling this function).
    """
    event = get_event(db, event_id)
    if not event:
        return None

    # Get all guests for the event
    guests = list_guests(db, event_id)

    # Get all venue tables for the event
    tables = list_venue_tables(db, event_id)

    # Get all constraints for the event (using constraint_repository)
    constraints = constraint_repository.list_constraints(db, event_id)

    return {
        "event": event,
        "guests": guests,
        "tables": tables,
        "constraints": constraints,
    }