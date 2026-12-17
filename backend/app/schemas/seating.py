from enum import Enum

from pydantic import BaseModel, Field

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
