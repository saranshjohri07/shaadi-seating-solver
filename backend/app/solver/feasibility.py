"""Quick necessary-condition checks, run before the (slow) optimizer.

A blocker is a definite contradiction: no valid seating can exist until the
organizer changes something. A warning is information only.

Passing every check does NOT prove a seating exists. These are necessary
conditions, so the report always says so. Only the solver can find a plan.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from app.schemas.guest import WarmRequirement, Zone
from app.schemas.seating import OptimizationInput
from app.solver.preprocessing import Group, Problem, build_problem

NOT_A_PROOF = (
    "These checks only rule out obvious problems; passing them does not "
    "guarantee a valid seating exists."
)


@dataclass
class FeasibilityReport:
    blockers: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        """True when no definite blocker was found (not a feasibility proof)."""
        return not self.blockers


def check_feasibility(data: OptimizationInput) -> FeasibilityReport:
    return check_problem(build_problem(data))


def _describe(problem: Problem, group: Group) -> str:
    labels = [problem.label(m) for m in group.members]
    text = ", ".join(labels[:4])
    if len(labels) > 4:
        text += f" and {len(labels) - 4} more"
    return text


def _needs(group: Group) -> str:
    needs = []
    if group.size > 1:
        needs.append(f"{group.size} seats together")
    if group.warm_required:
        needs.append("a warm table")
    if group.wheelchair_count:
        needs.append(f"{group.wheelchair_count} wheelchair space(s)")
    return ", ".join(needs) or "a seat"


def check_problem(problem: Problem) -> FeasibilityReport:
    blockers = list(problem.errors)
    warnings = list(problem.notes)
    guests, tables = problem.guests, problem.tables

    if not guests:
        warnings.append("No confirmed guests to seat; the seating plan will be empty.")
        return FeasibilityReport(blockers, warnings)

    # ---- venue-wide totals ------------------------------------------------
    seats = sum(t.capacity for t in tables.values())
    if seats < len(guests):
        blockers.append(
            f"Only {seats} seats are available for {len(guests)} confirmed guests "
            f"(short by {len(guests) - seats}). Add tables or seats."
        )

    warm_guests = [
        g
        for g in guests.values()
        if g.requirements.warm_seating == WarmRequirement.REQUIRED
    ]
    warm_tables = [t for t in tables.values() if t.zone == Zone.WARM]
    warm_seats = sum(t.capacity for t in warm_tables)
    if len(warm_guests) > warm_seats:
        blockers.append(
            f"{len(warm_guests)} guests require a warm table but warm tables "
            f"have only {warm_seats} seats."
        )

    wheelchair_guests = [g for g in guests.values() if g.requirements.wheelchair_access]
    wheelchair_spaces = sum(t.wheelchair_spaces for t in tables.values())
    if len(wheelchair_guests) > wheelchair_spaces:
        blockers.append(
            f"{len(wheelchair_guests)} guests need wheelchair access but tables "
            f"have only {wheelchair_spaces} wheelchair spaces."
        )

    both = [g for g in warm_guests if g.requirements.wheelchair_access]
    warm_wheelchair_spaces = sum(t.wheelchair_spaces for t in warm_tables)
    if len(both) > warm_wheelchair_spaces:
        blockers.append(
            f"{len(both)} guests need both a warm table and wheelchair access, "
            f"but warm tables have only {warm_wheelchair_spaces} wheelchair spaces."
        )

    # ---- together-groups --------------------------------------------------
    for group in problem.groups:
        if not group.eligible_tables:
            blockers.append(
                f"No available table can host {_describe(problem, group)}: "
                f"they need {_needs(group)} at one table. Add a suitable table "
                f"or change the together rule."
            )

    for a, b in problem.separate_pairs:
        if problem.group_of[a] == problem.group_of[b]:
            blockers.append(
                f"{problem.label(a)} and {problem.label(b)} must sit apart, but "
                f"mandatory together rules (possibly through other guests) link "
                f"them to the same table. Remove one of the rules."
            )

    # ---- locks ------------------------------------------------------------
    groups = {g.group_id: g for g in problem.groups}
    locked_tables: dict[str, set[str]] = defaultdict(set)  # group -> tables
    locks_per_table: Counter[str] = Counter()

    for gid, tid in sorted(problem.locks.items()):
        group = groups[problem.group_of[gid]]
        locked_tables[group.group_id].add(tid)
        if tid not in tables:
            blockers.append(
                f"{problem.label(gid)} is locked to table {tid}, which is unknown "
                f"or unavailable. Unlock the guest or restore the table."
            )
            continue
        locks_per_table[tid] += 1
        if tid not in group.eligible_tables:
            blockers.append(
                f"{problem.label(gid)} is locked to {tables[tid].name}, which "
                f"cannot meet their seating requirements. Unlock them or pick "
                f"another table."
            )

    for group_id, locked in sorted(locked_tables.items()):
        if len(locked) > 1:
            blockers.append(
                f"{_describe(problem, groups[group_id])} must sit together but "
                f"are locked to different tables."
            )

    for tid, count in sorted(locks_per_table.items()):
        if count > tables[tid].capacity:
            blockers.append(
                f"{count} guests are locked to {tables[tid].name}, which has only "
                f"{tables[tid].capacity} seats."
            )

    for a, b in problem.separate_pairs:
        if a in problem.locks and problem.locks.get(a) == problem.locks.get(b):
            blockers.append(
                f"{problem.label(a)} and {problem.label(b)} must sit apart but "
                f"are locked to the same table."
            )

    if not blockers:
        warnings.append(NOT_A_PROOF)
    return FeasibilityReport(blockers, warnings)
