"""DynamoDB job repository (J2 job layout).

Items live in the jobs table under pk=EVENT#<event_id> and
sk=JOB#<job_id>. Status changes are conditional updates.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from botocore.exceptions import ClientError

from app.core.config import settings
from app.core.dynamodb import event_pk, job_sk
from app.repositories.dynamodb_common import (
    AttributeDict,
    client_or_default,
    decode_item,
    get_raw_item,
    is_conditional_failure,
    serialize,
    utc_now,
)

QUEUED = "queued"
RUNNING = "running"
COMPLETED = "completed"
FAILED = "failed"
STALE = "stale"

TRANSITIONS: dict[str, set[str]] = {
    QUEUED: {RUNNING, FAILED},
    RUNNING: {COMPLETED, STALE, FAILED},
    COMPLETED: set(),
    FAILED: set(),
    STALE: set(),
}


def _job_key(event_id: str, job_id: str) -> dict[str, str]:
    return {"pk": event_pk(event_id), "sk": job_sk(job_id)}


def _normalize_job(item: AttributeDict) -> AttributeDict:
    item.setdefault("job_id", str(item.get("sk", "")).removeprefix("JOB#"))
    item.setdefault("event_id", str(item.get("pk", "")).removeprefix("EVENT#"))
    item.setdefault("plan_id", None)
    item.setdefault("reserved_plan_id", None)
    item.setdefault("error", None)
    item.setdefault("request_payload", AttributeDict())
    item.setdefault("result", None)
    return item


def create_job(
    client=None,
    *,
    event_id: str,
    input_version: int,
    mode: str = "generate",
    request_payload: dict[str, Any] | None = None,
    job_id: str | None = None,
    reserved_plan_id: str | None = None,
    snapshot_id: str | None = None,
    status: str = QUEUED,
    require_current_version: bool = False,
) -> AttributeDict:
    """Create a queued job. reserved_plan_id uses if_not_exists."""
    client = client_or_default(client)
    job_id = job_id or str(uuid4())
    reserved_plan_id = reserved_plan_id or str(uuid4())
    now = utc_now()

    item: dict[str, Any] = {
        "pk": event_pk(event_id),
        "sk": job_sk(job_id),
        "entity": "JOB",
        "job_id": job_id,
        "event_id": event_id,
        "input_version": input_version,
        "mode": mode,
        "status": status,
        "request_payload": request_payload or {},
        "reserved_plan_id": reserved_plan_id,
        "created_at": now,
        "updated_at": now,
    }
    if snapshot_id is not None:
        item["snapshot_id"] = snapshot_id

    if require_current_version:
        if not snapshot_id:
            raise ValueError("A published snapshot is required")
        item["snapshot_schema_version"] = 1
        from app.core.dynamodb import transact_write
        from app.core.exceptions import DomainError

        try:
            transact_write(client, [
                {"ConditionCheck": {
                    "TableName": settings.events_table,
                    "Key": serialize({"pk": event_pk(event_id), "sk": "META"}),
                    "ConditionExpression": "#version = :version",
                    "ExpressionAttributeNames": {"#version": "version"},
                    "ExpressionAttributeValues": serialize({":version": input_version}),
                }},
                {"Put": {
                    "TableName": settings.jobs_table,
                    "Item": serialize(item),
                    "ConditionExpression": "attribute_not_exists(pk)",
                }},
            ])
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "TransactionCanceledException":
                from app.repositories.dynamodb_common import get_event_version
                if get_event_version(client, event_id) != input_version:
                    raise DomainError("Event version changed before job creation", 409) from exc
            raise
        return _normalize_job(AttributeDict(item))

    names = {
        "#status": "status",
        "#pk": "pk",
        "#sk": "sk",
        "#entity": "entity",
        "#job_id": "job_id",
        "#event_id": "event_id",
        "#input_version": "input_version",
        "#mode": "mode",
        "#request_payload": "request_payload",
        "#reserved_plan_id": "reserved_plan_id",
        "#created_at": "created_at",
        "#updated_at": "updated_at",
    }
    set_parts = [
        "#status = :status",
        "#entity = :entity",
        "#job_id = :job_id",
        "#event_id = :event_id",
        "#input_version = :input_version",
        "#mode = :mode",
        "#request_payload = :request_payload",
        "#reserved_plan_id = if_not_exists(#reserved_plan_id, :reserved_plan_id)",
        "#created_at = :now",
        "#updated_at = :now",
    ]
    values: dict[str, Any] = {
        ":status": status,
        ":entity": "JOB",
        ":job_id": job_id,
        ":event_id": event_id,
        ":input_version": input_version,
        ":mode": mode,
        ":request_payload": request_payload or {},
        ":reserved_plan_id": reserved_plan_id,
        ":now": now,
    }
    if snapshot_id is not None:
        names["#snapshot_id"] = "snapshot_id"
        set_parts.append("#snapshot_id = :snapshot_id")
        values[":snapshot_id"] = snapshot_id

    response = client.update_item(
        TableName=settings.jobs_table,
        Key=serialize(_job_key(event_id, job_id)),
        UpdateExpression="SET " + ", ".join(set_parts),
        ConditionExpression="attribute_not_exists(#pk) AND attribute_not_exists(#sk)",
        ExpressionAttributeNames=names,
        ExpressionAttributeValues=serialize(values),
        ReturnValues="ALL_NEW",
    )
    return _normalize_job(decode_item(response["Attributes"]))


def get_job(
    client=None,
    event_id: str | None = None,
    job_id: str | None = None,
) -> AttributeDict | None:
    client = client_or_default(client)
    if event_id is None or job_id is None:
        raise ValueError("event_id and job_id are required")
    item = get_raw_item(
        client,
        table=settings.jobs_table,
        key=_job_key(event_id, job_id),
    )
    if item is None:
        return None
    return _normalize_job(item)


def get_job_by_id(
    client=None,
    job_id: str | None = None,
    event_id: str | None = None,
) -> AttributeDict | None:
    """Get a job by ID with GetItem using pk=EVENT#<event_id>."""
    client = client_or_default(client)
    if job_id is None:
        raise ValueError("job_id is required")
    if event_id is None:
        raise ValueError("event_id is required")
    return get_job(client, event_id, job_id)


def list_jobs(client=None, event_id: str | None = None) -> list[AttributeDict]:
    client = client_or_default(client)
    if event_id is None:
        raise ValueError("event_id is required")
    from app.repositories.dynamodb_common import query_prefix

    return [
        _normalize_job(item)
        for item in query_prefix(
            client,
            table=settings.jobs_table,
            pk=event_pk(event_id),
            sk_prefix="JOB#",
        )
    ]


def reserve_plan_id(
    client=None,
    event_id: str | None = None,
    job_id: str | None = None,
    *,
    plan_id: str | None = None,
) -> str:
    """Set reserved_plan_id once with if_not_exists and return the reserved ID."""
    client = client_or_default(client)
    if event_id is None or job_id is None:
        raise ValueError("event_id and job_id are required")
    candidate = plan_id or str(uuid4())
    response = client.update_item(
        TableName=settings.jobs_table,
        Key=serialize(_job_key(event_id, job_id)),
        UpdateExpression=(
            "SET reserved_plan_id = if_not_exists(reserved_plan_id, :plan_id), "
            "updated_at = :now"
        ),
        ConditionExpression="attribute_exists(pk) AND attribute_exists(sk)",
        ExpressionAttributeValues=serialize(
            {":plan_id": candidate, ":now": utc_now()}
        ),
        ReturnValues="ALL_NEW",
    )
    return str(response["Attributes"]["reserved_plan_id"]["S"])


def _transition(
    *,
    client=None,
    event_id: str,
    job_id: str,
    to_status: str,
    allowed_from: tuple[str, ...],
    updates: dict[str, Any] | None = None,
    remove: tuple[str, ...] = (),
) -> AttributeDict | None:
    client = client_or_default(client)
    if to_status not in {s for source in allowed_from for s in TRANSITIONS[source]}:
        raise ValueError(f"Invalid job transition: {allowed_from} -> {to_status}")

    updates = dict(updates or {})
    updates["status"] = to_status
    updates["updated_at"] = utc_now()

    names: dict[str, str] = {}
    values: dict[str, Any] = {}
    set_parts: list[str] = []
    for index, (key, value) in enumerate(updates.items()):
        if value is None:
            remove = (*remove, key)
            continue
        name_placeholder = f"#f{index}"
        value_placeholder = f":v{index}"
        names[name_placeholder] = key
        values[value_placeholder] = value
        set_parts.append(f"{name_placeholder} = {value_placeholder}")

    remove_parts: list[str] = []
    for index, key in enumerate(dict.fromkeys(remove)):
        placeholder = f"#r{index}"
        names[placeholder] = key
        remove_parts.append(placeholder)

    update_parts: list[str] = []
    if set_parts:
        update_parts.append("SET " + ", ".join(set_parts))
    if remove_parts:
        update_parts.append("REMOVE " + ", ".join(remove_parts))

    names["#status"] = "status"
    values[":from0"] = allowed_from[0]
    if len(allowed_from) == 1:
        condition = "#status = :from0"
    elif len(allowed_from) == 2:
        values[":from1"] = allowed_from[1]
        condition = "(#status = :from0 OR #status = :from1)"
    else:
        placeholders = []
        for i, status in enumerate(allowed_from):
            placeholder = f":from{i}"
            values[placeholder] = status
            placeholders.append(placeholder)
        condition = f"#status IN ({', '.join(placeholders)})"

    try:
        response = client.update_item(
            TableName=settings.jobs_table,
            Key=serialize(_job_key(event_id, job_id)),
            UpdateExpression=" ".join(update_parts),
            ConditionExpression=f"attribute_exists(pk) AND {condition}",
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=serialize(values),
            ReturnValues="ALL_NEW",
        )
    except ClientError as exc:
        if is_conditional_failure(exc):
            return None
        raise
    return _normalize_job(decode_item(response["Attributes"]))


def transition_job(
    client=None,
    event_id: str | None = None,
    job_id: str | None = None,
    *,
    from_status: str | tuple[str, ...] | list[str] = QUEUED,
    to_status: str,
    updates: dict[str, Any] | None = None,
    remove: tuple[str, ...] = (),
) -> AttributeDict | None:
    if event_id is None or job_id is None:
        raise ValueError("event_id and job_id are required")
    sources = (from_status,) if isinstance(from_status, str) else tuple(from_status)
    return _transition(
        client=client,
        event_id=event_id,
        job_id=job_id,
        to_status=to_status,
        allowed_from=sources,
        updates=updates,
        remove=remove,
    )


def mark_job_running(
    client=None, event_id: str | None = None, job_id: str | None = None
) -> AttributeDict | None:
    return _transition(
        client=client,
        event_id=event_id,
        job_id=job_id,
        to_status=RUNNING,
        allowed_from=(QUEUED,),
        updates={"error": None},
        remove=("error",),
    )


def mark_job_completed(
    client=None,
    event_id: str | None = None,
    job_id: str | None = None,
    *,
    plan_id: str | None = None,
    result: dict[str, Any] | None = None,
    error: str | None = None,
) -> AttributeDict | None:
    updates: dict[str, Any] = {"error": None}
    if plan_id is not None:
        updates["plan_id"] = plan_id
    if result is not None:
        updates["result"] = result
    if error is not None:
        updates["error"] = error
    return _transition(
        client=client,
        event_id=event_id,
        job_id=job_id,
        to_status=COMPLETED,
        allowed_from=(RUNNING,),
        updates=updates,
        remove=("error",) if error is None else (),
    )


def mark_job_stale(
    client=None,
    event_id: str | None = None,
    job_id: str | None = None,
    *,
    result: dict[str, Any] | None = None,
) -> AttributeDict | None:
    updates: dict[str, Any] = {"error": None}
    if result is not None:
        updates["result"] = result
    return _transition(
        client=client,
        event_id=event_id,
        job_id=job_id,
        to_status=STALE,
        allowed_from=(RUNNING,),
        updates=updates,
        remove=("error",),
    )


def mark_job_failed(
    client=None,
    event_id: str | None = None,
    job_id: str | None = None,
    error: str = "Optimization job failed",
    *,
    result: dict[str, Any] | None = None,
) -> AttributeDict | None:
    updates: dict[str, Any] = {"error": error}
    if result is not None:
        updates["result"] = result
    return _transition(
        client=client,
        event_id=event_id,
        job_id=job_id,
        to_status=FAILED,
        allowed_from=(QUEUED, RUNNING),
        updates=updates,
    )


def update_job(
    client=None,
    event_id: str | None = None,
    job_id: str | None = None,
    data: dict[str, Any] | None = None,
) -> AttributeDict | None:
    client = client_or_default(client)
    if event_id is None or job_id is None:
        raise ValueError("event_id and job_id are required")
    data = dict(data or {})
    if "status" in data and "from_status" not in data:
        current = get_job(client, event_id, job_id)
        if current is None:
            return None
        source = current.get("status")
        return _transition(
            client=client,
            event_id=event_id,
            job_id=job_id,
            to_status=data.pop("status"),
            allowed_from=(source,),
            updates=data,
        )
    names: dict[str, str] = {}
    values: dict[str, Any] = {}
    parts: list[str] = []
    remove_parts: list[str] = []
    for index, (key, value) in enumerate(data.items()):
        if value is None:
            placeholder = f"#r{index}"
            names[placeholder] = key
            remove_parts.append(placeholder)
        else:
            placeholder = f"#f{index}"
            value_placeholder = f":v{index}"
            names[placeholder] = key
            values[value_placeholder] = value
            parts.append(f"{placeholder} = {value_placeholder}")
    if not parts and not remove_parts:
        return get_job(client, event_id, job_id)
    values[":now"] = utc_now()
    names["#updated_at"] = "updated_at"
    parts.append("#updated_at = :now")
    update_expression = "SET " + ", ".join(parts)
    if remove_parts:
        update_expression += " REMOVE " + ", ".join(remove_parts)
    response = client.update_item(
        TableName=settings.jobs_table,
        Key=serialize(_job_key(event_id, job_id)),
        UpdateExpression=update_expression,
        ConditionExpression="attribute_exists(pk) AND attribute_exists(sk)",
        ExpressionAttributeNames=names,
        ExpressionAttributeValues=serialize(values),
        ReturnValues="ALL_NEW",
    )
    return _normalize_job(decode_item(response["Attributes"]))


# Aliases for callers that use shorter transition names.
start_job = mark_job_running
complete_job = mark_job_completed
stale_job = mark_job_stale
fail_job = mark_job_failed
prepare_job = mark_job_running
mark_running = mark_job_running
mark_completed = mark_job_completed
mark_stale = mark_job_stale
mark_failed = mark_job_failed
transition_status = transition_job


def record_execution_arn(client=None, *, job: dict[str, Any], execution_arn: str):
    """Record dispatch acknowledgement without changing the job lifecycle."""
    client = client_or_default(client)
    event_id, job_id = job["event_id"], job["job_id"]
    try:
        response = client.update_item(
            TableName=settings.jobs_table,
            Key=serialize(_job_key(event_id, job_id)),
            UpdateExpression="SET execution_arn = :arn",
            ConditionExpression=(
                "attribute_exists(pk) AND attribute_not_exists(execution_arn) "
                "AND event_id = :event AND job_id = :job "
                "AND input_version = :version AND snapshot_id = :snapshot"
            ),
            ExpressionAttributeValues=serialize({
                ":arn": execution_arn, ":event": event_id, ":job": job_id,
                ":version": job["input_version"], ":snapshot": job["snapshot_id"],
            }),
            ReturnValues="ALL_NEW",
        )
    except ClientError as exc:
        if not is_conditional_failure(exc):
            raise
        current = get_job(client, event_id, job_id)
        if current and all(current.get(key) == job[key] for key in (
            "event_id", "job_id", "input_version", "snapshot_id"
        )) and current.get("execution_arn") == execution_arn:
            return current
        raise
    return _normalize_job(decode_item(response["Attributes"]))
