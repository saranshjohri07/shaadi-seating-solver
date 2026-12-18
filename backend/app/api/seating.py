from concurrent.futures import Executor
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.seating import (
    OptimizationJobCreate,
    OptimizationJobResponse,
    PlanDiff,
    ReadinessReport,
    SeatingPlanDetail,
    SeatingPlanSummary,
    ValidateRequest,
)
from app.services import seating_service
from app.services.seating_service import get_job_executor

router = APIRouter(prefix="/api/events", tags=["seating"])

DbSession = Annotated[Session, Depends(get_db)]


@router.post("/{event_id}/validate", response_model=ReadinessReport)
def validate_event(
    event_id: str,
    db: DbSession,
    payload: ValidateRequest | None = None,
) -> ReadinessReport:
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
    return seating_service.get_job(db, event_id, job_id)


@router.get(
    "/{event_id}/plans",
    response_model=list[SeatingPlanSummary],
)
def list_plans(
    event_id: str,
    db: DbSession,
) -> list[SeatingPlanSummary]:
    return seating_service.list_plans(db, event_id)


@router.get(
    "/{event_id}/plans/{plan_id}",
    response_model=SeatingPlanDetail,
)
def get_plan(
    event_id: str,
    plan_id: str,
    db: DbSession,
) -> SeatingPlanDetail:
    return seating_service.get_plan(db, event_id, plan_id)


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
    return seating_service.get_plan_diff(
        db, event_id, plan_id, previous_plan_id
    )
