from sqlalchemy.orm import Session

from app.core.exceptions import DomainError
from app.models.wedding import FamilyGroup, Guest
from app.repositories.wedding_repository import (
    bump_event_version,
    create_family_group,
    create_guest,
    delete_guest,
    get_event,
    get_family_group,
    get_guest,
    guest_exists_in_constraints,
    list_family_groups,
    list_guests,
    update_guest,
)
from app.schemas.guest import (
    FamilyGroup as FamilyGroupSchema,
    FamilyGroupCreate,
    Guest as GuestSchema,
    GuestCreate,
    GuestUpdate,
    GuestRequirements,
    GuestPreferences,
    RSVPStatus,
    WarmRequirement,
    Zone,
)


def _validate_name(name: str) -> str:
    trimmed = name.strip()
    if not trimmed:
        raise DomainError("Name cannot be empty or whitespace", 422)
    return trimmed


def _validate_family_belongs_to_event(db: Session, family_group_id: str, event_id: str) -> FamilyGroup:
    family = get_family_group(db, family_group_id)
    if not family:
        raise DomainError("Family group not found", 404)
    if family.event_id != event_id:
        # Family exists but belongs to a different event - mismatched event-scoped resource
        raise DomainError("Family group not found", 404)
    return family


def _merge_requirements(existing: dict, update: dict | GuestRequirements | None) -> dict:
    if update is None:
        return existing

    # Handle both dict (from model_dump) and GuestRequirements model
    if isinstance(update, GuestRequirements):
        update_dict = update.model_dump(exclude_unset=True)
    else:
        update_dict = update

    merged = existing.copy()

    # Only merge explicitly provided fields
    if "warm_seating" in update_dict:
        # Validate via schema enum
        WarmRequirement(update_dict["warm_seating"])
        merged["warm_seating"] = update_dict["warm_seating"]

    if "wheelchair_access" in update_dict:
        merged["wheelchair_access"] = bool(update_dict["wheelchair_access"])

    return merged


def _merge_preferences(existing: dict, update: dict | GuestPreferences | None) -> dict:
    if update is None:
        return existing

    # Handle both dict (from model_dump) and GuestPreferences model
    if isinstance(update, GuestPreferences):
        update_dict = update.model_dump(exclude_unset=True)
    else:
        update_dict = update

    merged = existing.copy()

    # Only merge explicitly provided fields
    if "preferred_zone" in update_dict:
        # Validate via schema enum (None is allowed)
        if update_dict["preferred_zone"] is not None:
            Zone(update_dict["preferred_zone"])
        merged["preferred_zone"] = update_dict["preferred_zone"]

    return merged


# Family Group operations
def create_family_group_service(db: Session, event_id: str, data: FamilyGroupCreate) -> FamilyGroupSchema:
    event = get_event(db, event_id)
    if not event:
        raise DomainError("Event not found", 404)

    _validate_name(data.name)

    family = FamilyGroup(event_id=event_id, name=data.name.strip())
    created = create_family_group(db, family)
    db.commit()
    return FamilyGroupSchema.model_validate(created)


def list_family_groups_service(db: Session, event_id: str) -> list[FamilyGroupSchema]:
    event = get_event(db, event_id)
    if not event:
        raise DomainError("Event not found", 404)

    families = list_family_groups(db, event_id)
    return [FamilyGroupSchema.model_validate(f) for f in families]


# Guest operations
def create_guest_service(db: Session, event_id: str, data: GuestCreate) -> GuestSchema:
    event = get_event(db, event_id)
    if not event:
        raise DomainError("Event not found", 404)

    _validate_name(data.name)

    if data.family_group_id:
        _validate_family_belongs_to_event(db, data.family_group_id, event_id)

    if data.rsvp_status not in [RSVPStatus.CONFIRMED, RSVPStatus.PENDING, RSVPStatus.DECLINED]:
        raise DomainError("Invalid RSVP status", 422)

    guest = Guest(
        event_id=event_id,
        name=data.name.strip(),
        family_group_id=data.family_group_id,
        rsvp_status=data.rsvp_status.value,
        requirements={
            "warm_seating": data.requirements.warm_seating.value,
            "wheelchair_access": data.requirements.wheelchair_access,
        },
        preferences={
            "preferred_zone": data.preferences.preferred_zone.value if data.preferences.preferred_zone else None,
        },
    )
    created = create_guest(db, guest)

    # Bump event version for optimization-relevant mutation
    bump_event_version(db, event_id)

    db.commit()
    return GuestSchema.model_validate(created)


def list_guests_service(
    db: Session,
    event_id: str,
    search: str | None = None,
    rsvp_status: str | None = None,
    family_group_id: str | None = None,
) -> list[GuestSchema]:
    event = get_event(db, event_id)
    if not event:
        raise DomainError("Event not found", 404)

    if rsvp_status and rsvp_status not in [RSVPStatus.CONFIRMED, RSVPStatus.PENDING, RSVPStatus.DECLINED]:
        raise DomainError("Invalid RSVP status filter", 422)

    if family_group_id:
        _validate_family_belongs_to_event(db, family_group_id, event_id)

    guests = list_guests(db, event_id, search, rsvp_status, family_group_id)
    return [GuestSchema.model_validate(g) for g in guests]


def get_guest_service(db: Session, event_id: str, guest_id: str) -> GuestSchema:
    event = get_event(db, event_id)
    if not event:
        raise DomainError("Event not found", 404)

    guest = get_guest(db, guest_id)
    if not guest:
        raise DomainError("Guest not found", 404)

    if guest.event_id != event_id:
        raise DomainError("Guest not found", 404)

    return GuestSchema.model_validate(guest)


def update_guest_service(db: Session, event_id: str, guest_id: str, data: GuestUpdate) -> GuestSchema:
    event = get_event(db, event_id)
    if not event:
        raise DomainError("Event not found", 404)

    guest = get_guest(db, guest_id)
    if not guest:
        raise DomainError("Guest not found", 404)

    if guest.event_id != event_id:
        raise DomainError("Guest not found", 404)

    update_data = data.model_dump(exclude_unset=True)

    if not update_data:
        # No-op update - return current guest without version bump
        return GuestSchema.model_validate(guest)

    if "name" in update_data:
        _validate_name(update_data["name"])
        update_data["name"] = update_data["name"].strip()

    if "family_group_id" in update_data:
        if update_data["family_group_id"] is not None:
            _validate_family_belongs_to_event(db, update_data["family_group_id"], event_id)

    if "rsvp_status" in update_data:
        if update_data["rsvp_status"] not in [RSVPStatus.CONFIRMED, RSVPStatus.PENDING, RSVPStatus.DECLINED]:
            raise DomainError("Invalid RSVP status", 422)
        update_data["rsvp_status"] = update_data["rsvp_status"].value

    if "requirements" in update_data:
        update_data["requirements"] = _merge_requirements(guest.requirements, update_data["requirements"])

    if "preferences" in update_data:
        update_data["preferences"] = _merge_preferences(guest.preferences, update_data["preferences"])

    updated = update_guest(db, guest_id, update_data)
    if not updated:
        raise DomainError("Guest not found", 404)

    # Bump event version for optimization-relevant mutation
    bump_event_version(db, event_id)

    db.commit()
    return GuestSchema.model_validate(updated)


def delete_guest_service(db: Session, event_id: str, guest_id: str) -> None:
    event = get_event(db, event_id)
    if not event:
        raise DomainError("Event not found", 404)

    guest = get_guest(db, guest_id)
    if not guest:
        raise DomainError("Guest not found", 404)

    if guest.event_id != event_id:
        raise DomainError("Guest not found", 404)

    # Check if guest is referenced by constraints
    if guest_exists_in_constraints(db, guest_id):
        raise DomainError("Guest is referenced by existing constraints", 409)

    delete_guest(db, guest_id)

    # Bump event version for optimization-relevant mutation
    bump_event_version(db, event_id)

    db.commit()