import json
from pathlib import Path

from app.core.config import settings
from app.core.dynamodb import event_meta_sk, event_pk, serialize_item
from app.repositories import dynamodb_jobs_repository as jobs
from app.repositories import dynamodb_plans_repository as plans
from app.repositories import dynamodb_snapshots_repository as snapshots
from app.solver_lambda_handler import lambda_handler

FIXTURE = Path(__file__).parent / "fixtures" / "small_wedding.json"


def _seed_event(client, event_id, version=1):
    client.put_item(
        TableName=settings.events_table,
        Item=serialize_item(
            {"pk": event_pk(event_id), "sk": event_meta_sk(), "version": version}
        ),
    )


def test_solver_handler_flow_and_idempotent_reentry(dynamo_client):
    snapshot = json.loads(FIXTURE.read_text(encoding="utf-8"))
    _seed_event(dynamo_client, "W001", 1)
    job = jobs.create_job(
        dynamo_client,
        event_id="W001",
        input_version=1,
        mode="generate",
        request_payload={"request": {"mode": "generate"}, "input_snapshot": snapshot},
        job_id="j1",
    )

    result = lambda_handler({"job_id": "j1", "event_id": "W001"}, None)
    assert result["job_id"] == "j1"
    assert result["status"] == "completed"
    assert result["plan_id"] == job["reserved_plan_id"]

    plan = plans.get_plan(dynamo_client, "W001", result["plan_id"])
    assert plan["publication_state"] == "READY"
    assert len(plan["assignments"]) == 4

    again = lambda_handler({"job_id": "j1", "event_id": "W001"}, None)
    assert again == result
    assert len(plans.list_plans(dynamo_client, "W001")) == 1


def test_solver_handler_loads_snapshot_table(dynamo_client):
    snapshot = json.loads(FIXTURE.read_text(encoding="utf-8"))
    _seed_event(dynamo_client, "W001", 1)
    snapshots.save_snapshot(
        dynamo_client,
        event_id="W001",
        snapshot=snapshot,
        snapshot_id="s1",
        input_version=1,
        chunk_size_bytes=250,
    )
    jobs.create_job(
        dynamo_client,
        event_id="W001",
        input_version=1,
        request_payload={"request": {"mode": "generate"}},
        job_id="j2",
        snapshot_id="s1",
    )
    result = lambda_handler({"job_id": "j2", "event_id": "W001"}, None)
    assert result["status"] == "completed"
    assert result["plan_id"]
