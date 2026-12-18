"""Independent validator for candidate seating assignments.

This is the safety net: it decides whether a plan may be shown or saved.
It reads only the raw OptimizationInput and the candidate assignments. It does
not import preprocessing, feasibility or the optimizer, and it never corrects
a plan. It only lists what is wrong. No database, no HTTP.

Only MANDATORY rules and hard requirements are checked. Preferences are scored
elsewhere; a low score is never a violation.
"""

from __future__ import annotations

from collections import defaultdict
from itertools import combinations

from app.schemas.constraint import ConstraintPriority, ConstraintType
from app.schemas.guest import RSVPStatus, WarmRequirement, Zone
from app.schemas.seating import OptimizationInput, SeatingAssignment, ValidationReport


def validate_assignments(
    data: OptimizationInput, assignments: list[SeatingAssignment]
) -> ValidationReport:
    violations: list[str] = []

    # ---- index the input (duplicates and wrong-event records are violations)
    guests: dict = {}
    for g in data.guests:
        if g.guest_id in guests:
            violations.append(f"Duplicate guest ID in input: {g.guest_id}")
            continue
        if g.event_id != data.event_id:
            violations.append(f"Guest {g.guest_id} belongs to a different event")
        guests[g.guest_id] = g

    tables: dict = {}
    for t in data.tables:
        if t.table_id in tables:
            violations.append(f"Duplicate table ID in input: {t.table_id}")
            continue
        if t.event_id != data.event_id:
            violations.append(f"Table {t.table_id} belongs to a different event")
        tables[t.table_id] = t

    active = {
        gid for gid, g in guests.items() if g.rsvp_status == RSVPStatus.CONFIRMED
    }

    def label(gid: str) -> str:
        g = guests.get(gid)
        return f"{g.name} ({gid})" if g else gid

    def table_name(tid: str) -> str:
        t = tables.get(tid)
        return t.name if t else tid

    # ---- every assignment must be a real, allowed placement -----------------
    seen: set[str] = set()
    placed: dict[str, str] = {}  # guest_id -> table_id, valid placements only
    for a in assignments:
        if a.guest_id in seen:
            violations.append(f"{label(a.guest_id)} is assigned more than once")
            continue
        seen.add(a.guest_id)
        if a.guest_id not in guests:
            violations.append(f"Assignment refers to unknown guest {a.guest_id}")
        elif a.guest_id not in active:
            violations.append(
                f"{label(a.guest_id)} is not confirmed and must not be seated"
            )
        elif a.table_id not in tables:
            violations.append(
                f"{label(a.guest_id)} is assigned to unknown table {a.table_id}"
            )
        elif not tables[a.table_id].available:
            violations.append(
                f"{label(a.guest_id)} is assigned to {table_name(a.table_id)}, "
                f"which is unavailable"
            )
        else:
            placed[a.guest_id] = a.table_id

    for gid in sorted(active - seen):
        violations.append(f"Confirmed guest {label(gid)} has no table")

    # ---- table-level limits and zone requirements ---------------------------
    occupants: dict[str, list[str]] = defaultdict(list)
    for gid, tid in placed.items():
        occupants[tid].append(gid)

    for tid in sorted(occupants):
        table, members = tables[tid], occupants[tid]
        if len(members) > table.capacity:
            violations.append(
                f"{table.name} is over capacity ({len(members)} guests, "
                f"{table.capacity} seats)"
            )
        wheelchairs = [m for m in members if guests[m].requirements.wheelchair_access]
        if len(wheelchairs) > table.wheelchair_spaces:
            violations.append(
                f"{table.name} has {len(wheelchairs)} wheelchair users but only "
                f"{table.wheelchair_spaces} wheelchair spaces"
            )
        if table.zone != Zone.WARM:
            for m in sorted(members):
                if guests[m].requirements.warm_seating == WarmRequirement.REQUIRED:
                    violations.append(
                        f"{label(m)} requires a warm table but is at "
                        f"{table.name} ({table.zone.value} zone)"
                    )

    # ---- mandatory together / separate rules --------------------------------
    for rule in data.constraints:
        if rule.event_id != data.event_id:
            violations.append(f"Rule {rule.constraint_id} belongs to a different event")
        unknown = [gid for gid in rule.guest_ids if gid not in guests]
        if unknown:
            violations.append(
                f"Rule {rule.constraint_id} refers to unknown guest "
                f"{', '.join(unknown)}"
            )
            continue
        if rule.priority != ConstraintPriority.MANDATORY:
            continue
        members = [gid for gid in rule.guest_ids if gid in active]
        if rule.type == ConstraintType.TOGETHER:
            if len({placed[m] for m in members if m in placed}) > 1:
                violations.append(
                    f"Rule {rule.constraint_id}: guests who must sit together "
                    f"are at different tables"
                )
        else:
            for a, b in combinations(members, 2):
                if a in placed and b in placed and placed[a] == placed[b]:
                    violations.append(
                        f"Rule {rule.constraint_id}: {label(a)} and {label(b)} "
                        f"must sit apart but share {table_name(placed[a])}"
                    )

    # ---- locks (a lock on a no-longer-confirmed guest is simply history) ----
    for lock in data.locked_assignments:
        if lock.guest_id not in guests:
            violations.append(f"Lock refers to unknown guest {lock.guest_id}")
        elif lock.guest_id in active and placed.get(lock.guest_id) != lock.table_id:
            violations.append(
                f"{label(lock.guest_id)} is locked to {table_name(lock.table_id)} "
                f"but is not seated there"
            )

    return ValidationReport(valid=not violations, violations=violations)