"""AWS Lambda handler for solver jobs backed by DynamoDB.

Event input: {"job_id": "...", "event_id": "..."} (the event_id may be omitted
when the job can be resolved by ID). The handler is idempotent: a job that is
not queued returns its current recorded state.
"""

from __future__ import annotations

from typing import Any

from app.repositories import dynamodb_jobs_repository as jobs_repo
from app.repositories import dynamodb_plans_repository as plans_repo
from app.repositories import dynamodb_publication_repository as publication_repo
from app.repositories import dynamodb_snapshots_repository as snapshots_repo
from app.schemas.seating import (
    JobStatus,
    OptimizationInput,
    OptimizationMode,
    OptimizationResult,
    SolverStatus,
    ValidationReport,
)
from app.solver.optimizer import optimize_seating
from app.solver.reflow import reflow_seating
from app.solver.scoring import score_assignments
from app.solver.validator import validate_assignments


def _result_envelope(
    result: OptimizationResult,
    validation: ValidationReport,
    preference_score: float | None,
) -> dict[str, Any]:
    return {
        "solver_status": result.solver_status.value,
        "diagnostics": list(result.diagnostics),
        "runtime_seconds": result.runtime_seconds,
        "preference_score": preference_score,
        "validation_report": validation.model_dump(mode="json"),
        "moved_guest_count": result.moved_guest_count,
    }


def _response(job: dict[str, Any], status: str | None = None) -> dict[str, Any]:
    return {
        "job_id": job.get("job_id"),
        "plan_id": job.get("plan_id"),
        "status": status or job.get("status"),
    }


def lambda_handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    client = None
    job_id = event.get("job_id") or event.get("jobId")
    event_id = event.get("event_id") or event.get("eventId") or event.get("eventID")
    if not job_id:
        raise ValueError("event is missing job_id")

    if event_id:
        job = jobs_repo.get_job(client, event_id, job_id)
    else:
        job = jobs_repo.get_job_by_id(client, job_id)
    if job is None:
        raise ValueError(f"Job {job_id} not found")
    event_id = job["event_id"]

    # Idempotent entry: only a queued job may start solving.
    if job.get("status") != JobStatus.QUEUED.value:
        return _response(job)

    running = jobs_repo.mark_job_running(client, event_id, job_id)
    if running is None:
        current = jobs_repo.get_job(client, event_id, job_id)
        if current is None:
            raise ValueError(f"Job {job_id} not found")
        return _response(current)
    job = running

    reserved_plan_id = job.get("reserved_plan_id") or jobs_repo.reserve_plan_id(
        client, event_id, job_id
    )

    try:
        snapshot = snapshots_repo.load_snapshot(
            client,
            event_id,
            job=job,
        )
        data = OptimizationInput.model_validate(snapshot)
        if job.get("mode") == OptimizationMode.REFLOW.value:
            result = reflow_seating(data)
        else:
            result = optimize_seating(data)

        if result.solver_status in (SolverStatus.OPTIMAL, SolverStatus.FEASIBLE):
            validation = validate_assignments(data, result.assignments)
            if not validation.valid:
                envelope = _result_envelope(result, validation, None)
                failed = jobs_repo.mark_job_failed(
                    client,
                    event_id,
                    job_id,
                    "Plan failed independent validation",
                    result=envelope,
                )
                return _response(failed or job, JobStatus.FAILED.value)

            preference_score = score_assignments(data, result.assignments)
            envelope = _result_envelope(result, validation, preference_score)
            plans_repo.stage_plan(
                client,
                event_id=event_id,
                plan_id=reserved_plan_id,
                input_version=job["input_version"],
                solver_status=result.solver_status.value,
                preference_score=preference_score,
                validation_report=validation.model_dump(mode="json"),
                input_snapshot=data.model_dump(mode="json"),
                assignments=result.assignments,
                status="draft",
            )
            publication = publication_repo.publish_plan(
                client,
                event_id=event_id,
                job_id=job_id,
                plan_id=reserved_plan_id,
                input_version=job["input_version"],
                result=envelope,
            )
            status = publication["status"]
            if status == "completed":
                return {
                    "job_id": job_id,
                    "plan_id": reserved_plan_id,
                    "status": "completed",
                }
            if status == "stale":
                return {"job_id": job_id, "plan_id": None, "status": "stale"}
            return {"job_id": job_id, "plan_id": None, "status": status}

        if result.solver_status in (
            SolverStatus.INFEASIBLE,
            SolverStatus.UNKNOWN,
        ):
            envelope = _result_envelope(result, result.validation_report, None)
            completed = jobs_repo.mark_job_completed(
                client,
                event_id,
                job_id,
                result=envelope,
            )
            if completed is None:
                current = jobs_repo.get_job(client, event_id, job_id)
                return _response(current or job)
            return _response(completed)

        if result.solver_status == SolverStatus.MODEL_INVALID:
            envelope = _result_envelope(result, result.validation_report, None)
            failed = jobs_repo.mark_job_failed(
                client,
                event_id,
                job_id,
                "Optimization model is invalid",
                result=envelope,
            )
            return _response(failed or job, JobStatus.FAILED.value)

        failed = jobs_repo.mark_job_failed(
            client,
            event_id,
            job_id,
            "Optimization job returned an unexpected solver status",
        )
        return _response(failed or job, JobStatus.FAILED.value)
    except Exception:  # noqa: BLE001 - worker must fail the job, not crash
        failed = jobs_repo.mark_job_failed(
            client,
            event_id,
            job_id,
            "Optimization job failed due to an internal error",
        )
        return _response(failed or job, JobStatus.FAILED.value)


handler = lambda_handler


if __name__ == "__main__":  # pragma: no cover - manual invocation helper
    import json
    import sys

    print(json.dumps(lambda_handler(json.loads(sys.argv[1]), None)))
