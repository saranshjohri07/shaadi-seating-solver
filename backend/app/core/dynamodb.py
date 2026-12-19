"""Shared DynamoDB primitives for application and solver persistence."""

import time
from decimal import Decimal
from functools import lru_cache
from typing import Any

import boto3
from boto3.dynamodb.types import TypeDeserializer, TypeSerializer

from app.core.config import Settings, settings


@lru_cache(maxsize=1)
def get_dynamodb_client():
    """Create the client lazily using the AWS credential provider chain."""
    return boto3.client("dynamodb", region_name=settings.aws_region)


# Partition and sort keys


def event_pk(event_id: str) -> str:
    return f"EVENT#{event_id}"


def event_meta_sk() -> str:
    return "META"


def family_sk(revision: str, family_id: str) -> str:
    return f"PEOPLE#{revision}#FAMILY#{family_id}"


def guest_sk(revision: str, guest_id: str) -> str:
    return f"PEOPLE#{revision}#GUEST#{guest_id}"


def venue_table_sk(revision: str, table_id: str) -> str:
    return f"VENUE#{revision}#TABLE#{table_id}"


def constraint_sk(revision: str, constraint_id: str) -> str:
    return f"RULESET#{revision}#CONSTRAINT#{constraint_id}"


def job_sk(job_id: str) -> str:
    return f"JOB#{job_id}"


def plan_meta_sk(plan_id: str) -> str:
    return f"PLANMETA#{plan_id}"


def _part_number(number: int) -> str:
    if not isinstance(number, int) or isinstance(number, bool):
        raise TypeError("Part number must be an integer.")
    if not 1 <= number <= 999999:
        raise ValueError("Part number must be between 1 and 999999.")
    return f"{number:06d}"


def plan_assignment_sk(plan_id: str, chunk_number: int) -> str:
    return f"PLANASSIGN#{plan_id}#{_part_number(chunk_number)}"


def snapshot_meta_sk(snapshot_id: str) -> str:
    return f"SNAPSHOT#{snapshot_id}#META"


def snapshot_part_sk(snapshot_id: str, number: int) -> str:
    return f"SNAPSHOT#{snapshot_id}#PART#{_part_number(number)}"


# Serialization


def _normalize(value: Any) -> Any:
    """Convert Python floats to DynamoDB-compatible Decimal values."""
    if isinstance(value, float):
        return Decimal(str(value))

    if isinstance(value, dict):
        return {key: _normalize(item) for key, item in value.items()}

    if isinstance(value, (list, tuple)):
        return [_normalize(item) for item in value]

    if isinstance(value, (set, frozenset)):
        return {_normalize(item) for item in value}

    return value


def serialize_item(item: dict[str, Any]) -> dict[str, Any]:
    serializer = TypeSerializer()
    return {
        key: serializer.serialize(_normalize(value))
        for key, value in item.items()
    }


def deserialize_item(item: dict[str, Any]) -> dict[str, Any]:
    """Decode AttributeValues, preserving Decimal numeric precision."""
    deserializer = TypeDeserializer()
    return {
        key: deserializer.deserialize(value)
        for key, value in item.items()
    }


# Paginated reads


def query_all(client, **query: Any) -> list[dict[str, Any]]:
    """Return all raw AttributeValue items from a paginated query."""
    request = dict(query)
    request.setdefault("ConsistentRead", True)

    items = []

    while True:
        response = client.query(**request)
        items.extend(response.get("Items", []))

        last_key = response.get("LastEvaluatedKey")

        if not last_key:
            return items

        request["ExclusiveStartKey"] = last_key


# Batched writes


def batch_write_all(
    client,
    request_items: dict[str, list[dict[str, Any]]],
    *,
    max_attempts: int = 5,
    base_delay: float = 0.1,
) -> None:
    """Submit batches of at most 25 writes and retry unprocessed items.

    Batch writes are not atomic. Publication and business consistency
    remain the responsibility of the calling repository or service.
    """
    if max_attempts < 1 or base_delay < 0:
        raise ValueError("Invalid retry configuration.")

    flattened = [
        (table, request)
        for table, requests in request_items.items()
        for request in requests
    ]

    for offset in range(0, len(flattened), 25):
        pending = {}

        for table, request in flattened[offset:offset + 25]:
            pending.setdefault(table, []).append(request)

        for attempt in range(max_attempts):
            response = client.batch_write_item(RequestItems=pending)

            pending = {
                table: requests
                for table, requests in response.get(
                    "UnprocessedItems", {}
                ).items()
                if requests
            }

            if not pending:
                break

            if attempt + 1 < max_attempts:
                time.sleep(min(base_delay * (2 ** attempt), 2.0))

        if pending:
            count = sum(len(requests) for requests in pending.values())
            raise RuntimeError(
                f"DynamoDB batch incomplete: {count} unprocessed writes."
            )


# Transactions


def transact_write(
    client,
    operations: list[dict[str, Any]],
    *,
    client_request_token: str | None = None,
) -> dict[str, Any]:
    """Submit caller-defined transactional writes without hidden retries."""
    if not 1 <= len(operations) <= 100:
        raise ValueError("Transaction must contain 1 to 100 operations.")

    request = {"TransactItems": operations}

    if client_request_token is not None:
        request["ClientRequestToken"] = client_request_token

    return client.transact_write_items(**request)



def to_json_compatible(value: Any) -> Any:
    """Convert DynamoDB Decimal values for JSON-facing DTOs."""
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Non-finite Decimal is not JSON-compatible.")
        if value == value.to_integral_value():
            return int(value)
        return float(value)

    if isinstance(value, dict):
        return {
            key: to_json_compatible(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple)):
        return [to_json_compatible(item) for item in value]

    if value is None or isinstance(value, (str, int, float, bool)):
        return value

    raise TypeError(f"Unsupported JSON value: {type(value).__name__}")


def create_test_tables(
    client,
    config: Settings | None = None,
) -> None:
    """Create the shared table schema using an injected test client.

    Intended for isolated Moto fixtures, never live AWS provisioning.
    """
    config = config or settings

    table_names = (
        config.events_table,
        config.constraints_table,
        config.jobs_table,
        config.plans_table,
        config.snapshots_table,
    )

    for table_name in table_names:
        client.create_table(
            TableName=table_name,
            AttributeDefinitions=[
                {"AttributeName": "pk", "AttributeType": "S"},
                {"AttributeName": "sk", "AttributeType": "S"},
            ],
            KeySchema=[
                {"AttributeName": "pk", "KeyType": "HASH"},
                {"AttributeName": "sk", "KeyType": "RANGE"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )
