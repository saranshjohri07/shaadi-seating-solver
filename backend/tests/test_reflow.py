"""B4: pure adaptive reflow, manual move and lock validation tests."""

from app.schemas.constraint import Constraint
from app.schemas.guest import Guest
from app.schemas.seating import (
    OptimizationInput,
    OptimizationMode,
    SeatingAssignment,
    SolverStatus,
)
from app.schemas.venue import VenueTable
from app.solver import reflow as reflow_module
from app.solver.optimizer import SolverOptions
from app.solver.reflow import (
    reflow_seating,
    validate_lock_change,
    validate_manual_move,
)
from app.solver.scoring import preference_totals, score_assignments

EVENT = "W001"
FAST = SolverOptions(time_limit_seconds=5, num_workers=1, random_seed=7)


def guest(gid, *, warm=False, rsvp="confirmed", family=None, zone=None):
    return Guest(
        guest_id=gid,
        event_id=EVENT,
        name=f"Guest {gid}",
        rsvp_status=rsvp,
        family_group_id=family,
        requirements={"warm_seating": "required" if warm else "none"},
        preferences={"preferred_zone": zone},
    )


def table(tid, capacity, *, zone="normal", available=True, wheelchair=0):
    return VenueTable(
        table_id=tid,
        event_id=EVENT,
        name=f"Table {tid}",
        capacity=capacity,
        zone=zone,
        available=available,
        wheelchair_spaces=wheelchair,
    )


def data(guests, tables, previous, *, locks=(), constraints=()):
    return OptimizationInput(
        event_id=EVENT,
        event_version=2,
        mode=OptimizationMode.REFLOW,
        guests=guests,
        tables=tables,
        constraints=list(constraints),
        previous_assignments=[
            SeatingAssignment(guest_id=g, table_id=t) for g, t in previous.items()
        ],
        locked_assignments=[
            SeatingAssignment(guest_id=g, table_id=t, locked=True) for g, t in locks
        ],
    )


def mapping(assignments):
    return {item.guest_id: item.table_id for item in assignments}


def test_reflow_inserts_new_guest_without_moving_continuing_guests():
    source = data(
        [guest("A"), guest("B"), guest("NEW")],
        [table("T1", 3)],
        {"A": "T1", "B": "T1"},
    )
    result = reflow_seating(source, FAST)
    assert result.solver_status in (SolverStatus.OPTIMAL, SolverStatus.FEASIBLE)
    assert result.validation_report.valid, result.validation_report.violations
    assert mapping(result.assignments) == {"A": "T1", "B": "T1", "NEW": "T1"}
    assert result.moved_guest_count == 0


def test_reflow_moves_minimum_continuing_guest_for_new_warm_arrival():
    source = data(
        [guest("A"), guest("B"), guest("NEW", warm=True)],
        [table("WARM", 2, zone="warm"), table("NORMAL", 2)],
        {"A": "WARM", "B": "WARM"},
    )
    result = reflow_seating(source, FAST)
    assert result.solver_status in (SolverStatus.OPTIMAL, SolverStatus.FEASIBLE)
    assert result.validation_report.valid, result.validation_report.violations
    assert mapping(result.assignments)["NEW"] == "WARM"
    assert result.moved_guest_count == 1


def test_reflow_returns_infeasible_when_compatible_capacity_is_insufficient():
    source = data(
        [guest("A", warm=True), guest("B", warm=True)],
        [table("WARM", 1, zone="warm"), table("NORMAL", 1)],
        {"A": "NORMAL"},
    )
    result = reflow_seating(source, FAST)
    assert result.solver_status == SolverStatus.INFEASIBLE
    assert result.assignments == []
    assert result.diagnostics


def test_declined_guest_lock_is_historical_and_does_not_block_reflow():
    source = data(
        [guest("A"), guest("GONE", rsvp="declined")],
        [table("T1", 2)],
        {"A": "T1", "GONE": "T1"},
        locks=[("GONE", "T1")],
    )
    result = reflow_seating(source, FAST)
    assert result.solver_status in (SolverStatus.OPTIMAL, SolverStatus.FEASIBLE)
    assert result.validation_report.valid
    assert mapping(result.assignments) == {"A": "T1"}
    assert result.moved_guest_count == 0
    assert {item.guest_id for item in source.previous_assignments} == {"A", "GONE"}


def test_conflicting_active_locks_are_reported_as_infeasible():
    source = data(
        [guest("A"), guest("B")],
        [table("T1", 2), table("T2", 2)],
        {"A": "T1", "B": "T2"},
        locks=[("A", "T1"), ("B", "T2")],
        constraints=[
            Constraint(
                constraint_id="C1",
                event_id=EVENT,
                type="together",
                guest_ids=["A", "B"],
                priority="mandatory",
            )
        ],
    )
    result = reflow_seating(source, FAST)
    assert result.solver_status == SolverStatus.INFEASIBLE
    assert result.assignments == []
    assert any("different tables" in item for item in result.diagnostics)


def test_removed_previous_table_is_counted_as_a_move_and_repaired():
    source = data(
        [guest("A"), guest("B")],
        [table("OLD", 2, available=False), table("NEW", 2)],
        {"A": "OLD", "B": "OLD"},
    )
    result = reflow_seating(source, FAST)
    assert result.solver_status in (SolverStatus.OPTIMAL, SolverStatus.FEASIBLE)
    assert mapping(result.assignments) == {"A": "NEW", "B": "NEW"}
    assert result.moved_guest_count == 2


def test_new_and_dropped_guests_are_not_counted_as_moved():
    source = data(
        [guest("A"), guest("ARRIVAL")],
        [table("T1", 3)],
        {"A": "T1", "DROPPED": "T1"},
    )
    result = reflow_seating(source, FAST)
    assert result.moved_guest_count == 0
    assert set(mapping(result.assignments)) == {"A", "ARRIVAL"}


def test_manual_move_accepts_valid_candidate_and_reports_score_delta():
    source = data(
        [guest("A", zone="warm")],
        [table("W", 2, zone="warm"), table("N", 2)],
        {"A": "W"},
    )

    current = [SeatingAssignment(guest_id="A", table_id="W")]

    check = validate_manual_move(source, current, "A", "N")

    assert check.accepted
    assert check.validation_report.valid
    assert check.preference_score_before == 100.0
    assert check.preference_score_after == 0.0
    assert check.preference_score_delta == -100.0


def test_manual_move_rejects_occupied_table_capacity_and_locked_guest():
    source = data(
        [guest("A"), guest("B"), guest("C")],
        [table("T1", 2), table("T2", 1)],
        {"A": "T1", "B": "T1", "C": "T2"},
        locks=[("A", "T1")],
    )
    current = [
        SeatingAssignment(guest_id="A", table_id="T1", locked=True),
        SeatingAssignment(guest_id="B", table_id="T1"),
        SeatingAssignment(guest_id="C", table_id="T2"),
    ]
    locked = validate_manual_move(source, current, "A", "T2")
    assert not locked.accepted
    assert any("locked" in item for item in locked.diagnostics)

    full = validate_manual_move(source, current, "C", "T1")
    assert not full.accepted
    assert any("capacity" in item for item in full.validation_report.violations)


def test_explicit_unlock_allows_move_and_lock_change_is_pure():
    source = data(
        [guest("A"), guest("B")],
        [table("T1", 2), table("T2", 2)],
        {"A": "T1", "B": "T2"},
        locks=[("A", "T1")],
    )
    current = [
        SeatingAssignment(guest_id="A", table_id="T1", locked=True),
        SeatingAssignment(guest_id="B", table_id="T2"),
    ]
    moved = validate_manual_move(
        source, current, "A", "T2", explicitly_unlocked_guest_ids={"A"}
    )
    assert moved.accepted
    assert mapping(moved.assignments)["A"] == "T2"
    assert source.locked_assignments[0].table_id == "T1"  # input untouched

    unlocked = validate_lock_change(source, current, "A", locked=False)
    assert unlocked.accepted
    locked = validate_lock_change(source, current, "B", locked=True)
    assert locked.accepted
    assert source.locked_assignments == [
        SeatingAssignment(guest_id="A", table_id="T1", locked=True)
    ]


def test_independent_score_uses_preferred_zone_and_family_cohesion():
    source = data(
        [guest("A", family="F", zone="warm"), guest("B", family="F")],
        [table("W", 2, zone="warm"), table("N", 2)],
        {"A": "W", "B": "W"},
    )
    assignments = [
        SeatingAssignment(guest_id="A", table_id="W"),
        SeatingAssignment(guest_id="B", table_id="W"),
    ]
    earned, maximum = preference_totals(source, assignments)
    assert earned == 2000
    assert maximum == 2000
    assert score_assignments(source, assignments) == 100.0


def test_score_is_none_when_there_are_no_eligible_preferences():
    source = data([guest("A")], [table("T1", 1)], {"A": "T1"})
    assert (
        score_assignments(source, [SeatingAssignment(guest_id="A", table_id="T1")])
        is None
    )


def test_reflow_preserves_actual_unknown_solver_status(monkeypatch):
    source = data(
        [guest("A")],
        [table("T1", 2)],
        {"A": "T1"},
    )

    def unknown(_model, _seconds, _options):
        return SolverStatus.UNKNOWN, None

    monkeypatch.setattr(reflow_module, "_run_solver", unknown)
    result = reflow_seating(source, FAST)
    assert result.solver_status == SolverStatus.UNKNOWN
    assert result.assignments == []
    assert result.diagnostics


def test_preferred_together_rule_contributes_weighted_score():
    preferred = Constraint(
        constraint_id="P1",
        event_id=EVENT,
        type="together",
        guest_ids=["A", "B"],
        priority="preferred",
        weight=3,
    )
    source = data(
        [guest("A"), guest("B")],
        [table("T1", 2), table("T2", 2)],
        {"A": "T1", "B": "T1"},
        constraints=[preferred],
    )
    together = [
        SeatingAssignment(guest_id="A", table_id="T1"),
        SeatingAssignment(guest_id="B", table_id="T1"),
    ]
    apart = [
        SeatingAssignment(guest_id="A", table_id="T1"),
        SeatingAssignment(guest_id="B", table_id="T2"),
    ]
    assert score_assignments(source, together) == 100.0
    assert score_assignments(source, apart) == 0.0


def test_family_partial_cohesion_uses_floor_rounding():
    source = data(
        [guest("A", family="F"), guest("B", family="F"), guest("C", family="F")],
        [table("T1", 2), table("T2", 2)],
        {"A": "T1", "B": "T1", "C": "T2"},
    )
    assignments = [
        SeatingAssignment(guest_id="A", table_id="T1"),
        SeatingAssignment(guest_id="B", table_id="T1"),
        SeatingAssignment(guest_id="C", table_id="T2"),
    ]
    earned, maximum = preference_totals(source, assignments)
    assert earned == 500
    assert maximum == 1000
    assert score_assignments(source, assignments) == 50.0
