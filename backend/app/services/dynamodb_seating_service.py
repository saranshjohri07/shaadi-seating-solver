"""Cloud implementation of the existing seating API; no in-process solver jobs."""

import json
import logging
from datetime import UTC, datetime

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import settings
from app.core.dynamodb import (
    event_pk,
    get_dynamodb_client,
    plan_meta_sk,
    serialize_item,
    transact_write,
)
from app.core.exceptions import DomainError
from app.repositories import dynamodb_jobs_repository as jobs
from app.repositories import dynamodb_plans_repository as plans
from app.repositories.dynamodb_application_repository import ApplicationRepository
from app.schemas.seating import (
    FinalizeRequest,
    LockChangeRequest,
    MovePreview,
    MoveRequest,
    OptimizationInput,
    OptimizationJobCreate,
    OptimizationJobResponse,
    OptimizationMode,
    PlanDiff,
    ReadinessReport,
    SeatingPlanDetail,
    SeatingPlanSummary,
    ValidateRequest,
)
from app.services import seating_service as shared
from app.services.dynamodb_snapshot_service import (
    build_optimization_input,
    create_snapshot,
    load_snapshot,
)
from app.solver.feasibility import check_feasibility
from app.solver.reflow import validate_lock_change, validate_manual_move
from app.solver.validator import validate_assignments

logger = logging.getLogger(__name__)


def _version(event_id: str) -> int:
    return ApplicationRepository().get_meta(event_id)["version"]


def validate_event(event_id: str, request: ValidateRequest | None = None) -> ReadinessReport:
    data = build_optimization_input(event_id, request.event_version if request else None)
    report = check_feasibility(data)
    return ReadinessReport(
        ready=report.ready, event_version=data.event_version,
        blockers=report.blockers, warnings=report.warnings,
    )


def _workflow_client():
    return boto3.client(
        "stepfunctions", region_name=settings.aws_region,
        config=Config(connect_timeout=2, read_timeout=3,
                      retries={"mode": "standard", "total_max_attempts": 2}),
    )


def _job_response(job) -> OptimizationJobResponse:
    result = job.get("result") or {}
    return OptimizationJobResponse.model_validate({
        **job,
        "solver_status": result.get("solver_status"),
        "diagnostics": result.get("diagnostics") or [],
    })


def _dispatch(job, *, recovery_only: bool = False):
    """Start one Standard execution per job, recover a lost acknowledgement."""
    arn = settings.state_machine_arn
    if not arn:
        raise DomainError("Optimization workflow is not configured", 503)
    payload = {key: job[key] for key in (
        "job_id", "event_id", "snapshot_id", "input_version"
    )}
    event_id, job_id = job["event_id"], job["job_id"]
    execution_arn = arn.replace(":stateMachine:", ":execution:", 1) + ":" + job_id
    client = _workflow_client()
    try:
        if recovery_only:
            execution = client.describe_execution(executionArn=execution_arn)
            if json.loads(execution["input"]) != payload:
                raise DomainError("Optimization workflow input mismatch", 409)
            if execution["status"] in {"FAILED", "TIMED_OUT", "ABORTED"}:
                jobs.mark_job_failed(event_id=event_id, job_id=job_id,
                                     error="Optimization workflow execution failed")
            return jobs.record_execution_arn(job=job, execution_arn=execution_arn)
        response = client.start_execution(
            stateMachineArn=arn, name=job_id,
            input=json.dumps(payload, sort_keys=True, separators=(",", ":")),
        )
        execution_arn = response["executionArn"]
    except (BotoCoreError, ClientError) as exc:
        # A timed-out start may already have created an execution. Never mark
        # a running job failed or dispatch a new name for the same job.
        if recovery_only:
            if isinstance(exc, ClientError) and exc.response["Error"]["Code"] == "ExecutionDoesNotExist":
                jobs.transition_job(
                    event_id=event_id, job_id=job_id,
                    from_status=jobs.QUEUED, to_status=jobs.FAILED,
                    updates={"error": "Optimization workflow execution was not found"},
                )
            return jobs.get_job(event_id=event_id, job_id=job_id) or job
        try:
            execution = client.describe_execution(executionArn=execution_arn)
        except (BotoCoreError, ClientError):
            code = exc.response["Error"]["Code"] if isinstance(exc, ClientError) else ""
            if code in {
                "AccessDeniedException", "AccessDenied", "InvalidArn",
                "InvalidExecutionInput", "InvalidName", "StateMachineDoesNotExist",
                "ValidationException", "StateMachineDeleting",
            }:
                jobs.transition_job(
                    event_id=event_id, job_id=job_id,
                    from_status=jobs.QUEUED, to_status=jobs.FAILED,
                    updates={"error": "Optimization workflow dispatch failed"},
                )
            # For ambiguous errors leave the job queued. A subsequent poll
            # retries with exactly the same name and payload.
            logger.warning("Workflow dispatch unconfirmed for job %s", job_id)
            return jobs.get_job(event_id=event_id, job_id=job_id) or job
        if json.loads(execution["input"]) != payload:
            logger.error("Workflow input mismatch for job %s", job_id)
            jobs.transition_job(
                event_id=event_id, job_id=job_id,
                from_status=jobs.QUEUED, to_status=jobs.FAILED,
                updates={"error": "Optimization workflow input mismatch"},
            )
            return jobs.get_job(event_id=event_id, job_id=job_id) or job
    # This updates only metadata, not status; the solver may have finished.
    return jobs.record_execution_arn(job=job, execution_arn=execution_arn)


def create_job(event_id: str, request: OptimizationJobCreate) -> OptimizationJobResponse:
    if not settings.state_machine_arn:
        raise DomainError("Optimization workflow is not configured", 503)
    data = build_optimization_input(event_id, request.event_version)
    if request.mode == OptimizationMode.REFLOW:
        if not request.previous_plan_id:
            raise DomainError("Reflow jobs require previous_plan_id", 422)
        previous = get_plan(event_id, request.previous_plan_id)
        guests = {guest.guest_id for guest in data.guests}
        data = data.model_copy(update={
            "mode": OptimizationMode.REFLOW,
            "previous_assignments": previous.assignments,
            "locked_assignments": [
                item for item in previous.assignments
                if item.locked and item.guest_id in guests
            ],
        })
    snapshot_id = create_snapshot(event_id, data)
    job = jobs.create_job(
        event_id=event_id, input_version=data.event_version,
        mode=request.mode.value, snapshot_id=snapshot_id,
        request_payload={"request": request.model_dump(mode="json")},
        require_current_version=True,
    )
    return _job_response(_dispatch(job))


def get_job(event_id: str, job_id: str) -> OptimizationJobResponse:
    job = jobs.get_job(event_id=event_id, job_id=job_id)
    if job is None:
        raise DomainError("Job not found", 404)
    if job["status"] in {jobs.QUEUED, jobs.RUNNING} and job.get("snapshot_id"):
        if not job.get("execution_arn"):
            # Never re-start an old job after the bounded recovery window.
            age = datetime.now(UTC) - datetime.fromisoformat(job["created_at"])
            job = _dispatch(
                job, recovery_only=job["status"] == jobs.RUNNING or age.total_seconds() > 300
            )
        else:
            # Recover a terminal workflow failure if Catch could not update DynamoDB.
            job = _dispatch(job, recovery_only=True)
    return _job_response(job)


def _summary(plan, version: int) -> SeatingPlanSummary:
    return SeatingPlanSummary.model_validate({
        **plan, "outdated": plan["input_version"] != version,
    })


def _ready_plans(event_id: str):
    return [
        item for item in plans.list_plans(event_id=event_id)
        if item.get("publication_state") == plans.PUBLICATION_READY
    ]


def list_plans(event_id: str) -> list[SeatingPlanSummary]:
    version = _version(event_id)
    return [_summary(plan, version) for plan in _ready_plans(event_id)]


def get_plan(event_id: str, plan_id: str) -> SeatingPlanDetail:
    version = _version(event_id)
    plan = plans.get_plan_meta(event_id=event_id, plan_id=plan_id)
    if not plan or plan.get("publication_state") != plans.PUBLICATION_READY:
        raise DomainError("Plan not found", 404)
    try:
        assignments = plans.list_plan_assignments(
            event_id=event_id, plan_id=plan_id,
            expected_chunk_count=plan["chunk_count"],
            expected_assignment_count=plan.get("assignment_count"),
        )
    except (KeyError, ValueError) as exc:
        raise DomainError("Plan assignments are incomplete", 409) from exc
    snapshot = None
    if plan.get("snapshot_id"):
        snapshot = load_snapshot(event_id, plan["snapshot_id"]).model_dump(mode="json")
    elif plan.get("input_snapshot"):
        # Compatibility with solver v3 and existing published plans.
        snapshot = OptimizationInput.model_validate(plan["input_snapshot"]).model_dump(mode="json")
    if not snapshot or snapshot["event_id"] != event_id or snapshot["event_version"] != plan["input_version"]:
        raise DomainError("Plan snapshot is invalid", 409)
    return SeatingPlanDetail.model_validate({
        **plan, "outdated": plan["input_version"] != version,
        "input_snapshot": snapshot, "assignments": assignments,
    })


def get_latest_finalized_plan(event_id: str) -> SeatingPlanDetail:
    _version(event_id)
    candidates = [p for p in _ready_plans(event_id) if p["status"] == "finalized"]
    if not candidates:
        raise DomainError("Finalized plan not found", 404)
    plan = max(candidates, key=lambda p: (p.get("finalized_at") or "", p["plan_id"]))
    return get_plan(event_id, plan["plan_id"])


def _current(event_id: str, plan_id: str, expected: int) -> SeatingPlanDetail:
    plan = get_plan(event_id, plan_id)
    shared._check_plan_current(plan, _version(event_id), expected)
    return plan


def preview_move(event_id: str, plan_id: str, request: MoveRequest) -> MovePreview:
    plan = _current(event_id, plan_id, request.event_version)
    data = shared._input_from_plan(plan, plan.assignments)
    check = validate_manual_move(data, plan.assignments, request.guest_id, request.table_id)
    return MovePreview(
        valid=check.accepted, violations=check.validation_report.violations,
        score_delta=check.preference_score_delta if check.accepted else None,
    )


def _conditional_plan_update(event_id, plan_id, version, *, update, condition, values, names):
    """Publish/finalize only while the event version is still current."""
    client = get_dynamodb_client()
    try:
        transact_write(client, [
            {"ConditionCheck": {
                "TableName": settings.events_table,
                "Key": serialize_item({"pk": event_pk(event_id), "sk": "META"}),
                "ConditionExpression": "#version = :version",
                "ExpressionAttributeNames": {"#version": "version"},
                "ExpressionAttributeValues": serialize_item({":version": version}),
            }},
            {"Update": {
                "TableName": settings.plans_table,
                "Key": serialize_item({"pk": event_pk(event_id), "sk": plan_meta_sk(plan_id)}),
                "ConditionExpression": condition + " AND input_version = :version",
                "UpdateExpression": update,
                "ExpressionAttributeNames": names,
                "ExpressionAttributeValues": serialize_item({**values, ":version": version}),
            }},
        ])
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "TransactionCanceledException":
            raise DomainError("Event or plan changed concurrently", 409) from exc
        raise


def _derive(plan, check, operation: str) -> SeatingPlanDetail:
    if not check.accepted:
        raise DomainError(
            f"Invalid {operation}: " + "; ".join(check.validation_report.violations), 409
        )
    snapshot = OptimizationInput.model_validate(
        shared._snapshot_with_locks(plan.input_snapshot, check.assignments)
    )
    snapshot_id = create_snapshot(plan.event_id, snapshot)
    derived = plans.stage_plan(
        event_id=plan.event_id, input_version=plan.input_version,
        solver_status=plan.solver_status.value, preference_score=check.preference_score_after,
        validation_report=check.validation_report.model_dump(mode="json"),
        snapshot_id=snapshot_id, assignments=check.assignments, status="draft",
    )
    _conditional_plan_update(
        plan.event_id, derived["plan_id"], plan.input_version,
        update="SET #publication = :ready",
        condition="#publication = :writing",
        names={"#publication": "publication_state"},
        values={":ready": plans.PUBLICATION_READY, ":writing": plans.PUBLICATION_WRITING},
    )
    return get_plan(plan.event_id, derived["plan_id"])


def apply_move(event_id: str, plan_id: str, request: MoveRequest) -> SeatingPlanDetail:
    plan = _current(event_id, plan_id, request.event_version)
    if plan.status == "finalized":
        raise DomainError("Plan is finalized and cannot be edited", 409)
    data = shared._input_from_plan(plan, plan.assignments)
    return _derive(
        plan, validate_manual_move(data, plan.assignments, request.guest_id, request.table_id),
        "move",
    )


def change_lock(
    event_id: str, plan_id: str, guest_id: str, request: LockChangeRequest
) -> SeatingPlanDetail:
    plan = _current(event_id, plan_id, request.event_version)
    if plan.status == "finalized":
        raise DomainError("Plan is finalized and cannot be edited", 409)
    data = shared._input_from_plan(plan, plan.assignments)
    return _derive(
        plan, validate_lock_change(data, plan.assignments, guest_id, locked=request.locked),
        "lock change",
    )


def finalize_plan(event_id: str, plan_id: str, request: FinalizeRequest) -> SeatingPlanDetail:
    plan = _current(event_id, plan_id, request.event_version)
    data = shared._input_from_plan(plan, plan.assignments)
    report = validate_assignments(data, plan.assignments)
    if not report.valid:
        raise DomainError(
            "Plan is invalid and cannot be finalized: " + "; ".join(report.violations), 409
        )
    if plan.status == "finalized":
        return plan
    try:
        _conditional_plan_update(
            event_id, plan_id, plan.input_version,
            update="SET #status = :finalized, finalized_at = :now",
            condition="#publication = :ready AND #status = :draft",
            names={"#publication": "publication_state", "#status": "status"},
            values={
                ":ready": plans.PUBLICATION_READY, ":draft": "draft",
                ":finalized": "finalized", ":now": datetime.now(UTC).isoformat(),
            },
        )
    except DomainError:
        # A racing finalize is idempotent, but an outdated plan is not.
        latest = _current(event_id, plan_id, request.event_version)
        if latest.status == "finalized":
            return latest
        raise
    return get_plan(event_id, plan_id)


def get_plan_diff(event_id: str, plan_id: str, previous_plan_id: str) -> PlanDiff:
    current = get_plan(event_id, plan_id)
    previous = get_plan(event_id, previous_plan_id)
    return shared.build_plan_diff(
        current.assignments, previous.assignments,
        current_snapshot=current.input_snapshot, previous_snapshot=previous.input_snapshot,
        current_score=current.preference_score, previous_score=previous.preference_score,
    )
