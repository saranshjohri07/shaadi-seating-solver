"""Event-scoped DynamoDB application repository using immutable revisions."""

from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from botocore.exceptions import ClientError

from app.core.config import settings
from app.core.dynamodb import (
    batch_write_all,
    constraint_sk,
    deserialize_item,
    event_pk,
    family_sk,
    get_dynamodb_client,
    guest_sk,
    query_all,
    serialize_item,
    to_json_compatible,
    venue_table_sk,
)
from app.core.exceptions import DomainError
from app.schemas.constraint import Constraint
from app.schemas.event import WeddingEvent
from app.schemas.guest import FamilyGroup, Guest
from app.schemas.venue import VenueTable

REVISION_FIELDS = ("people_revision", "venue_revision", "ruleset_revision")


def decode(item: dict[str, Any]) -> dict[str, Any]:
    return to_json_compatible(deserialize_item(item))


@dataclass
class EventData:
    meta: dict[str, Any]
    families: list[FamilyGroup]
    guests: list[Guest]
    tables: list[VenueTable]
    constraints: list[Constraint]

    @property
    def event(self) -> WeddingEvent:
        return WeddingEvent.model_validate(self.meta)


class ApplicationRepository:
    def __init__(self, client: Any = None):
        self.client = client if client is not None else get_dynamodb_client()

    def get_meta(self, event_id: str) -> dict[str, Any]:
        response = self.client.get_item(
            TableName=settings.events_table,
            Key=serialize_item({"pk": event_pk(event_id), "sk": "META"}),
            ConsistentRead=True,
        )
        if not response.get("Item"):
            raise DomainError("Event not found", 404)
        return decode(response["Item"])

    def list_events(self) -> list[WeddingEvent]:
        request = {
            "TableName": settings.events_table,
            "FilterExpression": "#sk = :meta",
            "ExpressionAttributeNames": {"#sk": "sk"},
            "ExpressionAttributeValues": serialize_item({":meta": "META"}),
            "ConsistentRead": True,
        }
        result = []
        while True:
            page = self.client.scan(**request)
            result.extend(
                WeddingEvent.model_validate(decode(item))
                for item in page.get("Items", [])
            )
            if not page.get("LastEvaluatedKey"):
                return result
            request["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def create_event(self, event: WeddingEvent) -> WeddingEvent:
        item = {
            **event.model_dump(mode="json"),
            "pk": event_pk(event.event_id),
            "sk": "META",
            **{field: str(uuid4()) for field in REVISION_FIELDS},
        }
        self.client.put_item(
            TableName=settings.events_table,
            Item=serialize_item(item),
            ConditionExpression="attribute_not_exists(pk)",
        )
        return event

    def _query(self, table: str, event_id: str, prefix: str) -> list[dict[str, Any]]:
        items = query_all(
            self.client,
            TableName=table,
            KeyConditionExpression="#pk = :pk AND begins_with(#sk, :prefix)",
            ExpressionAttributeNames={"#pk": "pk", "#sk": "sk"},
            ExpressionAttributeValues=serialize_item({
                ":pk": event_pk(event_id),
                ":prefix": prefix,
            }),
        )
        return [decode(item) for item in items]

    def read_current(
        self,
        event_id: str,
        *,
        people: bool = False,
        venue: bool = False,
        rules: bool = False,
    ) -> EventData:
        """Read one coherent set of active revisions; retry on pointer changes."""
        for _ in range(3):
            meta = self.get_meta(event_id)
            families = []
            guests = []
            tables = []
            constraints = []
            if people:
                prefix = f"PEOPLE#{meta['people_revision']}#"
                families = [
                    FamilyGroup.model_validate(item)
                    for item in self._query(
                        settings.events_table, event_id, prefix + "FAMILY#"
                    )
                ]
                guests = [
                    Guest.model_validate(item)
                    for item in self._query(
                        settings.events_table, event_id, prefix + "GUEST#"
                    )
                ]
            if venue:
                tables = [
                    VenueTable.model_validate(item)
                    for item in self._query(
                        settings.events_table,
                        event_id,
                        f"VENUE#{meta['venue_revision']}#TABLE#",
                    )
                ]
            if rules:
                constraints = [
                    Constraint.model_validate(item)
                    for item in self._query(
                        settings.constraints_table,
                        event_id,
                        f"RULESET#{meta['ruleset_revision']}#CONSTRAINT#",
                    )
                ]
            if meta == self.get_meta(event_id):
                return EventData(meta, families, guests, tables, constraints)
        raise DomainError("Event changed concurrently; retry the request", 409)

    def update_meta(
        self, meta: dict[str, Any], changes: dict[str, Any]
    ) -> dict[str, Any]:
        """Compare and swap version/revision pointers without overwriting other fields."""
        if not changes:
            return meta
        expected_fields = ("version", *REVISION_FIELDS)
        names = {f"#e{i}": field for i, field in enumerate(expected_fields)}
        values = {f":e{i}": meta[field] for i, field in enumerate(expected_fields)}
        conditions = [f"#e{i} = :e{i}" for i in range(len(expected_fields))]
        updates = []
        for i, (field, value) in enumerate(changes.items()):
            names[f"#u{i}"] = field
            values[f":u{i}"] = value
            updates.append(f"#u{i} = :u{i}")
        try:
            result = self.client.update_item(
                TableName=settings.events_table,
                Key=serialize_item({"pk": meta["pk"], "sk": "META"}),
                ConditionExpression=" AND ".join(conditions),
                UpdateExpression="SET " + ", ".join(updates),
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=serialize_item(values),
                ReturnValues="ALL_NEW",
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise DomainError("Event changed concurrently; retry the request", 409) from exc
            raise
        return decode(result["Attributes"])

    def _stage(self, data: list[dict[str, Any]]) -> None:
        batch_write_all(
            self.client,
            {settings.events_table: [
                {"PutRequest": {"Item": serialize_item(item)}} for item in data
            ]},
        )

    def publish_people(
        self, current: EventData, *, bump_version: bool
    ) -> int:
        revision = str(uuid4())
        event_id = current.meta["event_id"]
        pk = event_pk(event_id)
        rows = [
            {
                **item.model_dump(mode="json"),
                "pk": pk,
                "sk": family_sk(revision, item.family_group_id),
            }
            for item in current.families
        ]
        rows.extend({
            **item.model_dump(mode="json"),
            "pk": pk,
            "sk": guest_sk(revision, item.guest_id),
        } for item in current.guests)
        self._stage(rows)
        meta = self.update_meta(
            current.meta,
            {
                "people_revision": revision,
                "version": current.meta["version"] + int(bump_version),
            },
        )
        return meta["version"]

    def publish_venue(
        self, current: EventData, tables: list[VenueTable], *, bump_version: bool
    ) -> int:
        revision = str(uuid4())
        self._stage([
            {
                **item.model_dump(mode="json"),
                "pk": event_pk(current.meta["event_id"]),
                "sk": venue_table_sk(revision, item.table_id),
            }
            for item in tables
        ])
        meta = self.update_meta(
            current.meta,
            {
                "venue_revision": revision,
                "version": current.meta["version"] + int(bump_version),
            },
        )
        return meta["version"]


    def publish_rules(self, current: EventData, rules: list[Constraint]) -> int:
        revision = str(uuid4())
        event_id = current.meta["event_id"]
        rows = [
            {"PutRequest": {"Item": serialize_item({
                **rule.model_dump(mode="json"),
                "pk": event_pk(event_id),
                "sk": constraint_sk(revision, rule.constraint_id),
            })}}
            for rule in rules
        ]
        if rows:
            batch_write_all(self.client, {settings.constraints_table: rows})
        meta = self.update_meta(current.meta, {
            "ruleset_revision": revision,
            "version": current.meta["version"] + 1,
        })
        return meta["version"]
