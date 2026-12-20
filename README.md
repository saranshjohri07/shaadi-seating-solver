# The Perfect Seat : Shaadi Seating Solver

**Twin Telepathy** · WeMakeDevs Winter Hacks · 17–20 December 2026

**Live preview** — `https://vo0tiiqe28--shaadi-seating-solver-rkd0x9.amplify.app/` · **Demo video** — `https://www.youtube.com/watch?v=a7U8OriPt1s`

> Use synthetic data only. The demo API has no authentication. The Guest Portal previews a selected guest’s experience.

**400 guests, a handful of warm tables and one late RSVP. Who actually needs to move?**

Shaadi Seating Solver assigns guests to tables at Indian winter weddings. It respects mandatory warmth, wheelchair capacity and seating rules, then tries to keep families together and honor preferences. When attendance changes, organizers can compare a revised draft with the original before handing a new seating list to venue staff.

| Evidence | Result |
|---|---|
| Local 400-guest solve, seed 42 | All confirmed guests seated, zero hard-rule violations, FEASIBLE at 30 seconds |
| Local 400-guest reflow | About 2 seconds, zero existing guests moved when compatible space was available |
| AWS end-to-end run | 4 guests, OPTIMAL, separation rule verified |
| Automated checks | 394 passed, 5 optional benchmarks skipped, Ruff clean |

[Try the demo](#try-the-demo) · [Architecture](#architecture) · [Results](#results) · [Local setup](#run-locally) · [API](#api-overview)

## Try the demo

1. **Choose a wedding.** Open a disposable synthetic event in the Organizer Portal. Compare expected attendance with confirmed RSVPs on the dashboard.
2. **Prepare the room.** Add guests individually or import a CSV. Group families, enter table capacities, zones and wheelchair spaces, then add together or separate rules. Leave one guest pending and one compatible seat free.
3. **Generate a plan.** Check readiness, resolve conflicts and start optimization. Inspect a table, preview a manual move or lock an assignment in a draft. Finalize the valid plan.
4. **Change an RSVP.** Open the pending guest in the Guest Portal, confirm attendance, review warmth and wheelchair requirements and save. A preferred zone is optional. Return to the organizer view to see the outdated plan.
5. **Run adaptive reflow.** Compare retained, moved, new and dropped guests. Check that the new arrival has a suitable table. Finalize the revised draft and export the CSV. The previous plan remains available for comparison.

<!-- SCREENSHOTS: Replace this comment with Markdown images for the Guest Portal, dashboard, seating workspace and reflow comparison. Use synthetic data. -->

## How the solver chooses tables

OR-Tools CP-SAT uses Boolean variables for eligible guest–table pairs. The solver removes incompatible choices and groups guests who must sit together using union-find. It searches for assignments that satisfy every mandatory rule, then optimizes weighted preferences. A separate validator checks the proposed assignments before publication.

For example, a guest who requires warmth must sit at a warm table. A guest who simply prefers warmth can take a normal table if that frees the only suitable place for someone else.

## Features

- **Hard rules:** every confirmed guest seated exactly once, table capacity, mandatory warm seating, wheelchair spaces, mandatory together/separate, locked assignments.
- **Soft preferences:** preferred zones, weighted together/separate rules, family cohesion.
- **Independent validation** before any plan is saved. The validator does not reuse the solver's model.
- **Honest outcomes:** `OPTIMAL`, `FEASIBLE`, `INFEASIBLE`, `UNKNOWN`, `MODEL_INVALID`. Infeasible and unknown runs produce no plan.
- **Adaptive reflow** of late RSVPs into a new draft, with a diff of retained, moved, new and dropped guests.
- **Manual control:** read-only move preview, apply as a new draft, lock/unlock, finalize, CSV export.

The system uses explicit guest and organizer inputs. Nothing is inferred from names, and wheelchair spaces are organizer-entered rather than verified route geometry.

## Architecture

```mermaid
flowchart TD
  U[Guest or organizer browser] --> FE[React + TypeScript - Amplify Hosting target]
  FE --> GW[API Gateway HTTP API]
  GW --> APP[Application Lambda - FastAPI]
  APP --> DDB[(DynamoDB: events, constraints, jobs, plans, snapshots)]
  APP -->|StartExecution: event_id, job_id, snapshot_id, input_version| SFN[Step Functions - Standard workflow]
  SFN --> SOLV[Solver Lambda - ECR image, OR-Tools CP-SAT]
  SOLV -->|load snapshot, validate, atomic publish| DDB
  APP -.logs.-> CW[CloudWatch]
  SOLV -.logs.-> CW
  SFN -.logs.-> CW
```

The application Lambda accepts a job and returns HTTP 202 so the browser can poll while Step Functions coordinates the longer search. ECR stores the solver image. CloudWatch collects logs and IAM scopes each runtime’s permissions.

**Application layers.** the API parses HTTP, services own policy and transactions, repositories own persistence, and the solver is a pure function over typed input with no HTTP or database dependency. Persistence switches with `PERSISTENCE_BACKEND=sqlite|dynamodb` (SQLite locally). Region: `ap-south-1`.

## Design decisions

- **Immutable snapshots.** A job runs against a frozen, checksummed copy of the input (stored as byte-limited parts plus a manifest published last), so historical plans retain their original inputs even when later searches produce different scores.
- **Atomic publication with a version check.** One DynamoDB transaction checks `event.version == input_version`, moves the plan `WRITING -> READY` and moves the job `running -> completed`. If the event changed during the solve, the job is marked `stale` and nothing is published.
- **WRITING to READY plan state.** Assignment chunks are staged under a `WRITING` manifest and are invisible to readers until the manifest is `READY`. This internal state is separate from the business status (`draft` / `finalized`). Large plans are chunked by UTF-8 bytes to stay within DynamoDB item and transaction limits.
- **Idempotent, conditional job transitions.** Terminal states (`completed`, `failed`, `stale`) are immutable, and attempt fencing means a retried or replayed execution cannot overwrite a `READY` plan.
- **Finalize does not supersede earlier plans.** Finalizing only sets the plan status to `finalized`. The event version is unchanged and earlier finalized plans are kept. The latest finalized plan is the one with the greatest `finalized_at`.
- **Adaptive reflow creates a new draft.** A late RSVP bumps the event version, which marks existing plans outdated. A reflow job tries a zero-move insertion first, then minimizes moved continuing guests, then maximizes preference score within that movement bound, and saves a new draft. The previous plan stays untouched and can be diffed.
- **Finalized plans are read-only at the API:** moves and lock changes on them return HTTP 409.

## Results

### Local solver benchmarks (seed 42, 3 runs, 30 s limit, 4 workers)

| Guests | Solver status | Runtime | Valid | Coverage |
|---:|---|---|---|---|
| 4 | OPTIMAL | < 0.1 s | yes | 100% |
| 50 | OPTIMAL | < 0.1 s | yes | 100% |
| 100 | FEASIBLE | hits the 30 s limit | yes | 100% |
| 200 | FEASIBLE | hits the 30 s limit | yes | 100% |
| 400 | FEASIBLE | hits the 30 s limit | yes | 100% |

**What FEASIBLE means:** the plan is valid, every confirmed guest is seated and no hard rule is violated, but the solver did not prove it is the best possible plan before the time limit. We report it as feasible and make no optimality claim. An earlier run with seed 7 reached OPTIMAL at every size, with 400 guests solved in 1.95 s. That timing applies only to the earlier run.

Two hard scenarios model the "everyone wants the same warm tables" case, and both solve to OPTIMAL:

| Scenario | Status |
|---|---|
| `sample-tight-capacity` | OPTIMAL |
| `sample-contested-warm` | OPTIMAL |

The 400-guest `sample-400-grand` scenario is FEASIBLE at the 30 s limit, valid, with 100% coverage.

### Local adaptive reflow (late RSVP)

| Guests | Reflow runtime (end to end) | Moved guests | Stability |
|---:|---|---:|---:|
| 100 | about 0.2 s | 0 | 100% |
| 400 | about 2 s | 0 | 100% |

These scenarios add the late guest into spare compatible capacity, so the zero-move path succeeds. They do not yet exercise movement minimization. See Known limitations.

### Live cloud run (4 guests, through API Gateway)

| Step | Observed |
|---|---|
| Job | `queued` then `completed`, `202` on creation |
| Solver | `OPTIMAL` |
| Step Functions | execution `SUCCEEDED` |
| Plan | `READY` with 4 assignments |
| Constraint | the separation rule held |
| DynamoDB | job, snapshot and plan records verified |

### Tests and quality

- **394 passed, 5 skipped** (the skipped tests are the optional benchmarks, enabled with `RUN_BENCHMARK=1`), **Ruff clean**.
- Integration coverage includes HTTP end-to-end tests, export-after-finalize tests, and Moto-based DynamoDB persistence tests for jobs, plans, constraints and snapshots (conditional transitions, publication transaction, stale and failure handling, snapshot integrity).
- Finalize re-validates the assignments, and export is covered for current, stale, invalid and unfinalized plans.

### Behaviours covered by the automated tests

- **Stale job not published:** the event-version `ConditionCheck` in the publication transaction fails if the event changed, the job becomes `stale`, and no plan is created.
- **Replay is idempotent:** terminal jobs are immutable and a retried attempt cannot overwrite a `READY` plan.
- **Moves and locks:** previews are read-only, applying a move or lock creates a new draft, locked guests are respected by moves and by reflow, and a diff compares any two plans of an event.
- **Finalize and export:** finalize requires a current, valid plan. CSV export accepts only a current, valid, finalized plan (HTTP 409 otherwise), writes `table_id, table_name, guest_id, guest_name` with a UTF-8 BOM, and neutralizes values starting with `=`, `+`, `-`, `@`, tab, CR or newline.
- **Cross-event isolation:** every read and write is scoped by event, and references to another event's guests, tables, rules or plans are rejected.

## Run locally

Start with Git, Docker Compose, Node.js and npm. Clone the repository in PowerShell.

```powershell
git clone https://github.com/saranshjohri07/shaadi-seating-solver.git
Set-Location shaadi-seating-solver
```

### Backend

Local mode uses SQLite and an in-process job runner, so no AWS account is needed.

```powershell
Copy-Item .env.example .env
docker compose up --build -d
Invoke-RestMethod http://localhost:8000/api/health
# Swagger UI: http://localhost:8000/docs
```

### Frontend

In a second PowerShell terminal at the repository root, start Vite and open the local URL it prints.

```powershell
Set-Location frontend
npm install
$env:VITE_API_BASE_URL = "http://localhost:8000"
npm run dev
```

Create a synthetic wedding. For a quick check, add two tables with two seats each, confirm four guests and require two of them to sit separately. Generate a plan and verify those two guests appear at different tables.

### Tests and lint

Run from the repository root.

```powershell
docker compose run --rm -e DATABASE_URL=sqlite:////tmp/test.db backend python -m pytest -v
docker compose exec backend python -m ruff check .
```

The DynamoDB tests run against Moto with dummy credentials:

```powershell
docker compose run --build --rm --no-deps `
    -e DATABASE_URL=sqlite:////tmp/test.db -e PERSISTENCE_BACKEND=sqlite `
    -e AWS_ACCESS_KEY_ID=testing -e AWS_SECRET_ACCESS_KEY=testing -e AWS_SESSION_TOKEN=testing `
    -e AWS_DEFAULT_REGION=ap-south-1 -e AWS_EC2_METADATA_DISABLED=true `
    backend sh -c "python -m pip install -r requirements-cloud-test.txt && python -m pytest -q && python -m ruff check ."
```

Benchmarks (seed 42, 3 runs, 30 s limit, 4 workers). The 5 benchmark tests are skipped by default.

```powershell
docker compose run --rm -e RUN_BENCHMARK=1 -e DATABASE_URL=sqlite:////tmp/test.db backend python -m pytest -v
```

## API overview

**Cloud API** — `https://5wmkkg9oq7.execute-api.ap-south-1.amazonaws.com` · [Health check](https://5wmkkg9oq7.execute-api.ap-south-1.amazonaws.com/api/health)

The API has 30 documented operations. Event routes below use full paths. Other routes are relative to `/api/events/{event_id}`. See [local Swagger UI](http://localhost:8000/docs) for request bodies and methods.

| Area | Routes |
|---|---|
| Events | `GET/POST /api/events`, `GET/PATCH /api/events/{id}`, `GET /api/events/{id}/summary` |
| Guests and families | `/families`, `/guests` (CRUD, filters), `POST /guests/import` (CSV) |
| Venue and rules | `GET/PUT /venue`, `GET/PUT /constraints`, `POST /validate` |
| Optimization | `POST /optimization-jobs` (HTTP 202, modes `generate` and `reflow`), `GET /optimization-jobs/{job_id}` |
| Plans | `GET /plans`, `/plans/latest-finalized`, `/plans/{id}`, then under `/plans/{id}` use `/diff?previous_plan_id={previous_id}`, `/preview-move`, `/moves`, `/assignments/{guest}/lock`, `/finalize`, `/export` |

RSVP changes use `PATCH` on a guest. Reflow is a job with `mode=reflow`. Errors are `{"detail": "..."}`. Request validation returns 422.

## Known limitations

- **FEASIBLE at the 30 s limit.** On the seed-42 benchmark, the 100, 200 and 400 guest instances end FEASIBLE rather than OPTIMAL. Plans are valid and complete but not proven optimal.
- **Lambda timeout.** The solver Lambda has a 180 s timeout (3008 MB) with a 30 s solver search limit, inside a Standard Step Functions workflow (270 s execution, 210 s task timeout). Searches longer than this are not possible without changing the deployment.
- **Reflow movement is not yet demonstrated.** All current reflow scenarios place the new guest without moving anyone (0 moved, 100% stability). A scenario that forces guests to move, which would exercise the movement-minimization step, has not been added. Reflow preference scores can also vary between runs on the same instance. We have not yet pinned down the cause, and the search being multi-threaded is the leading suspect rather than a confirmed explanation.
- **Cloud 400-guest solve not yet benchmarked.** The 400-guest numbers above are local. The deployed workflow has been exercised end to end with 4 guests. Cloud runtime, cold start and status at 400 guests have not been recorded.
- **No authentication.** The HTTP API has no authorizer and CORS is not access control. Use synthetic guests only.
- **Organizer-entered accessibility.** Wheelchair spaces are not verified against route geometry.

## Team Twin Telepathy

| Member | Contributions |
|---|---|
| Saransh Johri | Wedding, guest and venue management, DynamoDB foundation, application Lambda, frontend and CSV export |
| Harshika Singh | Constraints, feasibility checks, CP-SAT, validation, jobs, plans, adaptive reflow and cloud solver execution |
