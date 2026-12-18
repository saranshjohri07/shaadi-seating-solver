from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.constraint import Constraint
from app.schemas.guest import Guest
from app.schemas.venue import VenueTable


class SolverStatus(str, Enum):
    OPTIMAL = "OPTIMAL"
    FEASIBLE = "FEASIBLE"
    INFEASIBLE = "INFEASIBLE"
    UNKNOWN = "UNKNOWN"
    MODEL_INVALID = "MODEL_INVALID"


class OptimizationMode(str, Enum):
    GENERATE = "generate"
    REFLOW = "reflow"


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    STALE = "stale"


class SeatingAssignment(BaseModel):
    guest_id: str
    table_id: str
    locked: bool = False


class ValidationReport(BaseModel):
    valid: bool
    violations: list[str] = Field(default_factory=list)


class OptimizationInput(BaseModel):
    event_id: str
    event_version: int = Field(ge=1)
    mode: OptimizationMode = OptimizationMode.GENERATE

    guests: list[Guest]
    tables: list[VenueTable]

    constraints: list[Constraint] = Field(default_factory=list)

    previous_assignments: list[SeatingAssignment] = Field(default_factory=list)

    locked_assignments: list[SeatingAssignment] = Field(default_factory=list)


class OptimizationResult(BaseModel):
    solver_status: SolverStatus

    assignments: list[SeatingAssignment] = Field(default_factory=list)

    validation_report: ValidationReport

    preference_score: float | None = Field(default=None, ge=0, le=100)

    moved_guest_count: int = Field(default=0, ge=0)
    runtime_seconds: float = Field(default=0, ge=0)

    diagnostics: list[str] = Field(default_factory=list)


class OptimizationJobCreate(BaseModel):
    mode: OptimizationMode = OptimizationMode.GENERATE
    event_version: int = Field(ge=1)
    previous_plan_id: str | None = None


class OptimizationJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    job_id: str
    event_id: str
    input_version: int
    mode: OptimizationMode
    status: JobStatus
    plan_id: str | None = None
    error: str | None = None
    solver_status: SolverStatus | None = None
    diagnostics: list[str] = Field(default_factory=list)


class SeatingPlanSummary(BaseModel):
    plan_id: str
    event_id: str
    input_version: int
    status: str
    solver_status: SolverStatus
    preference_score: float | None = None
    outdated: bool
    finalized_at: datetime | None = None


class SeatingPlanDetail(SeatingPlanSummary):
    validation_report: ValidationReport
    assignments: list[SeatingAssignment] = Field(default_factory=list)
    input_snapshot: dict


class PlanDiffGuest(BaseModel):
    guest_id: str
    name: str
    old_table_id: str | None = None
    new_table_id: str | None = None


class PlanDiff(BaseModel):
    retained: list[PlanDiffGuest] = Field(default_factory=list)
    moved: list[PlanDiffGuest] = Field(default_factory=list)
    new: list[PlanDiffGuest] = Field(default_factory=list)
    dropped: list[PlanDiffGuest] = Field(default_factory=list)
    score_delta: float | None = None
    stability: float | None = None


class MoveRequest(BaseModel):
    guest_id: str
    table_id: str
    event_version: int = Field(ge=1)


class MovePreview(BaseModel):
    valid: bool
    violations: list[str] = Field(default_factory=list)
    score_delta: float | None = None


class LockChangeRequest(BaseModel):
    locked: bool
    event_version: int = Field(ge=1)


class FinalizeRequest(BaseModel):
    event_version: int = Field(ge=1)


class ValidateRequest(BaseModel):
    event_version: int | None = Field(default=None, ge=1)


class ReadinessReport(BaseModel):
    ready: bool
    event_version: int
    blockers: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)