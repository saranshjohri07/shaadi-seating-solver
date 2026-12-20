"""Shared J3 immutable snapshot store, used by application and solver Lambdas."""

from datetime import UTC, datetime
from hashlib import sha256
from typing import Any
from uuid import uuid4

from botocore.exceptions import ClientError

from app.core.config import settings
from app.core.dynamodb import (
    event_pk,
    get_dynamodb_client,
    query_all,
    serialize_item,
    snapshot_meta_sk,
    snapshot_part_sk,
    transact_write,
)
from app.core.exceptions import DomainError
from app.repositories.dynamodb_application_repository import (
    ApplicationRepository,
    decode,
)
from app.schemas.seating import OptimizationInput

PART_BYTES = 256 * 1024
SCHEMA_VERSION = 1


class SnapshotIntegrityError(RuntimeError):
    """Published snapshot is missing, malformed or failed integrity checks."""


def build_optimization_input(
    event_id: str, event_version: int | None = None
) -> OptimizationInput:
    """Read one coherent event snapshot; caller supplies reflow context if needed."""
    data = ApplicationRepository().read_current(
        event_id, people=True, venue=True, rules=True
    )
    if event_version is not None and data.event.version != event_version:
        raise DomainError(
            f"Event version mismatch: expected {event_version}, current {data.event.version}", 409
        )
    return OptimizationInput(
        event_id=event_id, event_version=data.event.version,
        guests=data.guests, tables=data.tables, constraints=data.constraints,
    )


def _utf8_parts(raw: bytes) -> list[bytes]:
    parts = []
    offset = 0
    while offset < len(raw):
        end = min(offset + PART_BYTES, len(raw))
        while end < len(raw) and raw[end] & 0b11000000 == 0b10000000:
            end -= 1
        parts.append(raw[offset:end])
        offset = end
    return parts


def create_snapshot(event_id: str, optimization_input: OptimizationInput) -> str:
    client = get_dynamodb_client()
    if optimization_input.event_id != event_id:
        raise DomainError("Snapshot event does not match", 422)
    meta = ApplicationRepository(client).get_meta(event_id)
    if meta["version"] != optimization_input.event_version:
        raise DomainError("Event version changed before snapshot creation", 409)
    snapshot_id = str(uuid4())
    raw = optimization_input.model_dump_json().encode("utf-8")
    parts = _utf8_parts(raw)
    for number, part in enumerate(parts, start=1):
        client.put_item(
            TableName=settings.snapshots_table,
            Item=serialize_item({
                "pk": event_pk(event_id),
                "sk": snapshot_part_sk(snapshot_id, number),
                "event_id": event_id,
                "snapshot_id": snapshot_id,
                "part_number": number,
                "byte_length": len(part),
                "data": part.decode("utf-8"),
            }),
            ConditionExpression="attribute_not_exists(pk)",
        )
    manifest = {
        "pk": event_pk(event_id),
        "sk": snapshot_meta_sk(snapshot_id),
        "snapshot_id": snapshot_id,
        "event_id": event_id,
        "input_version": optimization_input.event_version,
        "part_count": len(parts),
        "total_bytes": len(raw),
        "checksum": sha256(raw).hexdigest(),
        "schema_version": SCHEMA_VERSION,
        "created_at": datetime.now(UTC).isoformat(),
    }
    # The manifest is visible only after all parts and the current version check.
    try:
        transact_write(client, [
            {"ConditionCheck": {
                "TableName": settings.events_table,
                "Key": serialize_item({"pk": event_pk(event_id), "sk": "META"}),
                "ConditionExpression": "#version = :version",
                "ExpressionAttributeNames": {"#version": "version"},
                "ExpressionAttributeValues": serialize_item({
                    ":version": optimization_input.event_version,
                }),
            }},
            {"Put": {
                "TableName": settings.snapshots_table,
                "Item": serialize_item(manifest),
                "ConditionExpression": "attribute_not_exists(pk)",
            }},
        ])
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "TransactionCanceledException":
            latest = ApplicationRepository(client).get_meta(event_id)
            if latest["version"] != optimization_input.event_version:
                raise DomainError("Event version changed before snapshot publication", 409) from exc
        raise
    return snapshot_id


def load_snapshot(event_id: str, snapshot_id: str) -> OptimizationInput:
    client = get_dynamodb_client()
    result = client.get_item(
        TableName=settings.snapshots_table,
        Key=serialize_item({"pk": event_pk(event_id), "sk": snapshot_meta_sk(snapshot_id)}),
        ConsistentRead=True,
    )
    if not result.get("Item"):
        raise SnapshotIntegrityError("Snapshot manifest not found")
    try:
        meta = decode(result["Item"])
        if (
            meta["schema_version"] != SCHEMA_VERSION
            or meta["event_id"] != event_id
            or meta["snapshot_id"] != snapshot_id
            or type(meta["part_count"]) is not int
            or meta["part_count"] < 1
        ):
            raise SnapshotIntegrityError("Invalid snapshot manifest")
        raw_parts: list[dict[str, Any]] = query_all(
            client,
            TableName=settings.snapshots_table,
            KeyConditionExpression="#pk = :pk AND begins_with(#sk, :prefix)",
            ExpressionAttributeNames={"#pk": "pk", "#sk": "sk"},
            ExpressionAttributeValues=serialize_item({
                ":pk": event_pk(event_id),
                ":prefix": f"SNAPSHOT#{snapshot_id}#PART#",
            }),
        )
        if len(raw_parts) != meta["part_count"]:
            raise SnapshotIntegrityError("Incorrect snapshot part count")
        parts = []
        for number, item in enumerate(raw_parts, start=1):
            part = decode(item)
            if (
                part["sk"] != snapshot_part_sk(snapshot_id, number)
                or part["part_number"] != number
                or part["event_id"] != event_id
                or part["snapshot_id"] != snapshot_id
            ):
                raise SnapshotIntegrityError("Invalid snapshot part identity")
            raw = part["data"].encode("utf-8")
            if len(raw) != part["byte_length"] or len(raw) > PART_BYTES:
                raise SnapshotIntegrityError("Invalid snapshot part length")
            parts.append(raw)
        raw = b"".join(parts)
        if len(raw) != meta["total_bytes"] or sha256(raw).hexdigest() != meta["checksum"]:
            raise SnapshotIntegrityError("Snapshot checksum mismatch")
        data = OptimizationInput.model_validate_json(raw)
        if data.event_id != event_id or data.event_version != meta["input_version"]:
            raise SnapshotIntegrityError("Snapshot identity or version mismatch")
        return data
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise SnapshotIntegrityError("Invalid snapshot data") from exc
