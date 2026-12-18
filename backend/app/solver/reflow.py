"""Pure adaptive reflow and candidate move/lock validation.

No database, HTTP, or persistence code lives here. Reflow treats the previous
assignments as a stability reference, never mutates them, and independently
validates every returned candidate.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from ortools.sat.python import cp_model

from app.schemas.seating import (
    OptimizationInput,
    OptimizationResult,
    SeatingAssignment,
    SolverStatus,
    ValidationReport,
)
from app.solver.feasibility import check_problem
from app.solver.optimizer import (
    _STATUS_MAP,
    SolverOptions,
    _build_model,
    _extract,
    _no_plan,
    default_options,
)
from app.solver.preprocessing import build_problem
from app.solver.scoring import add_preference_objective, score_assignments
from app.solver.validator import validate_assignments


@dataclass
class CandidateCheck:
    accepted: bool
    assignments: list[SeatingAssignment]
    validation_report: ValidationReport
    preference_score_before: float | None = None
    preference_score_after: float | None = None
    preference_score_delta: float | None = None
    diagnostics: list[str] = field(default_factory=list)


def _movement_terms(data: OptimizationInput, problem, y):
    """One movement indicator per continuing confirmed guest."""
    previous = {a.guest_id: a.table_id for a in data.previous_assignments}
    terms = []
    continuing = sorted(set(previous) & set(problem.guests))
    for gid in continuing:
        group_id = problem.group_of[gid]
        old_table = previous[gid]
        old_var = y.get((group_id, old_table))
        # If the old table was removed or is no longer eligible, this guest
        # necessarily moved and contributes a constant one.
        terms.append(1 - old_var if old_var is not None else 1)
    return terms, continuing


def _status_result(status_code):
    return _STATUS_MAP.get(status_code, SolverStatus.MODEL_INVALID)


def _run_solver(model, seconds: float, options: SolverOptions):
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(0.001, seconds)
    solver.parameters.num_workers = options.num_workers
    solver.parameters.random_seed = options.random_seed
    status_code = solver.solve(model)
    return _status_result(status_code), solver


def _validate_candidate(data, assignments):
    report = validate_assignments(data, assignments)
    return report


def reflow_seating(
    data: OptimizationInput, options: SolverOptions | None = None
) -> OptimizationResult:
    """Repair a plan with movement as the primary objective, score second.

    The first solve minimizes moves among continuing guests. The second solve
    fixes the best movement bound found and maximizes the shared soft score.
    A FEASIBLE first-stage result is reported honestly as best-found, not as a
    proof of globally minimum movement.
    """
    options = options or default_options()
    started = time.perf_counter()
    problem = build_problem(data)

    if data.mode.value != "reflow":
        return _no_plan(
            SolverStatus.MODEL_INVALID,
            ["Adaptive reflow requires OptimizationMode.REFLOW."],
            started,
        )
    if not data.previous_assignments:
        return _no_plan(
            SolverStatus.MODEL_INVALID,
            ["Reflow requires previous_assignments as its movement reference."],
            started,
        )
    if problem.errors:
        return _no_plan(
            SolverStatus.MODEL_INVALID,
            ["The reflow input is inconsistent: " + item for item in problem.errors],
            started,
        )

    feasibility = check_problem(problem)
    if feasibility.blockers:
        return _no_plan(SolverStatus.INFEASIBLE, feasibility.blockers, started)

    previous_ids = [item.guest_id for item in data.previous_assignments]
    if len(previous_ids) != len(set(previous_ids)):
        return _no_plan(
            SolverStatus.MODEL_INVALID,
            ["Previous assignments contain duplicate guest IDs."],
            started,
        )
    model, y_or_reason = _build_model(problem)
    if model is None:
        return _no_plan(SolverStatus.INFEASIBLE, [y_or_reason], started)
    movement_terms, continuing = _movement_terms(data, problem, y_or_reason)
    movement_expr = sum(movement_terms) if movement_terms else 0
    model.minimize(movement_expr)

    first_budget = options.time_limit_seconds - (time.perf_counter() - started)
    if first_budget <= 0:
        return _no_plan(
            SolverStatus.UNKNOWN,
            ["The shared solver time budget expired before the movement search began."],
            started,
        )
    first_status, first_solver = _run_solver(model, first_budget, options)
    if first_status not in (SolverStatus.OPTIMAL, SolverStatus.FEASIBLE):
        return _no_plan(
            first_status,
            [
                "No valid reflow was found while minimizing changes to continuing guests."
            ],
            started,
        )

    first_assignments = _extract(problem, y_or_reason, first_solver)
    first_validation = _validate_candidate(data, first_assignments)
    if not first_validation.valid:
        return _no_plan(
            SolverStatus.MODEL_INVALID,
            [
                "The reflow candidate failed independent validation.",
                *first_validation.violations,
            ],
            started,
        )
    best_moves = sum(
        1
        for gid in continuing
        if next(a.table_id for a in first_assignments if a.guest_id == gid)
        != next(a.table_id for a in data.previous_assignments if a.guest_id == gid)
    )

    elapsed = time.perf_counter() - started
    remaining = options.time_limit_seconds - elapsed
    diagnostics = list(problem.notes)
    if first_status == SolverStatus.FEASIBLE:
        diagnostics.append(
            f"Movement stage found a valid plan with {best_moves} moves, but did not prove this is the minimum."
        )
    else:
        diagnostics.append(f"Minimum movement count proven: {best_moves}.")

    # Rebuild a clean model for stage two and constrain movement to the
    # best bound. This avoids carrying the first objective into preference scoring.
    if remaining > 0:
        second_model, second_y = _build_model(problem)
        if second_model is not None:
            second_terms, _ = _movement_terms(data, problem, second_y)
            second_movement = sum(second_terms) if second_terms else 0
            second_model.add(second_movement <= best_moves)
            preference_objective = add_preference_objective(
                problem, second_model, second_y
            )
            if preference_objective is not None:
                second_model.maximize(preference_objective)
                second_status, second_solver = _run_solver(
                    second_model, remaining, options
                )
                if second_status in (SolverStatus.OPTIMAL, SolverStatus.FEASIBLE):
                    candidate = _extract(problem, second_y, second_solver)
                    validation = _validate_candidate(data, candidate)
                    if validation.valid:
                        assignments = candidate
                        final_status = (
                            SolverStatus.OPTIMAL
                            if first_status == SolverStatus.OPTIMAL
                            and second_status == SolverStatus.OPTIMAL
                            else SolverStatus.FEASIBLE
                        )
                        if second_status == SolverStatus.FEASIBLE:
                            diagnostics.append(
                                "Preference optimization returned a valid best-found plan; preference optimality was not proven."
                            )
                    else:
                        assignments = first_assignments
                        final_status = SolverStatus.FEASIBLE
                        diagnostics.extend(
                            [
                                "Preference-stage candidate failed independent validation; retained the validated movement-stage plan.",
                                *validation.violations,
                            ]
                        )
                else:
                    assignments = first_assignments
                    final_status = SolverStatus.FEASIBLE
                    diagnostics.append(
                        f"Preference stage ended with {second_status.value}; retained the validated movement-stage plan."
                    )
            else:
                assignments = first_assignments
                final_status = (
                    SolverStatus.OPTIMAL
                    if first_status == SolverStatus.OPTIMAL
                    else SolverStatus.FEASIBLE
                )
                diagnostics.append("No eligible soft preferences were configured.")
        else:
            assignments = first_assignments
            final_status = SolverStatus.FEASIBLE
            diagnostics.append(
                "Preference-stage model could not be rebuilt; retained the validated movement-stage plan."
            )
    else:
        assignments = first_assignments
        final_status = SolverStatus.FEASIBLE
        diagnostics.append(
            "Shared time budget exhausted before preference optimization; retained the validated movement-stage plan."
        )

    final_validation = _validate_candidate(data, assignments)
    if not final_validation.valid:
        return _no_plan(
            SolverStatus.MODEL_INVALID,
            [
                "Final reflow candidate failed independent validation.",
                *final_validation.violations,
            ],
            started,
        )

    moved = sum(
        1
        for gid in continuing
        if next(a.table_id for a in assignments if a.guest_id == gid)
        != next(a.table_id for a in data.previous_assignments if a.guest_id == gid)
    )
    # A new guest is not counted as moved. A declined/cancelled guest is
    # absent from the active plan and is not counted as moved either.
    score = score_assignments(data, assignments)
    return OptimizationResult(
        solver_status=final_status,
        assignments=assignments,
        validation_report=final_validation,
        preference_score=score,
        moved_guest_count=moved,
        runtime_seconds=time.perf_counter() - started,
        diagnostics=diagnostics,
    )


def validate_manual_move(
    data: OptimizationInput,
    assignments: list[SeatingAssignment],
    guest_id: str,
    target_table_id: str,
    *,
    explicitly_unlocked_guest_ids: set[str] | None = None,
) -> CandidateCheck:
    """Build and validate a one-guest move without mutating source data."""
    explicitly_unlocked_guest_ids = explicitly_unlocked_guest_ids or set()
    before = score_assignments(data, assignments)
    locks = {a.guest_id: a.table_id for a in data.locked_assignments}
    locked_flags = {a.guest_id for a in assignments if a.locked}
    if (
        guest_id in locks or guest_id in locked_flags
    ) and guest_id not in explicitly_unlocked_guest_ids:
        report = ValidationReport(
            valid=False,
            violations=[
                f"Guest {guest_id} is locked; explicitly unlock before moving."
            ],
        )
        return CandidateCheck(
            False, list(assignments), report, before, before, None, report.violations
        )

    if not any(a.guest_id == guest_id for a in assignments):
        report = ValidationReport(
            valid=False, violations=[f"Guest {guest_id} has no current assignment."]
        )
        return CandidateCheck(
            False, list(assignments), report, before, before, None, report.violations
        )

    candidate = [
        SeatingAssignment(
            guest_id=item.guest_id,
            table_id=target_table_id if item.guest_id == guest_id else item.table_id,
            locked=item.locked and item.guest_id not in explicitly_unlocked_guest_ids,
        )
        for item in assignments
    ]
    candidate_data = data.model_copy(deep=True)
    if explicitly_unlocked_guest_ids:
        candidate_data.locked_assignments = [
            lock
            for lock in candidate_data.locked_assignments
            if lock.guest_id not in explicitly_unlocked_guest_ids
        ]
    report = validate_assignments(candidate_data, candidate)
    after = score_assignments(candidate_data, candidate) if report.valid else before
    diagnostics = list(report.violations)
    if report.valid:
        diagnostics.append("Candidate move satisfies all hard constraints.")
    return CandidateCheck(
        accepted=report.valid,
        assignments=candidate if report.valid else list(assignments),
        validation_report=report,
        preference_score_before=before,
        preference_score_after=after,
        preference_score_delta=(after - before)
        if before is not None and after is not None
        else None,
        diagnostics=diagnostics,
    )


def validate_lock_change(
    data: OptimizationInput,
    assignments: list[SeatingAssignment],
    guest_id: str,
    *,
    locked: bool,
) -> CandidateCheck:
    """Validate adding/removing a lock against the complete current candidate."""
    if not any(item.guest_id == guest_id for item in assignments):
        report = ValidationReport(
            valid=False, violations=[f"Guest {guest_id} has no current assignment."]
        )
        return CandidateCheck(
            False, list(assignments), report, diagnostics=report.violations
        )

    table_id = next(item.table_id for item in assignments if item.guest_id == guest_id)
    candidate_data = data.model_copy(deep=True)
    candidate_data.locked_assignments = [
        item for item in candidate_data.locked_assignments if item.guest_id != guest_id
    ]
    if locked:
        candidate_data.locked_assignments.append(
            SeatingAssignment(guest_id=guest_id, table_id=table_id, locked=True)
        )
    candidate_assignments = [
        SeatingAssignment(
            guest_id=item.guest_id,
            table_id=item.table_id,
            locked=(locked if item.guest_id == guest_id else item.locked),
        )
        for item in assignments
    ]
    report = validate_assignments(candidate_data, candidate_assignments)
    score = (
        score_assignments(candidate_data, candidate_assignments)
        if report.valid
        else None
    )
    return CandidateCheck(
        accepted=report.valid,
        assignments=candidate_assignments if report.valid else [],
        validation_report=report,
        preference_score_before=score,
        preference_score_after=score,
        preference_score_delta=0.0 if score is not None else None,
        diagnostics=report.violations
        or [f"Lock {'added' if locked else 'removed'} for {guest_id}."],
    )


# Short, discoverable alias for callers that use the project terminology.
optimize_reflow = reflow_seating
