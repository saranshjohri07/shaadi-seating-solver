"""CP-SAT seating optimizer, stage 1: hard rules and honest statuses.

    optimize_seating(data) -> OptimizationResult

Pipeline:  build_problem -> quick checks -> CP-SAT model -> solve ->
           extract plan -> INDEPENDENT validator -> result.

A plan is only returned when the validator agrees with the solver. Every other
outcome (INFEASIBLE, UNKNOWN, MODEL_INVALID) returns no assignments and no
score, plus diagnostics that say what actually happened.

No database, no FastAPI. Soft preferences are maximized as a secondary goal (see scoring.py).

Model
-----
Guests joined by mandatory "together" rules form a group (see preprocessing).
For every group G and every table t the group could legally use:

    y[G, t] = 1  if the whole group sits at table t

so "together" holds by construction, and "warm" and "table big enough" are
handled by simply not creating variables for unsuitable tables. Constraints:

    each group sits at exactly one table
    sum over groups of size(G) * y[G, t]            <= capacity(t)
    sum over groups of wheelchairs(G) * y[G, t]     <= wheelchair_spaces(t)
    y[Ga, t] + y[Gb, t] <= 1    for each mandatory "separate" pair, each t
    y[G, t] = 1                 for a locked guest's group and table

For guest g, "g is at t" is y[group_of[g], t], which stage 3 uses for scoring.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass

from ortools.sat.python import cp_model

from app.schemas.seating import (
    OptimizationInput,
    OptimizationResult,
    SeatingAssignment,
    SolverStatus,
    ValidationReport,
)
from app.solver.feasibility import check_problem
from app.solver.preprocessing import Problem, build_problem
from app.solver.scoring import add_preference_objective, score_assignments
from app.solver.validator import validate_assignments

_STATUS_MAP = {
    cp_model.OPTIMAL: SolverStatus.OPTIMAL,
    cp_model.FEASIBLE: SolverStatus.FEASIBLE,
    cp_model.INFEASIBLE: SolverStatus.INFEASIBLE,
    cp_model.MODEL_INVALID: SolverStatus.MODEL_INVALID,
    cp_model.UNKNOWN: SolverStatus.UNKNOWN,
}


@dataclass(frozen=True)
class SolverOptions:
    time_limit_seconds: float = 30.0
    num_workers: int = 4
    random_seed: int = 0


def default_options() -> SolverOptions:
    """Read the SOLVER_* settings from the environment (see .env.example)."""
    return SolverOptions(
        time_limit_seconds=float(os.environ.get("SOLVER_TIME_LIMIT_SECONDS", "30")),
        num_workers=int(os.environ.get("SOLVER_NUM_WORKERS", "4")),
    )


def _build_model(problem: Problem):
    """Return (model, y) or (None, reason) if a lock cannot be honoured."""
    model = cp_model.CpModel()
    y: dict[tuple[str, str], cp_model.IntVar] = {}

    for group in problem.groups:
        for tid in group.eligible_tables:
            y[group.group_id, tid] = model.new_bool_var(f"y_{group.group_id}_{tid}")
        model.add_exactly_one([y[group.group_id, tid] for tid in group.eligible_tables])

    for tid, table in problem.tables.items():
        seats = [
            (g.size, y[g.group_id, tid])
            for g in problem.groups
            if (g.group_id, tid) in y
        ]
        if seats:
            model.add(sum(size * var for size, var in seats) <= table.capacity)
        chairs = [
            (g.wheelchair_count, y[g.group_id, tid])
            for g in problem.groups
            if g.wheelchair_count and (g.group_id, tid) in y
        ]
        if chairs:
            model.add(sum(n * var for n, var in chairs) <= table.wheelchair_spaces)

    eligible = {g.group_id: set(g.eligible_tables) for g in problem.groups}
    seen_pairs: set[tuple[str, str]] = set()
    for a, b in problem.separate_pairs:
        ga, gb = problem.group_of[a], problem.group_of[b]
        pair = (min(ga, gb), max(ga, gb))
        if ga == gb or pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        for tid in sorted(eligible[ga] & eligible[gb]):
            model.add(y[ga, tid] + y[gb, tid] <= 1)

    for gid, tid in sorted(problem.locks.items()):
        key = (problem.group_of[gid], tid)
        if key not in y:
            return (
                None,
                f"{problem.label(gid)} is locked to a table that cannot seat them.",
            )
        model.add(y[key] == 1)

    return model, y


def _solve(model: cp_model.CpModel, options: SolverOptions):
    """Run CP-SAT. A separate function so tests can fake a controlled outcome."""
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = options.time_limit_seconds
    solver.parameters.num_workers = options.num_workers
    solver.parameters.random_seed = options.random_seed
    return solver.solve(model), solver


def _extract(problem: Problem, y, solver: cp_model.CpSolver) -> list[SeatingAssignment]:
    assignments = []
    for group in problem.groups:
        table_id = next(
            t for t in group.eligible_tables if solver.value(y[group.group_id, t])
        )
        for member in group.members:
            assignments.append(
                SeatingAssignment(
                    guest_id=member,
                    table_id=table_id,
                    locked=member in problem.locks,
                )
            )
    assignments.sort(key=lambda a: a.guest_id)
    return assignments


def _no_plan(status: SolverStatus, diagnostics: list[str], started: float):
    return OptimizationResult(
        solver_status=status,
        assignments=[],
        validation_report=ValidationReport(valid=False, violations=[]),
        preference_score=None,
        moved_guest_count=0,
        runtime_seconds=time.perf_counter() - started,
        diagnostics=diagnostics,
    )


def optimize_seating(
    data: OptimizationInput, options: SolverOptions | None = None
) -> OptimizationResult:
    options = options or default_options()
    started = time.perf_counter()

    problem = build_problem(data)
    report = check_problem(problem)

    # The input itself is broken (duplicate IDs, unknown references, ...).
    if problem.errors:
        return _no_plan(
            SolverStatus.MODEL_INVALID,
            ["The input data is inconsistent: " + e for e in problem.errors],
            started,
        )

    # A quick check already found a definite contradiction: no solver needed.
    if report.blockers:
        return _no_plan(SolverStatus.INFEASIBLE, report.blockers, started)

    # Nobody to seat: an empty plan is trivially valid.
    if not problem.guests:
        return OptimizationResult(
            solver_status=SolverStatus.OPTIMAL,
            assignments=[],
            validation_report=ValidationReport(valid=True, violations=[]),
            preference_score=None,
            moved_guest_count=0,
            runtime_seconds=time.perf_counter() - started,
            diagnostics=report.warnings,
        )

    model, y = _build_model(problem)
    if model is None:  # in that case y holds the reason
        return _no_plan(SolverStatus.INFEASIBLE, [y], started)

    # Soft preferences: maximize the same rewards that score_assignments reports.
    # With no objective the solver just stops at the first valid plan.
    preference_objective = add_preference_objective(problem, model, y)
    if preference_objective is not None:
        model.maximize(preference_objective)

    cp_status, solver = _solve(model, options)
    status = _STATUS_MAP.get(cp_status, SolverStatus.MODEL_INVALID)

    if status == SolverStatus.INFEASIBLE:
        return _no_plan(
            status,
            [
                (
                    "The solver proved that no seating satisfies every mandatory "
                    "rule at once."
                ),
                (
                    "The quick checks found no single cause, so the conflict comes "
                    "from rules interacting (for example several 'must sit apart' "
                    "rules with too few tables). Remove or relax a mandatory rule, "
                    "or add tables."
                ),
            ],
            started,
        )
    if status == SolverStatus.UNKNOWN:
        return _no_plan(
            status,
            [
                (
                    f"The search stopped after {options.time_limit_seconds:g} "
                    "seconds without finding a seating or proving that none "
                    "exists. This does not mean the problem is impossible. Try "
                    "again with a longer time limit or simplify the rules."
                ),
            ],
            started,
        )
    if status == SolverStatus.MODEL_INVALID:
        return _no_plan(
            status,
            ["The optimization model was rejected as invalid. This is a bug."],
            started,
        )

    # OPTIMAL / FEASIBLE: only publishable if the independent validator agrees.
    assignments = _extract(problem, y, solver)
    validation = validate_assignments(data, assignments)
    if not validation.valid:
        return _no_plan(
            SolverStatus.MODEL_INVALID,
            [
                (
                    "The solver returned a plan that failed independent "
                    "validation and was discarded. This is a bug."
                ),
                *validation.violations,
            ],
            started,
        )

    diagnostics = list(problem.notes)
    if status == SolverStatus.FEASIBLE and preference_objective is not None:
        diagnostics.append(
            "Preference optimization returned a valid best-found plan; "
            "preference optimality was not proven."
        )
    return OptimizationResult(
        solver_status=status,
        assignments=assignments,
        validation_report=validation,
        # Computed independently of the solver variables, like reflow does.
        preference_score=score_assignments(data, assignments),
        moved_guest_count=0,
        runtime_seconds=time.perf_counter() - started,
        diagnostics=diagnostics,
    )