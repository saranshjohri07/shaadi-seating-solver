from sqlalchemy.orm import Session

from app.core.exceptions import DomainError
from app.models.wedding import VenueTable
from app.repositories.wedding_repository import (
    bump_event_version,
    get_event,
    list_venue_tables,
    replace_venue_tables,
)
from app.schemas.venue import VenueTable, VenueTableReplace


def _validate_event_exists(db: Session, event_id: str) -> None:
    event = get_event(db, event_id)
    if not event:
        raise DomainError("Event not found", 404)


def _validate_table_data(data: VenueTableReplace, existing_ids: set[str] | None = None) -> dict:
    """Validate and convert table data to dict for repository."""
    if existing_ids is None:
        existing_ids = set()

    table_dict = data.model_dump(exclude_unset=False)

    # Validate capacity
    if table_dict["capacity"] <= 0:
        raise DomainError("Table capacity must be positive", 422)

    # Validate wheelchair spaces
    if table_dict["wheelchair_spaces"] < 0:
        raise DomainError("Wheelchair spaces cannot be negative", 422)
    if table_dict["wheelchair_spaces"] > table_dict["capacity"]:
        raise DomainError("Wheelchair spaces cannot exceed table capacity", 422)

    # Validate position coordinates are finite
    position = table_dict.get("position", {"x": 0, "y": 0})
    if not isinstance(position, dict):
        raise DomainError("Position must be an object with x and y", 422)
    x = position.get("x", 0)
    y = position.get("y", 0)
    if not (isinstance(x, (int, float)) and isinstance(y, (int, float))):
        raise DomainError("Position coordinates must be numbers", 422)
    if not (float("-inf") < x < float("inf") and float("-inf") < y < float("inf")):
        raise DomainError("Position coordinates must be finite", 422)

    # Check for duplicate table_id within the request
    table_id = table_dict.get("table_id")
    if table_id:
        if table_id in existing_ids:
            raise DomainError(f"Duplicate table_id in request: {table_id}", 422)
        existing_ids.add(table_id)

    return table_dict


def list_venue_service(db: Session, event_id: str) -> list[VenueTable]:
    _validate_event_exists(db, event_id)

    tables = list_venue_tables(db, event_id)
    return [VenueTable.model_validate(t) for t in tables]


def replace_venue_service(db: Session, event_id: str, tables_data: list[VenueTableReplace]) -> list[VenueTable]:
    _validate_event_exists(db, event_id)

    # Validate all tables first before any writes
    existing_ids = set()
    validated_tables = []

    for table_data in tables_data:
        validated = _validate_table_data(table_data, existing_ids)
        validated_tables.append(validated)

    # Check for cross-event table IDs (client-provided IDs that exist in other events)
    for table in validated_tables:
        table_id = table.get("table_id")
        if table_id:
            from app.repositories.wedding_repository import get_venue_table
            existing_table = get_venue_table(db, table_id)
            if existing_table and existing_table.event_id != event_id:
                raise DomainError(f"Table ID {table_id} belongs to a different event", 404)

    # Get current tables for version comparison
    current_tables = list_venue_tables(db, event_id)
    current_count = len(current_tables)

    # Perform atomic replacement
    try:
        new_tables = replace_venue_tables(db, event_id, validated_tables)
    except ValueError as e:
        raise DomainError(str(e), 422)

    # Determine if seating-relevant changes occurred
    # Seating-relevant: table count changed, capacity, zone, wheelchair_spaces, or availability changed
    seating_relevant_change = False

    if len(new_tables) != current_count:
        seating_relevant_change = True
    else:
        # Compare each table for seating-relevant changes
        current_by_id = {t.table_id: t for t in current_tables}
        for new_table in new_tables:
            old_table = current_by_id.get(new_table.table_id)
            if old_table:
                if (old_table.capacity != new_table.capacity or
                    old_table.zone != new_table.zone or
                    old_table.wheelchair_spaces != new_table.wheelchair_spaces or
                    old_table.available != new_table.available):
                    seating_relevant_change = True
                    break
            else:
                seating_relevant_change = True
                break

    if seating_relevant_change:
        bump_event_version(db, event_id)

    db.commit()
    return [VenueTable.model_validate(t) for t in new_tables]