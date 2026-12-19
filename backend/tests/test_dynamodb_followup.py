import json
from decimal import Decimal
from unittest.mock import Mock

import pytest

from app.core.config import Settings
from app.core.dynamodb import (
    create_test_tables,
    plan_assignment_sk,
    snapshot_part_sk,
    to_json_compatible,
)


def test_json_numeric_conversion():
    result = to_json_compatible({
        "version": Decimal(7),
        "score": Decimal("91.25"),
        "nested": [Decimal("2.00"), True, None],
    })

    assert type(result["version"]) is int
    assert type(result["score"]) is float
    assert result == {
        "version": 7,
        "score": 91.25,
        "nested": [2, True, None],
    }
    json.dumps(result)


def test_nonfinite_decimal_rejected():
    with pytest.raises(ValueError):
        to_json_compatible(Decimal("NaN"))


def test_one_based_keys():
    assert plan_assignment_sk("P1", 1) == "PLANASSIGN#P1#000001"
    assert snapshot_part_sk("S1", 1) == "SNAPSHOT#S1#PART#000001"


@pytest.mark.parametrize("number", [0, -1, 1000000])
def test_invalid_part_number(number):
    with pytest.raises(ValueError):
        snapshot_part_sk("S1", number)

    with pytest.raises(ValueError):
        plan_assignment_sk("P1", number)


def test_shared_table_schema():
    client = Mock()

    config = Settings(
        _env_file=None,
        events_table="test-events",
        constraints_table="test-constraints",
        jobs_table="test-jobs",
        plans_table="test-plans",
        snapshots_table="test-snapshots",
    )

    create_test_tables(client, config)

    calls = client.create_table.call_args_list

    assert len(calls) == 5

    assert [call.kwargs["TableName"] for call in calls] == [
        "test-events",
        "test-constraints",
        "test-jobs",
        "test-plans",
        "test-snapshots",
    ]

    for call in calls:
        assert call.kwargs["BillingMode"] == "PAY_PER_REQUEST"
        assert call.kwargs["KeySchema"] == [
            {"AttributeName": "pk", "KeyType": "HASH"},
            {"AttributeName": "sk", "KeyType": "RANGE"},
        ]
        assert call.kwargs["AttributeDefinitions"] == [
            {"AttributeName": "pk", "AttributeType": "S"},
            {"AttributeName": "sk", "AttributeType": "S"},
        ]
