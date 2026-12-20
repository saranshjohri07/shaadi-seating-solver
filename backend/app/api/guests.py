from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.schemas.guest import (
    FamilyGroup,
    FamilyGroupCreate,
    Guest,
    GuestCreate,
    GuestImportResult,
    GuestUpdate,
)
from app.services import dynamodb_application_service, guest_service


def _service():
    return (
        dynamodb_application_service
        if settings.persistence_backend == "dynamodb"
        else guest_service
    )


router = APIRouter(prefix="/api/events/{event_id}", tags=["families", "guests"])

DbSession = Annotated[Session, Depends(get_db)]


# Family Group endpoints
@router.post("/families", response_model=FamilyGroup, status_code=status.HTTP_201_CREATED)
def create_family_group(event_id: str, family: FamilyGroupCreate, db: DbSession) -> FamilyGroup:
    return _service().create_family_group_service(db, event_id, family)


@router.get("/families", response_model=list[FamilyGroup])
def list_family_groups(event_id: str, db: DbSession) -> list[FamilyGroup]:
    return _service().list_family_groups_service(db, event_id)


# Guest endpoints
@router.post("/guests", response_model=Guest, status_code=status.HTTP_201_CREATED)
def create_guest(event_id: str, guest: GuestCreate, db: DbSession) -> Guest:
    return _service().create_guest_service(db, event_id, guest)


@router.get("/guests", response_model=list[Guest])
def list_guests(
    event_id: str,
    search: str | None = Query(None, description="Search by guest name"),
    rsvp_status: str | None = Query(None, description="Filter by RSVP status"),
    family_group_id: str | None = Query(None, description="Filter by family group"),
    db: DbSession = None,
) -> list[Guest]:
    return _service().list_guests_service(db, event_id, search, rsvp_status, family_group_id)


@router.get("/guests/{guest_id}", response_model=Guest)
def get_guest(event_id: str, guest_id: str, db: DbSession) -> Guest:
    return _service().get_guest_service(db, event_id, guest_id)


@router.patch("/guests/{guest_id}", response_model=Guest)
def update_guest(event_id: str, guest_id: str, guest: GuestUpdate, db: DbSession) -> Guest:
    return _service().update_guest_service(db, event_id, guest_id, guest)


@router.delete("/guests/{guest_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_guest(event_id: str, guest_id: str, db: DbSession) -> None:
    _service().delete_guest_service(db, event_id, guest_id)


@router.post("/guests/import", response_model=GuestImportResult)
async def import_guests(event_id: str, file: Annotated[UploadFile, File()], db: DbSession) -> GuestImportResult:
    if not file.filename or not file.filename.endswith(".csv"):
        from app.core.exceptions import DomainError
        raise DomainError("File must be a CSV file", 422)

    content = await file.read()
    if not content:
        from app.core.exceptions import DomainError
        raise DomainError("Empty file", 422)

    return _service().import_guests_service(db, event_id, content)