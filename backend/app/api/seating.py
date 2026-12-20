from concurrent.futures import Executor
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.schemas.seating import (
    FinalizeRequest,
    LockChangeRequest,
    MovePreview,
    MoveRequest,
    OptimizationJobCreate,
    OptimizationJobResponse,
    PlanDiff,
    ReadinessReport,
    SeatingPlanDetail,
    SeatingPlanSummary,
    ValidateRequest,
)
from app.services import dynamodb_seating_service, seating_service
from app.services.export_service import generate_seating_csv
from app.services.seating_service import get_job_executor

router = APIRouter(prefix="/api/events", tags=["seating"])

DbSession = Annotated[Session, Depends(get_db)]


@router.post("/{event_id}/validate", response_model=ReadinessReport)
def validate_event(
    event_id: str,
    db: DbSession,
    payload: ValidateRequest | None = None,
) -> ReadinessReport:
    if settings.persistence_backend == "dynamodb":
        return dynamodb_seating_service.validate_event(event_id, payload)
    return seating_service.validate_event(db, event_id, payload)


@router.post(
    "/{event_id}/optimization-jobs",
    response_model=OptimizationJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_optimization_job(
    event_id: str,
    payload: OptimizationJobCreate,
    db: DbSession,
    executor: Annotated[Executor, Depends(get_job_executor)],
) -> OptimizationJobResponse:
    if settings.persistence_backend == "dynamodb":
        return dynamodb_seating_service.create_job(event_id, payload)
    return seating_service.create_job(db, event_id, payload, executor)


@router.get(
    "/{event_id}/optimization-jobs/{job_id}",
    response_model=OptimizationJobResponse,
)
def get_optimization_job(
    event_id: str,
    job_id: str,
    db: DbSession,
) -> OptimizationJobResponse:
    if settings.persistence_backend == "dynamodb":
        return dynamodb_seating_service.get_job(event_id, job_id)
    return seating_service.get_job(db, event_id, job_id)


@router.get(
    "/{event_id}/plans",
    response_model=list[SeatingPlanSummary],
)
def list_plans(
    event_id: str,
    db: DbSession,
) -> list[SeatingPlanSummary]:
    if settings.persistence_backend == "dynamodb":
        return dynamodb_seating_service.list_plans(event_id)
    return seating_service.list_plans(db, event_id)


@router.get(
    "/{event_id}/plans/latest-finalized",
    response_model=SeatingPlanDetail,
)
def get_latest_finalized_plan(
    event_id: str,
    db: DbSession,
) -> SeatingPlanDetail:
    if settings.persistence_backend == "dynamodb":
        return dynamodb_seating_service.get_latest_finalized_plan(event_id)
    return seating_service.get_latest_finalized_plan(db, event_id)


@router.get(
    "/{event_id}/plans/{plan_id}",
    response_model=SeatingPlanDetail,
)
def get_plan(
    event_id: str,
    plan_id: str,
    db: DbSession,
) -> SeatingPlanDetail:
    if settings.persistence_backend == "dynamodb":
        return dynamodb_seating_service.get_plan(event_id, plan_id)
    return seating_service.get_plan(db, event_id, plan_id)


@router.post(
    "/{event_id}/plans/{plan_id}/preview-move",
    response_model=MovePreview,
)
def preview_move(
    event_id: str,
    plan_id: str,
    payload: MoveRequest,
    db: DbSession,
) -> MovePreview:
    if settings.persistence_backend == "dynamodb":
        return dynamodb_seating_service.preview_move(event_id, plan_id, payload)
    return seating_service.preview_move(db, event_id, plan_id, payload)


@router.post(
    "/{event_id}/plans/{plan_id}/moves",
    response_model=SeatingPlanDetail,
    status_code=status.HTTP_201_CREATED,
)
def apply_move(
    event_id: str,
    plan_id: str,
    payload: MoveRequest,
    db: DbSession,
) -> SeatingPlanDetail:
    if settings.persistence_backend == "dynamodb":
        return dynamodb_seating_service.apply_move(event_id, plan_id, payload)
    return seating_service.apply_move(db, event_id, plan_id, payload)


@router.patch(
    "/{event_id}/plans/{plan_id}/assignments/{guest_id}/lock",
    response_model=SeatingPlanDetail,
)
def change_lock(
    event_id: str,
    plan_id: str,
    guest_id: str,
    payload: LockChangeRequest,
    db: DbSession,
) -> SeatingPlanDetail:
    if settings.persistence_backend == "dynamodb":
        return dynamodb_seating_service.change_lock(event_id, plan_id, guest_id, payload)
    return seating_service.change_lock(
        db, event_id, plan_id, guest_id, payload
    )


@router.post(
    "/{event_id}/plans/{plan_id}/finalize",
    response_model=SeatingPlanDetail,
)
def finalize_plan(
    event_id: str,
    plan_id: str,
    payload: FinalizeRequest,
    db: DbSession,
) -> SeatingPlanDetail:
    if settings.persistence_backend == "dynamodb":
        return dynamodb_seating_service.finalize_plan(event_id, plan_id, payload)
    return seating_service.finalize_plan(db, event_id, plan_id, payload)


@router.get(
    "/{event_id}/plans/{plan_id}/diff",
    response_model=PlanDiff,
)
def get_plan_diff(
    event_id: str,
    plan_id: str,
    previous_plan_id: str,
    db: DbSession,
) -> PlanDiff:
    if settings.persistence_backend == "dynamodb":
        return dynamodb_seating_service.get_plan_diff(event_id, plan_id, previous_plan_id)
    return seating_service.get_plan_diff(
        db, event_id, plan_id, previous_plan_id
    )


@router.get(
    "/{event_id}/plans/{plan_id}/export",
)
def export_plan(
    event_id: str,
    plan_id: str,
    db: DbSession,
):
    """Export a finalized seating plan as CSV.

    Returns 404 if plan not found or cross-event.
    Returns 409 if plan is outdated, invalid, or not finalized.
    """
    if settings.persistence_backend == "dynamodb":
        plan = dynamodb_seating_service.get_plan(event_id, plan_id)
    else:
        plan = seating_service.get_plan(db, event_id, plan_id)

    # Check plan is current (input_version matches event version)
    if plan.outdated:
        from app.core.exceptions import DomainError
        raise DomainError("Plan is outdated", 409)

    # Check plan is valid
    if not plan.validation_report.valid:
        from app.core.exceptions import DomainError
        raise DomainError("Plan is invalid and cannot be exported", 409)

    # Check plan is finalized
    if plan.status != "finalized":
        from app.core.exceptions import DomainError
        raise DomainError("Only finalized plans can be exported", 409)

    csv_bytes, filename = generate_seating_csv(plan)

    from fastapi.responses import Response
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
