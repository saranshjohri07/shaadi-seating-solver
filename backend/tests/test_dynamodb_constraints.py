from app.core.config import settings
from app.core.dynamodb import (
    constraint_sk,
    deserialize_item,
    event_meta_sk,
    event_pk,
    serialize_item,
)
from app.repositories import dynamodb_constraints_repository as constraints


def _seed_event(client, event_id, version=1):
    client.put_item(
        TableName=settings.events_table,
        Item=serialize_item(
            {"pk": event_pk(event_id), "sk": event_meta_sk(), "version": version}
        ),
    )


def test_constraint_crud_uses_revision_keys(dynamo_client):
    _seed_event(dynamo_client, "e1", 1)
    created = constraints.create_constraint(
        dynamo_client,
        "e1",
        {
            "type": "together",
            "guest_ids": ["g1", "g2"],
            "priority": "mandatory",
            "weight": 1,
        },
        constraint_id="c1",
    )
    assert created["constraint_id"] == "c1"

    raw = deserialize_item(
        dynamo_client.get_item(
            TableName=settings.constraints_table,
            Key={
                "pk": {"S": event_pk("e1")},
                "sk": {"S": constraint_sk(1, "c1")},
            },
        )["Item"]
    )
    assert raw["sk"] == "RULESET#1#CONSTRAINT#c1"
    assert raw["type"] == "together"

    updated = constraints.update_constraint(
        dynamo_client,
        "e1",
        "c1",
        {
            "type": "together",
            "guest_ids": ["g1", "g2"],
            "priority": "preferred",
            "weight": 5,
        },
    )
    assert updated["priority"] == "preferred"
    assert updated["weight"] == 5
    assert [c["constraint_id"] for c in constraints.list_constraints(dynamo_client, "e1")] == ["c1"]
    assert constraints.delete_constraint(dynamo_client, "e1", "c1") == 1
    assert constraints.list_constraints(dynamo_client, "e1") == []


def test_replace_constraints_bumps_event_version_and_keeps_ids(dynamo_client):
    _seed_event(dynamo_client, "e1", 1)
    saved = constraints.replace_constraints(
        dynamo_client,
        "e1",
        [
            {
                "type": "together",
                "guest_ids": ["g1", "g2"],
                "priority": "mandatory",
                "weight": 1,
            },
            {
                "type": "separate",
                "guest_ids": ["g1", "g3"],
                "priority": "preferred",
                "weight": 2,
            },
        ],
    )
    assert len(saved) == 2
    assert all(item["revision"] == 2 for item in saved)

    raw_event = deserialize_item(
        dynamo_client.get_item(
            TableName=settings.events_table,
            Key={
                "pk": {"S": event_pk("e1")},
                "sk": {"S": event_meta_sk()},
            },
        )["Item"]
    )
    assert raw_event["version"] == 2

    first_id = saved[0]["constraint_id"]
    second_id = saved[1]["constraint_id"]
    unchanged = constraints.replace_constraints(
        dynamo_client,
        "e1",
        [
            {
                "constraint_id": first_id,
                "type": "together",
                "guest_ids": ["g1", "g2"],
                "priority": "mandatory",
                "weight": 1,
            },
            {
                "constraint_id": second_id,
                "type": "separate",
                "guest_ids": ["g1", "g3"],
                "priority": "preferred",
                "weight": 2,
            },
        ],
    )
    assert [item["constraint_id"] for item in unchanged] == [first_id, second_id]
    assert all(item["revision"] == 2 for item in unchanged)

    replaced = constraints.replace_constraints(
        dynamo_client,
        "e1",
        [
            {
                "constraint_id": first_id,
                "type": "together",
                "guest_ids": ["g1", "g2"],
                "priority": "mandatory",
                "weight": 1,
            }
        ],
    )
    assert [item["constraint_id"] for item in replaced] == [first_id]
    assert replaced[0]["revision"] == 3
    current = constraints.list_constraints(dynamo_client, "e1")
    assert [item["constraint_id"] for item in current] == [first_id]
