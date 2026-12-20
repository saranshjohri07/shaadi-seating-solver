"""DynamoDB implementations of the existing Developer 1 API operations."""

import math
from uuid import uuid4

from app.core.exceptions import DomainError
from app.repositories.dynamodb_application_repository import (
    ApplicationRepository,
    EventData,
)
from app.schemas.event import EventCreate, EventSummary, EventUpdate, WeddingEvent
from app.schemas.guest import (
    FamilyGroup,
    FamilyGroupCreate,
    Guest,
    GuestCreate,
    GuestImportResult,
    GuestUpdate,
)
from app.schemas.venue import VenueTable, VenueTableReplace
from app.services.guest_service import parse_guest_import


def _name(value: str | None) -> str:
    if value is None or not value.strip():
        raise DomainError("Name cannot be empty or whitespace", 422)
    return value.strip()


def _guest(current: EventData, guest_id: str) -> Guest:
    for guest in current.guests:
        if guest.guest_id == guest_id:
            return guest
    raise DomainError("Guest not found", 404)


def _family(current: EventData, family_id: str | None) -> None:
    if family_id is not None and not any(
        item.family_group_id == family_id for item in current.families
    ):
        raise DomainError("Family group not found", 404)


def create_event_service(db, data: EventCreate) -> WeddingEvent:
    event = WeddingEvent(
        **data.model_dump(exclude={"name"}),
        name=_name(data.name),
        event_id=str(uuid4()),
    )
    return ApplicationRepository().create_event(event)


def list_events_service(db) -> list[WeddingEvent]:
    return ApplicationRepository().list_events()


def get_event_service(db, event_id: str) -> WeddingEvent:
    return WeddingEvent.model_validate(ApplicationRepository().get_meta(event_id))


def update_event_service(db, event_id: str, data: EventUpdate) -> WeddingEvent:
    repo = ApplicationRepository()
    meta = repo.get_meta(event_id)
    updates = data.model_dump(mode="json", exclude_unset=True)
    if "name" in updates:
        updates["name"] = _name(updates["name"])
    if "expected_guests" in updates and updates["expected_guests"] is None:
        raise DomainError("Expected guests cannot be null", 422)
    return WeddingEvent.model_validate(repo.update_meta(meta, updates))


def get_event_summary_service(db, event_id: str) -> EventSummary:
    data = ApplicationRepository().read_current(event_id, people=True, venue=True)
    return EventSummary(
        event_id=event_id,
        version=data.event.version,
        total_guests=len(data.guests),
        confirmed_guests=sum(g.rsvp_status == "confirmed" for g in data.guests),
        pending_guests=sum(g.rsvp_status == "pending" for g in data.guests),
        declined_guests=sum(g.rsvp_status == "declined" for g in data.guests),
        table_count=len(data.tables),
        available_seats=sum(t.capacity for t in data.tables if t.available),
        warm_seats=sum(t.capacity for t in data.tables if t.available and t.zone == "warm"),
        wheelchair_spaces=sum(t.wheelchair_spaces for t in data.tables if t.available),
    )


def create_family_group_service(db, event_id: str, data: FamilyGroupCreate) -> FamilyGroup:
    repo = ApplicationRepository()
    current = repo.read_current(event_id, people=True)
    family = FamilyGroup(
        event_id=event_id, family_group_id=str(uuid4()), name=_name(data.name)
    )
    current.families.append(family)
    repo.publish_people(current, bump_version=False)
    return family


def list_family_groups_service(db, event_id: str) -> list[FamilyGroup]:
    return ApplicationRepository().read_current(event_id, people=True).families


def create_guest_service(db, event_id: str, data: GuestCreate) -> Guest:
    repo = ApplicationRepository()
    current = repo.read_current(event_id, people=True)
    _family(current, data.family_group_id)
    guest = Guest(
        **data.model_dump(exclude={"name"}),
        event_id=event_id,
        guest_id=str(uuid4()),
        name=_name(data.name),
    )
    current.guests.append(guest)
    repo.publish_people(current, bump_version=True)
    return guest


def list_guests_service(
    db, event_id: str, search: str | None = None,
    rsvp_status: str | None = None, family_group_id: str | None = None,
) -> list[Guest]:
    current = ApplicationRepository().read_current(event_id, people=True)
    if rsvp_status and rsvp_status not in {"confirmed", "pending", "declined"}:
        raise DomainError("Invalid RSVP status filter", 422)
    if family_group_id:
        _family(current, family_group_id)
    return [
        guest for guest in current.guests
        if (not search or search.casefold() in guest.name.casefold())
        and (not rsvp_status or guest.rsvp_status == rsvp_status)
        and (not family_group_id or guest.family_group_id == family_group_id)
    ]


def get_guest_service(db, event_id: str, guest_id: str) -> Guest:
    return _guest(ApplicationRepository().read_current(event_id, people=True), guest_id)


def update_guest_service(db, event_id: str, guest_id: str, data: GuestUpdate) -> Guest:
    repo = ApplicationRepository()
    current = repo.read_current(event_id, people=True)
    guest = _guest(current, guest_id)
    updates = data.model_dump(mode="json", exclude_unset=True)
    if "name" in updates:
        updates["name"] = _name(updates["name"])
    if "family_group_id" in updates:
        _family(current, updates["family_group_id"])
    if "rsvp_status" in updates and updates["rsvp_status"] is None:
        raise DomainError("Invalid RSVP status", 422)
    original = guest.model_dump(mode="json")
    for nested in ("requirements", "preferences"):
        if nested in updates:
            updates[nested] = {**original[nested], **(updates[nested] or {})}
    updated = Guest.model_validate({**original, **updates})
    if updated == guest:
        return guest
    current.guests = [
        updated if item.guest_id == guest_id else item for item in current.guests
    ]
    repo.publish_people(current, bump_version=True)
    return updated


def delete_guest_service(db, event_id: str, guest_id: str) -> None:
    repo = ApplicationRepository()
    current = repo.read_current(event_id, people=True, rules=True)
    _guest(current, guest_id)
    if any(guest_id in rule.guest_ids for rule in current.constraints):
        raise DomainError("Guest is referenced by existing constraints", 409)
    current.guests = [item for item in current.guests if item.guest_id != guest_id]
    repo.publish_people(current, bump_version=True)


def import_guests_service(db, event_id: str, file_content: bytes) -> GuestImportResult:
    repo = ApplicationRepository()
    current = repo.read_current(event_id, people=True)

    def resolve_family(name):
        matches = [family for family in current.families if family.name == name]
        return matches[0] if len(matches) == 1 else None

    rows = parse_guest_import(file_content, resolve_family)
    guests = [
        Guest(
            event_id=event_id,
            guest_id=str(uuid4()),
            name=row["name"],
            family_group_id=row["family_group_id"],
            rsvp_status=row["rsvp_status"],
            requirements={
                "warm_seating": row["warm_seating"],
                "wheelchair_access": row["wheelchair_access"],
            },
            preferences={"preferred_zone": row["preferred_zone"]},
        )
        for row in rows
    ]
    current.guests.extend(guests)
    version = repo.publish_people(current, bump_version=True)
    return GuestImportResult(imported_count=len(guests), event_version=version)


def list_venue_service(db, event_id: str) -> list[VenueTable]:
    return ApplicationRepository().read_current(event_id, venue=True).tables


def replace_venue_service(
    db, event_id: str, tables_data: list[VenueTableReplace]
) -> list[VenueTable]:
    repo = ApplicationRepository()
    current = repo.read_current(event_id, venue=True)
    old = {table.table_id: table for table in current.tables}
    supplied = [item.table_id for item in tables_data if item.table_id]
    if len(supplied) != len(set(supplied)):
        raise DomainError("Duplicate table_id in request", 422)

    unknown = set(supplied) - set(old)
    if unknown:
        # Legacy API accepts new supplied IDs, but reject IDs found in other events.
        for event in repo.list_events():
            if event.event_id == event_id:
                continue
            other = repo.read_current(event.event_id, venue=True)
            if unknown.intersection(table.table_id for table in other.tables):
                raise DomainError("Table ID belongs to a different event", 404)

    tables = []
    for item in tables_data:
        if not all(math.isfinite(v) for v in (item.position.x, item.position.y)):
            raise DomainError("Position coordinates must be finite", 422)
        tables.append(VenueTable(
            **item.model_dump(exclude={"table_id"}),
            table_id=item.table_id or str(uuid4()),
            event_id=event_id,
        ))

    def seating_fields(items: list[VenueTable]):
        return {
            item.table_id: (item.capacity, item.zone, item.wheelchair_spaces, item.available)
            for item in items
        }

    new = {table.table_id: table for table in tables}
    if new != old:
        repo.publish_venue(
            current, tables,
            bump_version=seating_fields(tables) != seating_fields(current.tables),
        )
    return tables
