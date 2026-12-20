/**
 * TypeScript mirrors of the frozen backend Pydantic schemas (backend/app/schemas/*).
 * Uses const objects instead of TS enums to satisfy erasableSyntaxOnly.
 */

export const RSVPStatus = {
  CONFIRMED: "confirmed",
  PENDING: "pending",
  DECLINED: "declined",
} as const;
export type RSVPStatus = (typeof RSVPStatus)[keyof typeof RSVPStatus];

export const WarmRequirement = {
  NONE: "none",
  REQUIRED: "required",
} as const;
export type WarmRequirement = (typeof WarmRequirement)[keyof typeof WarmRequirement];

export const Zone = {
  WARM: "warm",
  NORMAL: "normal",
  DRAUGHT: "draught",
} as const;
export type Zone = (typeof Zone)[keyof typeof Zone];

export const ConstraintType = {
  TOGETHER: "together",
  SEPARATE: "separate",
} as const;
export type ConstraintType = (typeof ConstraintType)[keyof typeof ConstraintType];

export const ConstraintPriority = {
  MANDATORY: "mandatory",
  PREFERRED: "preferred",
} as const;
export type ConstraintPriority = (typeof ConstraintPriority)[keyof typeof ConstraintPriority];

export const SolverStatus = {
  OPTIMAL: "OPTIMAL",
  FEASIBLE: "FEASIBLE",
  INFEASIBLE: "INFEASIBLE",
  UNKNOWN: "UNKNOWN",
  MODEL_INVALID: "MODEL_INVALID",
} as const;
export type SolverStatus = (typeof SolverStatus)[keyof typeof SolverStatus];

export const OptimizationMode = {
  GENERATE: "generate",
  REFLOW: "reflow",
} as const;
export type OptimizationMode = (typeof OptimizationMode)[keyof typeof OptimizationMode];

export const JobStatus = {
  QUEUED: "queued",
  RUNNING: "running",
  COMPLETED: "completed",
  FAILED: "failed",
  STALE: "stale",
} as const;
export type JobStatus = (typeof JobStatus)[keyof typeof JobStatus];

/* Health */
export interface HealthResponse {
  status: string;
  app: string;
  environment: string;
}

/* Events */
export interface EventCreate {
  name: string;
  wedding_date?: string | null;
  expected_guests?: number;
}

export interface EventUpdate {
  name?: string | null;
  wedding_date?: string | null;
  expected_guests?: number | null;
}

export interface WeddingEvent {
  event_id: string;
  name: string;
  wedding_date: string | null;
  expected_guests: number;
  status: string;
  version: number;
}

export interface EventSummary {
  event_id: string;
  version: number;
  total_guests: number;
  confirmed_guests: number;
  pending_guests: number;
  declined_guests: number;
  table_count: number;
  available_seats: number;
  warm_seats: number;
  wheelchair_spaces: number;
}

/* Families & Guests */
export interface FamilyGroupCreate {
  name: string;
}

export interface FamilyGroup {
  family_group_id: string;
  event_id: string;
  name: string;
}

export interface GuestRequirements {
  warm_seating: WarmRequirement;
  wheelchair_access: boolean;
}

export interface GuestPreferences {
  preferred_zone: Zone | null;
}

export interface GuestCreate {
  name: string;
  family_group_id?: string | null;
  rsvp_status?: RSVPStatus;
  requirements?: GuestRequirements;
  preferences?: GuestPreferences;
}

export interface GuestUpdate {
  name?: string | null;
  family_group_id?: string | null;
  rsvp_status?: RSVPStatus | null;
  requirements?: Partial<GuestRequirements> | null;
  preferences?: Partial<GuestPreferences> | null;
}

export interface Guest {
  guest_id: string;
  event_id: string;
  name: string;
  family_group_id: string | null;
  rsvp_status: RSVPStatus;
  requirements: GuestRequirements;
  preferences: GuestPreferences;
}

export interface GuestImportError {
  row: number;
  field: string;
  message: string;
}

export interface GuestImportResult {
  imported_count: number;
  errors: GuestImportError[];
  event_version: number;
}

/* Venue */
export interface Position {
  x: number;
  y: number;
}

export interface VenueTableCreate {
  name: string;
  capacity: number;
  zone: Zone;
  wheelchair_spaces: number;
  position: Position;
  available: boolean;
}

export interface VenueTableReplace extends VenueTableCreate {
  table_id?: string | null;
}

export interface VenueTable extends VenueTableCreate {
  table_id: string;
  event_id: string;
}

/* Constraints */
export interface ConstraintCreate {
  type: ConstraintType;
  guest_ids: string[];
  priority: ConstraintPriority;
  weight: number;
}

export interface ConstraintReplaceItem extends ConstraintCreate {
  constraint_id?: string | null;
}

export interface Constraint extends ConstraintCreate {
  constraint_id: string;
  event_id: string;
}

/* Seating & Optimization */
export interface SeatingAssignment {
  guest_id: string;
  table_id: string;
  locked: boolean;
}

export interface ValidationReport {
  valid: boolean;
  violations: string[];
}

export interface ValidateRequest {
  event_version?: number | null;
}

export interface ReadinessReport {
  ready: boolean;
  event_version: number;
  blockers: string[];
  warnings: string[];
}

export interface OptimizationJobCreate {
  mode: OptimizationMode;
  event_version: number;
  previous_plan_id?: string | null;
}

export interface OptimizationJobResponse {
  job_id: string;
  event_id: string;
  input_version: number;
  mode: OptimizationMode;
  status: JobStatus;
  plan_id: string | null;
  error: string | null;
  solver_status: SolverStatus | null;
  diagnostics: string[];
}

export interface SeatingPlanSummary {
  plan_id: string;
  event_id: string;
  input_version: number;
  status: string;
  solver_status: SolverStatus;
  preference_score: number | null;
  outdated: boolean;
  finalized_at: string | null;
}

export interface InputSnapshot {
  event_id?: string;
  event_version?: number;
  mode?: OptimizationMode;
  guests?: Guest[];
  tables?: VenueTable[];
  constraints?: Constraint[];
  previous_assignments?: SeatingAssignment[];
  locked_assignments?: SeatingAssignment[];
  [key: string]: unknown;
}

export interface SeatingPlanDetail extends SeatingPlanSummary {
  validation_report: ValidationReport;
  assignments: SeatingAssignment[];
  input_snapshot: InputSnapshot;
}

export interface PlanDiffGuest {
  guest_id: string;
  name: string;
  old_table_id: string | null;
  new_table_id: string | null;
}

export interface PlanDiff {
  retained: PlanDiffGuest[];
  moved: PlanDiffGuest[];
  new: PlanDiffGuest[];
  dropped: PlanDiffGuest[];
  score_delta: number | null;
  stability: number | null;
}

export interface MoveRequest {
  guest_id: string;
  table_id: string;
  event_version: number;
}

export interface MovePreview {
  valid: boolean;
  violations: string[];
  score_delta: number | null;
}

export interface LockChangeRequest {
  locked: boolean;
  event_version: number;
}

export interface FinalizeRequest {
  event_version: number;
}

/* FastAPI / Pydantic error detail shapes */
export interface ValidationErrorIssue {
  loc?: Array<string | number>;
  msg?: string;
  type?: string;
}

export type ErrorDetailPayload = string | ValidationErrorIssue[] | unknown;
