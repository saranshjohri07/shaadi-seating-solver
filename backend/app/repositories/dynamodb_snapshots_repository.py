"""DynamoDB snapshot persistence and solver snapshot loading (J2 layout)."""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

from app.core import dynamodb as dynamo_core
from app.core.config import settings
from app.core.dynamodb import (
    event_pk,
    snapshot_meta_sk,
    snapshot_part_sk,
)
from app.repositories.dynamodb_common import (
    AttributeDict,
    client_or_default,
    get_raw_item,
    put_item,
    query_prefix,
    serialize,
    to_plain,
    utc_now,
)

DEFAULT_SNAPSHOT_CHUNK_BYTES = 300_000


def _split_utf8(text: str, limit: int) -> list[str]:
    encoded = text.encode("utf-8")
    if len(encoded) <= limit:
        return [text]
    chunks: list[str] = []
    current = bytearray()
    for char in text:
        data = char.encode("utf-8")
        if current and len(current) + len(data) > limit:
            chunks.append(current.decode("utf-8"))
            current = bytearray()
        current.extend(data)
    if current:
        chunks.append(current.decode("utf-8"))
    return chunks


def save_snapshot(
    client=None,
    *,
    event_id: str,
    snapshot: dict[str, Any],
    snapshot_id: str | None = None,
    input_version: int | None = None,
    chunk_size_bytes: int = DEFAULT_SNAPSHOT_CHUNK_BYTES,
) -> AttributeDict:
    """Write SNAPSHOT#<id>#META and SNAPSHOT#<id>#PART#<six-digit> items."""
    client = client_or_default(client)
    snapshot_id = snapshot_id or str(uuid4())
    payload = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
    parts = _split_utf8(payload, int(chunk_size_bytes))
    now = utc_now()

    meta = {
        "pk": event_pk(event_id),
        "sk": snapshot_meta_sk(snapshot_id),
        "entity": "SNAPSHOTMETA",
        "snapshot_id": snapshot_id,
        "event_id": event_id,
        "part_count": len(parts),
        "chunk_count": len(parts),
        "size_bytes": len(payload.encode("utf-8")),
        "created_at": now,
    }
    if input_version is not None:
        meta["input_version"] = input_version
    put_item(client, settings.snapshots_table, meta)

    requests = []
    for number, part in enumerate(parts, start=1):
        item = {
            "pk": event_pk(event_id),
            "sk": snapshot_part_sk(snapshot_id, number),
            "entity": "SNAPSHOTPART",
            "snapshot_id": snapshot_id,
            "part_number": number,
            "data": part,
        }
        requests.append({"PutRequest": {"Item": serialize(item)}})
    if requests:
        dynamo_core.batch_write_all(
            client,
            {settings.snapshots_table: requests},
            max_attempts=5,
            base_delay=0.05,
        )
    return AttributeDict(meta)


def _part_payload(part: AttributeDict) -> Any:
    for key in ("data", "content", "chunk", "payload", "value", "json", "body"):
        if key in part:
            return part[key]
    # If the part itself carries a list of records, use that list.
    if "items" in part:
        return part["items"]
    return None


def load_snapshot(
    client=None,
    event_id: str | None = None,
    snapshot_id: Any = None,
    *,
    job: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Load an OptimizationInput snapshot for the solver handler.

    Supports snapshots embedded on the job (input_snapshot or
    request_payload.input_snapshot) and snapshots stored in the snapshots table
    under SNAPSHOT#<snapshot_id>#META / PART#000001...
    """
    if job is None and isinstance(snapshot_id, dict):
        job = snapshot_id
        snapshot_id = None
    if job is not None:
        if isinstance(job.get("input_snapshot"), dict):
            return job["input_snapshot"]
        payload = job.get("request_payload") or {}
        if isinstance(payload, dict) and isinstance(
            payload.get("input_snapshot"), dict
        ):
            return payload["input_snapshot"]
        if snapshot_id is None:
            snapshot_id = job.get("snapshot_id")

    if isinstance(snapshot_id, dict):
        return snapshot_id
    if snapshot_id is None:
        raise ValueError("Snapshot not found for job")
    if event_id is None:
        raise ValueError("event_id is required to load a stored snapshot")

    client = client_or_default(client)
    meta = get_raw_item(
        client,
        table=settings.snapshots_table,
        key={"pk": event_pk(event_id), "sk": snapshot_meta_sk(snapshot_id)},
    )

    parts = query_prefix(
        client,
        table=settings.snapshots_table,
        pk=event_pk(event_id),
        sk_prefix=f"SNAPSHOT#{snapshot_id}#PART#",
    )
    parts.sort(key=lambda item: item.get("sk", ""))

    if not parts and meta is None:
        raise ValueError(f"Snapshot {snapshot_id} not found")

    values = [_part_payload(part) for part in parts]
    values = [value for value in values if value is not None]

    if meta is not None:
        for key in ("data", "content", "snapshot"):
            if isinstance(meta.get(key), dict):
                return to_plain(meta[key])
        if isinstance(meta.get("chunks"), list):
            values = meta["chunks"]

    if values and all(isinstance(value, str) for value in values):
        text = "".join(values)
        try:
            return to_plain(json.loads(text))
        except json.JSONDecodeError:
            if len(values) == 1:
                return to_plain(json.loads(values[0]))
            raise
    if len(values) == 1 and isinstance(values[0], dict):
        return to_plain(values[0])
    if all(isinstance(value, dict) for value in values):
        # Parts may be JSON fragments or record lists.
        combined: list[Any] = []
        for value in values:
            if isinstance(value, list):
                combined.extend(value)
            else:
                combined.append(value)
        if (
            combined
            and all(isinstance(item, dict) for item in combined)
            and any("guest_id" in item for item in combined)
        ):
            return {"guests": to_plain(combined)}
        return to_plain(combined)
    raise ValueError("Unsupported snapshot part format")


load_solver_snapshot = load_snapshot
