from collections.abc import Sequence

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.models.wedding import OptimizationJob, SeatingPlan
from app.models.wedding import SeatingAssignment as SeatingAssignmentModel
from app.schemas.seating import JobStatus, SeatingAssignment


def create_job(
    db: Session,
    *,
    event_id: str,
    input_version: int,
    mode: str,
    request_payload: dict,
) -> OptimizationJob:
    job = OptimizationJob(
        event_id=event_id,
        input_version=input_version,
        mode=mode,
        status="queued",
        request_payload=request_payload,
    )
    db.add(job)
    db.flush()
    return job


def get_job_by_id(
    db: Session, job_id: str
) -> OptimizationJob | None:
    return db.get(OptimizationJob, job_id)


def get_job(
    db: Session, event_id: str, job_id: str
) -> OptimizationJob | None:
    return db.scalar(
        select(OptimizationJob).where(
            OptimizationJob.job_id == job_id,
            OptimizationJob.event_id == event_id,
        )
    )


def update_job(
    db: Session, job: OptimizationJob, data: dict
) -> OptimizationJob:
    for key, value in data.items():
        setattr(job, key, value)
    db.flush()
    return job


def save_plan(
    db: Session,
    *,
    event_id: str,
    input_version: int,
    solver_status: str,
    preference_score: float | None,
    validation_report: dict,
    input_snapshot: dict,
    assignments: Sequence[SeatingAssignment],
    status: str = "draft",
) -> SeatingPlan:
    plan = SeatingPlan(
        event_id=event_id,
        input_version=input_version,
        status=status,
        solver_status=solver_status,
        preference_score=preference_score,
        validation_report=validation_report,
        input_snapshot=input_snapshot,
    )
    db.add(plan)
    db.flush()
    db.add_all(
        [
            SeatingAssignmentModel(
                plan_id=plan.plan_id,
                guest_id=assignment.guest_id,
                table_id=assignment.table_id,
                locked=assignment.locked,
            )
            for assignment in assignments
        ]
    )
    db.flush()
    return plan


def update_plan(
    db: Session, plan: SeatingPlan, data: dict
) -> SeatingPlan:
    for key, value in data.items():
        setattr(plan, key, value)
    db.flush()
    return plan


def get_latest_finalized_plan(
    db: Session, event_id: str
) -> SeatingPlan | None:
    return db.scalar(
        select(SeatingPlan)
        .where(
            SeatingPlan.event_id == event_id,
            SeatingPlan.status == "finalized",
        )
        .order_by(
            SeatingPlan.finalized_at.desc(), SeatingPlan.plan_id.desc()
        )
        .limit(1)
    )


def list_plans(db: Session, event_id: str) -> list[SeatingPlan]:
    rows = db.scalars(
        select(SeatingPlan)
        .where(SeatingPlan.event_id == event_id)
        .order_by(SeatingPlan.plan_id)
    )
    return list(rows)


def get_plan(
    db: Session, event_id: str, plan_id: str
) -> SeatingPlan | None:
    return db.scalar(
        select(SeatingPlan).where(
            SeatingPlan.plan_id == plan_id,
            SeatingPlan.event_id == event_id,
        )
    )


def list_plan_assignments(
    db: Session, event_id: str, plan_id: str
) -> list[SeatingAssignmentModel]:
    rows = db.scalars(
        select(SeatingAssignmentModel)
        .join(
            SeatingPlan,
            SeatingAssignmentModel.plan_id == SeatingPlan.plan_id,
        )
        .where(
            SeatingAssignmentModel.plan_id == plan_id,
            SeatingPlan.event_id == event_id,
        )
        .order_by(SeatingAssignmentModel.guest_id)
    )
    return list(rows)


def fail_interrupted_jobs(db: Session) -> int:
    result = db.execute(
        update(OptimizationJob)
        .where(
            OptimizationJob.status.in_(
                (JobStatus.QUEUED.value, JobStatus.RUNNING.value)
            )
        )
        .values(
            status=JobStatus.FAILED.value,
            error="interrupted by restart",
        )
    )
    db.flush()
    return result.rowcount


def lock_event_version(db: Session, event_id: str, version: int) -> bool:
    """Take the SQLite write lock only if the event version still matches.

    The caller must commit or roll back the surrounding transaction.
    """
    result = db.execute(
        text(
            "UPDATE events SET version = version "
            "WHERE event_id = :e AND version = :v"
        ),
        {"e": event_id, "v": version},
    )
    return result.rowcount == 1
