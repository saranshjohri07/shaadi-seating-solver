"""B2 + B3 tests: preprocessing, feasibility, validator and the CP-SAT optimizer.

Pure unit tests: no database, no FastAPI. Inputs are built in Python with the
small helpers below so each test shows exactly the scenario it checks.
"""

import math
import os
import random
from collections import defaultdict
from pathlib import Path

import pytest
from ortools.sat.python import cp_model

from app.schemas.constraint import Constraint
from app.schemas.guest import Guest, RSVPStatus
from app.schemas.seating import (
    OptimizationInput,
    SeatingAssignment,
    SolverStatus,
    ValidationReport,
)
from app.schemas.venue import VenueTable
from app.solver import optimizer
from app.solver.feasibility import check_feasibility
from app.solver.optimizer import SolverOptions, default_options, optimize_seating
from app.solver.preprocessing import build_problem
from app.solver.validator import validate_assignments

EVENT = "W001"
FIXTURE = Path(__file__).parent / "fixtures" / "small_wedding.json"


# ---------------------------------------------------------------- builders


def guest(gid, rsvp="confirmed", warm=False, wheelchair=False):
    return Guest(
        guest_id=gid,
        event_id=EVENT,
        name=f"Guest {gid}",
        rsvp_status=rsvp,
        requirements={
            "warm_seating": "required" if warm else "none",
            "wheelchair_access": wheelchair,
        },
    )


def table(tid, capacity, zone="normal", wheelchair=0, available=True):
    return VenueTable(
        table_id=tid,
        event_id=EVENT,
        name=f"Table {tid}",
        capacity=capacity,
        zone=zone,
        wheelchair_spaces=wheelchair,
        available=available,
    )


def rule(cid, kind, ids, priority="mandatory", weight=1):
    return Constraint(
        constraint_id=cid,
        event_id=EVENT,
        type=kind,
        guest_ids=ids,
        priority=priority,
        weight=weight,
    )


def make_input(guests, tables, rules=(), locks=()):
    return OptimizationInput(
        event_id=EVENT,
        event_version=1,
        guests=list(guests),
        tables=list(tables),
        constraints=list(rules),
        locked_assignments=[
            SeatingAssignment(guest_id=g, table_id=t, locked=True) for g, t in locks
        ],
    )


def seat(mapping):
    return [SeatingAssignment(guest_id=g, table_id=t) for g, t in mapping.items()]


def small_wedding():
    """Same scenario as tests/fixtures/small_wedding.json, built in code."""
    return make_input(
        guests=[
            guest("G001", warm=True),
            guest("G002"),
            guest("G003", wheelchair=True),
            guest("G004"),
        ],
        tables=[
            table("T001", 2, zone="warm"),
            table("T002", 2, wheelchair=1),
        ],
        rules=[
            rule("C001", "together", ["G001", "G002"]),
            rule("C002", "separate", ["G001", "G004"]),
        ],
    )


GOOD_PLAN = {"G001": "T001", "G002": "T001", "G003": "T002", "G004": "T002"}


def violations_text(report):
    return " | ".join(report.violations)


# ---------------------------------------------------------------- validator


def test_validator_accepts_the_forced_small_wedding_plan():
    report = validate_assignments(small_wedding(), seat(GOOD_PLAN))
    assert report.valid, report.violations
    assert report.violations == []


def test_validator_rejects_warm_guest_at_non_warm_table():
    plan = {**GOOD_PLAN, "G001": "T002", "G002": "T002", "G003": "T001"}
    report = validate_assignments(small_wedding(), seat(plan))
    assert not report.valid
    assert "requires a warm table" in violations_text(report)


def test_validator_rejects_broken_together_rule():
    plan = {**GOOD_PLAN, "G002": "T002", "G004": "T001"}
    report = validate_assignments(small_wedding(), seat(plan))
    assert not report.valid
    assert "C001" in violations_text(report)


def test_validator_rejects_broken_separate_rule():
    # G001 and G004 both at T001 (G002 moved out so capacity is not the issue)
    plan = {"G001": "T001", "G004": "T001", "G002": "T002", "G003": "T002"}
    report = validate_assignments(small_wedding(), seat(plan))
    assert not report.valid
    assert "C002" in violations_text(report)


def test_validator_rejects_missing_confirmed_guest():
    plan = {k: v for k, v in GOOD_PLAN.items() if k != "G004"}
    report = validate_assignments(small_wedding(), seat(plan))
    assert not report.valid
    assert "no table" in violations_text(report)


def test_validator_rejects_duplicate_assignment_for_one_guest():
    plan = seat(GOOD_PLAN) + [SeatingAssignment(guest_id="G004", table_id="T001")]
    report = validate_assignments(small_wedding(), plan)
    assert not report.valid
    assert "more than once" in violations_text(report)


def test_validator_rejects_unknown_guest_and_unknown_table():
    plan = seat(GOOD_PLAN) + [SeatingAssignment(guest_id="G999", table_id="T001")]
    report = validate_assignments(small_wedding(), plan)
    assert "unknown guest G999" in violations_text(report)

    plan = seat({**GOOD_PLAN, "G004": "T777"})
    report = validate_assignments(small_wedding(), plan)
    assert "unknown table T777" in violations_text(report)


def test_validator_rejects_unavailable_table():
    data = make_input([guest("A")], [table("T1", 4), table("T2", 4, available=False)])
    report = validate_assignments(data, seat({"A": "T2"}))
    assert not report.valid
    assert "unavailable" in violations_text(report)


def test_validator_rejects_seating_a_guest_who_is_not_confirmed():
    data = make_input([guest("A"), guest("P", rsvp="pending")], [table("T1", 4)])
    report = validate_assignments(data, seat({"A": "T1", "P": "T1"}))
    assert not report.valid
    assert "not confirmed" in violations_text(report)


def test_validator_rejects_over_capacity():
    data = make_input([guest("A"), guest("B"), guest("C")], [table("T1", 2)])
    report = validate_assignments(data, seat({"A": "T1", "B": "T1", "C": "T1"}))
    assert not report.valid
    assert "over capacity" in violations_text(report)


def test_validator_rejects_too_many_wheelchair_users_at_one_table():
    data = make_input(
        [guest("A", wheelchair=True), guest("B", wheelchair=True)],
        [table("T1", 4, wheelchair=1)],
    )
    report = validate_assignments(data, seat({"A": "T1", "B": "T1"}))
    assert not report.valid
    assert "wheelchair" in violations_text(report)


def test_validator_rejects_moving_a_locked_guest():
    data = make_input(
        [guest("A"), guest("B")],
        [table("T1", 2), table("T2", 2)],
        locks=[("A", "T1")],
    )
    report = validate_assignments(data, seat({"A": "T2", "B": "T2"}))
    assert not report.valid
    assert "locked" in violations_text(report)


def test_validator_ignores_lock_on_guest_who_is_no_longer_confirmed():
    data = make_input(
        [guest("A", rsvp="declined"), guest("B")],
        [table("T1", 2)],
        locks=[("A", "T1")],
    )
    report = validate_assignments(data, seat({"B": "T1"}))
    assert report.valid, report.violations


def test_validator_flags_rule_that_points_at_unknown_guest():
    data = make_input(
        [guest("A")], [table("T1", 2)], rules=[rule("C9", "separate", ["A", "ZZZ"])]
    )
    report = validate_assignments(data, seat({"A": "T1"}))
    assert not report.valid
    assert "unknown guest ZZZ" in violations_text(report)


def test_validator_accepts_empty_event():
    report = validate_assignments(make_input([], [table("T1", 2)]), [])
    assert report.valid


def test_validator_does_not_enforce_preferred_rules_as_hard():
    data = make_input(
        [guest("A"), guest("B")],
        [table("T1", 2), table("T2", 2)],
        rules=[rule("P1", "together", ["A", "B"], priority="preferred")],
    )
    report = validate_assignments(data, seat({"A": "T1", "B": "T2"}))
    assert report.valid, report.violations


# ------------------------------------------------------------ preprocessing


def test_preprocessing_builds_groups_and_eligible_tables_for_small_wedding():
    problem = build_problem(small_wedding())
    assert problem.errors == []

    groups = {g.members: g for g in problem.groups}
    together = groups[("G001", "G002")]
    assert together.warm_required
    assert together.eligible_tables == ("T001",)  # warm and big enough

    assert groups[("G003",)].wheelchair_count == 1
    assert groups[("G003",)].eligible_tables == ("T002",)  # only wheelchair space
    assert groups[("G004",)].eligible_tables == ("T001", "T002")
    assert problem.separate_pairs == [("G001", "G004")]


def test_preprocessing_chains_together_rules_into_one_group():
    data = make_input(
        [guest("A"), guest("B"), guest("C"), guest("D")],
        [table("T1", 4)],
        rules=[rule("C1", "together", ["A", "B"]), rule("C2", "together", ["B", "C"])],
    )
    problem = build_problem(data)
    assert {g.members for g in problem.groups} == {("A", "B", "C"), ("D",)}
    assert problem.group_of["A"] == problem.group_of["C"]


def test_preprocessing_only_keeps_confirmed_guests_and_available_tables():
    data = make_input(
        [guest("A"), guest("P", rsvp="pending"), guest("X", rsvp="declined")],
        [table("T1", 2), table("T2", 2, available=False)],
    )
    problem = build_problem(data)
    assert list(problem.guests) == ["A"]
    assert list(problem.tables) == ["T1"]


def test_preprocessing_ignores_rules_with_fewer_than_two_confirmed_guests():
    data = make_input(
        [guest("A"), guest("P", rsvp="pending"), guest("B")],
        [table("T1", 4)],
        rules=[
            rule("C1", "together", ["A", "P"]),
            rule("C2", "separate", ["B", "P"]),
            rule("C3", "together", ["A", "P"], priority="preferred"),
        ],
    )
    problem = build_problem(data)
    assert problem.separate_pairs == []
    assert problem.soft_rules == []
    assert [len(g.members) for g in problem.groups] == [1, 1]
    assert len(problem.notes) == 3  # each ignored rule is reported, not hidden


def test_preprocessing_keeps_preferred_rules_as_soft_rules():
    data = make_input(
        [guest("A"), guest("B")],
        [table("T1", 4)],
        rules=[rule("P1", "together", ["A", "B"], priority="preferred", weight=7)],
    )
    problem = build_problem(data)
    assert len(problem.groups) == 2  # preferred rules never merge guests
    assert problem.soft_rules[0].weight == 7
    assert problem.soft_rules[0].guest_ids == ("A", "B")


def test_preprocessing_reports_structural_errors():
    data = make_input(
        [guest("A"), guest("A"), guest("B")],
        [table("T1", 2)],
        rules=[rule("C1", "separate", ["A", "NOPE"])],
        locks=[("B", "T1"), ("B", "T2")],
    )
    problem = build_problem(data)
    text = " | ".join(problem.errors)
    assert "Duplicate guest ID: A" in text
    assert "unknown guest NOPE" in text
    assert "contradictory locks" in text


def test_preprocessing_reports_cross_event_records():
    other = Guest(guest_id="Z", event_id="OTHER", name="Z")
    data = make_input([guest("A"), other], [table("T1", 2)])
    problem = build_problem(data)
    assert any("different event" in e for e in problem.errors)


def test_small_wedding_fixture_file_loads_and_preprocesses():
    data = OptimizationInput.model_validate_json(FIXTURE.read_text(encoding="utf-8"))
    problem = build_problem(data)
    assert problem.errors == []
    assert {g.members for g in problem.groups} == {
        ("G001", "G002"),
        ("G003",),
        ("G004",),
    }


# -------------------------------------------------------------- feasibility


def test_feasibility_passes_small_wedding_but_says_it_is_not_a_proof():
    report = check_feasibility(small_wedding())
    assert report.ready
    assert report.blockers == []
    assert any("not guarantee" in w for w in report.warnings)


def test_feasibility_zero_seats():
    report = check_feasibility(make_input([guest("A")], []))
    assert not report.ready
    assert any("0 seats" in b for b in report.blockers)


def test_feasibility_removed_table_reduces_capacity():
    data = make_input(
        [guest("A"), guest("B"), guest("C")],
        [table("T1", 2), table("T2", 2, available=False)],
    )
    report = check_feasibility(data)
    assert not report.ready
    assert any("2 seats" in b and "3 confirmed" in b for b in report.blockers)


def test_feasibility_pending_guests_do_not_use_up_seats():
    data = make_input(
        [guest("A"), guest("P", rsvp="pending"), guest("D", rsvp="declined")],
        [table("T1", 1)],
    )
    assert check_feasibility(data).ready


def test_feasibility_two_wheelchair_guests_one_wheelchair_space():
    data = make_input(
        [guest("A", wheelchair=True), guest("B", wheelchair=True)],
        [table("T1", 4, wheelchair=1)],
    )
    report = check_feasibility(data)
    assert not report.ready
    assert any("wheelchair" in b for b in report.blockers)


def test_feasibility_three_warm_guests_two_warm_seats():
    data = make_input(
        [guest("A", warm=True), guest("B", warm=True), guest("C", warm=True)],
        [table("W", 2, zone="warm"), table("N", 10)],
    )
    report = check_feasibility(data)
    assert not report.ready
    assert any("warm" in b for b in report.blockers)


def test_feasibility_guest_needing_warm_and_wheelchair_needs_both_at_one_table():
    # Each requirement alone is satisfiable; together they are not.
    data = make_input(
        [guest("A", warm=True, wheelchair=True)],
        [table("W", 4, zone="warm"), table("N", 4, wheelchair=2)],
    )
    report = check_feasibility(data)
    assert not report.ready
    assert any("warm" in b and "wheelchair" in b for b in report.blockers)


def test_feasibility_group_larger_than_any_table():
    data = make_input(
        [guest("A"), guest("B"), guest("C")],
        [table("T1", 2), table("T2", 2)],
        rules=[rule("C1", "together", ["A", "B"]), rule("C2", "together", ["B", "C"])],
    )
    report = check_feasibility(data)
    assert not report.ready
    assert any("No available table can host" in b for b in report.blockers)


def test_feasibility_separate_rule_inside_a_together_group():
    data = make_input(
        [guest("A"), guest("B"), guest("C")],
        [table("T1", 4)],
        rules=[
            rule("C1", "together", ["A", "B"]),
            rule("C2", "together", ["B", "C"]),
            rule("C3", "separate", ["A", "C"]),
        ],
    )
    report = check_feasibility(data)
    assert not report.ready
    assert any("apart" in b and "together" in b for b in report.blockers)


def test_feasibility_locks_in_one_group_on_different_tables():
    data = make_input(
        [guest("A"), guest("B")],
        [table("T1", 2), table("T2", 2)],
        rules=[rule("C1", "together", ["A", "B"])],
        locks=[("A", "T1"), ("B", "T2")],
    )
    report = check_feasibility(data)
    assert not report.ready
    assert any("locked to different tables" in b for b in report.blockers)


def test_feasibility_lock_on_unavailable_or_ineligible_table():
    data = make_input(
        [guest("A"), guest("W", warm=True)],
        [table("T1", 2), table("T2", 2, available=False)],
        locks=[("A", "T2"), ("W", "T1")],
    )
    report = check_feasibility(data)
    assert not report.ready
    text = " | ".join(report.blockers)
    assert "unknown or unavailable" in text
    assert "cannot meet" in text


def test_feasibility_more_locks_than_seats_and_separate_guests_locked_together():
    data = make_input(
        [guest("A"), guest("B"), guest("C")],
        [table("T1", 2), table("T2", 5)],
        rules=[rule("C1", "separate", ["A", "B"])],
        locks=[("A", "T1"), ("B", "T1"), ("C", "T1")],
    )
    report = check_feasibility(data)
    text = " | ".join(report.blockers)
    assert "guests are locked to" in text
    assert "must sit apart" in text


def test_feasibility_empty_event_is_ready_with_a_warning():
    report = check_feasibility(make_input([], [table("T1", 2)]))
    assert report.ready
    assert any("No confirmed guests" in w for w in report.warnings)


def test_feasibility_surfaces_structural_errors_as_blockers():
    data = make_input([guest("A"), guest("A")], [table("T1", 4)])
    report = check_feasibility(data)
    assert not report.ready
    assert any("Duplicate guest ID" in b for b in report.blockers)


# ------------------------------------------------------- optimizer (B3, hard rules)

FAST = SolverOptions(time_limit_seconds=10, num_workers=2, random_seed=1)


def assert_publishable(data, result):
    """A usable plan: right status, validated twice, every confirmed guest once."""
    assert result.solver_status in (SolverStatus.OPTIMAL, SolverStatus.FEASIBLE)
    assert result.validation_report.valid, result.validation_report.violations
    independent = validate_assignments(data, result.assignments)
    assert independent.valid, independent.violations
    confirmed = sorted(
        g.guest_id for g in data.guests if g.rsvp_status == RSVPStatus.CONFIRMED
    )
    assert sorted(a.guest_id for a in result.assignments) == confirmed


def assert_no_plan(result, status):
    """A negative outcome never carries a plan or a score."""
    assert result.solver_status == status
    assert result.assignments == []
    assert result.preference_score is None
    assert not result.validation_report.valid
    assert result.diagnostics


def test_optimizer_solves_small_wedding_to_the_forced_plan():
    data = small_wedding()
    result = optimize_seating(data, FAST)
    assert_publishable(data, result)
    plan = {a.guest_id: a.table_id for a in result.assignments}
    assert plan == GOOD_PLAN  # the only valid arrangement
    assert result.preference_score is None  # no soft objective yet (B3 stage 3)
    assert result.moved_guest_count == 0
    assert result.runtime_seconds > 0


def test_optimizer_empty_event_gives_empty_plan():
    result = optimize_seating(make_input([], [table("T1", 2)]), FAST)
    assert result.solver_status == SolverStatus.OPTIMAL
    assert result.assignments == []
    assert result.validation_report.valid
    assert result.preference_score is None


def test_optimizer_seats_only_confirmed_guests():
    data = make_input(
        [guest("A"), guest("P", rsvp="pending"), guest("D", rsvp="declined")],
        [table("T1", 1)],
    )
    result = optimize_seating(data, FAST)
    assert_publishable(data, result)
    assert [a.guest_id for a in result.assignments] == ["A"]


def test_optimizer_respects_locks_and_marks_them_locked():
    data = make_input(
        [guest("A"), guest("B")],
        [table("T1", 2), table("T2", 2)],
        locks=[("A", "T2")],
    )
    result = optimize_seating(data, FAST)
    assert_publishable(data, result)
    by_guest = {a.guest_id: a for a in result.assignments}
    assert by_guest["A"].table_id == "T2"
    assert by_guest["A"].locked and not by_guest["B"].locked


def test_optimizer_ignores_lock_on_declined_guest():
    data = make_input(
        [guest("A", rsvp="declined"), guest("B")],
        [table("T1", 1)],
        locks=[("A", "T1")],
    )
    result = optimize_seating(data, FAST)
    assert_publishable(data, result)


def test_optimizer_does_not_modify_its_input():
    data = small_wedding()
    before = data.model_dump()
    optimize_seating(data, FAST)
    assert data.model_dump() == before


def test_optimizer_does_not_enforce_preferred_rules_as_hard():
    data = make_input(
        [guest("A"), guest("B")],
        [table("T1", 2)],
        rules=[rule("P1", "separate", ["A", "B"], priority="preferred")],
    )
    result = optimize_seating(data, FAST)
    assert_publishable(data, result)  # they must share T1; that is allowed


def test_optimizer_reports_prechecked_impossibility_without_running_the_solver(
    monkeypatch,
):
    def must_not_run(*args, **kwargs):
        raise AssertionError("the solver should not run when a precheck fails")

    monkeypatch.setattr(optimizer, "_solve", must_not_run)
    result = optimize_seating(make_input([guest("A")], []), FAST)
    assert_no_plan(result, SolverStatus.INFEASIBLE)
    assert any("0 seats" in d for d in result.diagnostics)


def test_optimizer_solver_proves_infeasible_when_prechecks_pass():
    # Three guests who must all sit apart, but only two tables: no quick check
    # sees this; only the solver can prove it.
    data = make_input(
        [guest("A"), guest("B"), guest("C")],
        [table("T1", 5), table("T2", 5)],
        rules=[
            rule("C1", "separate", ["A", "B"]),
            rule("C2", "separate", ["B", "C"]),
            rule("C3", "separate", ["A", "C"]),
        ],
    )
    assert check_feasibility(data).ready  # the prechecks really do pass
    result = optimize_seating(data, FAST)
    assert_no_plan(result, SolverStatus.INFEASIBLE)


def test_optimizer_enforces_wheelchair_spaces_per_table():
    # Two tables with one wheelchair space each, so the venue-wide check passes.
    # But C must avoid both A and B, so A and B would have to share the table C
    # is not at: two wheelchair users, one space. Truly impossible.
    data = make_input(
        [guest("A", wheelchair=True), guest("B", wheelchair=True), guest("C")],
        [table("T1", 2, wheelchair=1), table("T2", 2, wheelchair=1)],
        rules=[
            rule("C1", "separate", ["A", "C"]),
            rule("C2", "separate", ["B", "C"]),
        ],
    )
    assert check_feasibility(data).ready
    result = optimize_seating(data, FAST)
    assert_no_plan(result, SolverStatus.INFEASIBLE)  # not MODEL_INVALID


def test_optimizer_invalid_input_is_model_invalid_not_infeasible():
    data = make_input([guest("A"), guest("A")], [table("T1", 4)])
    result = optimize_seating(data, FAST)
    assert_no_plan(result, SolverStatus.MODEL_INVALID)
    assert any("Duplicate guest ID" in d for d in result.diagnostics)


def test_optimizer_unknown_is_never_reported_as_infeasible(monkeypatch):
    # Controlled outcome instead of a flaky real timeout.
    monkeypatch.setattr(
        optimizer,
        "_solve",
        lambda model, options: (cp_model.UNKNOWN, cp_model.CpSolver()),
    )
    result = optimize_seating(small_wedding(), FAST)
    assert_no_plan(result, SolverStatus.UNKNOWN)
    assert any("does not mean" in d for d in result.diagnostics)


def test_optimizer_discards_its_own_plan_if_the_validator_disagrees(monkeypatch):
    bad = ValidationReport(valid=False, violations=["pretend corruption"])
    monkeypatch.setattr(optimizer, "validate_assignments", lambda data, a: bad)
    result = optimize_seating(small_wedding(), FAST)
    assert_no_plan(result, SolverStatus.MODEL_INVALID)
    assert "pretend corruption" in " ".join(result.diagnostics)


# ---------------------------------------------------- synthetic planted weddings


def planted_wedding(n_guests, seed=7):
    """Random wedding that is feasible by construction.

    A seating is planted first (warm/wheelchair guests placed first), then
    mandatory rules are drawn only from what that seating satisfies. The solver
    is never told the planted plan and may find a different valid one.
    """
    rng = random.Random(seed)
    n_tables = max(2, math.ceil(n_guests * 1.15 / 10))
    tables = [
        table(
            f"T{i:03d}",
            10,
            zone="warm" if i % 4 == 0 else "normal",
            wheelchair=2 if i % 3 == 0 else 0,
        )
        for i in range(n_tables)
    ]

    n_warm, n_wheel, n_pending = n_guests // 10, max(1, n_guests // 25), n_guests // 20
    picked = rng.sample(range(n_guests), n_warm + n_wheel + n_pending)
    warm_ids = set(picked[:n_warm])
    wheel_ids = set(picked[n_warm : n_warm + n_wheel])
    pending_ids = set(picked[n_warm + n_wheel :])

    guests = [
        guest(
            f"G{i:04d}",
            rsvp="pending" if i in pending_ids else "confirmed",
            warm=i in warm_ids,
            wheelchair=i in wheel_ids,
        )
        for i in range(n_guests)
    ]

    room = {t.table_id: t.capacity for t in tables}
    wheel_room = {t.table_id: t.wheelchair_spaces for t in tables}
    planted: dict[str, str] = {}
    confirmed = [g for g in guests if g.rsvp_status == RSVPStatus.CONFIRMED]
    confirmed.sort(
        key=lambda g: (
            -(
                g.requirements.warm_seating.value == "required"
                or g.requirements.wheelchair_access
            )
        )
    )
    for g in confirmed:
        needs_warm = g.requirements.warm_seating.value == "required"
        needs_wheel = g.requirements.wheelchair_access
        options = [
            t
            for t in tables
            if room[t.table_id] > 0
            and (not needs_warm or t.zone.value == "warm")
            and (not needs_wheel or wheel_room[t.table_id] > 0)
        ]
        chosen = rng.choice(options).table_id
        planted[g.guest_id] = chosen
        room[chosen] -= 1
        if needs_wheel:
            wheel_room[chosen] -= 1

    rules = []
    by_table = defaultdict(list)
    for gid, tid in planted.items():
        by_table[tid].append(gid)
    for tid in sorted(by_table):
        occupants = sorted(by_table[tid])
        rng.shuffle(occupants)
        if len(occupants) >= 3 and rng.random() < 0.6:
            members = sorted(occupants[: rng.choice([2, 3])])
            rules.append(rule(f"C{len(rules):04d}", "together", members))

    confirmed_ids = sorted(planted)
    pairs = set()
    while len(pairs) < n_guests // 10 and len(confirmed_ids) > 1:
        a, b = sorted(rng.sample(confirmed_ids, 2))
        if planted[a] != planted[b]:
            pairs.add((a, b))
    for a, b in sorted(pairs):
        rules.append(rule(f"C{len(rules):04d}", "separate", [a, b]))

    all_ids = [g.guest_id for g in guests]
    for _ in range(n_guests // 20):
        a, b = sorted(rng.sample(all_ids, 2))
        kind = rng.choice(["together", "separate"])
        rules.append(
            rule(
                f"C{len(rules):04d}",
                kind,
                [a, b],
                priority="preferred",
                weight=rng.randint(1, 100),
            )
        )
    return make_input(guests, tables, rules)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_optimizer_planted_instances_satisfy_every_hard_rule(seed):
    data = planted_wedding(60, seed=seed)
    assert check_feasibility(data).ready
    result = optimize_seating(data, FAST)
    assert_publishable(data, result)


@pytest.mark.skipif(
    not os.environ.get("RUN_BENCHMARK"), reason="set RUN_BENCHMARK=1 to run"
)
@pytest.mark.parametrize("n_guests", [4, 50, 100, 200, 400])
def test_benchmark_synthetic_wedding(n_guests):
    """Prints one line of real measurements per size. Run with:
    RUN_BENCHMARK=1 pytest -s tests/test_solver.py -k benchmark
    """
    data = planted_wedding(n_guests, seed=7)
    options = default_options()
    result = optimize_seating(data, options)
    confirmed = sum(g.rsvp_status == RSVPStatus.CONFIRMED for g in data.guests)
    valid = (
        validate_assignments(data, result.assignments).valid
        if result.assignments
        else None
    )
    print(
        f"BENCH guests={n_guests} confirmed={confirmed} tables={len(data.tables)} "
        f"rules={len(data.constraints)} seed=7 workers={options.num_workers} "
        f"limit={options.time_limit_seconds}s status={result.solver_status.value} "
        f"runtime={result.runtime_seconds:.2f}s valid={valid} "
        f"seated={len(result.assignments)}/{confirmed}"
    )
    if result.assignments:  # a plan, if there is one, must always be valid
        assert valid
