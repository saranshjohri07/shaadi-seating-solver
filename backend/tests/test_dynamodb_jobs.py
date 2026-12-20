import pytest

from app.core.dynamodb import deserialize_item, event_pk, job_sk
from app.repositories import dynamodb_jobs_repository as jobs


def _raw_job(client, event_id, job_id, table):
    response = client.get_item(
        TableName=table,
        Key={"pk": {"S": event_pk(event_id)}, "sk": {"S": job_sk(job_id)}},
    )
    return deserialize_item(response["Item"])


def test_create_job_and_reserved_plan_id(dynamo_client):
    from app.core.config import settings

    job = jobs.create_job(
        dynamo_client,
        event_id="e1",
        input_version=3,
        mode="generate",
        request_payload={"request": {"mode": "generate"}, "result": None},
        job_id="j1",
    )
    assert job["status"] == "queued"
    assert job["reserved_plan_id"]
    raw = _raw_job(dynamo_client, "e1", "j1", settings.jobs_table)
    assert raw["pk"] == "EVENT#e1"
    assert raw["sk"] == "JOB#j1"
    assert raw["status"] == "queued"

    same = jobs.reserve_plan_id(
        dynamo_client, "e1", "j1", plan_id="another-plan"
    )
    assert same == job["reserved_plan_id"]

    other = jobs.create_job(
        dynamo_client,
        event_id="e1",
        input_version=3,
        mode="reflow",
        request_payload={},
        job_id="j2",
    )
    assert other["reserved_plan_id"] != job["reserved_plan_id"]


def test_conditional_transitions(dynamo_client):
    jobs.create_job(
        dynamo_client,
        event_id="e1",
        input_version=1,
        request_payload={},
        job_id="j-run",
    )
    assert jobs.mark_job_running(dynamo_client, "e1", "j-run")["status"] == "running"
    assert jobs.mark_job_running(dynamo_client, "e1", "j-run") is None

    completed = jobs.mark_job_completed(
        dynamo_client, "e1", "j-run", plan_id="p1", result={"solver_status": "OPTIMAL"}
    )
    assert completed["status"] == "completed"
    assert completed["plan_id"] == "p1"
    assert jobs.mark_job_failed(dynamo_client, "e1", "j-run", "late") is None
    assert jobs.mark_job_stale(dynamo_client, "e1", "j-run") is None

    jobs.create_job(
        dynamo_client, event_id="e1", input_version=1, request_payload={}, job_id="j-fail"
    )
    failed = jobs.mark_job_failed(dynamo_client, "e1", "j-fail", "boom")
    assert failed["status"] == "failed"
    assert failed["error"] == "boom"
    assert jobs.mark_job_running(dynamo_client, "e1", "j-fail") is None

    jobs.create_job(
        dynamo_client, event_id="e1", input_version=1, request_payload={}, job_id="j-stale"
    )
    assert jobs.mark_job_running(dynamo_client, "e1", "j-stale")
    stale = jobs.mark_job_stale(dynamo_client, "e1", "j-stale")
    assert stale["status"] == "stale"
    assert jobs.mark_job_failed(dynamo_client, "e1", "j-stale", "too late") is None

    jobs.create_job(
        dynamo_client, event_id="e1", input_version=1, request_payload={}, job_id="j2"
    )
    assert jobs.get_job(dynamo_client, "e1", "j2")["status"] == "queued"
    assert jobs.get_job_by_id(dynamo_client, "j2", event_id="e1")["job_id"] == "j2"


def test_get_job_by_id_requires_event_id_and_uses_get_item(
    dynamo_client, monkeypatch
):
    jobs.create_job(
        dynamo_client, event_id="e1", input_version=1, request_payload={}, job_id="j3"
    )

    def fail_scan(*args, **kwargs):
        raise AssertionError("scan must not be used")

    monkeypatch.setattr(dynamo_client, "scan", fail_scan)

    assert jobs.get_job_by_id(dynamo_client, "j3", event_id="e1")["job_id"] == "j3"
    assert jobs.get_job_by_id(dynamo_client, "j3", event_id="other") is None
    with pytest.raises(ValueError, match="event_id is required"):
        jobs.get_job_by_id(dynamo_client, "j3")
