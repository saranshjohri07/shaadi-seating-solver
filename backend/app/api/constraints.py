from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.schemas.constraint import Constraint, ConstraintReplaceItem
from app.services import constraint_service, dynamodb_constraint_service

DbSession = Annotated[Session, Depends(get_db)]

router = APIRouter(prefix="/api/events", tags=["constraints"])


@router.get("/{event_id}/constraints", response_model=list[Constraint])
def get_constraints(
    event_id: str,
    db: DbSession,
) -> list[Constraint]:
    if settings.persistence_backend == "dynamodb":
        return dynamodb_constraint_service.list_constraints(event_id)
    return constraint_service.list_constraints(db, event_id)


@router.put("/{event_id}/constraints", response_model=list[Constraint])
def replace_constraints(
    event_id: str,
    payload: list[ConstraintReplaceItem],
    db: DbSession,
) -> list[Constraint]:
    if settings.persistence_backend == "dynamodb":
        return dynamodb_constraint_service.replace_constraints(event_id, payload)
    return constraint_service.replace_constraints(db, event_id, payload)
