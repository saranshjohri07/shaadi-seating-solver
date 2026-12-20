import csv
import io

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.exceptions import DomainError
from app.models.wedding import FamilyGroup, Guest
from app.repositories.wedding_repository import (
    bump_event_version,
    create_family_group,
    create_guest,
    create_guests_bulk,
    delete_guest,
    get_event,
    get_family_group,
    get_family_group_by_name,
    get_guest,
    guest_exists_in_constraints,
    list_family_groups,
    list_guests,
    update_guest,
)
from app.schemas.guest import FamilyGroup as FamilyGroupSchema
from app.schemas.guest import (
    FamilyGroupCreate,
    GuestCreate,
    GuestImportError,
    GuestImportResult,
    GuestPreferences,
    GuestRequirements,
    GuestUpdate,
    RSVPStatus,
    WarmRequirement,
    Zone,
)
from app.schemas.guest import Guest as GuestSchema


def _validate_name(name: str) -> str:
    trimmed = name.strip()
    if not trimmed:
        raise DomainError("Name cannot be empty or whitespace", 422)
    return trimmed


def _validate_family_belongs_to_event(db: Session, family_group_id: str, event_id: str) -> FamilyGroup:
    family = get_family_group(db, family_group_id)
    if not family or family.event_id != event_id:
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

    if "family_group_id" in update_data and update_data["family_group_id"] is not None:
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
    if not guest or guest.event_id != event_id:
        raise DomainError("Guest not found", 404)

    # Check if guest is referenced by constraints
    if guest_exists_in_constraints(db, guest_id):
        raise DomainError("Guest is referenced by existing constraints", 409)

    delete_guest(db, guest_id)

    # Bump event version for optimization-relevant mutation
    bump_event_version(db, event_id)

    db.commit()


def _parse_bool(value: str | None) -> bool | str | None:
    """Parse boolean from string. Returns None if value is None/empty.
    Returns the original stripped string for invalid values so validation can catch them."""
    if value is None or value.strip() == "":
        return None
    v = value.strip().lower()
    if v in ("true", "1", "yes", "y"):
        return True
    if v in ("false", "0", "no", "n"):
        return False
    return value.strip()  # Return original for invalid values


def _parse_warm_requirement(value: str | None) -> str | None:
    """Parse warm_seating requirement. Returns None if value is None/empty.
    Returns the original stripped string for invalid values so validation can catch them."""
    if value is None or value.strip() == "":
        return None
    v = value.strip().lower()
    if v in ("required", "none"):
        return v
    return value.strip()  # Return original for invalid values


def _parse_zone(value: str | None) -> str | None:
    """Parse zone preference. Returns None if value is None/empty.
    Returns the original stripped string for invalid values so validation can catch them."""
    if value is None or value.strip() == "":
        return None
    v = value.strip().lower()
    if v in ("warm", "normal", "draught"):
        return v
    return value.strip()  # Return original for invalid values


def _parse_rsvp_status(value: str | None) -> str | None:
    """Parse RSVP status. Returns None if value is None/empty.
    Returns the original stripped string for invalid values so validation can catch them."""
    if value is None or value.strip() == "":
        return None
    v = value.strip().lower()
    if v in ("confirmed", "pending", "declined"):
        return v
    return value.strip()  # Return original for invalid values


def _format_import_errors(errors: list[GuestImportError]) -> str:
    """Format import errors into a single message string for DomainError."""
    if not errors:
        return "CSV validation failed"
    parts = []
    for e in errors:
        parts.append(f"row {e.row}: {e.field}: {e.message}")
    return "CSV validation failed: " + "; ".join(parts)


def parse_guest_import(file_content: bytes, resolve_family):
    """Validate CSV and resolve family names using the caller's backend."""
    # Decode CSV content (handle UTF-8 with BOM)
    try:
        content = file_content.decode("utf-8-sig")  # utf-8-sig handles BOM automatically
    except UnicodeDecodeError:
        raise DomainError("Invalid file encoding", 422)

    # Parse CSV
    reader = csv.DictReader(io.StringIO(content))
    rows = list(reader)

    if not rows:
        raise DomainError("CSV file is empty or contains no data rows", 422)

    # Expected columns
    expected_columns = {"name", "family_group", "rsvp_status", "warm_seating", "wheelchair_access", "preferred_zone"}
    actual_columns = set(reader.fieldnames or [])
    missing_columns = expected_columns - actual_columns
    extra_columns = actual_columns - expected_columns

    errors: list[GuestImportError] = []

    if missing_columns:
        for col in missing_columns:
            errors.append(GuestImportError(row=0, field=col, message=f"Missing required column: {col}"))
    if extra_columns:
        for col in extra_columns:
            errors.append(GuestImportError(row=0, field=col, message=f"Unexpected column: {col}"))

    if errors:
        raise DomainError(_format_import_errors(errors), 422)

    # Track seen rows for duplicate detection within batch
    seen_rows: dict[tuple[str, str | None, str, str, str, str], int] = {}
    guest_data_list: list[dict] = []

    for idx, row in enumerate(rows, start=1):
        row_errors: list[GuestImportError] = []
        if None in row or any(value is None for value in row.values()):
            errors.append(GuestImportError(
                row=idx, field="row", message="Incorrect number of CSV fields"
            ))
            continue

        # Parse name (required)
        name = (row.get("name") or "").strip()
        if not name:
            row_errors.append(GuestImportError(row=idx, field="name", message="Name is required"))

        # Parse family_group (optional, map to family_group_id)
        family_group_name = (row.get("family_group") or "").strip() or None
        family_group_id = None
        if family_group_name:
            family = resolve_family(family_group_name)
            if family:
                family_group_id = family.family_group_id
            else:
                row_errors.append(GuestImportError(
                    row=idx, field="family_group",
                    message=f"Family group '{family_group_name}' not found or ambiguous in this event"
                ))

        # Parse RSVP status
        rsvp_status = _parse_rsvp_status(row.get("rsvp_status"))
        if rsvp_status is None:
            rsvp_status = "pending"  # default
        elif rsvp_status not in ("confirmed", "pending", "declined"):
            row_errors.append(GuestImportError(
                row=idx, field="rsvp_status",
                message=f"Invalid RSVP status: '{row.get('rsvp_status')}'. Must be one of: confirmed, pending, declined"
            ))

        # Parse warm_seating
        warm_seating = _parse_warm_requirement(row.get("warm_seating"))
        if warm_seating is None:
            warm_seating = "none"  # default
        elif warm_seating not in ("none", "required"):
            row_errors.append(GuestImportError(
                row=idx, field="warm_seating",
                message=f"Invalid warm_seating: '{row.get('warm_seating')}'. Must be 'none' or 'required'"
            ))

        # Parse wheelchair_access
        wheelchair_access = _parse_bool(row.get("wheelchair_access"))
        if wheelchair_access is None:
            wheelchair_access = False  # default
        elif not isinstance(wheelchair_access, bool):
            # Invalid value returned as string
            row_errors.append(GuestImportError(
                row=idx, field="wheelchair_access",
                message=f"Invalid wheelchair_access: '{row.get('wheelchair_access')}'. Must be 'true'/'false', '1'/'0', 'yes'/'no', or 'y'/'n'"
            ))

        # Parse preferred_zone
        preferred_zone = _parse_zone(row.get("preferred_zone"))
        if preferred_zone is not None and preferred_zone not in ("warm", "normal", "draught"):
            row_errors.append(GuestImportError(
                row=idx, field="preferred_zone",
                message=f"Invalid preferred_zone: '{row.get('preferred_zone')}'. Must be 'warm', 'normal', or 'draught'"
            ))

        if row_errors:
            errors.extend(row_errors)
            continue

        # Check for exact duplicate rows within the batch
        row_key = (name, family_group_id, rsvp_status, warm_seating, str(wheelchair_access).lower(), preferred_zone or "")
        if row_key in seen_rows:
            errors.append(GuestImportError(
                row=idx, field="duplicate",
                message=f"Exact duplicate of row {seen_rows[row_key]}"
            ))
            continue
        seen_rows[row_key] = idx

        guest_data_list.append({
            "name": name,
            "family_group_id": family_group_id,
            "rsvp_status": rsvp_status,
            "warm_seating": warm_seating,
            "wheelchair_access": wheelchair_access,
            "preferred_zone": preferred_zone,
        })

    if errors:
        raise DomainError(_format_import_errors(errors), 422)

    return guest_data_list


def import_guests_service(db: Session, event_id: str, file_content: bytes) -> GuestImportResult:
    """Import guests from CSV file. Validates all rows before persistence. Atomic batch."""
    event = get_event(db, event_id)
    if not event:
        raise DomainError("Event not found", 404)

    guest_data_list = parse_guest_import(
        file_content,
        lambda name: get_family_group_by_name(db, event_id, name),
    )

    # All rows valid - create guests in bulk
    guests_to_create: list[Guest] = []
    for guest_data in guest_data_list:
        guest = Guest(
            event_id=event_id,
            name=guest_data["name"].strip(),
            family_group_id=guest_data["family_group_id"],
            rsvp_status=guest_data["rsvp_status"],
            requirements={
                "warm_seating": guest_data["warm_seating"],
                "wheelchair_access": guest_data["wheelchair_access"],
            },
            preferences={
                "preferred_zone": guest_data["preferred_zone"],
            },
        )
        guests_to_create.append(guest)

    try:
        created_guests = create_guests_bulk(db, guests_to_create)
        imported_count = len(created_guests)

        # Bump event version once for the complete batch
        new_version = event.version
        if imported_count > 0:
            new_version = bump_event_version(db, event_id)

        db.commit()

        return GuestImportResult(
            imported_count=imported_count,
            errors=[],
            event_version=new_version
        )
    except SQLAlchemyError:
        db.rollback()
        raise DomainError("Import failed due to server error", 500)