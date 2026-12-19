"""Shared helpers for the DynamoDB repositories."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from botocore.exceptions import ClientError

from app.core import dynamodb as dynamo_core
from app.core.config import settings
from app.core.dynamodb import deserialize_item, event_meta_sk, event_pk, serialize_item


class AttributeDict(dict):
    """Dictionary whose keys can also be read and written as attributes."""

    def __getattr__(self, name: str) -> Any:
        try:
            return self[name]
        except KeyError as exc:
            raise AttributeError(name) from exc

    def __setattr__(self, name: str, value: Any) -> None:
        self[name] = value


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def strip_none(value: Any) -> Any:
    """Remove None values, which DynamoDB attributes cannot store."""
    if isinstance(value, dict):
        return {
            key: strip_none(item)
            for key, item in value.items()
            if item is not None
        }
    if isinstance(value, (list, tuple)):
        return [strip_none(item) for item in value if item is not None]
    if isinstance(value, set):
        return {strip_none(item) for item in value if item is not None}
    return value


def serialize(value: Any) -> dict[str, Any]:
    return serialize_item(strip_none(value))


def to_plain(value: Any) -> Any:
    """Convert DynamoDB Decimal values into JSON-friendly Python values."""
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    if isinstance(value, dict):
        return AttributeDict({key: to_plain(item) for key, item in value.items()})
    if isinstance(value, list):
        return [to_plain(item) for item in value]
    if isinstance(value, tuple):
        return [to_plain(item) for item in value]
    if isinstance(value, set):
        return [to_plain(item) for item in value]
    return value


def decode_item(raw: dict[str, Any]) -> AttributeDict:
    return to_plain(deserialize_item(raw))


def client_or_default(client):
    return client if client is not None else dynamo_core.get_dynamodb_client()


def is_conditional_failure(exc: ClientError) -> bool:
    return exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"


def get_raw_item(client, *, table: str, key: dict[str, Any]) -> AttributeDict | None:
    response = client.get_item(
        TableName=table,
        Key=serialize_item(key),
        ConsistentRead=True,
    )
    raw = response.get("Item")
    if raw is None:
        return None
    return decode_item(raw)


def put_item(client, table: str, item: dict[str, Any], **kwargs: Any) -> None:
    client.put_item(TableName=table, Item=serialize(item), **kwargs)


def query_prefix(
    client,
    *,
    table: str,
    pk: str,
    sk_prefix: str,
    extra_condition: str | None = None,
    expression_values: dict[str, Any] | None = None,
) -> list[AttributeDict]:
    values: dict[str, Any] = {
        ":pk": {"S": pk},
        ":prefix": {"S": sk_prefix},
    }
    expression = "pk = :pk AND begins_with(sk, :prefix)"
    if extra_condition:
        expression = f"{expression} AND {extra_condition}"
    if expression_values:
        values.update(expression_values)
    raw_items = dynamo_core.query_all(
        client,
        TableName=table,
        KeyConditionExpression=expression,
        ExpressionAttributeValues=values,
    )
    return [decode_item(raw) for raw in raw_items]


def get_event_version(client, event_id: str) -> int | None:
    item = get_raw_item(
        client,
        table=settings.events_table,
        key={"pk": event_pk(event_id), "sk": event_meta_sk()},
    )
    if item is None:
        return None
    version = item.get("version")
    return int(version) if version is not None else None


def bump_event_version(
    client,
    event_id: str,
    *,
    expected_version: int | None = None,
) -> int:
    """Increment the event version atomically and return the new version."""
    values: dict[str, Any] = {":one": 1, ":now": utc_now()}
    condition = "attribute_exists(pk) AND attribute_exists(sk)"
    if expected_version is not None:
        condition = f"{condition} AND #version = :expected"
        values[":expected"] = expected_version
    response = client.update_item(
        TableName=settings.events_table,
        Key=serialize({"pk": event_pk(event_id), "sk": event_meta_sk()}),
        UpdateExpression="SET #version = #version + :one, updated_at = :now",
        ConditionExpression=condition,
        ExpressionAttributeNames={"#version": "version"},
        ExpressionAttributeValues=serialize(values),
        ReturnValues="ALL_NEW",
    )
    return int(response["Attributes"]["version"]["N"])
