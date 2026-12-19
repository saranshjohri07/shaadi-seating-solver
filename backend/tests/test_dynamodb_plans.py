from app.core.dynamodb import (
    deserialize_item,
    event_pk,
    plan_assignment_sk,
    plan_meta_sk,
)
from app.repositories import dynamodb_plans_repository as plans


def test_chunk_assignments_by_utf8_size():
    assignments = [
        {"guest_id": "g1", "table_id": "t1", "locked": False},
        {"guest_id": "g2", "table_id": "t1", "locked": False},
        {"guest_id": "ગ3", "table_id": "t2", "locked": True},
        {"guest_id": "g4", "table_id": "t2", "locked": False},
    ]
    single = len(
        b'[{"guest_id":"g1","table_id":"t1","locked":false}]'
    )
    chunks = plans.chunk_assignments(assignments, max_bytes=single + 1)
    assert len(chunks) >= 2
    assert [a["guest_id"] for chunk in chunks for a in chunk] == [
        "g1",
        "g2",
        "ગ3",
        "g4",
    ]
    for chunk in chunks:
        assert len(plans._json_bytes(chunk)) <= single + 1


def test_stage_plan_writes_writing_meta_and_one_based_chunks(dynamo_client):
    from app.core.config import settings

    meta = plans.stage_plan(
        dynamo_client,
        event_id="e1",
        plan_id="p1",
        input_version=2,
        solver_status="OPTIMAL",
        preference_score=88.5,
        validation_report={"valid": True, "violations": []},
        input_snapshot={"event_id": "e1", "event_version": 2},
        assignments=[
            {"guest_id": f"g{i}", "table_id": "t1", "locked": False}
            for i in range(5)
        ],
        chunk_size_bytes=100,
    )
    assert meta["publication_state"] == "WRITING"
    assert meta["status"] == "draft"
    assert meta["chunk_count"] >= 2

    raw_meta = deserialize_item(
        dynamo_client.get_item(
            TableName=settings.plans_table,
            Key={
                "pk": {"S": event_pk("e1")},
                "sk": {"S": plan_meta_sk("p1")},
            },
        )["Item"]
    )
    assert raw_meta["publication_state"] == "WRITING"
    assert raw_meta["status"] == "draft"

    first_chunk = deserialize_item(
        dynamo_client.get_item(
            TableName=settings.plans_table,
            Key={
                "pk": {"S": event_pk("e1")},
                "sk": {"S": plan_assignment_sk("p1", 1)},
            },
        )["Item"]
    )
    assert raw_meta["sk"] == "PLANMETA#p1"
    assert first_chunk["sk"] == "PLANASSIGN#p1#000001"
    assert first_chunk["chunk_number"] == 1

    stored = plans.get_plan(dynamo_client, "e1", "p1")
    assert stored["publication_state"] == "WRITING"
    assert [a["guest_id"] for a in stored["assignments"]] == [
        "g0",
        "g1",
        "g2",
        "g3",
        "g4",
    ]
    assert plans.list_plans(dynamo_client, "e1")[0]["plan_id"] == "p1"
