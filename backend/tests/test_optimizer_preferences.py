"""B5 step 1: generate mode maximizes soft preferences.

Pure unit tests, no database. Each case checks two things:
  1. the plan actually follows the preference, and
  2. the CP-SAT objective value equals the independent scorer's earned units,
     so the model-side and scorer-side implementations cannot drift apart.
"""

import pytest

from app.schemas.constraint import Constraint
from app.schemas.guest import Guest
from app.schemas.seating import (
    OptimizationInput,
    OptimizationMode,
    SolverStatus,
)
from app.schemas.venue import VenueTable
from app.solver import optimizer
from app.solver.optimizer import SolverOptions, optimize_seating
from app.solver.scoring import preference_totals

EVENT = "W001"
FAST = SolverOptions(time_limit_seconds=10, num_workers=1, random_seed=1)


def guest(gid, *, family=None, zone=None):
    return Guest(
        guest_id=gid,
        event_id=EVENT,
        name=f"Guest {gid}",
        rsvp_status="confirmed",
        family_group_id=family,
        preferences={"preferred_zone": zone},
    )


def table(tid, capacity, *, zone="normal"):
    return VenueTable(
        table_id=tid, event_id=EVENT, name=f"Table {tid}", capacity=capacity, zone=zone
    )


def make_input(guests, tables, constraints=()):
    return OptimizationInput(
        event_id=EVENT,
        event_version=1,
        mode=OptimizationMode.GENERATE,
        guests=guests,
        tables=tables,
        constraints=list(constraints),
    )


@pytest.fixture
def captured_objective(monkeypatch):
    """Record the CP-SAT objective value of the solve optimize_seating runs."""
    seen = {}
    real_solve = optimizer._solve

    def spy(model, options):
        status, solver = real_solve(model, options)
        seen["objective"] = solver.objective_value
        return status, solver

    monkeypatch.setattr(optimizer, "_solve", spy)
    return seen


def assert_objective_matches_score(data, result, seen):
    earned, maximum = preference_totals(data, result.assignments)
    assert seen["objective"] == earned
    assert result.preference_score == 100.0 * earned / maximum


def test_preferred_zone_is_honoured(captured_objective):
    # Every table has room, so only the preference decides where A sits.
    data = make_input(
        [guest("A", zone="warm"), guest("B")],
        [table("N1", 2), table("W1", 2, zone="warm")],
    )
    result = optimize_seating(data, FAST)
    placed = {a.guest_id: a.table_id for a in result.assignments}
    assert result.solver_status == SolverStatus.OPTIMAL
    assert placed["A"] == "W1"
    assert result.preference_score == 100.0
    assert_objective_matches_score(data, result, captured_objective)


def test_family_stays_together_when_capacity_allows(captured_objective):
    data = make_input(
        [guest("A", family="F"), guest("B", family="F"), guest("C")],
        [table("T1", 2), table("T2", 2)],
    )
    result = optimize_seating(data, FAST)
    placed = {a.guest_id: a.table_id for a in result.assignments}
    assert placed["A"] == placed["B"]
    assert result.preference_score == 100.0
    assert_objective_matches_score(data, result, captured_objective)


def test_preferred_together_rule_is_followed(captured_objective):
    rule = Constraint(
        constraint_id="P1",
        event_id=EVENT,
        type="together",
        guest_ids=["A", "B"],
        priority="preferred",
        weight=3,
    )
    data = make_input(
        [guest("A"), guest("B")],
        [table("T1", 2), table("T2", 2)],
        constraints=[rule],
    )
    result = optimize_seating(data, FAST)
    placed = {a.guest_id: a.table_id for a in result.assignments}
    assert placed["A"] == placed["B"]
    assert_objective_matches_score(data, result, captured_objective)


def test_split_family_scores_partial_credit_and_matches(captured_objective):
    # A family of 3 cannot fit at one table of 2, so one member must split off.
    data = make_input(
        [guest("A", family="F"), guest("B", family="F"), guest("C", family="F")],
        [table("T1", 2), table("T2", 2)],
    )
    result = optimize_seating(data, FAST)
    assert result.preference_score == 50.0  # floor(1000 * (3 - 2) / 2) of 1000
    assert_objective_matches_score(data, result, captured_objective)


def test_no_preferences_gives_no_score():
    data = make_input([guest("A"), guest("B")], [table("T1", 2)])
    result = optimize_seating(data, FAST)
    assert result.solver_status == SolverStatus.OPTIMAL
    assert result.preference_score is None