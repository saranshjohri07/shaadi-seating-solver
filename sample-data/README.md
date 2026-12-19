# Shaadi Seating Solver - Synthetic Datasets

This directory contains reproducible synthetic Indian wedding datasets for testing,
benchmarking, and demonstration of the Shaadi Seating Solver.

## Dataset Overview

| Scenario | Guests | Confirmed | Tables | Type |
|----------|--------|-----------|--------|------|
| `04-guest-small` | 4 | 4 | 2 | Feasible (fixture) |
| `50-guest-intimate` | 50 | ~45 | 8 | Feasible |
| `100-guest-medium` | 100 | ~90 | 12 | Feasible |
| `200-guest-large` | 200 | ~180 | 30 | Feasible |
| `400-guest-grand` | 400 | 400 | 44 | Feasible (stress) |
| `24-guest-reflow-initial` | 24 | 24 | 4 | Reflow baseline |
| `24-guest-reflow` | 26* | 24 | 4 | Reflow scenario |
| `edge-insufficient-capacity` | 3 | 3 | 1 | Infeasible |
| `edge-insufficient-warm` | 3 | 3 | 2 | Infeasible |
| `edge-insufficient-wheelchair` | 2 | 2 | 1 | Infeasible |
| `edge-mandatory-conflict` | 3 | 3 | 1 | Infeasible |
| `edge-unavailable-table` | 2 | 2 | 2 | Feasible |
| `edge-inactive-constraints` | 4 | 2 | 1 | Feasible |
| `edge-zero-movement-initial` | 2 | 2 | 1 | Reflow (0 moves) |
| `edge-zero-movement-reflow` | 3 | 3 | 1 | Reflow (0 moves) |
| `edge-forced-movement-initial` | 2 | 2 | 2 | Reflow (1 move) |
| `edge-forced-movement-reflow` | 3 | 3 | 2 | Reflow (1 move) |
| `edge-valid-lock-preservation` | 2 | 2 | 1 | Feasible |
| `edge-invalid-lock` | 2 | 2 | 2 | Infeasible |
| `edge-conflicting-locks` | 2 | 2 | 2 | Infeasible |
| `edge-invalid-csv` | 1 | 1 | 1 | CSV validation |
| `edge-duplicate-names` | 4 | 3 | 1 | Feasible |

*Reflow scenario has 26 total guests (24 initial - 2 cancelled + 2 new)

## File Formats

Each scenario directory contains:

| File | Purpose | Format |
|------|---------|--------|
| `guests.csv` | CSV import for POST /guests/import | UTF-8 with BOM, headers: name,family_group,rsvp_status,warm_seating,wheelchair_access,preferred_zone |
| `venue.json` | PUT /venue payload | Array of table objects with table_id,name,capacity,zone,wheelchair_spaces,position,available |
| `constraints.json` | PUT /constraints payload | Array of constraint objects with constraint_id,type,guest_ids,priority,weight |
| `optimization_input.json` | Direct solver input | OptimizationInput schema (only confirmed guests) |
| `reference_assignments.json` | Known valid seating | Array of {guest_id,table_id,locked} |
| `expected.json` | Acceptance criteria | JSON with expected solver status, counts, etc. |
| `README.md` | Human-readable docs | Markdown |

## Reproducibility

All datasets generated with fixed random seed `42` using `generate_datasets.py`.

```bash
cd sample-data
python generate_datasets.py
```

## Validation

### Direct Solver Validation
```python
from app.schemas.seating import OptimizationInput
from app.solver.optimizer import optimize_seating, default_options
from app.solver.validator import validate_assignments

with open("scenario/optimization_input.json") as f:
    data = OptimizationInput.model_validate_json(f.read())

result = optimize_seating(data, default_options())
print(f"Status: {result.solver_status}")
print(f"Score: {result.preference_score}")

if result.assignments:
    valid, violations = validate_assignments(data, result.assignments)
    print(f"Valid: {valid}")
    if not valid:
        print(f"Violations: {violations}")
```

### API Integration Test
See individual scenario README.md for curl commands.

## Benchmark Recording

For each feasible dataset, record:

| Metric | Description |
|--------|-------------|
| `guest_count` | Total guests in CSV |
| `active_guest_count` | Confirmed guests |
| `table_count` | Available tables |
| `constraint_count` | Total constraints |
| `seed` | Random seed (42) |
| `solver_workers` | Configured workers (4) |
| `time_limit` | Time limit (30s) |
| `solver_status` | OPTIMAL/FEASIBLE/INFEASIBLE/UNKNOWN |
| `solver_runtime` | CP-SAT solve time |
| `e2e_runtime` | End-to-end API time |
| `validity` | Validator pass/fail |
| `coverage` | % confirmed guests seated |
| `preference_score` | 0-100 soft preference score |
| `moved_guest_count` | For reflow only |
| `stability` | % retained for reflow only |

## Edge Cases

The `edge-*` scenarios test specific failure modes:
- **Capacity**: insufficient total/warm/wheelchair seats
- **Constraints**: contradictory mandatory rules, inactive constraints
- **Reflow**: zero moves, forced moves, lock preservation/conflicts
- **Import**: invalid CSV values, atomic rollback, duplicate names

## Important Notes

1. **Server-generated IDs**: CSV import and API calls generate new IDs. The `optimization_input.json` and reference files use stable synthetic IDs for direct solver testing.

2. **Pending/Declined guests**: Included in CSV but excluded from `optimization_input.json` (only confirmed guests are seated).

3. **Family mapping**: CSV uses family *names* (e.g., "Family F001"). API returns family *IDs*. The seeding utility maps names to IDs.

4. **Reflow datasets**: Include both initial and reflow states. The reflow scenario modifies RSVP statuses and adds new guests.

5. **400-guest benchmark**: Uses all 400 confirmed guests, 44 tables of 10 (12 warm, 26 normal, 6 draught).

## Developer 2 Handoff

- **Direct solver benchmarks**: Use `optimization_input.json` with `app.solver.optimizer.optimize_seating`
- **End-to-end tests**: Use CSV/JSON files with API endpoints
- **Reflow tests**: Use initial + reflow dataset pairs
- **Export tests**: Finalize plan then call GET /plans/{plan_id}/export
- **Stale job tests**: Modify event version during job execution

Run validation before benchmarks:
```bash
python -m pytest backend/tests/ -v
docker compose exec backend python -m ruff check .
```
