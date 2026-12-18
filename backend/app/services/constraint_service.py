from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.core.exceptions import DomainError
from app.models.wedding import Constraint as ConstraintModel
from app.repositories import constraint_repository, wedding_repository
from app.schemas.constraint import (
    ConstraintPriority,
    ConstraintReplaceItem,
    ConstraintType,
)


def _find(parent: dict[str, str], guest_id: str) -> str:
    parent.setdefault(guest_id, guest_id)
    while parent[guest_id] != guest_id:
        parent[guest_id] = parent[parent[guest_id]]
        guest_id = parent[guest_id]
    return guest_id


def _union(parent: dict[str, str], first: str, second: str) -> None:
    parent[_find(parent, first)] = _find(parent, second)


def _validate_rule_batch(items: Sequence[ConstraintReplaceItem]) -> None:
    seen_keys: set[tuple[ConstraintType, frozenset[str]]] = set()
    parent: dict[str, str] = {}
    for item in items:
        key = (item.type, frozenset(item.guest_ids))
        if key in seen_keys:
            raise DomainError("Duplicate constraint rule", 422)
        seen_keys.add(key)

        if (
            item.type == ConstraintType.TOGETHER
            and item.priority == ConstraintPriority.MANDATORY
        ):
            first = item.guest_ids[0]
            for other in item.guest_ids[1:]:
                _union(parent, first, other)

    for item in items:
        if (
            item.type == ConstraintType.SEPARATE
            and item.priority == ConstraintPriority.MANDATORY
            and _find(parent, item.guest_ids[0]) == _find(parent, item.guest_ids[1])
        ):
            raise DomainError("Contradictory mandatory constraints", 422)


def _same_rule(constraint: ConstraintModel, item: ConstraintReplaceItem) -> bool:
    return (
        constraint.type == item.type.value
        and constraint.priority == item.priority.value
        and constraint.weight == item.weight
        and set(constraint.guest_ids) == set(item.guest_ids)
    )


def list_constraints(db: Session, event_id: str) -> list[ConstraintModel]:
    if not constraint_repository.event_exists(db, event_id):
        raise DomainError("Event not found", 404)
    return constraint_repository.list_constraints(db, event_id)


def replace_constraints(
    db: Session,
    event_id: str,
    items: Sequence[ConstraintReplaceItem],
) -> list[ConstraintModel]:
    try:
        if not constraint_repository.event_exists(db, event_id):
            raise DomainError("Event not found", 404)

        existing = constraint_repository.list_constraints(db, event_id)
        existing_by_id = {item.constraint_id: item for item in existing}

        referenced_guest_ids = {
            guest_id for item in items for guest_id in item.guest_ids
        }
        found_guest_ids = constraint_repository.get_existing_guest_ids(
            db, event_id, referenced_guest_ids
        )
        missing_guest_ids = sorted(referenced_guest_ids - found_guest_ids)
        if missing_guest_ids:
            raise DomainError(
                f"Guest IDs not found in event: {', '.join(missing_guest_ids)}",
                404,
            )

        supplied_ids: set[str] = set()
        for item in items:
            if item.constraint_id is None:
                continue
            if item.constraint_id in supplied_ids:
                raise DomainError("Duplicate constraint IDs in request", 422)
            supplied_ids.add(item.constraint_id)
            if item.constraint_id not in existing_by_id:
                raise DomainError(
                    f"Constraint not found in event: {item.constraint_id}", 404
                )

        _validate_rule_batch(items)

        constraints_to_delete = [
            constraint
            for constraint in existing
            if constraint.constraint_id not in supplied_ids
        ]
        changed = bool(constraints_to_delete)
        if not changed:
            for item in items:
                existing_constraint = (
                    existing_by_id.get(item.constraint_id)
                    if item.constraint_id is not None
                    else None
                )
                if existing_constraint is None or not _same_rule(
                    existing_constraint, item
                ):
                    changed = True
                    break

        if not changed:
            return [existing_by_id[item.constraint_id] for item in items]

        saved: list[ConstraintModel] = []
        for item in items:
            if item.constraint_id is None:
                saved.append(
                    constraint_repository.create_constraint(db, event_id, item)
                )
            else:
                existing_constraint = existing_by_id[item.constraint_id]
                saved.append(
                    constraint_repository.update_constraint(
                        db, existing_constraint, item
                    )
                )
        if constraints_to_delete:
            constraint_repository.delete_constraints(db, constraints_to_delete)

        wedding_repository.bump_event_version(db, event_id)
        db.commit()
        return saved
    except Exception:
        db.rollback()
        raise
