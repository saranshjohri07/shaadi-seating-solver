from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.schemas.venue import VenueTable, VenueTableReplace
from app.services import dynamodb_application_service, venue_service


def _service():
    return (
        dynamodb_application_service
        if settings.persistence_backend == "dynamodb"
        else venue_service
    )


router = APIRouter(prefix="/api/events/{event_id}", tags=["venue"])

DbSession = Annotated[Session, Depends(get_db)]


@router.get("/venue", response_model=list[VenueTable])
def get_venue(event_id: str, db: DbSession) -> list[VenueTable]:
    return _service().list_venue_service(db, event_id)


@router.put("/venue", response_model=list[VenueTable])
def put_venue(event_id: str, tables: list[VenueTableReplace], db: DbSession) -> list[VenueTable]:
    return _service().replace_venue_service(db, event_id, tables)