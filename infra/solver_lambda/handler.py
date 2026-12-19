"""Minimal container-image AWS Lambda smoke test for the Shaadi seating solver.

Contract
--------
Input event::

    {"guests": <int>, "tables": <int>}

Output::

    {"status": <str>, "runtime_s": <float>, "assignments": {guest_id: table_id}}

The handler builds a small CP-SAT model that assigns every guest to exactly one
table and balances the seating by minimizing the load on the busiest table. It
solves under a 10-second limit and reports the true solver status.

This module intentionally has no HTTP, database, or backend dependencies.
"""

from __future__ import annotations

import time
from typing import Any

from ortools.sat.python import cp_model

# Hard solve budget for the smoke test.
SOLVE_TIME_LIMIT_SECONDS = 10.0

# Solver statuses that mean "we have a usable seating assignment." Compared via
# CpSolver.StatusName() so this stays correct across ortools versions.
_SOLUTION_STATUS_NAMES = frozenset({"OPTIMAL", "FEASIBLE"})


def _read_int(event: dict[str, Any], key: str) -> int:
    """Read a required positive-integer field from the event, or raise ValueError."""
    raw = event.get(key)
    if raw is None:
        raise ValueError(f"event is missing required key {key!r}")
    value = int(raw)
    if value <= 0:
        raise ValueError(f"event[{key!r}] must be a positive integer, got {value!r}")
    return value


def _build_assignment_model(
    guests: int, tables: int
) -> tuple[cp_model.CpModel, dict[tuple[int, int], "cp_model.IntVar"]]:
    """Build a balanced guest -> table CP-SAT assignment model.

    Returns ``(model, x)`` where ``x[(g, t)]`` is the boolean variable that is 1
    when guest ``g`` is seated at table ``t``.
    """
    model = cp_model.CpModel()
    x = {
        (g, t): model.NewBoolVar(f"x_{g}_{t}")
        for g in range(guests)
        for t in range(tables)
    }

    # Hard constraint: every guest sits at exactly one table.
    for g in range(guests):
        model.AddExactlyOne(x[g, t] for t in range(tables))

    # Objective: balance the seating by minimizing the busiest table's load.
    loads = [sum(x[g, t] for g in range(guests)) for t in range(tables)]
    max_load = model.NewIntVar(0, guests, "max_load")
    model.AddMaxEquality(max_load, loads)
    model.Minimize(max_load)

    return model, x


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """AWS Lambda entrypoint. Returns {"status", "runtime_s", "assignments"}."""
    started = time.perf_counter()

    guests = _read_int(event, "guests")
    tables = _read_int(event, "tables")

    model, x = _build_assignment_model(guests, tables)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = SOLVE_TIME_LIMIT_SECONDS
    status = solver.Solve(model)
    status_name = solver.StatusName(status)

    assignments: dict[int, int] = {}
    if status_name in _SOLUTION_STATUS_NAMES:
        for g in range(guests):
            for t in range(tables):
                if solver.Value(x[g, t]):
                    assignments[g] = t
                    break

    return {
        "status": status_name,
        "runtime_s": round(time.perf_counter() - started, 4),
        "assignments": assignments,
    }
