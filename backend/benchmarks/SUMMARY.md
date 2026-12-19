# Benchmark summary

- Dataset seed: 42
- Runs per size: 3
- Solver time limit: 30 s
- Solver workers: 4
- App path: real FastAPI app through TestClient (create event, import guests, set venue and constraints, create job, poll until done).
- Reflow: after each solve, one late RSVP family of 4, 5 or 6 guests is added, then a reflow job runs against the previous plan.

## Seed-42 end-to-end results

| Scenario | Size (guests) | Runs | Median e2e (s) | Worst e2e (s) | Median solver (s) | Worst solver (s) | Median reflow e2e (s) | Worst reflow e2e (s) | Statuses | Valid | Coverage median | Score median | Moved median | Stability median |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---:|
| synthetic-4 | 4 | 3 | 0.05 | 0.07 | 0.00 | 0.02 | 0.05 | 0.05 | OPTIMAL x3 | True x3 | 100.00 | 2.06 | 0.00 | 100.00 |
| synthetic-50 | 50 | 3 | 0.13 | 0.46 | 0.07 | 0.42 | 0.08 | 0.08 | OPTIMAL x3 | True x3 | 100.00 | 82.70 | 0.00 | 100.00 |
| synthetic-100 | 100 | 3 | 30.08 | 30.09 | 30.03 | 30.04 | 0.19 | 0.19 | FEASIBLE x3 | True x3 | 100.00 | 89.95 | 0.00 | 100.00 |
| synthetic-200 | 200 | 3 | 30.18 | 30.19 | 30.09 | 30.12 | 0.48 | 0.54 | FEASIBLE x3 | True x3 | 100.00 | 88.37 | 0.00 | 100.00 |
| synthetic-400 | 400 | 3 | 30.53 | 30.53 | 30.44 | 30.45 | 1.76 | 2.32 | FEASIBLE x3 | True x3 | 100.00 | 89.47 | 0.00 | 100.00 |
| forced-displacement | 2 | 3 | 0.04 | 0.05 | 0.00 | 0.01 | 0.04 | 0.04 | OPTIMAL x3 | True x3 | 100.00 | 100.00 | 1.00 | 50.00 |
| sample-tight-capacity | 4 | 3 | 0.04 | 0.04 | 0.00 | 0.01 | 0.04 | 0.06 | OPTIMAL x3 | True x3 | 100.00 | 100.00 |  |  |
| sample-contested-warm | 26 | 3 | 0.04 | 0.04 | 0.01 | 0.01 | 0.05 | 0.06 | OPTIMAL x3 | True x3 | 100.00 | 70.97 | 0.00 | 100.00 |
| sample-400-grand | 400 | 3 | 30.60 | 30.60 | 30.41 | 30.50 | 2.29 | 2.37 | FEASIBLE x3 | True x3 | 100.00 | 90.43 | 0.00 | 100.00 |
| synthetic-400-5s | 400 | 1 | 5.61 | 5.61 | 5.42 | 5.42 | 1.89 | 1.89 | FEASIBLE x1 | True x1 | 100.00 | 65.57 | 0.00 | 100.00 |
| synthetic-400-10s | 400 | 1 | 10.58 | 10.58 | 10.48 | 10.48 | 1.87 | 1.87 | FEASIBLE x1 | True x1 | 100.00 | 87.45 | 0.00 | 100.00 |
| synthetic-400-30s | 400 | 1 | 30.61 | 30.61 | 30.39 | 30.39 | 2.22 | 2.22 | FEASIBLE x1 | True x1 | 100.00 | 89.40 | 0.00 | 100.00 |

Notes:
- Coverage is the percentage of confirmed guests seated.
- Score is the stored 0-100 preference score.
- Moved and stability come from the plan diff endpoint.
- Blank reflow move or stability values mean the reflow produced no plan; the reflow status column in results.csv shows why.
- forced-displacement adds one warm late guest to a full warm table, so at least one continuing guest must move.
- synthetic-400-5s/10s/30s are an optional time-limit sweep of the 400-guest planted wedding (one run each).

## Old seed-7 results (existing direct-solver benchmark test)

These rows come from the existing `test_benchmark_synthetic_wedding` test in `tests/test_solver.py` (seed 7, direct optimizer call). They are kept separate and are not mixed with the seed-42 end-to-end runs above.

| guests | confirmed | tables | rules | seed | workers | limit | status | runtime | valid | seated |
|---|---|---|---|---|---|---|---|---|---|---|
| 4 | 4 | 2 | 1 | 7 | 4 | 30.0s | OPTIMAL | 0.01s | True | 4/4 |
| 50 | 48 | 6 | 10 | 7 | 4 | 30.0s | OPTIMAL | 0.07s | True | 48/48 |
| 100 | 95 | 12 | 23 | 7 | 4 | 30.0s | OPTIMAL | 0.09s | True | 95/95 |
| 200 | 190 | 23 | 42 | 7 | 4 | 30.0s | OPTIMAL | 0.33s | True | 190/190 |
| 400 | 380 | 46 | 91 | 7 | 4 | 30.0s | OPTIMAL | 1.51s | True | 380/380 |
