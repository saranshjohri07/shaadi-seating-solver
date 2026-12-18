from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.wedding import Constraint as ConstraintModel
from app.models.wedding import Guest, WeddingEvent
from app.schemas.constraint import ConstraintCreate


def event_exists(db: Session, event_id: str) -> bool:
    return db.get(WeddingEvent, event_id) is not None


def get_existing_guest_ids(
    db: Session, event_id: str, guest_ids: set[str]
) -> set[str]:
    if not guest_ids:
        return set()
    rows = db.scalars(
        select(Guest.guest_id).where(
            Guest.event_id == event_id,
            Guest.guest_id.in_(guest_ids),
        )
    )
    return set(rows)


def list_constraints(db: Session, event_id: str) -> list[ConstraintModel]:
    rows = db.scalars(
        select(ConstraintModel)
        .where(ConstraintModel.event_id == event_id)
        .order_by(ConstraintModel.constraint_id)
    )
    return list(rows)


def create_constraint(
    db: Session, event_id: str, data: ConstraintCreate
) -> ConstraintModel:
    constraint = ConstraintModel(
        event_id=event_id,
        type=data.type.value,
        guest_ids=list(data.guest_ids),
        priority=data.priority.value,
        weight=data.weight,
    )
    db.add(constraint)
    db.flush()
    return constraint


def update_constraint(
    db: Session, constraint: ConstraintModel, data: ConstraintCreate
) -> ConstraintModel:
    constraint.type = data.type.value
    constraint.guest_ids = list(data.guest_ids)
    constraint.priority = data.priority.value
    constraint.weight = data.weight
    db.flush()
    return constraint


def delete_constraints(db: Session, constraints: Iterable[ConstraintModel]) -> None:
    for constraint in constraints:
        db.delete(constraint)
    db.flush()
