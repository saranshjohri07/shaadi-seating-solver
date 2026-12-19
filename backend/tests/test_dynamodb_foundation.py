from decimal import Decimal
from unittest.mock import Mock

import pytest

from app.core.config import Settings
from app.core.dynamodb import (
    batch_write_all,
    constraint_sk,
    deserialize_item,
    event_meta_sk,
    event_pk,
    family_sk,
    guest_sk,
    job_sk,
    plan_assignment_sk,
    plan_meta_sk,
    query_all,
    serialize_item,
    snapshot_meta_sk,
    snapshot_part_sk,
    transact_write,
    venue_table_sk,
)


def test_configuration():
    config = Settings(_env_file=None, persistence_backend="sqlite")

    assert config.persistence_backend == "sqlite"
    assert config.events_table == "shaadi-events"
    assert config.constraints_table == "shaadi-constraints"
    assert config.jobs_table == "shaadi-jobs"
    assert config.plans_table == "shaadi-plans"
    assert config.snapshots_table == "shaadi-snapshots"

    with pytest.raises(ValueError):
        Settings(_env_file=None, persistence_backend="invalid")


def test_key_contract():
    assert event_pk("e1") == "EVENT#e1"
    assert event_meta_sk() == "META"
    assert family_sk("r1", "f1") == "PEOPLE#r1#FAMILY#f1"
    assert guest_sk("r1", "g1") == "PEOPLE#r1#GUEST#g1"
    assert venue_table_sk("r1", "t1") == "VENUE#r1#TABLE#t1"
    assert constraint_sk("r1", "c1") == "RULESET#r1#CONSTRAINT#c1"
    assert job_sk("j1") == "JOB#j1"
    assert plan_meta_sk("p1") == "PLANMETA#p1"
    assert plan_assignment_sk("p1", 2) == "PLANASSIGN#p1#000002"
    assert snapshot_meta_sk("s1") == "SNAPSHOT#s1#META"
    assert snapshot_part_sk("s1", 3) == "SNAPSHOT#s1#PART#000003"


def test_serialization_round_trip():
    data = {
        "pk": "EVENT#e1",
        "enabled": True,
        "score": 1.25,
        "nested": [{"count": 4, "value": None}],
    }

    result = deserialize_item(serialize_item(data))

    assert result["pk"] == data["pk"]
    assert result["enabled"] is True
    assert result["score"] == Decimal("1.25")
    assert result["nested"] == data["nested"]


def test_paginated_query():
    client = Mock()
    last_key = serialize_item({"pk": "EVENT#e1", "sk": "META"})
    first = serialize_item({"sk": "FIRST"})
    second = serialize_item({"sk": "SECOND"})

    client.query.side_effect = [
        {"Items": [first], "LastEvaluatedKey": last_key},
        {"Items": [second]},
    ]

    result = query_all(
        client,
        TableName="test-table",
        KeyConditionExpression="pk = :pk",
        ExpressionAttributeValues={":pk": {"S": "EVENT#e1"}},
    )

    assert result == [first, second]
    assert client.query.call_count == 2
    assert client.query.call_args_list[0].kwargs["ConsistentRead"] is True
    assert client.query.call_args_list[1].kwargs[
        "ExclusiveStartKey"
    ] == last_key


def test_batch_chunking():
    client = Mock()
    client.batch_write_item.return_value = {"UnprocessedItems": {}}

    requests = [
        {"PutRequest": {"Item": serialize_item({"id": str(i)})}}
        for i in range(53)
    ]

    batch_write_all(client, {"test-table": requests})

    lengths = [
        len(call.kwargs["RequestItems"]["test-table"])
        for call in client.batch_write_item.call_args_list
    ]

    assert lengths == [25, 25, 3]


def test_batch_retries_unprocessed_items():
    client = Mock()
    request = {"PutRequest": {"Item": {"id": {"S": "1"}}}}

    client.batch_write_item.side_effect = [
        {"UnprocessedItems": {"test-table": [request]}},
        {"UnprocessedItems": {}},
    ]

    batch_write_all(
        client,
        {"test-table": [request]},
        base_delay=0,
    )

    assert client.batch_write_item.call_count == 2


def test_batch_retry_exhaustion():
    client = Mock()
    request = {"PutRequest": {"Item": {"id": {"S": "1"}}}}

    client.batch_write_item.return_value = {
        "UnprocessedItems": {"test-table": [request]}
    }

    with pytest.raises(RuntimeError, match="batch incomplete"):
        batch_write_all(
            client,
            {"test-table": [request]},
            max_attempts=2,
            base_delay=0,
        )

    assert client.batch_write_item.call_count == 2


def test_transaction_forwarding():
    client = Mock()
    client.transact_write_items.return_value = {"Response": "OK"}
    operations = [{"ConditionCheck": {"TableName": "test-table"}}]

    result = transact_write(
        client,
        operations,
        client_request_token="test-token",
    )

    assert result == {"Response": "OK"}

    client.transact_write_items.assert_called_once_with(
        TransactItems=operations,
        ClientRequestToken="test-token",
    )

    with pytest.raises(ValueError):
        transact_write(client, [])
