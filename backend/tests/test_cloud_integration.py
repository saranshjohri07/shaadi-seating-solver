"""J4 API through DynamoDB, with the deployed solver entrypoint and a workflow fake."""

import json

import pytest
from botocore.exceptions import ClientError, ReadTimeoutError
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.dynamodb import event_pk, serialize_item, snapshot_part_sk
from app.repositories import dynamodb_jobs_repository as jobs
from app.repositories import dynamodb_plans_repository as plans
from app.services import dynamodb_seating_service as cloud
from app.services.dynamodb_snapshot_service import load_snapshot
from app.solver_lambda_handler import lambda_handler

ARN = "arn:aws:states:us-east-1:123456789012:stateMachine:shaadi-solver-workflow"


class Workflow:
    """Exercise the real worker separately from StartExecution acknowledgement."""

    def __init__(self):
        self.inputs = {}
        self.starts = []
        self.lose_ack = False

    def start_execution(self, *, stateMachineArn, name, input):
        assert stateMachineArn == ARN
        data = json.loads(input)
        assert set(data) == {"event_id", "job_id", "snapshot_id", "input_version"}
        assert name == data["job_id"]
        execution = ARN.replace(":stateMachine:", ":execution:") + ":" + name
        assert execution not in self.inputs
        self.inputs[execution] = input
        self.starts.append(data)
        if self.lose_ack:
            raise ReadTimeoutError(endpoint_url="https://states.example.invalid")
        return {"executionArn": execution}

    def describe_execution(self, *, executionArn):
        if executionArn not in self.inputs:
            raise ClientError({"Error": {"Code": "ExecutionDoesNotExist"}}, "DescribeExecution")
        return {"input": self.inputs[executionArn], "status": "RUNNING"}


@pytest.fixture
def api(dynamo_client, monkeypatch):
    from app.main import app
    monkeypatch.setattr(settings, "persistence_backend", "dynamodb")
    monkeypatch.setattr(settings, "state_machine_arn", ARN)
    workflow = Workflow()
    monkeypatch.setattr(cloud, "_workflow_client", lambda: workflow)
    with TestClient(app) as client:
        yield client, workflow


def _create(api):
    event = api.post("/api/events", json={"name": "Synthetic wedding", "expected_guests": 4})
    assert event.status_code == 201, event.text
    event_id = event.json()["event_id"]
    base = f"/api/events/{event_id}"
    guests = []
    for index in range(4):
        response = api.post(base + "/guests", json={
            "name": f"Synthetic Guest {index}", "rsvp_status": "confirmed",
        })
        assert response.status_code == 201, response.text
        guests.append(response.json()["guest_id"])
    response = api.put(base + "/venue", json=[
        {"name": "A", "capacity": 4}, {"name": "B", "capacity": 4}
    ])
    assert response.status_code == 200, response.text
    tables = [row["table_id"] for row in response.json()]
    return event_id, base, guests, tables


def _submit(api, base, **payload):
    version = api.get(base).json()["version"]
    response = api.post(base + "/optimization-jobs", json={
        "event_version": version, **payload,
    })
    assert response.status_code == 202, response.text
    return response.json()


def test_full_cloud_api_lifecycle(api):
    client, workflow = api
    event_id, base, guest_ids, table_ids = _create(client)
    version = client.get(base).json()["version"]
    assert client.get(base + "/constraints").json() == []
    response = client.put(base + "/constraints", json=[{
        "type": "separate", "priority": "mandatory", "guest_ids": guest_ids[:2],
    }])
    assert response.status_code == 200, response.text
    rules = response.json()
    assert client.get(base).json()["version"] == version + 1
    assert client.put(base + "/constraints", json=rules).status_code == 200
    assert client.get(base).json()["version"] == version + 1
    assert client.get(base + "/constraints").json() == rules
    version += 1

    assert client.post(base + "/validate", json={"event_version": version}).json()["ready"]
    assert client.post(base + "/optimization-jobs", json={
        "event_version": version - 1,
    }).status_code == 409
    queued = _submit(client, base)
    assert queued["status"] == "queued"
    data = workflow.starts[-1]
    assert data["job_id"] == queued["job_id"]
    assert data["input_version"] == version
    snapshot = load_snapshot(event_id, data["snapshot_id"])
    assert len(snapshot.guests) == 4
    assert snapshot.constraints[0].constraint_id == rules[0]["constraint_id"]
    assert client.get(base + "/plans").json() == []

    result = lambda_handler(data)
    assert result["status"] == "completed", result
    plan_id = result["plan_id"]
    assert lambda_handler(data) == result
    status = client.get(base + "/optimization-jobs/" + queued["job_id"]).json()
    assert status["status"] == "completed"
    assert status["plan_id"] == plan_id
    assert status["solver_status"] in ("OPTIMAL", "FEASIBLE")
    path = base + "/plans/" + plan_id
    plan = client.get(path).json()
    assignments = {row["guest_id"]: row["table_id"] for row in plan["assignments"]}
    assert set(assignments) == set(guest_ids)
    assert assignments[guest_ids[0]] != assignments[guest_ids[1]]
    assert plan["validation_report"]["valid"]
    assert len(client.get(base + "/plans").json()) == 1

    # The first guest cannot move to the second guest's table (hard rule).
    invalid_move = {
        "guest_id": guest_ids[0], "table_id": assignments[guest_ids[1]],
        "event_version": version,
    }
    assert not client.post(path + "/preview-move", json=invalid_move).json()["valid"]
    assert client.post(path + "/moves", json=invalid_move).status_code == 409
    # Guests without rules can move to a different table.
    target = next(item for item in table_ids if item != assignments[guest_ids[2]])
    valid_move = {"guest_id": guest_ids[2], "table_id": target, "event_version": version}
    assert client.post(path + "/preview-move", json=valid_move).json()["valid"]
    moved = client.post(path + "/moves", json=valid_move)
    assert moved.status_code == 201, moved.text
    moved_id = moved.json()["plan_id"]
    assert moved_id != plan_id
    moved_path = base + "/plans/" + moved_id
    diff = client.get(moved_path + "/diff", params={"previous_plan_id": plan_id}).json()
    assert len(diff["moved"]) == 1

    lock = client.patch(
        moved_path + f"/assignments/{guest_ids[0]}/lock",
        json={"locked": True, "event_version": version},
    )
    assert lock.status_code == 200, lock.text
    locked_plan = lock.json()
    locked_path = base + "/plans/" + locked_plan["plan_id"]
    assert len(locked_plan["input_snapshot"]["locked_assignments"]) == 1
    assert client.get(locked_path + "/export").status_code == 409
    final = client.post(locked_path + "/finalize", json={"event_version": version})
    assert final.status_code == 200, final.text
    assert final.json()["status"] == "finalized"
    assert client.post(locked_path + "/finalize", json={"event_version": version}).json() == final.json()
    assert client.get(base + "/plans/latest-finalized").json() == final.json()

    # Finalized plans cannot be edited.
    before = client.get(base + "/plans").json()

    assigned_table = next(
        item["table_id"]
        for item in final.json()["assignments"]
        if item["guest_id"] == guest_ids[2]
    )
    target_table = next(
        table_id for table_id in table_ids
        if table_id != assigned_table
    )

    rejected_move = client.post(
        locked_path + "/moves",
        json={
            "guest_id": guest_ids[2],
            "table_id": target_table,
            "event_version": version,
        },
    )
    assert rejected_move.status_code == 409

    for guest_id, locked in (
        (guest_ids[2], True),
        (guest_ids[0], False),
    ):
        rejected_lock = client.patch(
            locked_path + f"/assignments/{guest_id}/lock",
            json={"locked": locked, "event_version": version},
        )
        assert rejected_lock.status_code == 409

    assert client.get(base + "/plans").json() == before
    assert client.get(base).json()["version"] == version
    assert client.get(locked_path).json() == final.json()

    csv = client.get(locked_path + "/export")
    assert csv.status_code == 200
    assert len(csv.text.strip().splitlines()) == 5

    # RSVP makes the prior plan stale; reflow uses its assignments and locks.
    assert client.patch(base + "/guests/" + guest_ids[3], json={
        "rsvp_status": "declined",
    }).status_code == 200
    assert client.get(locked_path).json()["outdated"]
    assert client.get(locked_path + "/export").status_code == 409
    assert client.post(locked_path + "/finalize", json={"event_version": version + 1}).status_code == 409
    reflow = _submit(client, base, mode="reflow", previous_plan_id=locked_plan["plan_id"])
    assert lambda_handler(workflow.starts[-1])["status"] == "completed"
    repaired = client.get(base + "/optimization-jobs/" + reflow["job_id"]).json()
    new_plan = client.get(base + "/plans/" + repaired["plan_id"]).json()
    assert len(new_plan["assignments"]) == 3
    assert guest_ids[3] not in {row["guest_id"] for row in new_plan["assignments"]}
    assert any(row["guest_id"] == guest_ids[0] and row["locked"] for row in new_plan["assignments"])
    assert client.get(path).json()["assignments"] == plan["assignments"]

    # Cross-event data access and rule references are rejected.
    _, other, _, _ = _create(client)
    assert client.get(other + "/plans/" + plan_id).status_code == 404
    assert client.get(other + "/optimization-jobs/" + queued["job_id"]).status_code == 404
    assert client.put(other + "/constraints", json=[{
        "type": "separate", "priority": "mandatory", "guest_ids": guest_ids[:2],
    }]).status_code == 404


def test_lost_start_ack_and_stale_publication(api):
    client, workflow = api
    event_id, base, guest_ids, _ = _create(client)
    workflow.lose_ack = True
    queued = _submit(client, base)
    saved = jobs.get_job(event_id=event_id, job_id=queued["job_id"])
    assert saved["execution_arn"] in workflow.inputs
    assert client.get(base + "/optimization-jobs/" + queued["job_id"]).status_code == 200
    assert len(workflow.starts) == 1
    assert client.patch(base + "/guests/" + guest_ids[0], json={
        "requirements": {"wheelchair_access": False},
        "rsvp_status": "declined",
    }).status_code == 200
    result = lambda_handler(workflow.starts[-1])
    assert result["status"] == "stale"
    assert client.get(base + "/plans").json() == []
    assert result["plan_id"] is None
    assert all(plan["publication_state"] != "READY" for plan in plans.list_plans(event_id=event_id))


def test_unconfigured_dispatch_does_not_create_job(api, monkeypatch):
    client, _ = api
    event_id, base, _, _ = _create(client)
    monkeypatch.setattr(settings, "state_machine_arn", None)
    response = client.post(base + "/optimization-jobs", json={
        "event_version": client.get(base).json()["version"],
    })
    assert response.status_code == 503
    assert jobs.list_jobs(event_id=event_id) == []


def test_corrupt_published_snapshot_fails_closed(api, dynamo_client):
    client, workflow = api
    event_id, base, _, _ = _create(client)
    queued = _submit(client, base)
    data = workflow.starts[-1]
    # A syntactically valid snapshot with a modified guest name must fail
    # checksum verification, not produce a different seating plan.
    key = serialize_item({
        "pk": event_pk(event_id),
        "sk": snapshot_part_sk(data["snapshot_id"], 1),
    })
    original = dynamo_client.get_item(
        TableName=settings.snapshots_table, Key=key, ConsistentRead=True
    )["Item"]
    modified = original["data"]["S"].replace("Synthetic Guest", "Fabricated Guest", 1)
    assert modified != original["data"]["S"]
    dynamo_client.update_item(
        TableName=settings.snapshots_table, Key=key,
        UpdateExpression="SET #data = :data",
        ExpressionAttributeNames={"#data": "data"},
        ExpressionAttributeValues={":data": {"S": modified}},
    )
    assert lambda_handler(data)["status"] == "failed"
    saved = client.get(base + "/optimization-jobs/" + queued["job_id"]).json()
    assert saved["status"] == "failed" and saved["plan_id"] is None
    assert client.get(base + "/plans").json() == []


def test_infeasible_is_not_failed_job(api):
    client, workflow = api
    _, base, _, _ = _create(client)
    assert client.put(base + "/venue", json=[{"name": "Tiny table", "capacity": 1}]).status_code == 200
    assert not client.post(base + "/validate").json()["ready"]
    queued = _submit(client, base)
    assert lambda_handler(workflow.starts[-1])["status"] == "completed"
    outcome = client.get(base + "/optimization-jobs/" + queued["job_id"]).json()
    assert outcome["solver_status"] == "INFEASIBLE"
    assert outcome["plan_id"] is None
    assert client.get(base + "/plans").json() == []


def test_version_changes_after_solver_but_before_publication(api, monkeypatch):
    from app import solver_lambda_handler as worker

    client, workflow = api
    _, base, guest_ids, _ = _create(client)
    queued = _submit(client, base)
    original = worker.optimize_seating

    def solve_then_mutate(data):
        result = original(data)
        assert result.validation_report.valid
        assert client.patch(base + "/guests/" + guest_ids[0], json={
            "rsvp_status": "declined",
        }).status_code == 200
        return result

    monkeypatch.setattr(worker, "optimize_seating", solve_then_mutate)
    assert lambda_handler(workflow.starts[-1])["status"] == "stale"
    assert client.get(base + "/optimization-jobs/" + queued["job_id"]).json()["plan_id"] is None
    assert client.get(base + "/plans").json() == []
