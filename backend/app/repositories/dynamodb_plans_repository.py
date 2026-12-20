"""DynamoDB plan and assignment repository (J3 plan layout).

PLANMETA#<plan_id> stores plan metadata and publication_state
(WRITING while staged, READY after the publication transaction).
PLANASSIGN#<plan_id>#<six-digit one-based chunk> stores assignment chunks.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from typing import Any
from uuid import uuid4

from botocore.exceptions import ClientError

from app.core import dynamodb as dynamo_core
from app.core.config import settings
from app.core.dynamodb import event_pk, plan_assignment_sk, plan_meta_sk
from app.repositories.dynamodb_common import (
    AttributeDict,
    client_or_default,
    decode_item,
    get_raw_item,
    is_conditional_failure,
    put_item,
    query_prefix,
    serialize,
    to_plain,
    utc_now,
)

DEFAULT_ASSIGNMENT_CHUNK_BYTES = 300_000
PUBLICATION_WRITING = "WRITING"
PUBLICATION_READY = "READY"


def _json_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")


def _assignment_dict(assignment: Any) -> dict[str, Any]:
    if hasattr(assignment, "model_dump"):
        return assignment.model_dump(mode="json")
    if isinstance(assignment, dict):
        return dict(assignment)
    return {
        "guest_id": assignment.guest_id,
        "table_id": assignment.table_id,
        "locked": bool(getattr(assignment, "locked", False)),
    }


def _resolve_chunk_limit(
    limit: int | None,
    *,
    chunk_size_bytes: int | None = None,
    max_chunk_bytes: int | None = None,
    chunk_bytes: int | None = None,
    chunk_limit_bytes: int | None = None,
) -> int:
    values = [
        value
        for value in (
            limit,
            chunk_size_bytes,
            max_chunk_bytes,
            chunk_bytes,
            chunk_limit_bytes,
        )
        if value is not None
    ]
    result = values[0] if values else DEFAULT_ASSIGNMENT_CHUNK_BYTES
    if result <= 0:
        raise ValueError("Chunk byte limit must be positive.")
    return int(result)


def chunk_assignments(
    assignments: Sequence[Any] | Iterable[Any],
    max_bytes: int | None = None,
    *,
    chunk_size_bytes: int | None = None,
    max_chunk_bytes: int | None = None,
    chunk_bytes: int | None = None,
    chunk_limit_bytes: int | None = None,
) -> list[list[dict[str, Any]]]:
    """Split assignments into chunks whose JSON UTF-8 payload fits the limit."""
    limit = _resolve_chunk_limit(
        max_bytes,
        chunk_size_bytes=chunk_size_bytes,
        max_chunk_bytes=max_chunk_bytes,
        chunk_bytes=chunk_bytes,
        chunk_limit_bytes=chunk_limit_bytes,
    )
    chunks: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for raw in assignments:
        assignment = _assignment_dict(raw)
        candidate = [*current, assignment]
        if len(_json_bytes(candidate)) <= limit:
            current = candidate
            continue
        if not current:
            raise ValueError("A single assignment exceeds the chunk byte limit.")
        chunks.append(current)
        current = [assignment]
        if len(_json_bytes(current)) > limit:
            raise ValueError("A single assignment exceeds the chunk byte limit.")
    if current:
        chunks.append(current)
    return chunks


def _plan_meta_key(event_id: str, plan_id: str) -> dict[str, str]:
    return {"pk": event_pk(event_id), "sk": plan_meta_sk(plan_id)}


def _normalize_plan(item: AttributeDict) -> AttributeDict:
    item.setdefault("plan_id", str(item.get("sk", "")).removeprefix("PLANMETA#"))
    item.setdefault("event_id", str(item.get("pk", "")).removeprefix("EVENT#"))
    item.setdefault("status", "draft")
    item.setdefault("publication_state", PUBLICATION_READY)
    item.setdefault("preference_score", None)
    item.setdefault("finalized_at", None)
    item.setdefault("validation_report", AttributeDict({"valid": False, "violations": []}))
    return item


def stage_plan(
    client=None,
    *,
    event_id: str,
    input_version: int,
    solver_status: str,
    preference_score: float | None = None,
    validation_report: dict[str, Any] | None = None,
    input_snapshot: dict[str, Any] | None = None,
    snapshot_id: str | None = None,
    assignments: Sequence[Any] | Iterable[Any] = (),
    plan_id: str | None = None,
    status: str = "draft",
    finalized_at: str | None = None,
    chunk_size_bytes: int | None = None,
    max_chunk_bytes: int | None = None,
    chunk_bytes: int | None = None,
    chunk_limit_bytes: int | None = None,
    client_request_token: str | None = None,
) -> AttributeDict:
    """Write PLANMETA as WRITING and its assignment chunks (staged writes)."""
    client = client_or_default(client)
    plan_id = plan_id or str(uuid4())
    now = utc_now()
    chunks = chunk_assignments(
        assignments,
        chunk_size_bytes=chunk_size_bytes,
        max_chunk_bytes=max_chunk_bytes,
        chunk_bytes=chunk_bytes,
        chunk_limit_bytes=chunk_limit_bytes,
    )

    existing = get_raw_item(
        client,
        table=settings.plans_table,
        key=_plan_meta_key(event_id, plan_id),
    )
    if existing is not None and existing.get("publication_state") == PUBLICATION_READY:
        raise ValueError("Plan is already published and cannot be staged again.")

    meta: dict[str, Any] = {
        "pk": event_pk(event_id),
        "sk": plan_meta_sk(plan_id),
        "entity": "PLANMETA",
        "plan_id": plan_id,
        "event_id": event_id,
        "input_version": input_version,
        "status": status,
        "publication_state": PUBLICATION_WRITING,
        "solver_status": solver_status,
        "validation_report": validation_report
        or {"valid": False, "violations": []},
        "input_snapshot": input_snapshot or {},
        "chunk_count": len(chunks),
        "assignment_count": sum(len(chunk) for chunk in chunks),
        "created_at": existing.get("created_at") if existing else now,
        "updated_at": now,
    }
    if snapshot_id is not None:
        meta["snapshot_id"] = snapshot_id
        meta.pop("input_snapshot", None)
    if preference_score is not None:
        meta["preference_score"] = preference_score
    if finalized_at is not None:
        meta["finalized_at"] = finalized_at

    old_chunks = query_prefix(
        client,
        table=settings.plans_table,
        pk=event_pk(event_id),
        sk_prefix=f"PLANASSIGN#{plan_id}#",
    )

    meta_written = False
    try:
        put_item(
            client,
            settings.plans_table,
            meta,
            ConditionExpression=(
                "attribute_not_exists(pk) OR publication_state = :writing"
            ),
            ExpressionAttributeValues={":writing": {"S": PUBLICATION_WRITING}},
        )
        meta_written = True

        if old_chunks:
            dynamo_core.batch_write_all(
                client,
                {
                    settings.plans_table: [
                        {"DeleteRequest": {"Key": serialize({"pk": item["pk"], "sk": item["sk"]})}}
                        for item in old_chunks
                    ]
                },
                max_attempts=1,
                base_delay=0,
            )

        if chunks:
            requests = []
            for index, chunk in enumerate(chunks, start=1):
                item = {
                    "pk": event_pk(event_id),
                    "sk": plan_assignment_sk(plan_id, index),
                    "entity": "PLANASSIGN",
                    "plan_id": plan_id,
                    "chunk_number": index,
                    "assignments": chunk,
                }
                requests.append(
                    {
                        "PutRequest": {
                            "Item": serialize(item),
                        }
                    }
                )
            dynamo_core.batch_write_all(
                client,
                {settings.plans_table: requests},
                max_attempts=5,
                base_delay=0.05,
            )
    except Exception:
        # Best-effort cleanup of partial staging records. A READY plan is
        # never touched because the condition above rejects the write.
        if meta_written:
            try:
                keys = [
                    {
                        "DeleteRequest": {
                            "Key": serialize(_plan_meta_key(event_id, plan_id))
                        }
                    }
                ]
                leftovers = query_prefix(
                    client,
                    table=settings.plans_table,
                    pk=event_pk(event_id),
                    sk_prefix=f"PLANASSIGN#{plan_id}#",
                )
                keys.extend(
                    {
                        "DeleteRequest": {
                            "Key": serialize({"pk": item["pk"], "sk": item["sk"]})
                        }
                    }
                    for item in leftovers
                )
                dynamo_core.batch_write_all(
                    client,
                    {settings.plans_table: keys},
                    max_attempts=1,
                    base_delay=0,
                )
            except Exception:  # noqa: S110, BLE001 - cleanup must not hide the real error
                pass
        raise

    return _normalize_plan(to_plain(meta))


def save_plan(
    client=None,
    *,
    event_id: str,
    input_version: int,
    solver_status: str,
    preference_score: float | None,
    validation_report: dict[str, Any],
    input_snapshot: dict[str, Any],
    assignments: Sequence[Any] | Iterable[Any],
    status: str = "draft",
    plan_id: str | None = None,
    **kwargs: Any,
) -> AttributeDict:
    return stage_plan(
        client,
        event_id=event_id,
        input_version=input_version,
        solver_status=solver_status,
        preference_score=preference_score,
        validation_report=validation_report,
        input_snapshot=input_snapshot,
        assignments=assignments,
        status=status,
        plan_id=plan_id,
        **kwargs,
    )


create_plan = stage_plan


def get_plan_meta(
    client=None,
    event_id: str | None = None,
    plan_id: str | None = None,
) -> AttributeDict | None:
    client = client_or_default(client)
    if event_id is None or plan_id is None:
        raise ValueError("event_id and plan_id are required")
    item = get_raw_item(
        client,
        table=settings.plans_table,
        key=_plan_meta_key(event_id, plan_id),
    )
    if item is None:
        return None
    return _normalize_plan(item)


def list_plan_assignments(
    client=None,
    event_id: str | None = None,
    plan_id: str | None = None,
    *,
    expected_chunk_count: int | None = None,
    expected_assignment_count: int | None = None,
) -> list[AttributeDict]:
    """Read all PLANASSIGN chunks in six-digit chunk order."""
    client = client_or_default(client)
    if event_id is None or plan_id is None:
        raise ValueError("event_id and plan_id are required")
    chunks = query_prefix(
        client,
        table=settings.plans_table,
        pk=event_pk(event_id),
        sk_prefix=f"PLANASSIGN#{plan_id}#",
    )
    chunks.sort(key=lambda item: item.get("sk", ""))
    if expected_chunk_count is not None and (
        len(chunks) != expected_chunk_count
        or any(
            chunk.get("sk") != plan_assignment_sk(plan_id, number)
            or chunk.get("plan_id") != plan_id
            or chunk.get("chunk_number") != number
            for number, chunk in enumerate(chunks, start=1)
        )
    ):
        raise ValueError("Plan assignment chunks are incomplete or invalid")
    result: list[AttributeDict] = []
    for chunk in chunks:
        for assignment in chunk.get("assignments", []):
            result.append(AttributeDict(assignment))
    if expected_assignment_count is not None and len(result) != expected_assignment_count:
        raise ValueError("Plan assignment count mismatch")
    return result


def get_plan(
    client=None,
    event_id: str | None = None,
    plan_id: str | None = None,
) -> AttributeDict | None:
    client = client_or_default(client)
    meta = get_plan_meta(client, event_id, plan_id)
    if meta is None:
        return None
    meta["assignments"] = list_plan_assignments(client, event_id, plan_id)
    return meta


def list_plans(client=None, event_id: str | None = None) -> list[AttributeDict]:
    client = client_or_default(client)
    if event_id is None:
        raise ValueError("event_id is required")
    plans = query_prefix(
        client,
        table=settings.plans_table,
        pk=event_pk(event_id),
        sk_prefix="PLANMETA#",
    )
    return sorted(
        (_normalize_plan(item) for item in plans),
        key=lambda item: item.get("plan_id", ""),
    )


def get_latest_finalized_plan(
    client=None, event_id: str | None = None
) -> AttributeDict | None:
    finalized = [
        plan
        for plan in list_plans(client, event_id)
        if plan.get("status") == "finalized"
    ]
    if not finalized:
        return None
    finalized.sort(
        key=lambda item: (
            item.get("finalized_at") or "",
            item.get("plan_id") or "",
        ),
        reverse=True,
    )
    return finalized[0]


def update_plan(
    client=None,
    event_id: str | None = None,
    plan_id: str | None = None,
    data: dict[str, Any] | None = None,
    *,
    condition_publication_state: str | None = None,
) -> AttributeDict | None:
    client = client_or_default(client)
    if event_id is None or plan_id is None:
        raise ValueError("event_id and plan_id are required")
    updates = dict(data or {})
    updates["updated_at"] = utc_now()
    names: dict[str, str] = {}
    values: dict[str, Any] = {}
    parts: list[str] = []
    remove_parts: list[str] = []
    for index, (key, value) in enumerate(updates.items()):
        if value is None:
            placeholder = f"#r{index}"
            names[placeholder] = key
            remove_parts.append(placeholder)
        else:
            name_placeholder = f"#f{index}"
            value_placeholder = f":v{index}"
            names[name_placeholder] = key
            values[value_placeholder] = value
            parts.append(f"{name_placeholder} = {value_placeholder}")
    expression = "SET " + ", ".join(parts)
    if remove_parts:
        expression += " REMOVE " + ", ".join(remove_parts)
    condition = "attribute_exists(pk) AND attribute_exists(sk)"
    if condition_publication_state is not None:
        names["#pub_state"] = "publication_state"
        values[":pub_state"] = condition_publication_state
        condition += " AND #pub_state = :pub_state"
    try:
        response = client.update_item(
            TableName=settings.plans_table,
            Key=serialize(_plan_meta_key(event_id, plan_id)),
            UpdateExpression=expression,
            ConditionExpression=condition,
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=serialize(values),
            ReturnValues="ALL_NEW",
        )
    except ClientError as exc:
        if is_conditional_failure(exc):
            return None
        raise
    return _normalize_plan(decode_item(response["Attributes"]))


def publish_plan(client=None, **kwargs: Any) -> AttributeDict:
    """Route to the publication transaction module."""
    from app.repositories.dynamodb_publication_repository import (
        publish_plan as _publish,
    )

    return _publish(client, **kwargs)


def publish_solver_result(client=None, **kwargs: Any) -> AttributeDict:
    return publish_plan(client, **kwargs)
