import copy
from concurrent.futures import Executor, ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.exceptions import DomainError
from app.models.wedding import OptimizationJob
from app.repositories import seating_repository, wedding_repository
from app.schemas.constraint import Constraint
from app.schemas.guest import Guest
from app.schemas.seating import (
    FinalizeRequest,
    JobStatus,
    LockChangeRequest,
    MovePreview,
    MoveRequest,
    OptimizationInput,
    OptimizationJobCreate,
    OptimizationJobResponse,
    OptimizationMode,
    OptimizationResult,
    PlanDiff,
    PlanDiffGuest,
    ReadinessReport,
    SeatingAssignment,
    SeatingPlanDetail,
    SeatingPlanSummary,
    SolverStatus,
    ValidateRequest,
    ValidationReport,
)
from app.schemas.venue import VenueTable
from app.solver.feasibility import check_feasibility
from app.solver.optimizer import optimize_seating
from app.solver.reflow import (
    reflow_seating,
    validate_lock_change,
    validate_manual_move,
)
from app.solver.scoring import score_assignments
from app.solver.validator import validate_assignments

job_executor = ThreadPoolExecutor(max_workers=1)


def get_job_executor() -> Executor:
    return job_executor


@contextmanager
def _session_scope():
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _with_result(request_payload: dict, result: dict | None) -> dict:
    return {
        "request": request_payload["request"],
        "input_snapshot": request_payload["input_snapshot"],
        "result": result,
    }


def _result_envelope(
    result: OptimizationResult,
    validation: ValidationReport,
    preference_score: float | None,
) -> dict:
    return {
        "solver_status": result.solver_status.value,
        "diagnostics": list(result.diagnostics),
        "runtime_seconds": result.runtime_seconds,
        "preference_score": preference_score,
        "validation_report": validation.model_dump(mode="json"),
        "moved_guest_count": result.moved_guest_count,
    }


def _mark_job_failed(
    job_id: str, error: str, result: dict | None = None
) -> None:
    with _session_scope() as db:
        job = seating_repository.get_job_by_id(db, job_id)
        if job is None:
            return
        data = {
            "status": JobStatus.FAILED.value,
            "error": error,
        }
        if result is not None:
            data["request_payload"] = _with_result(
                job.request_payload, result
            )
        seating_repository.update_job(db, job, data)


def _mark_job_completed_without_plan(job_id: str, result: dict) -> None:
    with _session_scope() as db:
        job = seating_repository.get_job_by_id(db, job_id)
        if job is None:
            return
        seating_repository.update_job(
            db,
            job,
            {
                "status": JobStatus.COMPLETED.value,
                "error": None,
                "request_payload": _with_result(job.request_payload, result),
            },
        )


def _publish_valid_plan(
    *,
    job_id: str,
    event_id: str,
    input_version: int,
    snapshot: dict,
    result: OptimizationResult,
    validation: ValidationReport,
    preference_score: float | None,
) -> None:
    envelope = _result_envelope(result, validation, preference_score)
    with _session_scope() as db:
        locked = seating_repository.lock_event_version(
            db, event_id, input_version
        )
        job = seating_repository.get_job_by_id(db, job_id)
        if job is None:
            return
        request_payload = _with_result(job.request_payload, envelope)
        if not locked:
            seating_repository.update_job(
                db,
                job,
                {
                    "status": JobStatus.STALE.value,
                    "error": None,
                    "request_payload": request_payload,
                },
            )
            return

        plan = seating_repository.save_plan(
            db,
            event_id=event_id,
            input_version=input_version,
            solver_status=result.solver_status.value,
            preference_score=preference_score,
            validation_report=validation.model_dump(mode="json"),
            input_snapshot=snapshot,
            assignments=result.assignments,
            status="draft",
        )
        seating_repository.update_job(
            db,
            job,
            {
                "status": JobStatus.COMPLETED.value,
                "plan_id": plan.plan_id,
                "error": None,
                "request_payload": request_payload,
            },
        )


def _run_job(job_id: str) -> None:
    with _session_scope() as db:
        job = seating_repository.get_job_by_id(db, job_id)
        if job is None or job.status != JobStatus.QUEUED.value:
            return
        event_id = job.event_id
        input_version = job.input_version
        mode = job.mode
        payload = dict(job.request_payload)
        seating_repository.update_job(
            db, job, {"status": JobStatus.RUNNING.value, "error": None}
        )

    data = OptimizationInput.model_validate(payload["input_snapshot"])
    result = (
        reflow_seating(data)
        if mode == OptimizationMode.REFLOW.value
        else optimize_seating(data)
    )

    if result.solver_status in (SolverStatus.OPTIMAL, SolverStatus.FEASIBLE):
        validation = validate_assignments(data, result.assignments)
        if not validation.valid:
            _mark_job_failed(
                job_id,
                "Plan failed independent validation",
                _result_envelope(result, validation, None),
            )
            return
        preference_score = score_assignments(data, result.assignments)
        _publish_valid_plan(
            job_id=job_id,
            event_id=event_id,
            input_version=input_version,
            snapshot=payload["input_snapshot"],
            result=result,
            validation=validation,
            preference_score=preference_score,
        )
        return

    if result.solver_status in (SolverStatus.INFEASIBLE, SolverStatus.UNKNOWN):
        _mark_job_completed_without_plan(
            job_id,
            _result_envelope(result, result.validation_report, None),
        )
        return

    if result.solver_status == SolverStatus.MODEL_INVALID:
        _mark_job_failed(
            job_id,
            "Optimization model is invalid",
            _result_envelope(result, result.validation_report, None),
        )


def run_job(job_id: str) -> None:
    try:
        _run_job(job_id)
    except Exception:  # noqa: BLE001 - worker must fail the job, not crash
        _mark_job_failed(
            job_id, "Optimization job failed due to an internal error"
        )


def _job_response(job: OptimizationJob) -> OptimizationJobResponse:
    result = job.request_payload.get("result") or {}
    return OptimizationJobResponse(
        job_id=job.job_id,
        event_id=job.event_id,
        input_version=job.input_version,
        mode=job.mode,
        status=job.status,
        plan_id=job.plan_id,
        error=job.error,
        solver_status=result.get("solver_status"),
        diagnostics=result.get("diagnostics") or [],
    )


def _get_event_or_404(db: Session, event_id: str):
    event = wedding_repository.get_event(db, event_id)
    if event is None:
        raise DomainError("Event not found", 404)
    return event


def _check_event_version(expected: int | None, current: int) -> None:
    if expected is not None and expected != current:
        raise DomainError(
            f"Event version mismatch: expected {expected}, current {current}",
            409,
        )


def _build_optimization_input(
    db: Session, event_id: str
) -> tuple[int, OptimizationInput]:
    snapshot = wedding_repository.get_optimization_input(db, event_id)
    if snapshot is None:
        raise DomainError("Event not found", 404)

    event = snapshot["event"]
    data = OptimizationInput(
        event_id=event_id,
        event_version=event.version,
        guests=[Guest.model_validate(guest) for guest in snapshot["guests"]],
        tables=[
            VenueTable.model_validate(table) for table in snapshot["tables"]
        ],
        constraints=[
            Constraint.model_validate(constraint)
            for constraint in snapshot["constraints"]
        ],
    )
    return event.version, data


def validate_event(
    db: Session,
    event_id: str,
    request: ValidateRequest | None = None,
) -> ReadinessReport:
    event_version, data = _build_optimization_input(db, event_id)
    _check_event_version(
        request.event_version if request is not None else None,
        event_version,
    )

    report = check_feasibility(data)
    return ReadinessReport(
        ready=report.ready,
        event_version=event_version,
        blockers=report.blockers,
        warnings=report.warnings,
    )


def create_job(
    db: Session,
    event_id: str,
    request: OptimizationJobCreate,
    executor: Executor | None = None,
) -> OptimizationJobResponse:
    event_version, data = _build_optimization_input(db, event_id)
    _check_event_version(request.event_version, event_version)

    if request.mode == OptimizationMode.REFLOW:
        if not request.previous_plan_id:
            raise DomainError("Reflow jobs require previous_plan_id", 422)
        previous_plan = seating_repository.get_plan(
            db, event_id, request.previous_plan_id
        )
        if previous_plan is None:
            raise DomainError("Previous plan not found", 404)
        previous_assignments = _plan_assignments(
            db, event_id, previous_plan.plan_id
        )
        known_guest_ids = {guest.guest_id for guest in data.guests}
        data = data.model_copy(
            update={
                "mode": OptimizationMode.REFLOW,
                "previous_assignments": previous_assignments,
                "locked_assignments": [
                    item
                    for item in previous_assignments
                    if item.locked and item.guest_id in known_guest_ids
                ],
            }
        )

    job = seating_repository.create_job(
        db,
        event_id=event_id,
        input_version=event_version,
        mode=request.mode.value,
        request_payload={
            "request": request.model_dump(mode="json"),
            "input_snapshot": data.model_dump(mode="json"),
            "result": None,
        },
    )
    job_id = job.job_id
    db.commit()

    (executor or get_job_executor()).submit(run_job, job_id)
    return _job_response(job)


def get_job(
    db: Session, event_id: str, job_id: str
) -> OptimizationJobResponse:
    job = seating_repository.get_job(db, event_id, job_id)
    if job is None:
        raise DomainError("Job not found", 404)
    return _job_response(job)


def list_plans(db: Session, event_id: str) -> list[SeatingPlanSummary]:
    event = _get_event_or_404(db, event_id)
    plans = seating_repository.list_plans(db, event_id)
    return [
        SeatingPlanSummary(
            plan_id=plan.plan_id,
            event_id=plan.event_id,
            input_version=plan.input_version,
            status=plan.status,
            solver_status=plan.solver_status,
            preference_score=plan.preference_score,
            outdated=plan.input_version != event.version,
            finalized_at=plan.finalized_at,
        )
        for plan in plans
    ]


def _plan_assignments(
    db: Session, event_id: str, plan_id: str
) -> list[SeatingAssignment]:
    return [
        SeatingAssignment(
            guest_id=item.guest_id,
            table_id=item.table_id,
            locked=item.locked,
        )
        for item in seating_repository.list_plan_assignments(
            db, event_id, plan_id
        )
    ]


def get_plan(
    db: Session, event_id: str, plan_id: str
) -> SeatingPlanDetail:
    event = _get_event_or_404(db, event_id)
    plan = seating_repository.get_plan(db, event_id, plan_id)
    if plan is None:
        raise DomainError("Plan not found", 404)
    return SeatingPlanDetail(
        plan_id=plan.plan_id,
        event_id=plan.event_id,
        input_version=plan.input_version,
        status=plan.status,
        solver_status=plan.solver_status,
        preference_score=plan.preference_score,
        outdated=plan.input_version != event.version,
        finalized_at=plan.finalized_at,
        validation_report=ValidationReport.model_validate(
            plan.validation_report
        ),
        assignments=_plan_assignments(db, event_id, plan_id),
        input_snapshot=plan.input_snapshot,
    )


def _get_plan_or_404(db: Session, event_id: str, plan_id: str):
    plan = seating_repository.get_plan(db, event_id, plan_id)
    if plan is None:
        raise DomainError("Plan not found", 404)
    return plan


def _check_plan_current(
    plan, event_version: int, expected_version: int
) -> None:
    if plan.input_version != event_version:
        raise DomainError("Plan is outdated", 409)
    _check_event_version(expected_version, event_version)


def _input_from_plan(
    plan, assignments: list[SeatingAssignment]
) -> OptimizationInput:
    data = OptimizationInput.model_validate(plan.input_snapshot)
    return data.model_copy(
        update={
            "locked_assignments": [
                SeatingAssignment(
                    guest_id=item.guest_id,
                    table_id=item.table_id,
                    locked=True,
                )
                for item in assignments
                if item.locked
            ]
        }
    )


def _snapshot_with_locks(
    snapshot: dict, assignments: list[SeatingAssignment]
) -> dict:
    updated = copy.deepcopy(snapshot)
    updated["locked_assignments"] = [
        {"guest_id": item.guest_id, "table_id": item.table_id, "locked": True}
        for item in assignments
        if item.locked
    ]
    return updated


def _lock_current_version(db: Session, event_id: str, version: int) -> None:
    if not seating_repository.lock_event_version(db, event_id, version):
        db.rollback()
        raise DomainError("Event version changed concurrently", 409)
    db.expire_all()


def preview_move(
    db: Session, event_id: str, plan_id: str, request: MoveRequest
) -> MovePreview:
    event = _get_event_or_404(db, event_id)
    plan = _get_plan_or_404(db, event_id, plan_id)
    _check_plan_current(plan, event.version, request.event_version)

    assignments = _plan_assignments(db, event_id, plan.plan_id)
    data = _input_from_plan(plan, assignments)
    check = validate_manual_move(
        data, assignments, request.guest_id, request.table_id
    )
    return MovePreview(
        valid=check.accepted,
        violations=check.validation_report.violations,
        score_delta=(
            check.preference_score_delta if check.accepted else None
        ),
    )


def apply_move(
    db: Session, event_id: str, plan_id: str, request: MoveRequest
):
    event = _get_event_or_404(db, event_id)
    plan = _get_plan_or_404(db, event_id, plan_id)
    _check_plan_current(plan, event.version, request.event_version)
    if plan.status == "finalized":
        raise DomainError("Plan is finalized and cannot be edited", 409)
    _lock_current_version(db, event_id, event.version)

    event = _get_event_or_404(db, event_id)
    plan = _get_plan_or_404(db, event_id, plan_id)
    _check_plan_current(plan, event.version, request.event_version)
    if plan.status == "finalized":
        raise DomainError("Plan is finalized and cannot be edited", 409)

    assignments = _plan_assignments(db, event_id, plan.plan_id)
    data = _input_from_plan(plan, assignments)
    check = validate_manual_move(
        data, assignments, request.guest_id, request.table_id
    )
    if not check.accepted:
        db.rollback()
        raise DomainError(
            "Invalid move: " + "; ".join(check.validation_report.violations),
            409,
        )

    derived = seating_repository.save_plan(
        db,
        event_id=event_id,
        input_version=plan.input_version,
        solver_status=plan.solver_status,
        preference_score=check.preference_score_after,
        validation_report=check.validation_report.model_dump(mode="json"),
        input_snapshot=_snapshot_with_locks(
            plan.input_snapshot, check.assignments
        ),
        assignments=check.assignments,
        status="draft",
    )
    db.commit()
    return get_plan(db, event_id, derived.plan_id)


def change_lock(
    db: Session,
    event_id: str,
    plan_id: str,
    guest_id: str,
    request: LockChangeRequest,
):
    event = _get_event_or_404(db, event_id)
    plan = _get_plan_or_404(db, event_id, plan_id)
    _check_plan_current(plan, event.version, request.event_version)
    if plan.status == "finalized":
        raise DomainError("Plan is finalized and cannot be edited", 409)
    _lock_current_version(db, event_id, event.version)

    event = _get_event_or_404(db, event_id)
    plan = _get_plan_or_404(db, event_id, plan_id)
    _check_plan_current(plan, event.version, request.event_version)
    if plan.status == "finalized":
        raise DomainError("Plan is finalized and cannot be edited", 409)

    assignments = _plan_assignments(db, event_id, plan.plan_id)
    data = _input_from_plan(plan, assignments)
    check = validate_lock_change(
        data, assignments, guest_id, locked=request.locked
    )
    if not check.accepted:
        db.rollback()
        raise DomainError(
            "Invalid lock change: "
            + "; ".join(check.validation_report.violations),
            409,
        )

    derived = seating_repository.save_plan(
        db,
        event_id=event_id,
        input_version=plan.input_version,
        solver_status=plan.solver_status,
        preference_score=check.preference_score_after,
        validation_report=check.validation_report.model_dump(mode="json"),
        input_snapshot=_snapshot_with_locks(
            plan.input_snapshot, check.assignments
        ),
        assignments=check.assignments,
        status="draft",
    )
    db.commit()
    return get_plan(db, event_id, derived.plan_id)


def finalize_plan(
    db: Session, event_id: str, plan_id: str, request: FinalizeRequest
):
    event = _get_event_or_404(db, event_id)
    plan = _get_plan_or_404(db, event_id, plan_id)
    _check_plan_current(plan, event.version, request.event_version)
    _lock_current_version(db, event_id, event.version)

    event = _get_event_or_404(db, event_id)
    plan = _get_plan_or_404(db, event_id, plan_id)
    _check_plan_current(plan, event.version, request.event_version)

    assignments = _plan_assignments(db, event_id, plan.plan_id)
    data = _input_from_plan(plan, assignments)
    report = validate_assignments(data, assignments)
    if not report.valid:
        db.rollback()
        raise DomainError(
            "Plan is invalid and cannot be finalized: "
            + "; ".join(report.violations),
            409,
        )
    if plan.status == "finalized":
        db.rollback()
        return get_plan(db, event_id, plan_id)

    seating_repository.update_plan(
        db,
        plan,
        {
            "status": "finalized",
            "finalized_at": datetime.now(UTC).replace(tzinfo=None),
        },
    )
    db.commit()
    return get_plan(db, event_id, plan_id)


def get_latest_finalized_plan(
    db: Session, event_id: str
) -> SeatingPlanDetail:
    _get_event_or_404(db, event_id)
    plan = seating_repository.get_latest_finalized_plan(db, event_id)
    if plan is None:
        raise DomainError("Finalized plan not found", 404)
    return get_plan(db, event_id, plan.plan_id)


def _snapshot_guest_names(snapshot: dict | None) -> dict[str, str]:
    names: dict[str, str] = {}
    for guest in (snapshot or {}).get("guests", []):
        if guest_id := guest.get("guest_id"):
            names[guest_id] = guest.get("name") or guest_id
    return names


def build_plan_diff(
    current_assignments: list[SeatingAssignment],
    previous_assignments: list[SeatingAssignment],
    *,
    current_snapshot: dict,
    previous_snapshot: dict | None = None,
    current_score: float | None = None,
    previous_score: float | None = None,
) -> PlanDiff:
    current = {item.guest_id: item.table_id for item in current_assignments}
    previous = {item.guest_id: item.table_id for item in previous_assignments}
    names = _snapshot_guest_names(previous_snapshot)
    names.update(_snapshot_guest_names(current_snapshot))

    def guest_item(
        guest_id: str,
        old_table_id: str | None,
        new_table_id: str | None,
    ) -> PlanDiffGuest:
        return PlanDiffGuest(
            guest_id=guest_id,
            name=names.get(guest_id, guest_id),
            old_table_id=old_table_id,
            new_table_id=new_table_id,
        )

    retained: list[PlanDiffGuest] = []
    moved: list[PlanDiffGuest] = []
    for guest_id in sorted(set(current) & set(previous)):
        old_table_id = previous[guest_id]
        new_table_id = current[guest_id]
        target = retained if old_table_id == new_table_id else moved
        target.append(guest_item(guest_id, old_table_id, new_table_id))

    new = [
        guest_item(guest_id, None, current[guest_id])
        for guest_id in sorted(set(current) - set(previous))
    ]
    dropped = [
        guest_item(guest_id, previous[guest_id], None)
        for guest_id in sorted(set(previous) - set(current))
    ]
    continuing = len(retained) + len(moved)
    stability = (
        100.0 * len(retained) / continuing if continuing else None
    )
    score_delta = (
        current_score - previous_score
        if current_score is not None and previous_score is not None
        else None
    )
    return PlanDiff(
        retained=retained,
        moved=moved,
        new=new,
        dropped=dropped,
        score_delta=score_delta,
        stability=stability,
    )


def get_plan_diff(
    db: Session, event_id: str, plan_id: str, previous_plan_id: str
) -> PlanDiff:
    _get_event_or_404(db, event_id)
    plan = seating_repository.get_plan(db, event_id, plan_id)
    if plan is None:
        raise DomainError("Plan not found", 404)
    previous_plan = seating_repository.get_plan(
        db, event_id, previous_plan_id
    )
    if previous_plan is None:
        raise DomainError("Previous plan not found", 404)
    return build_plan_diff(
        _plan_assignments(db, event_id, plan.plan_id),
        _plan_assignments(db, event_id, previous_plan.plan_id),
        current_snapshot=plan.input_snapshot,
        previous_snapshot=previous_plan.input_snapshot,
        current_score=plan.preference_score,
        previous_score=previous_plan.preference_score,
    )


def recover_interrupted_jobs(db: Session) -> int:
    count = seating_repository.fail_interrupted_jobs(db)
    db.commit()
    return count
