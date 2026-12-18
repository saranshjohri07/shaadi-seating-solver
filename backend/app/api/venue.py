from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.venue import VenueTable, VenueTableReplace
from app.services.venue_service import list_venue_service, replace_venue_service

router = APIRouter(prefix="/api/events/{event_id}", tags=["venue"])

DbSession = Annotated[Session, Depends(get_db)]


@router.get("/venue", response_model=list[VenueTable])
def get_venue(event_id: str, db: DbSession) -> list[VenueTable]:
    return list_venue_service(db, event_id)


@router.put("/venue", response_model=list[VenueTable])
def put_venue(event_id: str, tables: list[VenueTableReplace], db: DbSession) -> list[VenueTable]:
    return replace_venue_service(db, event_id, tables)