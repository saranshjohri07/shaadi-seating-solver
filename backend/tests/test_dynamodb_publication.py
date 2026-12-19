from app.core.config import settings
from app.core.dynamodb import event_meta_sk, event_pk, serialize_item
from app.repositories import dynamodb_jobs_repository as jobs
from app.repositories import dynamodb_plans_repository as plans
from app.repositories import dynamodb_publication_repository as publication


def _seed_event_version(client, event_id, version):
    client.put_item(
        TableName=settings.events_table,
        Item=serialize_item(
            {"pk": event_pk(event_id), "sk": event_meta_sk(), "version": version}
        ),
    )


def _stage(client, event_id, job_id, input_version):
    job = jobs.create_job(
        client,
        event_id=event_id,
        input_version=input_version,
        request_payload={},
        job_id=job_id,
    )
    assert jobs.mark_job_running(client, event_id, job_id)
    plans.stage_plan(
        client,
        event_id=event_id,
        plan_id=job["reserved_plan_id"],
        input_version=input_version,
        solver_status="OPTIMAL",
        preference_score=90.0,
        validation_report={"valid": True, "violations": []},
        input_snapshot={"event_id": event_id},
        assignments=[{"guest_id": "g1", "table_id": "t1", "locked": False}],
    )
    return job["reserved_plan_id"]


def test_publication_transaction_completes_plan_and_job(dynamo_client):
    _seed_event_version(dynamo_client, "e1", 2)
    plan_id = _stage(dynamo_client, "e1", "j1", 2)

    result = publication.publish_plan(
        dynamo_client,
        event_id="e1",
        job_id="j1",
        plan_id=plan_id,
        input_version=2,
        result={"solver_status": "OPTIMAL", "preference_score": 90.0},
    )
    assert result["status"] == "completed"
    assert result == "completed"
    plan = plans.get_plan(dynamo_client, "e1", plan_id)
    assert plan["publication_state"] == "READY"
    assert plan["status"] == "draft"
    job = jobs.get_job(dynamo_client, "e1", "j1")
    assert job["status"] == "completed"
    assert job["plan_id"] == plan_id


def test_publication_is_stale_when_event_version_changed(dynamo_client):
    _seed_event_version(dynamo_client, "e1", 2)
    plan_id = _stage(dynamo_client, "e1", "j1", 2)
    _seed_event_version(dynamo_client, "e1", 3)

    result = publication.publish_plan(
        dynamo_client,
        event_id="e1",
        job_id="j1",
        plan_id=plan_id,
        input_version=2,
    )
    assert result["status"] == "stale"
    assert result["stale"] is True
    assert result["cancellation_reasons"][0]["Code"] in (
        "ConditionalCheckFailed",
        "ConditionalCheckFailedException",
    )
    assert plans.get_plan_meta(dynamo_client, "e1", plan_id)["publication_state"] == "WRITING"
    job = jobs.get_job(dynamo_client, "e1", "j1")
    assert job["status"] == "stale"
    assert job["plan_id"] is None
