"""Constraint replacement for the application's immutable ruleset pointers."""

from uuid import uuid4

from app.core.exceptions import DomainError
from app.repositories.dynamodb_application_repository import ApplicationRepository
from app.schemas.constraint import Constraint, ConstraintReplaceItem
from app.services.constraint_service import _validate_rule_batch


def list_constraints(event_id: str) -> list[Constraint]:
    return ApplicationRepository().read_current(event_id, rules=True).constraints


def replace_constraints(
    event_id: str, items: list[ConstraintReplaceItem]
) -> list[Constraint]:
    repo = ApplicationRepository()
    current = repo.read_current(event_id, people=True, rules=True)
    existing = {rule.constraint_id: rule for rule in current.constraints}
    known_guests = {guest.guest_id for guest in current.guests}
    references = {guest for rule in items for guest in rule.guest_ids}
    missing = sorted(references - known_guests)
    if missing:
        raise DomainError(f"Guest IDs not found in event: {', '.join(missing)}", 404)
    supplied = [rule.constraint_id for rule in items if rule.constraint_id is not None]
    if len(set(supplied)) != len(supplied):
        raise DomainError("Duplicate constraint IDs in request", 422)
    if set(supplied) - set(existing):
        raise DomainError("Constraint not found in event", 404)
    _validate_rule_batch(items)
    saved = [
        Constraint(
            **rule.model_dump(exclude={"constraint_id"}),
            constraint_id=rule.constraint_id or str(uuid4()),
            event_id=event_id,
        )
        for rule in items
    ]

    def identity(rule: Constraint):
        return (rule.type, rule.priority, rule.weight, frozenset(rule.guest_ids))

    if {rule.constraint_id: identity(rule) for rule in saved} == {
        key: identity(rule) for key, rule in existing.items()
    }:
        return [existing[rule.constraint_id] for rule in saved]

    repo.publish_rules(current, saved)
    return saved
