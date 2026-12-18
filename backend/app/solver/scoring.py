"""Independent preference scoring and CP-SAT preference objective helpers.

All rewards use integer units on a 1,000-point scale. The denominator is
input-dependent and fixed for a given OptimizationInput.
"""

from __future__ import annotations

from collections import defaultdict

from app.schemas.constraint import ConstraintPriority, ConstraintType
from app.schemas.guest import RSVPStatus
from app.schemas.seating import OptimizationInput, SeatingAssignment
from app.solver.preprocessing import Problem

SCALE = 1000


def _active_guests(data: OptimizationInput):
    return {
        guest.guest_id: guest
        for guest in data.guests
        if guest.rsvp_status == RSVPStatus.CONFIRMED
    }


def preference_totals(data: OptimizationInput, assignments: list[SeatingAssignment]):
    """Return (earned_units, maximum_units), independently from solver variables."""
    guests = _active_guests(data)
    tables = {table.table_id: table for table in data.tables if table.available}
    placed = {item.guest_id: item.table_id for item in assignments}
    earned = 0
    maximum = 0

    for rule in data.constraints:
        members = [gid for gid in rule.guest_ids if gid in guests]
        if rule.priority != ConstraintPriority.PREFERRED or len(members) < 2:
            continue
        reward = SCALE * rule.weight
        maximum += reward
        locations = [placed.get(gid) for gid in members]
        if rule.type == ConstraintType.TOGETHER:
            if locations[0] is not None and len(set(locations)) == 1:
                earned += reward
        elif (
            len(members) == 2 and None not in locations and locations[0] != locations[1]
        ):
            earned += reward

    for gid, guest in guests.items():
        preferred = guest.preferences.preferred_zone
        if preferred is None:
            continue
        maximum += SCALE
        tid = placed.get(gid)
        if tid in tables and tables[tid].zone == preferred:
            earned += SCALE

    families: dict[str, list[str]] = defaultdict(list)
    for gid, guest in guests.items():
        if guest.family_group_id:
            families[guest.family_group_id].append(gid)
    for members in families.values():
        if len(members) < 2:
            continue
        maximum += SCALE
        locations = {placed[gid] for gid in members if gid in placed}
        if len(locations) == 1 and len(members) == sum(
            gid in placed for gid in members
        ):
            earned += SCALE
        elif len(locations) and len(members) == sum(gid in placed for gid in members):
            earned += (SCALE * (len(members) - len(locations))) // (len(members) - 1)

    return earned, maximum


def score_assignments(
    data: OptimizationInput, assignments: list[SeatingAssignment]
) -> float | None:
    earned, maximum = preference_totals(data, assignments)
    return None if maximum == 0 else 100.0 * earned / maximum


def add_preference_objective(problem: Problem, model, y):
    """Add the agreed soft-preference rewards to a CP-SAT model.

    Returns the integer reward expression, or None when no eligible preference
    exists. This mirrors preference_totals but is deliberately a separate
    model-side implementation.
    """
    terms = []
    guests = problem.guests
    tables = problem.tables

    def var(group_id: str, table_id: str):
        return y.get((group_id, table_id))

    # Explicit preferred together/separate rules.
    for rule in problem.soft_rules:
        gids = [gid for gid in rule.guest_ids if gid in guests]
        if len(gids) < 2:
            continue
        reward = SCALE * rule.weight
        group_ids = sorted({problem.group_of[gid] for gid in gids})
        if rule.type == ConstraintType.TOGETHER:
            indicators = []
            for tid in sorted(
                set.intersection(
                    *[
                        set(problem.groups_by_id[group_id].eligible_tables)
                        if hasattr(problem, "groups_by_id")
                        else {table_id for (gid, table_id) in y if gid == group_id}
                        for group_id in group_ids
                    ]
                )
            ):
                and_var = model.new_bool_var(
                    f"pref_together_{rule.constraint_id}_{tid}"
                )
                member_vars = [var(group_id, tid) for group_id in group_ids]
                for member_var in member_vars:
                    model.add(and_var <= member_var)
                model.add(and_var >= sum(member_vars) - len(member_vars) + 1)
                indicators.append(and_var)
            if indicators:
                sat = model.new_bool_var(f"pref_together_sat_{rule.constraint_id}")
                model.add(sat == sum(indicators))
                terms.append(reward * sat)
        elif len(gids) == 2:
            first, second = (problem.group_of[gid] for gid in gids)
            if first == second:
                continue
            common_tables = sorted(
                {tid for (group_id, tid) in y if group_id == first}
                & {tid for (group_id, tid) in y if group_id == second}
            )
            same_vars = []
            for tid in common_tables:
                same = model.new_bool_var(
                    f"pref_separate_same_{rule.constraint_id}_{tid}"
                )
                model.add(same <= var(first, tid))
                model.add(same <= var(second, tid))
                model.add(same >= var(first, tid) + var(second, tid) - 1)
                same_vars.append(same)
            terms.append(reward * (1 - sum(same_vars)))

    # Preferred zone, once per confirmed guest with a configured zone.
    for gid, guest in guests.items():
        preferred = guest.preferences.preferred_zone
        if preferred is None:
            continue
        group_id = problem.group_of[gid]
        matching = [
            var(group_id, tid)
            for tid, table in tables.items()
            if table.zone == preferred and var(group_id, tid) is not None
        ]
        if matching:
            terms.append(SCALE * sum(matching))

    # Family cohesion: one reward per family, floor(1000*(n-k)/(n-1)).
    families: dict[str, list[str]] = defaultdict(list)
    for gid, guest in guests.items():
        if guest.family_group_id:
            families[guest.family_group_id].append(gid)
    for family_id, members in families.items():
        if len(members) < 2:
            continue
        group_ids = sorted({problem.group_of[gid] for gid in members})
        used = []
        for tid in tables:
            relevant = [
                var(group_id, tid)
                for group_id in group_ids
                if var(group_id, tid) is not None
            ]
            if not relevant:
                continue
            is_used = model.new_bool_var(f"family_{family_id}_{tid}_used")
            for placement in relevant:
                model.add(is_used >= placement)
            model.add(is_used <= sum(relevant))
            used.append(is_used)
        distinct = sum(used)
        reward = model.new_int_var(0, SCALE, f"family_{family_id}_reward")
        model.add_division_equality(
            reward, SCALE * (len(members) - distinct), len(members) - 1
        )
        terms.append(reward)

    return sum(terms) if terms else None
