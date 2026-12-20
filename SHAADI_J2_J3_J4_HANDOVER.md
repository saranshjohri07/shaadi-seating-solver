# Shaadi Seating Solver — J2, J3 & J4 integration handover

**Date:** 20 December 2026 (IST)  
**Developers:** Saransh (Developer 1 / application), Harshika (Developer 2 / solver)  
**Audience:** Both developers; engineering handover before final cloud integration and frontend development.  
**Baseline:** `main` at `2acc8518a8a93ce64fc4c6b8b4b9c36f4d39a9d7` (both cloud persistence PRs merged).

> **J2 is the shared DynamoDB foundation. J3 and J4 are the mutually confirmed integration contracts, not additional features to rebuild.** The user confirmed the joint freeze. The latest implementation must satisfy these agreements and the existing external API. Do not reopen the design or add alternate endpoints unnecessarily.

## Executive checkpoint

| Milestone | Status / evidence |
|---|---|
| J2 common DynamoDB foundation and follow-up | Merged and tested; five AWS tables active |
| J3 snapshot, job lifecycle, execution and publication contract | Joint freeze confirmed; snapshot code and solver persistence merged; live workflow verification still required |
| J4 application and API contract | Joint freeze confirmed; 30 existing operations audited; preserve their DTOs and behavior |
| Dev 2 cloud solver persistence PR #15 | Merged: `5b504ed`; solver repositories, handler, packaging, IAM/workflow definitions, deployment scripts and tests |
| Dev 1 cloud application PR #16 | Merged: `2acc851`; feature commit `5c1d1948c712f5b16f9015245db8b187133efad5` |
| Combined local Docker regression (merged baseline) | **385 passed, 5 skipped, 0 failed, 1 deprecation warning; Ruff clean** (95.10 s; Moto installed, dummy AWS credentials) |
| AWS application slice | Deployed and live-verified; application-v2 image, 16 API Gateway routes including health |
| Live application import | 400 synthetic guests persisted; 1.09 s measured for CSV import only, not solver runtime |
| Dev 2 AWS solver/workflow | Latest known configuration is provisioned solver Lambda; final deployment and live workflow await Dev 2 confirmation |
| Frontend | Not yet implemented at handover; can scaffold React + TypeScript + Vite independently, jointly brainstorm design |

**Status vocabulary:** “merged” means source is on main; “local verified” means tests actually ran; “deployed” means the AWS resource/image was observed; “live verified” means actual service requests succeeded. Merging does not redeploy a Lambda image. A successful local test is not an AWS end-to-end solve.

This handover reconciles the supplied J3 v2 draft, J4 API audit and subsequent decisions/results. The precise final Dev 2 source was not independently re-audited from a checked-out repository here; implementation-specific edge cases below are acceptance checks, not claims of completed live behavior. Where the earlier drafts conflict with the confirmed corrections, use the corrected contracts below.

---

# Part A — J2: shared DynamoDB foundation

## A1. Architecture and configuration

Local development remains SQLite + SQLAlchemy by default. Cloud persistence uses DynamoDB via repositories behind the same FastAPI routes. The solver remains independent of ORM/HTTP and consumes typed inputs. AWS region: **ap-south-1 (Mumbai)**. ECR and both Lambdas are in this region.

Shared Pydantic settings in `backend/app/core/config.py`:

| Setting / environment variable | Default or agreed value |
|---|---|
| `PERSISTENCE_BACKEND` | `sqlite` locally; `dynamodb` explicitly for both cloud runtimes |
| `AWS_REGION` | via AWS SDK/runtime or explicit region; `ap-south-1` deployment (Lambda supplies AWS_REGION) |
| `EVENTS_TABLE` | `shaadi-events` |
| `CONSTRAINTS_TABLE` | `shaadi-constraints` |
| `JOBS_TABLE` | `shaadi-jobs` |
| `PLANS_TABLE` | `shaadi-plans` |
| `SNAPSHOTS_TABLE` | `shaadi-snapshots` |
| `STATE_MACHINE_ARN` | Optional locally; required for cloud async job dispatch; set once workflow ARN is confirmed |
| `SOLVER_TIME_LIMIT_SECONDS` | 30 default; workflow deployment may tune up to agreed cap based on benchmark |
| `SOLVER_NUM_WORKERS` | 4 default; tune with Lambda resources/test evidence |
| `CORS_ORIGINS` | `http://localhost:5173` default; configure actual frontend origin at integration |
| `DATABASE_URL` | SQLite local; no local DB initialization or interrupted SQLite job recovery against cloud jobs |

Use SDK credential provider chain; Lambda uses its IAM execution role. Never embed access keys in code, Lambda env, browser bundles or Git. Dev 2's IAM user and the runtime roles are distinct.

## A2. Five tables and exact key contract

Each table uses two STRING attributes: partition key `pk` (HASH), sort key `sk` (RANGE), on-demand billing `PAY_PER_REQUEST`. All are active; no GSI is required for the current access patterns.

**Common partition key: `EVENT#{event_id}`.** All IDs are existing opaque strings; production job IDs are UUIDs. Never reject non-UUID fixture IDs merely because production uses UUIDs.

| Table | Item | Exact sort key |
|---|---|---|
| shaadi-events | Event metadata | `META` |
| shaadi-events | Family | `PEOPLE#{revision}#FAMILY#{family_id}` |
| shaadi-events | Guest | `PEOPLE#{revision}#GUEST#{guest_id}` |
| shaadi-events | Venue table | `VENUE#{revision}#TABLE#{table_id}` |
| shaadi-constraints | Constraint | `RULESET#{revision}#CONSTRAINT#{constraint_id}` |
| shaadi-jobs | Job | `JOB#{job_id}` |
| shaadi-plans | Plan manifest | `PLANMETA#{plan_id}` |
| shaadi-plans | Assignment chunk | `PLANASSIGN#{plan_id}#{chunk_number:06d}` |
| shaadi-snapshots | Snapshot manifest | `SNAPSHOT#{snapshot_id}#META` |
| shaadi-snapshots | Snapshot part | `SNAPSHOT#{snapshot_id}#PART#{part_number:06d}` |

Chunk/part numbering is one-based, six-digit zero-padded: 000001 through 999999. Non-integer (including bool) and out-of-range values are invalid. Lexicographic key order agrees with numerical order.

Event `META` stores the event DTO plus **version, people_revision, venue_revision, ruleset_revision**. The three revision values are opaque tokens; the Dev 1 implementation uses UUID strings. Active records belong to their current revision. A snapshot is not “the latest version of mutable data”; it is a coherent immutable input captured against a particular event version.

Access patterns:
- Get single event metadata with consistent read.
- List events via paginated Scan filtered to `sk=META` (no index needed for the hackathon).
- Query one event partition and exact active-revision prefix for families/guests/tables/rules.
- Write new records under a new revision, then atomically/conditionally update META revision pointer and version. Do not delete or overwrite currently active records before switching.
- Re-read META after consistent input assembly; retry boundedly or return 409 if version or any relevant revision changed. Display-only changes can alter a revision without incrementing seating version; the coherence check must still notice.
- Plan lists query PLANMETA prefix; only READY manifests are visible. Read ordered assignment chunks by plan prefix; preserve historical plans.
- Snapshot manifests and parts use their exact prefixes; incomplete staging is invisible.

Do not recreate tables or introduce another index/table without a demonstrated need. Keep DynamoDB item sizes and transaction limits in mind; a 400-guest batch must not be a single oversized transaction.

## A3. Shared primitives and follow-up (implemented)

Module: `backend/app/core/dynamodb.py`. The post-follow-up source was actually captured in the persistence audit.

| Helper | Contract |
|---|---|
| `get_dynamodb_client()` | Lazily cached boto3 low-level client; credentials via SDK chain |
| `event_pk(event_id)`, `event_meta_sk()` | Shared partition and META key construction |
| `family_sk(revision, family_id)`, `guest_sk(revision, guest_id)`, `venue_table_sk(revision, table_id)`, `constraint_sk(revision, constraint_id)` | Shared revision-key constructors |
| `job_sk(job_id)`, `plan_meta_sk(plan_id)`, `plan_assignment_sk(plan_id, chunk_number)`, `snapshot_meta_sk(snapshot_id)`, `snapshot_part_sk(snapshot_id, number)` | Shared job/plan/snapshot key constructors, enforce numbering |
| `serialize_item(item)` | Plain dict -> low-level DynamoDB AttributeValue map; recursive float -> Decimal(str(value)) |
| `deserialize_item(item)` | AttributeValue map -> Python values, preserves Decimal precision |
| `to_json_compatible(value)` | Recursive finite integral Decimal -> int; fractional Decimal -> float; JSON-compatible lists/dicts/scalars; reject unsupported types and non-finite Decimal |
| `query_all(client, **query)` | Paginate with LastEvaluatedKey/ExclusiveStartKey; ConsistentRead defaults to True, preserves explicitly supplied override; returns raw items |
| `batch_write_all(client, request_items, *, max_attempts=5, base_delay=0.1)` | Chunk at 25 requests; retry only unprocessed writes with bounded exponential backoff (cap 2 s); fail if exhausted; no atomicity or hidden commits |
| `transact_write(client, operations, *, client_request_token=None)` | 1–100 ordered operations, forwards conditions and optional idempotency token; returns SDK result; propagates ClientError including CancellationReasons when present; no hidden retries |
| `create_test_tables(client, config=None)` | Injected Moto test client, creates identical five-table schema; do not use for live provisioning |

For single GetItem use `ConsistentRead=True` explicitly when needed. Decode at the repository boundary with `to_json_compatible(deserialize_item(...))`. Do not reimplement numerical or key helpers in each repository. Do not assume batch writes are atomic.

Test evidence: original J2 targeted 8 passed, Docker regression 362 passed/5 skipped, Ruff passed. Follow-up targeted 15 passed; initial lint findings corrected and user confirmed merge. Combined regression subsequently 385 passed/5 skipped and Ruff clean. Follow-up covered numeric conversion, non-finite rejection, 1-based keys, test schema, and existing helper contracts.

---

# Part B — J3: snapshot, dispatch, solver and publication contract

## B1. Resolve the version notation and shared interface

**Important correction to J3 v2:** internal `OptimizationInput.event_version` is the existing Pydantic field (not `input_version`). Job/plan records, snapshot manifest, and Step Functions input use `input_version`. Check that all three represent the same event version at capture/dispatch/publication.

Dev 1 shared snapshot module: `backend/app/services/dynamodb_snapshot_service.py`.
- `build_optimization_input(event_id, event_version=None) -> OptimizationInput`: coherent active people/venue/rules read; reject requested version mismatch. Caller must explicitly supply mode, previous assignments and locked assignments for reflow.
- `create_snapshot(event_id, optimization_input) -> snapshot_id`: immutable capture.
- `load_snapshot(event_id, snapshot_id) -> OptimizationInput`: verified reconstruction.
- `SnapshotIntegrityError`: invalid/missing/corrupted snapshot.

Dev 2 merged an additional snapshot repository and compatibility modules. Ensure both sides use one compatible persisted format and interface; test cross-implementation round-trip (Dev 1 writes, Dev 2 reads) rather than assuming two locally passing implementations interoperate. No duplicate physical tables or incompatible new DTOs.

## B2. Snapshot serialization and publication

1. Check event ID and current event META.version against typed input.event_version. Snapshot input includes the exact existing guests, tables, constraints, previous assignments, locked assignments and mode. Read consistently using revision pointers.
2. Serialize via model_dump_json(), encode UTF-8 bytes. Hash the original bytes with SHA-256; record total byte length.
3. Split into parts of **at most 256 KiB (262,144 bytes)**, not characters. Retreat cut point if next byte is a UTF-8 continuation byte; never split a code point. Number parts from 000001.
4. Store text in each immutable part item: pk, sk, event_id, snapshot_id, part_number, byte_length, data. Conditional Put with attribute_not_exists(pk).
5. Publish META **last**. Fields: pk, sk, snapshot_id, event_id, input_version, part_count, total_bytes, checksum (hex SHA-256), schema_version (Dev 1 uses 1), created_at (ISO UTC).
6. Dev 1's implemented manifest publication uses an ordered DynamoDB transaction with event META version ConditionCheck plus conditional snapshot manifest Put. A changed version must not publish snapshot. A missing META means not published; partial parts or failed stage are never read as a complete snapshot.
7. Loader uses consistent GetItem for manifest, paginated consistent Query for parts, verifies identity, supported schema, exact part sequence/count, individual byte lengths <= cap, total byte count and SHA-256, validates JSON with OptimizationInput.model_validate_json, and verifies input event/version against manifest.
8. Load integrity failure is a failed job with sanitized diagnostics, not a retryable solver success or partial plan.

Plan detail reconstructs the same public input_snapshot dictionary. Keep snapshots immutable; derived plans after moves/locks must preserve historic snapshots (new immutable derived snapshot or equivalent correct reconstruction). Do not store an oversized duplicate input in a single job or plan item.

## B3. Jobs and dispatch

| Transition | Guard / owner |
|---|---|
| create queued | Conditional Put; same event and snapshot/input version, event-version check, no duplicate job ID |
| queued -> running; permitted running retry | Conditional update, fenced active attempt |
| running -> completed | Conditional publication / completion; plan only if valid candidate published |
| running -> stale | Conditional guard, changed event version; no plan ID |
| queued/running -> failed | Conditional guard; sanitized error, never overwrite terminal job |
| terminal -> anything | Forbidden (completed, failed, stale are immutable) |

Job IDs use existing UUID generator (36 chars, letters/digits/hyphens, suitable Step Functions names). Keep attempts counter and reserved plan ID for idempotency; expose plan_id only for completed job with published valid plan.

Cloud dispatch uses **Standard Step Functions**, not Express. Persist snapshot then conditionally create queued job; dispatch using:

```json
{
  "event_id": "existing-event-id",
  "job_id": "existing-job-uuid",
  "snapshot_id": "published-snapshot-id",
  "input_version": 7
}
```

StartExecution(name=job_id, input=deterministic JSON of these four fields). No guest records or large payloads in state input. Event-scoped GET polling reads job consistently and returns unchanged OptimizationJobResponse.

**Confirmed review corrections vs older draft:**
- Treat ExecutionAlreadyExists as success only after verifying same job/input (and that existing execution genuinely corresponds to it); a name collision/different input is not success.
- Reconcile ambiguous StartExecution failures before marking a job terminal. Use bounded, safe recovery for queued jobs where dispatch outcome is unknown; do not allow duplicate publication or silently abandon jobs. Grant only any needed scoped reconciliation actions (e.g. DescribeExecution) when actual code requires them.
- Record execution_arn conditionally when absent and identity matches, even if job already moved to running or terminal; do not overwrite recorded ARN. Do not require status=queued to record it.
- State machine Catch preserves original event_id/job_id; stores sanitized error details and never modifies terminal records.
- Local PERSISTENCE_BACKEND=sqlite continues using existing local runner; DynamoDB uses the actual workflow behind the same POST/GET paths.

## B4. Solver handler, plan publication, outcomes

Solver Lambda payload: the four identifiers/version above; return small outcome `{job_id, plan_id, status}` only. Read job consistently, validate job/snapshot/event/version, exit safely when terminal; conditionally claim/resume with attempt fencing. Load verified snapshot and solve using existing CP-SAT code, with independent validation. Only confirmed guests seated; hard constraints cannot be violated. An early event version check may save compute; final publication check is authoritative.

Staging:
- PLANMETA with publication_state=WRITING, assignment chunk count and assignment count (plus existing job/plan/snapshot metadata).
- Write chunks with one-based keys; only READY manifests visible to readers.
- Use attempt isolation/fencing so overlapping/retried attempts cannot corrupt an existing READY plan or mutate its assignments. Reserved plan ID does not by itself protect concurrent writes. A retry may never overwrite READY or replace its assignment data. Exact lease/fencing implementation must be verified against Dev 2's merged source/tests and live/replay checks; do not assume the earlier draft's unconditional rewrite is safe.
- Publish via transaction with caller-defined ordering for cancellation-reason interpretation:

| Index | Operation |
|---:|---|
| 0 | ConditionCheck events META.version == input_version |
| 1 | Conditional plan WRITING -> READY (active attempt/expected manifest) |
| 2 | Conditional running job -> completed, matching active attempt; set plan_id |

On cancellation caused by event version mismatch, mark running job stale, leave staged plan unpublished. If plan/job guard fails, re-read job; already completed matching published plan -> idempotent result; otherwise classify safely, never expose incomplete data. If CancellationReasons are absent, re-read rather than invent indexes. Retry only bounded transient conflicts/throttling; validation/integrity/solver failure not silently retried as success.

**Outcome contract (unchanged J4 response):**
- OPTIMAL/FEASIBLE + independent valid candidate + matching version -> completed, published plan_id.
- INFEASIBLE/UNKNOWN -> completed with null plan_id and actual solver_status/diagnostics (not generic failure or fabricated plan).
- MODEL_INVALID, invalid candidate, integrity/internal execution failure -> failed, null plan_id, sanitized error/real diagnostics.
- Changed-version / stale job -> stale, null plan_id; early detection can have null solver_status.
- Keep terminal states distinct from solver outcomes. The older local negative-outcome path does not recheck version; verify the actual agreed negative-outcome stale precedence in integrated tests, not an invented new rule. No public DTO/enum change is authorized.
- Internal runtime_seconds, moved_guest_count, validation_report, preference_score retain real solver values. Public job schema exposes only J4 fields; historical metrics must not be fabricated.

## B5. Workflow definition and AWS setup

Standard state machine: RunSolver, MarkFailed, Succeed/Fail. Invoke solver Lambda, handle service/throttle/SDK transient failures with bounded retry/backoff (J3 draft at most two attempts/retries configured; confirm actual ASL semantics). Do not retry algorithmic failure as if it were infrastructure failure. Catch preserves initial identifiers; MarkFailed conditionally updates `shaadi-jobs` item (EVENT#event_id / JOB#job_id) only if queued/running; already terminal -> safe no-op. CloudWatch error logging, execution data disabled; sanitize failure messages.

J3 proposed solver tier: 4–6 GB memory, solver cap ~60 s, Lambda timeout ~180 s, task timeout ~200 s. These are targets, not measured performance claims; size/tune with actual tests. Latest observed existing function was 2048 MB / 60 s; Dev 2 must confirm final actual config, image digest and small/400-guest results. Application Lambda is 512 MB / 30 s; job submit must return quickly, never block on solver.

Dev 2 merged:
- `backend/app/solver_lambda_handler.py` and solver entrypoint compatibility modules
- `backend/app/repositories/dynamodb_common.py`, constraint/job/plan/snapshot/publication repositories, persistence composition
- `infra/solver_lambda_v2/Dockerfile`, BUILD.md, solver requirements
- `infra/stepfunctions/shaadi-solver-workflow.asl.json`
- `infra/iam/shaadi-sfn-role/{trust-policy,permissions-policy}.json`
- `scripts/setup-shaadi-sfn-role.ps1`, `scripts/update-shaadi-solver-v2.ps1`, `scripts/deploy-shaadi-solver-workflow.ps1`
- Associated DynamoDB tests

These files are **merged**, not proof that the cloud deployment scripts have executed. Dev 2 owns solver/workflow provisioning. Dev 1 wires application dispatch configuration and API routing in coordination with Dev 2. Do not run another person's deployment script simultaneously.

---

# Part C — J4: frozen public application API

Audit evidence: full local OpenAPI 3.1.0, API version 0.1.0 (30 operations, 21 source files), captured at J2 baseline e4d2d986487c706d362209b34ef70111ad507c15 in shaadi-j4-audit.json. The user confirms the J3/J4 freeze. Preserve this contract during cloud integration; it is not proof that all 30 routes are already deployed. The latest observed API Gateway had 16 routes (1–16 below). The remaining 14 routes and their DynamoDB adapters/dispatch require integration verification.

## 1. Registered routes (verified against OpenAPI)

All paths below are relative to the API origin. Let `E = /api/events/{event_id}`. IDs are existing opaque string identifiers; production IDs use the existing generator. Do not require fixture IDs to be UUID-only. `T[]` denotes a JSON array of T. All bodies/responses are JSON unless noted. Only the success codes are enumerated in this table; see section 4 for domain and validation errors. Do not introduce /solve, /jobs/{id}, or new API prefixes.

| # | Method | Route | Request | Success / response | Owner |
|---:|---|---|---|---|---|
| 1 | GET | /api/health | — | 200 health object | Shared |
| 2 | GET | /api/events | — | 200 WeddingEvent[] | Dev 1 |
| 3 | POST | /api/events | EventCreate | 201 WeddingEvent | Dev 1 |
| 4 | GET | E | — | 200 WeddingEvent | Dev 1 |
| 5 | PATCH | E | EventUpdate | 200 WeddingEvent | Dev 1 |
| 6 | GET | E/summary | — | 200 EventSummary | Dev 1 |
| 7 | POST | E/families | FamilyGroupCreate | 201 FamilyGroup | Dev 1 |
| 8 | GET | E/families | — | 200 FamilyGroup[] | Dev 1 |
| 9 | POST | E/guests | GuestCreate | 201 Guest | Dev 1 |
| 10 | GET | E/guests | Optional query: search, rsvp_status, family_group_id | 200 Guest[] | Dev 1 |
| 11 | GET | E/guests/{guest_id} | — | 200 Guest | Dev 1 |
| 12 | PATCH | E/guests/{guest_id} | GuestUpdate | 200 Guest | Dev 1 |
| 13 | DELETE | E/guests/{guest_id} | — | 204, no body | Dev 1 |
| 14 | POST | E/guests/import | multipart/form-data, required file | 200 GuestImportResult | Dev 1 |
| 15 | GET | E/venue | — | 200 VenueTable[] | Dev 1 |
| 16 | PUT | E/venue | VenueTableReplace[] | 200 VenueTable[] | Dev 1 |
| 17 | GET | E/constraints | — | 200 Constraint[] | Dev 2 |
| 18 | PUT | E/constraints | ConstraintReplaceItem[] | 200 Constraint[] | Dev 2 |
| 19 | POST | E/validate | Optional ValidateRequest (or null/omitted) | 200 ReadinessReport | Dev 2 |
| 20 | POST | E/optimization-jobs | OptimizationJobCreate | 202 OptimizationJobResponse | Shared: Dev 1 API dispatch; Dev 2 workflow/solver |
| 21 | GET | E/optimization-jobs/{job_id} | — | 200 OptimizationJobResponse | Shared |
| 22 | GET | E/plans | — | 200 SeatingPlanSummary[] | Dev 2 |
| 23 | GET | E/plans/latest-finalized | — | 200 SeatingPlanDetail | Dev 2 |
| 24 | GET | E/plans/{plan_id} | — | 200 SeatingPlanDetail | Dev 2 |
| 25 | POST | E/plans/{plan_id}/preview-move | MoveRequest | 200 MovePreview | Dev 2 |
| 26 | POST | E/plans/{plan_id}/moves | MoveRequest | 201 SeatingPlanDetail | Dev 2 |
| 27 | PATCH | E/plans/{plan_id}/assignments/{guest_id}/lock | LockChangeRequest | 200 SeatingPlanDetail | Dev 2 |
| 28 | POST | E/plans/{plan_id}/finalize | FinalizeRequest | 200 SeatingPlanDetail | Shared |
| 29 | GET | E/plans/{plan_id}/diff | Required query: previous_plan_id | 200 PlanDiff | Dev 2 |
| 30 | GET | E/plans/{plan_id}/export | — | 200 text/csv attachment | Dev 1 |

No event-delete, family-edit/delete, standalone RSVP route, separate reflow route, or custom solver status endpoint is registered. RSVP uses PATCH guest; reflow uses POST optimization-jobs with mode=reflow. Keep the static latest-finalized route ahead of dynamic plan ID routing. The health endpoint responds with status="healthy", app name and environment string.

## 2. DTOs and data shapes (verified from app/schemas)

Notation: fields are required unless a default is shown; `?` means nullable, not necessarily omitted. Defaults below are the actual Pydantic defaults. Output values are the existing fields, not new cloud DTOs. IDs are strings; dates are ISO dates; timestamps are ISO datetime strings (existing finalize code stores naive UTC). JSON numeric values must be encodable without leaking DynamoDB Decimal/Binary into the HTTP layer.

### 2.1 Wedding and guest data

| Model | Exact fields and constraints |
|---|---|
| EventCreate | name:string (min length 1); wedding_date:date?=null; expected_guests:int>=0=0 |
| EventUpdate | name:string?=null (min length 1 if string); wedding_date:date?=null; expected_guests:int?=null (>=0 if number); use only explicitly present keys |
| WeddingEvent | EventCreate fields + event_id:string, status:string="draft", version:int=1 |
| EventSummary | event_id; version, total_guests, confirmed_guests, pending_guests, declined_guests, table_count, available_seats, warm_seats, wheelchair_spaces (all integer counts except event_id) |
| FamilyGroupCreate | name:string (min length 1) |
| FamilyGroup | family_group_id:string, event_id:string, name:string (min length 1) |
| GuestRequirements | warm_seating:WarmRequirement="none", wheelchair_access:bool=false |
| GuestPreferences | preferred_zone:Zone?=null |
| GuestCreate | name:string (min length 1), family_group_id:string?=null, rsvp_status:RSVPStatus="pending", requirements:GuestRequirements=defaults, preferences:GuestPreferences=defaults |
| GuestUpdate | name:string?=null (min length 1 if string), family_group_id:string?=null, rsvp_status:RSVPStatus?=null, requirements:GuestRequirements?=null, preferences:GuestPreferences?=null. Explicit keys only; merge explicitly provided nested keys |
| Guest | GuestCreate fields + guest_id:string, event_id:string |
| GuestImportError | row:int, field:string, message:string |
| GuestImportResult | imported_count:int, errors:GuestImportError[]=[], event_version:int |

Enums (case-sensitive JSON values): RSVPStatus = confirmed, pending, declined; WarmRequirement = none, required; Zone = warm, normal, draught.

### 2.2 Venue and constraints

| Model | Exact fields and constraints |
|---|---|
| Position | x:float=0, y:float=0 (service requires finite coordinates) |
| VenueTableCreate | name:string (min length 1), capacity:int>0, zone:Zone="normal", wheelchair_spaces:int>=0=0 (must not exceed capacity), position:Position=defaults, available:bool=true |
| VenueTableReplace | VenueTableCreate + table_id:string?=null |
| VenueTable | VenueTableCreate + table_id:string, event_id:string |
| ConstraintCreate | type:ConstraintType, guest_ids:string[] (min 2, no duplicates, precisely 2 for separate), priority:ConstraintPriority, weight:int=1 (1–100) |
| ConstraintReplaceItem | ConstraintCreate + constraint_id:string?=null |
| Constraint | ConstraintCreate + constraint_id:string, event_id:string |

ConstraintType = together, separate; ConstraintPriority = mandatory, preferred. Both PUT operations accept a **bare JSON array**, not an enclosing object. Omitted IDs create new items; existing IDs preserve identities according to event-scoped replacement rules. Empty array replaces with an empty set. Constraint replacement rejects unknown supplied IDs, duplicate IDs/rules and contradictory mandatory together/separate combinations. Venue service rejects foreign-event and duplicate table IDs; unknown supplied ID behavior depends on repository implementation and must be checked before cloud parity is claimed.

### 2.3 Readiness, asynchronous jobs and solver seam

| Model | Exact fields and constraints |
|---|---|
| ValidateRequest | event_version:int?=null (>=1 if number) |
| ReadinessReport | ready:bool, event_version:int, blockers:string[]=[], warnings:string[]=[] |
| OptimizationJobCreate | mode:OptimizationMode="generate", event_version:int>=1, previous_plan_id:string?=null |
| OptimizationJobResponse | job_id:string, event_id:string, input_version:int, mode:OptimizationMode, status:JobStatus, plan_id:string?=null, error:string?=null, solver_status:SolverStatus?=null, diagnostics:string[]=[] |
| SeatingAssignment | guest_id:string, table_id:string, locked:bool=false |
| ValidationReport | valid:bool, violations:string[]=[] |
| OptimizationInput (internal) | event_id:string, **event_version:int>=1**, mode:OptimizationMode="generate", guests:Guest[], tables:VenueTable[], constraints:Constraint[]=[], previous_assignments:SeatingAssignment[]=[], locked_assignments:SeatingAssignment[]=[] |
| OptimizationResult (internal) | solver_status:SolverStatus, assignments:SeatingAssignment[]=[], validation_report:ValidationReport, preference_score:float?=null (0–100), moved_guest_count:int>=0=0, runtime_seconds:float>=0=0, diagnostics:string[]=[] |

OptimizationMode = generate, reflow. JobStatus = **queued, running, completed, failed, stale** (lowercase). SolverStatus = OPTIMAL, FEASIBLE, INFEASIBLE, UNKNOWN, MODEL_INVALID (uppercase). Keep the two enums separate. Do not change `error` to `error_message`, remove stale, or expose only job_id from POST. The existing 202 response is the complete OptimizationJobResponse.

### 2.4 Seating plans and manual operations

| Model | Exact fields and constraints |
|---|---|
| SeatingPlanSummary | plan_id:string, event_id:string, input_version:int, status:string, solver_status:SolverStatus, preference_score:float?=null, outdated:bool, finalized_at:datetime?=null |
| SeatingPlanDetail | SeatingPlanSummary + validation_report:ValidationReport, assignments:SeatingAssignment[]=[], **input_snapshot:dict** |
| MoveRequest | guest_id:string, table_id:string, event_version:int>=1 |
| MovePreview | valid:bool, violations:string[]=[], score_delta:float?=null |
| LockChangeRequest | locked:bool, event_version:int>=1 |
| FinalizeRequest | event_version:int>=1 |
| PlanDiffGuest | guest_id:string, name:string, old_table_id:string?=null, new_table_id:string?=null |
| PlanDiff | retained:PlanDiffGuest[]=[], moved:PlanDiffGuest[]=[], new:PlanDiffGuest[]=[], dropped:PlanDiffGuest[]=[], score_delta:float?=null, stability:float?=null |

Business plan status is draft or finalized in the audited paths. DynamoDB publication_state (WRITING/READY) is a separate internal attribute; never leak it as plan.status. Keep preference_score in the plan, job diagnostics in the job, and return the complete input_snapshot in plan detail. Storing snapshot_id internally does not authorize changing the HTTP payload.

## 3. Behavioral contract

### 3.1 Event versions, RSVP, guests, venue and rules

- New event starts at version 1; wedding name/date/expected guest count and empty family creation do not require optimization version bumps. Frontend uses returned event/summary version; refresh after mutations and before version-checked requests.
- Guest create/delete and actual changes to seating-relevant guest data, constraint edits, seating-relevant venue changes and a successful non-empty CSV import increment the event version once per successful operation/batch. Constraints compare semantic rules, including guest set rather than list order. Venue version changes for table identity/set, capacity, zone, wheelchair spaces and availability; not display-only position/name changes. True no-ops and failures must not increment. **Historical source discrepancy:** original SQLite guest PATCH only skipped empty updates; Dev 1 cloud semantic-no-op behavior was live-tested (version remained unchanged for identical update). Retain regression and verify SQLite/cloud parity (see section 7).
- Event-scoped guest/family/venue/rule references are enforced. Guest delete returns 409 if referenced by an existing constraint. Keep historical snapshots/plans after input changes. Only confirmed guests are seated; retain pending/declined guests in the directory and snapshot. Respect existing solver inactive-rule and lock handling; do not silently delete rules on RSVP changes.
- Guest PATCH merges explicitly supplied nested requirements/preferences. Clear family with family_group_id:null or preferred zone with preferences.preferred_zone:null. Omit unchanged keys. See nullable PATCH edge cases in section 7.
- CSV import: multipart field `file`, filename ending in .csv, UTF-8/UTF-8 BOM. **All six header names are required** (order not prescribed, no extra headers): name,family_group,rsvp_status,warm_seating,wheelchair_access,preferred_zone. Name required per row; other cells may be blank, defaulting to no family, pending, none, false, null. Family name must resolve to an existing unambiguous family in the same event. Bool accepts true/false, 1/0, yes/no, y/n (case-insensitive). Enum values parsed case-insensitively. Exact duplicate rows within a batch are rejected (not name-only dedupe). Validate all before publish, reject invalid batch atomically, bump once; success returns imported_count, empty errors and event_version. Errors are HTTP 422 detail strings with row/field context, not GuestImportResult.errors in a failure response. Header errors row 0; data rows start 1.

### 3.2 Readiness, job creation and polling

Validate returns ready=false with blockers/warnings as HTTP 200, not an exception for an infeasible arrangement. Optional supplied event_version must match or 409. Readiness is not proof of global feasibility.

Generate request example: {"mode":"generate","event_version":7}. Reflow: {"mode":"reflow","event_version":8,"previous_plan_id":"P001"}. Reflow requires existing same-event previous plan (can be outdated); missing field yields 422, wrong/missing plan yields 404. Existing generate path ignores previous_plan_id; UI should omit it.

Job creation checks current version before creation; mismatch is 409. Persist immutable solver input and original request before dispatch. Poll the event-scoped job GET; missing/wrong-event job returns 404. POST returns 202 with the job response; the frontend must tolerate any status already reached, rather than assuming queued is guaranteed at response time. All status outcomes are represented in HTTP 200 polling, not HTTP errors.

| Outcome | Job status | plan_id | error / outcome data |
|---|---|---|---|
| Accepted / running | queued / running | null | error null; solver_status may be null, diagnostics initially empty |
| OPTIMAL/FEASIBLE, independently valid, event version still matches | completed | published plan ID | error null, true solver status/diagnostics |
| INFEASIBLE/UNKNOWN | completed | null | error null, actual solver status/diagnostics |
| MODEL_INVALID, failed validation or internal execution failure | failed | null | sanitized error; solver status/diagnostics when available |
| Version changed before publication of valid candidate | stale | null | error null, retain actual result metadata if available |

The original audited local worker's negative-outcome path records completed without checking the event version again; it never publishes a plan. J3 preserves negative outcomes and distinct stale/failed jobs; verify final implementation precedence for concurrent version changes rather than silently changing behavior. Early stale detection may legitimately have no solver_status. For cloud jobs terminal statuses are immutable and updates conditional. Persist result metadata (solver_status, diagnostics, runtime_seconds, preference_score, validation_report, moved_guest_count) as produced, with no invented values. Public job schema exposes only fields in section 2.3; runtime/movement are currently internal, not additional public fields.

### 3.3 Plans, reflow, comparison, export

- Plan list/read is event scoped. Older plans remain readable with outdated = (plan.input_version != current event.version). Only fully READY items are visible in cloud. No partial assignments or orphan plan should be presented as complete.
- Preview move is read-only: HTTP 200 for accepted/rejected preview (valid, violations, score_delta). Stale/version mismatch returns 409. Apply validates full candidate again, respects hard rules/locks, returns 201 **new draft plan ID**, source unchanged. Lock/unlock likewise returns 200 **new draft plan ID**, source unchanged, consistent lock data in the new plan snapshot. Both operations recheck current version atomically; plan-only changes do not bump event input version.
- Finalize validates current version and full assignment correctness; returns 409 if outdated/invalid. Sets finalized_at on first successful finalize. Re-finalization of same current finalized plan is idempotent and retains timestamp. Other finalized plans remain finalized. The existing test establishes selection by greatest finalized_at with max plan_id tie-break; latest-finalized returns 404 if none. Do not assume that latest is current: use outdated and validation_report.valid to determine export eligibility. Cloud metadata must retain finalized_at and deterministic selection; no new active-plan pointer required. Event status/version is unchanged by finalize in the audited test.
- Diff takes previous_plan_id explicitly; both plans must belong to the event. It classifies intersection and differences in guest assignments into retained, moved, new, dropped. Names are from snapshots (prefer current), stability = 100*retained/(retained+moved) or null if no continuing guests; score_delta=current_score-previous_score or null. No data mutation.
- Reflow uses current input and earlier assignments/eligible locks, preserving historical plan. Respect independent validation and existing optimization behavior.
- CSV export is read-only for a **current, valid, finalized** plan. 404 if missing/cross-event, 409 if outdated/invalid/not finalized. Body is text/csv; charset=utf-8, UTF-8 BOM and header table_id,table_name,guest_id,guest_name; rows sorted by table_id then guest_id. Names sourced from persisted snapshot, formula-prefixed names escaped, filename seating_{event_id}_{plan_id}_{UTC timestamp}.csv via Content-Disposition. Important: generated OpenAPI currently describes a generic JSON 200 for export, while actual handler returns CSV. Preserve runtime behavior; correct OpenAPI response metadata during cloud integration without changing the route.

## 4. Errors and input validation

Existing DomainError handler returns {"detail":"message"} with the assigned HTTP status. FastAPI request validation returns HTTP 422 with detail array. Frontend must handle both.

| Status | Expected use |
|---|---|
| 404 | Missing/cross-event resource, unknown rule/guest/family IDs, no finalized plan |
| 409 | Stale expected event version, outdated/invalid plan operations, invalid move/lock, guest referenced by constraints |
| 422 | Schema/domain input errors, unsupported filters, invalid CSV, missing reflow previous_plan_id, invalid constraint batch |
| 500 | Unexpected failures; sanitize response and internal job errors, never expose private guest data/stack traces |

The generated OpenAPI does not enumerate every domain status. Source behavior and tests supplement it. No custom error-code envelope is being introduced.

## 5. Frontend contract (design-independent)

One configurable API origin, append /api routes once; local localhost:8000 or deployed API Gateway base URL. Keep React TypeScript client typed to section 2. No invented routes, payload wrappers or enums. Handle 204 without JSON and CSV as a file download; expose Content-Disposition only if needed for browser download filename extraction.

- Use real event/summary version; refresh on inputs and 409.
- Render readiness blockers/warnings; ready is not proof of solver global feasibility.
- Poll queued/running, terminate on completed/failed/stale; completed with null plan_id means show actual solver_status and diagnostics. Stale triggers refresh and generate/reflow action. Do not treat negative outcome as a plan or fake status.
- Display seating from persisted plan.input_snapshot and assignments; historical names/table locations remain consistent. Mark outdated; move/lock returns derived plan ID; refresh selected plan. Do not treat latest-finalized as automatically exportable.
- Use actual measured metrics. No fake plans, fabricated performance or mock solver shown as actual deployed behavior.
- Local SQLite backend and deployed 16 application operations allow initial development now. Finish cloud-dependent features against actual integrated API once ready.
- React + TypeScript + Vite is the agreed foundation. Branding, colors, component design, flow/visual layout and division of UI implementation will be brainstormed jointly; do not lock visual decisions in this document.

## 6. Deployment access and safety

Use synthetic guests only until authorization is implemented and verified. The currently exposed HTTP API had AuthorizationType NONE on all observed routes and CORSConfiguration null at Gateway; CLI requests succeeded, browser CORS not established. FastAPI local CORS default is localhost:5173. Configure exact deployed frontend origin and test preflight, error headers, CSV download; avoid conflicting application and Gateway CORS policies. CORS is not authentication. Agree safe demo access and request throttling/limits before widely distributing the public URL. Do not log personal/relationship data. Budget alerts are not hard spend caps. Rotate any exposed administrator access keys immediately and verify the budget notification email (no key values or secrets here).

## 7. Historical audit findings to check — not new feature requests

| Earlier finding | Integration acceptance |
|---|---|
| Internal J3 input_version vs OptimizationInput.event_version typo | Correct mapping per B1; no public schema change |
| Earlier publication doc only described successful plans | Include no-plan completed and distinct stale/failed outcomes |
| Semantic no-op guest update | Dev 1 cloud live-tested; retain SQLite/cloud parity checks |
| Explicit null name/expected_guests and nested PATCH edge cases | 422 for non-null fields; supported nullable wedding date, family, preferred_zone can be cleared; test actual implementation |
| Malformed/short CSV rows | Return 422 with row/field context; no partially persisted batch |
| Venue/rule IDs and cross-event references | Check omitted/new/existing/foreign/duplicate IDs and replacement behavior, no partial state |
| Negative outcome concurrent version changes | Verify agreed precedence in final implementation, preserve public enum/no-plan behavior |
| Export OpenAPI generic JSON metadata vs CSV runtime | Keep actual text/csv behavior and correct advertised response metadata when integrating |
| Local-only startup, recovery, DB dependency | Cloud must not initialize or mutate SQLite; verify adapter dispatch for every route |
| Numeric/Moto/numbering shared helper follow-ups | Implemented and tested in J2 follow-up |
| Initial J4 review did not include full repository internals | Current combined regression passed; live API parity and all workflow cases still need acceptance |

---

# Part D — Current verified AWS deployment, IAM and handover

## D1. Resource status (observed during Dev 1 verification)

| Resource | Latest reported configuration / evidence | Status |
|---|---|---|
| Region | ap-south-1 | Confirmed |
| DynamoDB | All five J2 tables active, on-demand, pk/sk strings | Verified |
| Application ECR repository | shaadi-application; health-v1 and application-v2 | Verified |
| Application image | application-v2 digest sha256:884a03e94cb72b36f72e74a80d52669678f445e28a2a9e2c1f1240ff48f07615 | Verified prior deployment |
| Application Lambda | shaadi-application; x86_64 Image, 512 MB, 30 s; active/successful, PERSISTENCE_BACKEND=dynamodb | Live application slice verified |
| Solver Lambda | shaadi-solver; x86_64 Image, 2048 MB, 60 s in last CLI listing | Provisioned; final deployed v2/memory/timeout await Dev 2 confirmation |
| HTTP API | shaadi-http-api; ID 5wmkkg9oq7, integration a1ci3ap, $default stage; 16 routes | Verified application slice |
| Base URL | https://5wmkkg9oq7.execute-api.ap-south-1.amazonaws.com | GET /api/health returned production healthy |
| Step Functions | Last owner-side list-state-machines returned [] | Final Standard workflow ARN, status and execution history to be supplied by Dev 2 |
| CloudWatch logs | /aws/lambda/shaadi-application and /aws/lambda/shaadi-solver, both retention 7 days; stored logs observed | Verified |
| AWS budget | shaadi-hackathon-budget, USD 1 monthly alert, healthy, reported actual 0 USD at creation (includes credits) | Configured; verify recipient email; not spending limit |
| Account | Assumed AccountFullAccessRole used successfully; root password/access keys absent | Account observed; do not create root credentials just to enable MFA |

Dev 1 live smoke: health/list/create/read/patch event, family create/list, guest CRUD, venue replace/read, summary, expected deleted guest 404, synthetic CSV import all passed. Event version sequence 1 -> 2 -> 3 -> 4 -> 5 -> 6 -> 7; metadata/family/no-op patches unchanged. Final 400 persisted guests and version 7; import elapsed 1.09 s. This is **not** an end-to-end solver benchmark. Targeted Dev 1 cloud tests 6 passed (CRUD/version, cross-event/ref constraint, atomic 400 guests, conditional revision conflict, snapshot roundtrip/corruption, multi-part UTF-8). Combined main regression 385 passed, 5 skipped, one Starlette deprecation warning, Ruff clean. Skipped tests must not be counted as passed.

## D2. Developer access vs Lambda vs Step Functions

Dev 2 programmatic identity `shaadi-dev2-hackathon` has AdministratorAccess and no IAM permissions boundary. STS identified expected user; **40/40 region-aware DynamoDB simulations allowed** (8 actions across five tables: GetItem, PutItem, UpdateItem, DeleteItem, Query, Scan, BatchWriteItem, ConditionCheckItem). Earlier simulated explicitDeny for both developer identities was due to missing aws:RequestedRegion context; supplying ap-south-1 returned AllowedByOrganizations=true and allowed. Do not create more identities or change organization safeguards. Actual Dev 2 service operations still need confirmation from her own securely configured profile. Broad developer admin is a temporary hackathon choice, not required for runtime and not a production recommendation. Revoke exposed keys and narrow/remove temporary credentials after handover.

Application execution role `shaadi-application-lambda-role`: Lambda trust (lambda.amazonaws.com), AWSLambdaBasicExecutionRole (CloudWatch), inline policies shaadi-application-data-access-v1 and shaadi-application-integration-data-v1.
Solver execution role `shaadi-solver-lambda-role`: same Lambda trust and logging managed policy, inline shaadi-solver-data-access-v1. Neither runtime role has AdministratorAccess.

Exact data action matrix from inspected IAM policy documents (DynamoDB action prefix omitted for brevity):

| Table | Application Lambda | Solver Lambda |
|---|---|---|
| shaadi-events | GetItem, Query, Scan, PutItem, UpdateItem, BatchWriteItem, ConditionCheckItem | GetItem, ConditionCheckItem |
| shaadi-constraints | GetItem, Query, PutItem, UpdateItem, BatchWriteItem, ConditionCheckItem | None needed directly (solver uses snapshot) |
| shaadi-snapshots | GetItem, Query, PutItem | GetItem, Query |
| shaadi-jobs | GetItem, Query, PutItem, UpdateItem, ConditionCheckItem | GetItem, UpdateItem, ConditionCheckItem |
| shaadi-plans | GetItem, Query, PutItem, UpdateItem, BatchWriteItem, ConditionCheckItem | GetItem, Query, PutItem, UpdateItem, BatchWriteItem, ConditionCheckItem |

These cover the intended data paths, not every possible future API operation. A direct DeleteItem or cleanup operation, BatchGetItem, or additional reconciliation action needs specific source evidence and scoped IAM if used; avoid broad permissions. DynamoDB transactional writes require their underlying Put/Update/Get/Delete/ConditionCheck actions. Application snapshot manifest transaction uses events ConditionCheck and snapshots Put.

Remaining workflow permissions:
- Application role: states:StartExecution scoped to actual state machine ARN; only required reconciliation actions scoped appropriately.
- Step Functions role: trust states.amazonaws.com, limited to the intended account/workflow when feasible; lambda:InvokeFunction on actual solver function/alias and dynamodb:UpdateItem on shaadi-jobs for conditional MarkFailed, required workflow logging delivery permissions. Inspect the final ASL and policy documents.
- Dev 1 sets STATE_MACHINE_ARN in application Lambda, ensures both cloud runtimes have correct table config, preserves existing environment settings and IAM policies during updates.

## D3. Developer 1 closure and Developer 2 confirmation

**Developer 1 completed**: J2 account/region/table setup, shared helper follow-up; application CRUD, version/revision, CSV import, snapshot build/load; application container build/runtime; ECR push and Lambda update; scoped data role grants; API Gateway 15 application + health routes; live smoke; account budget and CloudWatch retention; feature branch commit/push, PR #16 merge and combined main tests. The remaining **application-side work is joint integration**, not a second implementation.

**Developer 2 — please report actual status/evidence, not just file/PR existence**:

- [ ] Sync latest main baseline (or report newer commit) and identify final branch/commit.
- [ ] Confirm constraint repository cloud CRUD, revision switching, same-event isolation, rule and readiness validation.
- [ ] Confirm Dev 1 snapshot -> Dev 2 loader compatibility (version, UTF-8, schema, integrity, previous/locked assignments).
- [ ] Confirm job/plan persistence, conditional transitions, attempts/fencing, no-plan outcomes, publication transaction, stale and failure handling; tests.
- [ ] Confirm solver v2 ECR image URI/digest, actual function state/role, persistence config, memory/timeout/architecture.
- [ ] Confirm Standard Step Functions state machine name/ARN, status, actual execution role, Catch/MarkFailed, error logging.
- [ ] Confirm API/service adapter wiring for constraint/validate, optimization jobs, plans, preview/move/lock/finalize/diff/export. Identify shared integration changes needed from Dev 1. (New repository modules were merged; changed-file listing alone did not establish that the old routers use them.)
- [ ] Confirm live job dispatch/polling and valid four-guest solver run from true cloud data; report job/plan/execution IDs and real outcome.
- [ ] Report 400-guest solver benchmark (runtime, solver status, hard violations, preference score and reflow movement where available) or clearly mark pending.
- [ ] Confirm actual live service access with her own CLI identity and report any missing permission/role/action; no credentials in responses.

Do not overlap writes to shared files or deploy the same resource while the other developer is deploying. Dev 1 owns application Lambda/API Gateway and coordinates application dispatch and export; Dev 2 owns workflow and solver, domain repository implementation; jointly approve shared router/service wiring and final behavior.

## D4. Joint final cloud integration in the fastest reliable order

1. Sync same main commit; do not rerun the branch merge that is already done. If code changes needed use one coordinated integration branch, coordinate shared editor, test, review PR. Preserve both prior merges.
2. Confirm Dev 2 workflow/solver actually deployed and ready; inspect state machine definition/ARN/role and solver resolved image digest before app changes.
3. Verify existing API routers/services select DynamoDB when persistence_backend=dynamodb; confirm dispatch implementation and compatibility (read existing source, do not rebuild 30 APIs). Keep SQLite local behavior.
4. Configure app role StartExecution for that exact ARN (plus proven reconciliation permissions), set STATE_MACHINE_ARN, retain original environment/table settings. Build integrated application container from verified combined commit, distinct version tag/digest; push to ECR & update function, wait until Active/Successful. Coordinate solver image commit as well. Avoid saying main merge redeployed AWS automatically.
5. Register remaining route operations #17–30 on same application integration as appropriate; keep #1–16 and current paths. Check resource policy permissions and static path ordering. Verify all 30 operations match audited API, cloud response DTOs and statuses. Configure exact frontend origin and safeguards as part of browser integration.
6. Use synthetic test event: application CRUD -> rule replacement -> validate -> create optimization job (202) -> poll terminal -> get published plan by ID. Confirm snapshot checksum, zero hard violations and correct assignments; correlate job, plan, state machine execution and CloudWatch logs. No fabricated result. Verify normal/negative/stale/failure outcomes; repeat/replay must not overwrite READY or duplicate plans.
7. Verify lock/unlock and preview valid/invalid (preview no write), apply move (new plan ID), RSVP version changes, adaptive reflow and diff (retain old plan), finalize current valid plan, read latest-finalized and export CSV, reject stale/invalid/cross-event. Verify 400-guest actual job and record runtime, score, movement, hard violation count, outcome; not merely CSV import.
8. Combined Docker regression + Ruff after any integration change; use isolated SQLite/Moto and dummy credentials. Record actual failures/skips/known limitations. Smoke both developers on same main commit; approve final integration merge only after verification.
9. Frontend development can begin in parallel from frozen J4. Build with React+TypeScript+Vite, configure API base URL, use real asynchronous polling and errors. Verify Amplify HTTPS, CORS, browser reload/persistence, synthetic demo access, cost/notification and logs. Demo shows actual cloud solution and real metrics.

## D5. Minimal verification commands (PowerShell, read-only unless running tests)

Both developers can synchronize when clean:
```powershell
git status --short
git switch main
git pull --ff-only origin main
git rev-parse HEAD
git log -5 --oneline
```

Combined test command already succeeded at 2acc851 with 385 passed / 5 skipped, Ruff clean; rerun if source changes:
```powershell
docker compose run --build --rm --no-deps `
    -e DATABASE_URL=sqlite:////tmp/test.db `
    -e PERSISTENCE_BACKEND=sqlite `
    -e AWS_ACCESS_KEY_ID=testing `
    -e AWS_SECRET_ACCESS_KEY=testing `
    -e AWS_SESSION_TOKEN=testing `
    -e AWS_DEFAULT_REGION=ap-south-1 `
    -e AWS_EC2_METADATA_DISABLED=true `
    backend sh -c "python -m pip install -r requirements-cloud-test.txt && python -m pytest -q && python -m ruff check ."
```

Review wiring (no changes; do not paste secrets):
```powershell
git grep -n -E "persistence_backend|dynamodb_persistence|state_machine_arn|start_execution" -- backend/app
```

Use each developer's configured profile (below assumes shaadi; change if the profile name differs). No need to recreate user/table/roles:
```powershell
aws sts get-caller-identity --profile shaadi
aws dynamodb list-tables --region ap-south-1 --profile shaadi --no-cli-pager
aws lambda list-functions --region ap-south-1 --profile shaadi --query "Functions[?starts_with(FunctionName, 'shaadi-')].{Name:FunctionName,Role:Role,Memory:MemorySize,Timeout:Timeout,Architecture:Architectures,Package:PackageType}" --no-cli-pager
aws stepfunctions list-state-machines --region ap-south-1 --profile shaadi --no-cli-pager
aws lambda get-function --function-name shaadi-solver --region ap-south-1 --profile shaadi --query "{Name:Configuration.FunctionName,State:Configuration.State,UpdateStatus:Configuration.LastUpdateStatus,Image:Code.ResolvedImageUri,Persistence:Configuration.Environment.Variables.PERSISTENCE_BACKEND}" --no-cli-pager
aws apigatewayv2 get-routes --api-id 5wmkkg9oq7 --region ap-south-1 --profile shaadi --query "Items[].{Route:RouteKey,Auth:AuthorizationType,Target:Target}" --output table --no-cli-pager
aws logs describe-log-groups --log-group-name-prefix "/aws/lambda/shaadi-" --region ap-south-1 --profile shaadi --query "logGroups[].{Name:logGroupName,Retention:retentionInDays}" --no-cli-pager
```

To check IAM simulations, supply the actual regional context `--context-entries "ContextKeyName=aws:RequestedRegion,ContextKeyValues=ap-south-1,ContextKeyType=string"`; note IAM simulation is not a live request. Do not use real keys in the test container or share credential values.

## D6. Source and evidence references

- J2 baseline source captured in `shaadi-persistence-audit.json` (post-follow-up config and core/dynamodb.py); J2 initial AWS table creation/describe logs; foundation tests and follow-up tests.
- J3 source: `J3 Contract Snapshot, Dispatch and Step Functions (v2).md` (earlier draft, amended by confirmed J3/J4 discussion).
- J4 source: `J4_API_CONTRACT.md` and `shaadi-j4-audit.json` (OpenAPI/source extraction at e4d2d986487c706d362209b34ef70111ad507c15). All 30 route and DTO details retained above; workflow and deployment status updated.
- `shaadi-application-dynamodb.patch` (Dev 1 implementation; snapshot manifest transaction and coherent active revision reads).
- Project roadmap, backend specification and Developer 1/2 tasks.
- User terminal evidence Dec 20, 2026: AWS list/describe/IAM simulation/live app smoke, both PR merges, main pull at 2acc851, 385-pass combined regression. User expressly confirms J3/J4 frozen.

**Bottom line:** J2 infrastructure, J3/J4 contracts, Dev 1 implementation/deployment and both persistence PR merges are complete. Dev 2 independently confirms the actual solver and workflow deployment and missing integration wiring; both then finish the joint cloud acceptance gate. Continue frontend foundation in parallel, without reopening frozen contracts or claiming the complete deployed workflow before live proof.
