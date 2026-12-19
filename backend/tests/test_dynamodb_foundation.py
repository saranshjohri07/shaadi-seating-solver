from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.dynamodb import (
    constraint_sk,
    deserialize_item,
    event_meta_sk,
    event_pk,
    family_sk,
    guest_sk,
    job_sk,
    plan_assignment_sk,
    plan_meta_sk,
    serialize_item,
    snapshot_meta_sk,
    snapshot_part_sk,
    venue_table_sk,
)


def test_dynamodb_configuration_defaults_and_validation(monkeypatch):
    config = Settings(_env_file=None, persistence_backend="dynamodb")
    assert config.persistence_backend == "dynamodb"
    assert config.events_table == "shaadi-events"
    assert config.constraints_table == "shaadi-constraints"
    assert config.jobs_table == "shaadi-jobs"
    assert config.plans_table == "shaadi-plans"
    assert config.snapshots_table == "shaadi-snapshots"

    default = Settings(_env_file=None)
    assert default.persistence_backend == "sqlite"

    with pytest.raises(ValidationError):
        Settings(_env_file=None, persistence_backend="invalid")


def test_key_contract():
    assert event_pk("e1") == "EVENT#e1"
    assert event_meta_sk() == "META"
    assert family_sk(1, "f1") == "PEOPLE#1#FAMILY#f1"
    assert guest_sk(1, "g1") == "PEOPLE#1#GUEST#g1"
    assert venue_table_sk(1, "t1") == "VENUE#1#TABLE#t1"
    assert constraint_sk(1, "c1") == "RULESET#1#CONSTRAINT#c1"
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
        "nested": {"count": 4},
    }
    result = deserialize_item(serialize_item(data))
    assert result["pk"] == "EVENT#e1"
    assert result["enabled"] is True
    assert result["score"] == Decimal("1.25")
    assert result["nested"]["count"] == Decimal(4)
