"""DynamoDB constraint repository.

Constraint items live in the constraints table under pk=EVENT#<event_id> and
sk=RULESET#<revision>#CONSTRAINT#<constraint_id>, where revision is the event
data version.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any
from uuid import uuid4

from botocore.exceptions import ClientError

from app.core import dynamodb as dynamo_core
from app.core.config import settings
from app.core.dynamodb import constraint_sk, event_pk
from app.core.exceptions import DomainError
from app.repositories.dynamodb_common import (
    AttributeDict,
    bump_event_version,
    client_or_default,
    decode_item,
    get_event_version,
    get_raw_item,
    is_conditional_failure,
    put_item,
    query_prefix,
    serialize,
    to_plain,
    utc_now,
)
from app.schemas.constraint import (
    ConstraintPriority,
    ConstraintReplaceItem,
    ConstraintType,
)


def _value(value: Any) -> Any:
    return value.value if hasattr(value, "value") else value



def event_exists(client=None, event_id: str | None = None) -> bool:
    client = client_or_default(client)
    if event_id is None:
        raise ValueError("event_id is required")
    return get_event_version(client, event_id) is not None


def get_existing_guest_ids(
    client=None,
    event_id: str | None = None,
    guest_ids: Iterable[str] = (),
    *,
    revision: int | None = None,
) -> set[str]:
    client = client_or_default(client)
    if event_id is None:
        raise ValueError("event_id is required")
    wanted = set(guest_ids)
    if not wanted:
        return set()
    if revision is None:
        version = get_event_version(client, event_id)
        if version is None:
            return set()
        revision = version
    found: set[str] = set()
    for guest_id in wanted:
        item = get_raw_item(
            client,
            table=settings.events_table,
            key={
                "pk": event_pk(event_id),
                "sk": dynamo_core.guest_sk(revision, guest_id),
            },
        )
        if item is not None:
            found.add(guest_id)
    return found


def _resolve_revision(client, event_id: str, revision: int | None) -> int:
    if revision is not None:
        return int(revision)
    version = get_event_version(client, event_id)
    if version is None:
        raise DomainError("Event not found", 404)
    return version


def _constraint_fields(data: Any) -> dict[str, Any]:
    if hasattr(data, "model_dump"):
        raw = data.model_dump()
    else:
        raw = dict(data)
    return {
        "type": _value(raw["type"]),
        "guest_ids": list(raw["guest_ids"]),
        "priority": _value(raw["priority"]),
        "weight": int(raw.get("weight", 1)),
    }


def _constraint_key(event_id: str, revision: int, constraint_id: str) -> dict[str, str]:
    return {
        "pk": event_pk(event_id),
        "sk": constraint_sk(revision, constraint_id),
    }


def _normalize_constraint(
    item: AttributeDict, event_id: str | None = None
) -> AttributeDict:
    if event_id is not None:
        item.setdefault("event_id", event_id)
    item.setdefault("guest_ids", [])
    item.setdefault("weight", 1)
    return item


def create_constraint(
    client=None,
    event_id: str | None = None,
    data: Any = None,
    *,
    revision: int | None = None,
    constraint_id: str | None = None,
) -> AttributeDict:
    client = client_or_default(client)
    if event_id is None or data is None:
        raise ValueError("event_id and constraint data are required")
    revision = _resolve_revision(client, event_id, revision)
    fields = _constraint_fields(data)
    if constraint_id is None:
        raw_id = (
            data.get("constraint_id")
            if isinstance(data, dict)
            else getattr(data, "constraint_id", None)
        )
        constraint_id = raw_id or str(uuid4())
    item = {
        "pk": event_pk(event_id),
        "sk": constraint_sk(revision, constraint_id),
        "entity": "CONSTRAINT",
        "constraint_id": constraint_id,
        "event_id": event_id,
        "revision": revision,
        **fields,
        "created_at": utc_now(),
        "updated_at": utc_now(),
    }
    put_item(
        client,
        settings.constraints_table,
        item,
        ConditionExpression="attribute_not_exists(pk) AND attribute_not_exists(sk)",
    )
    return _normalize_constraint(to_plain(item), event_id)


def get_constraint(
    client=None,
    event_id: str | None = None,
    constraint_id: str | None = None,
    *,
    revision: int | None = None,
) -> AttributeDict | None:
    client = client_or_default(client)
    if event_id is None or constraint_id is None:
        raise ValueError("event_id and constraint_id are required")
    revision = _resolve_revision(client, event_id, revision)
    item = get_raw_item(
        client,
        table=settings.constraints_table,
        key=_constraint_key(event_id, revision, constraint_id),
    )
    if item is None:
        return None
    return _normalize_constraint(item, event_id)


def list_constraints(
    client=None,
    event_id: str | None = None,
    revision: int | None = None,
) -> list[AttributeDict]:
    client = client_or_default(client)
    if event_id is None:
        raise ValueError("event_id is required")
    if revision is None:
        version = get_event_version(client, event_id)
        if version is None:
            return []
        revision = version
    items = query_prefix(
        client,
        table=settings.constraints_table,
        pk=event_pk(event_id),
        sk_prefix=f"RULESET#{revision}#CONSTRAINT#",
    )
    normalized = [_normalize_constraint(item, event_id) for item in items]
    normalized.sort(key=lambda item: item.get("constraint_id", ""))
    return normalized


def get_constraints(client=None, event_id: str | None = None, revision: int | None = None):
    return list_constraints(client, event_id, revision)


def update_constraint(
    client=None,
    event_id: str | None = None,
    constraint_id: str | None = None,
    data: Any = None,
    *,
    revision: int | None = None,
) -> AttributeDict | None:
    client = client_or_default(client)
    if event_id is None or constraint_id is None or data is None:
        raise ValueError("event_id, constraint_id and data are required")
    revision = _resolve_revision(client, event_id, revision)
    fields = _constraint_fields(data)
    item = {
        "pk": event_pk(event_id),
        "sk": constraint_sk(revision, constraint_id),
        "entity": "CONSTRAINT",
        "constraint_id": constraint_id,
        "event_id": event_id,
        "revision": revision,
        **fields,
        "updated_at": utc_now(),
    }
    try:
        response = client.update_item(
            TableName=settings.constraints_table,
            Key=serialize(_constraint_key(event_id, revision, constraint_id)),
            UpdateExpression=(
                "SET #type = :type, guest_ids = :guest_ids, #priority = :priority, "
                "#weight = :weight, updated_at = :now"
            ),
            ConditionExpression="attribute_exists(pk) AND attribute_exists(sk)",
            ExpressionAttributeNames={
                "#type": "type",
                "#priority": "priority",
                "#weight": "weight",
            },
            ExpressionAttributeValues=serialize(
                {
                    ":type": fields["type"],
                    ":guest_ids": fields["guest_ids"],
                    ":priority": fields["priority"],
                    ":weight": fields["weight"],
                    ":now": item["updated_at"],
                }
            ),
            ReturnValues="ALL_NEW",
        )
    except ClientError as exc:
        if is_conditional_failure(exc):
            return None
        raise
    return _normalize_constraint(decode_item(response["Attributes"]), event_id)


def delete_constraints(
    client=None,
    event_id: str | None = None,
    constraints: Iterable[Any] = (),
    *,
    revision: int | None = None,
) -> int:
    client = client_or_default(client)
    if event_id is None:
        raise ValueError("event_id is required")
    constraint_ids: list[str] = []
    for constraint in constraints:
        if isinstance(constraint, str):
            constraint_ids.append(constraint)
        elif isinstance(constraint, dict):
            constraint_ids.append(constraint["constraint_id"])
        else:
            constraint_ids.append(str(constraint.constraint_id))
    if not constraint_ids:
        return 0
    if revision is None:
        version = get_event_version(client, event_id)
        if version is None:
            return 0
        revision = version
    requests = [
        {
            "DeleteRequest": {
                "Key": serialize(
                    _constraint_key(event_id, revision, constraint_id)
                )
            }
        }
        for constraint_id in constraint_ids
    ]
    dynamo_core.batch_write_all(
        client,
        {settings.constraints_table: requests},
        max_attempts=5,
        base_delay=0.05,
    )
    return len(constraint_ids)


def delete_constraint(
    client=None,
    event_id: str | None = None,
    constraint_id: str | None = None,
    *,
    revision: int | None = None,
) -> int:
    if constraint_id is None:
        raise ValueError("constraint_id is required")
    return delete_constraints(
        client, event_id, [constraint_id], revision=revision
    )


def _validate_rule_batch(items: Sequence[ConstraintReplaceItem]) -> None:
    seen_keys: set[tuple[str, frozenset[str]]] = set()
    parent: dict[str, str] = {}

    def find(guest_id: str) -> str:
        parent.setdefault(guest_id, guest_id)
        while parent[guest_id] != guest_id:
            parent[guest_id] = parent[parent[guest_id]]
            guest_id = parent[guest_id]
        return guest_id

    for item in items:
        key = (item.type.value, frozenset(item.guest_ids))
        if key in seen_keys:
            raise DomainError("Duplicate constraint rule", 422)
        seen_keys.add(key)
        if (
            item.type == ConstraintType.TOGETHER
            and item.priority == ConstraintPriority.MANDATORY
        ):
            first = item.guest_ids[0]
            for other in item.guest_ids[1:]:
                parent[find(first)] = find(other)

    for item in items:
        if (
            item.type == ConstraintType.SEPARATE
            and item.priority == ConstraintPriority.MANDATORY
            and find(item.guest_ids[0]) == find(item.guest_ids[1])
        ):
            raise DomainError("Contradictory mandatory constraints", 422)


def _same_rule(constraint: dict[str, Any], item: ConstraintReplaceItem) -> bool:
    return (
        constraint.get("type") == item.type.value
        and constraint.get("priority") == item.priority.value
        and int(constraint.get("weight", 1)) == item.weight
        and set(constraint.get("guest_ids") or []) == set(item.guest_ids)
    )


def replace_constraints(
    client=None,
    event_id: str | None = None,
    items: Sequence[Any] = (),
    *,
    revision: int | None = None,
    bump_version: bool = True,
    validate_guests: bool = False,
    bump_event_version_on_change: bool | None = None,
) -> list[AttributeDict]:
    """Replace the event ruleset and bump the event version on change."""
    client = client_or_default(client)
    if event_id is None:
        raise ValueError("event_id is required")
    if bump_event_version_on_change is not None:
        bump_version = bump_event_version_on_change

    if revision is not None:
        current_revision = int(revision)
        explicit_revision = True
    else:
        version = get_event_version(client, event_id)
        if version is None:
            raise DomainError("Event not found", 404)
        current_revision = version
        explicit_revision = False

    parsed: list[ConstraintReplaceItem] = []
    for item in items:
        if isinstance(item, ConstraintReplaceItem):
            parsed.append(item)
        else:
            parsed.append(ConstraintReplaceItem.model_validate(item))

    existing = list_constraints(client, event_id, current_revision)
    existing_by_id = {item["constraint_id"]: item for item in existing}

    if validate_guests:
        referenced = {
            guest_id for item in parsed for guest_id in item.guest_ids
        }
        missing = sorted(
            guest_id
            for guest_id in referenced
            if get_raw_item(
                client,
                table=settings.events_table,
                key={
                    "pk": event_pk(event_id),
                    "sk": dynamo_core.guest_sk(current_revision, guest_id),
                },
            )
            is None
        )
        if missing:
            raise DomainError(
                f"Guest IDs not found in event: {', '.join(missing)}",
                404,
            )

    supplied_ids: set[str] = set()
    for item in parsed:
        if item.constraint_id is None:
            continue
        if item.constraint_id in supplied_ids:
            raise DomainError("Duplicate constraint IDs in request", 422)
        supplied_ids.add(item.constraint_id)
        if item.constraint_id not in existing_by_id:
            raise DomainError(
                f"Constraint not found in event: {item.constraint_id}",
                404,
            )

    _validate_rule_batch(parsed)

    removed_ids = [
        constraint["constraint_id"]
        for constraint in existing
        if constraint["constraint_id"] not in supplied_ids
    ]
    changed = bool(removed_ids)
    if not changed:
        for item in parsed:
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
        return [
            AttributeDict(existing_by_id[item.constraint_id])
            for item in parsed
            if item.constraint_id is not None
        ]

    if explicit_revision or not bump_version:
        target_revision = current_revision
        should_bump = False
    else:
        target_revision = current_revision + 1
        should_bump = True

    saved: list[AttributeDict] = []
    now = utc_now()
    for item in parsed:
        fields = _constraint_fields(item)
        constraint_id = item.constraint_id or str(uuid4())
        saved.append(
            AttributeDict(
                {
                    "pk": event_pk(event_id),
                    "sk": constraint_sk(target_revision, constraint_id),
                    "entity": "CONSTRAINT",
                    "constraint_id": constraint_id,
                    "event_id": event_id,
                    "revision": target_revision,
                    **fields,
                    "updated_at": now,
                }
            )
        )

    desired_ids = {item["constraint_id"] for item in saved}
    old_target = list_constraints(client, event_id, target_revision)
    writes: list[dict[str, Any]] = [
        {"PutRequest": {"Item": serialize(item)}} for item in saved
    ]
    for item in old_target:
        if item["constraint_id"] not in desired_ids:
            writes.append(
                {
                    "DeleteRequest": {
                        "Key": serialize(
                            _constraint_key(
                                event_id,
                                target_revision,
                                item["constraint_id"],
                            )
                        )
                    }
                }
            )
    if target_revision == current_revision:
        for constraint_id in removed_ids:
            writes.append(
                {
                    "DeleteRequest": {
                        "Key": serialize(
                            _constraint_key(event_id, target_revision, constraint_id)
                        )
                    }
                }
            )

    if writes:
        dynamo_core.batch_write_all(
            client,
            {settings.constraints_table: writes},
            max_attempts=5,
            base_delay=0.05,
        )

    if should_bump:
        try:
            bump_event_version(
                client, event_id, expected_version=current_revision
            )
        except ClientError as exc:
            if is_conditional_failure(exc):
                # Remove staged next-revision items after a version race.
                try:
                    dynamo_core.batch_write_all(
                        client,
                        {
                            settings.constraints_table: [
                                {
                                    "DeleteRequest": {
                                        "Key": serialize(
                                            _constraint_key(
                                                event_id,
                                                target_revision,
                                                item["constraint_id"],
                                            )
                                        )
                                    }
                                }
                                for item in saved
                            ]
                        },
                        max_attempts=1,
                        base_delay=0,
                    )
                except Exception:  # noqa: S110, BLE001
                    pass
                raise DomainError("Event version changed concurrently", 409) from exc
            raise

    return [
        _normalize_constraint(AttributeDict(item), event_id) for item in saved
    ]


def put_constraints(
    client=None,
    event_id: str | None = None,
    constraints: Sequence[Any] = (),
    *,
    revision: int | None = None,
) -> list[AttributeDict]:
    client = client_or_default(client)
    revision = _resolve_revision(client, event_id, revision)
    saved = []
    for data in constraints:
        fields = _constraint_fields(data)
        raw_id = (
            data.get("constraint_id")
            if isinstance(data, dict)
            else getattr(data, "constraint_id", None)
        )
        constraint_id = raw_id or str(uuid4())
        item = {
            "pk": event_pk(event_id),
            "sk": constraint_sk(revision, constraint_id),
            "entity": "CONSTRAINT",
            "constraint_id": constraint_id,
            "event_id": event_id,
            "revision": revision,
            **fields,
            "created_at": utc_now(),
            "updated_at": utc_now(),
        }
        put_item(client, settings.constraints_table, item)
        saved.append(_normalize_constraint(to_plain(item), event_id))
    return saved


save_constraints = put_constraints
replace_constraints_for_event = replace_constraints
