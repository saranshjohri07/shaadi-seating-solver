"""B2 tests: preprocessing, feasibility checks and the independent validator.

Pure unit tests: no database, no FastAPI. Inputs are built in Python with the
small helpers below so each test shows exactly the scenario it checks.
"""

from pathlib import Path

from app.schemas.constraint import Constraint
from app.schemas.guest import Guest
from app.schemas.seating import OptimizationInput, SeatingAssignment
from app.schemas.venue import VenueTable
from app.solver.feasibility import check_feasibility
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
    data = make_input(
        [guest("A")], [table("T1", 4), table("T2", 4, available=False)]
    )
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