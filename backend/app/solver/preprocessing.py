"""Turn a raw OptimizationInput into a clean, indexed Problem.

Pure Python: no database, no FastAPI, no OR-Tools. Feasibility checks and
(later) the CP-SAT model both read the Problem, so every decision about which
guests count, which tables are usable and which rules apply lives here once.

The validator deliberately does NOT import this module. It re-derives
everything from the raw input so a bug here cannot hide a bad seating plan.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.schemas.constraint import ConstraintPriority, ConstraintType
from app.schemas.guest import Guest, RSVPStatus, WarmRequirement, Zone
from app.schemas.seating import OptimizationInput
from app.schemas.venue import VenueTable


class DisjointSet:
    """Union-find. Merges guests joined by mandatory 'together' rules.

    The smaller ID always becomes the root, so results are deterministic.
    """

    def __init__(self, items):
        self._parent = {item: item for item in items}

    def find(self, item: str) -> str:
        root = item
        while self._parent[root] != root:
            root = self._parent[root]
        while self._parent[item] != root:  # path compression
            parent = self._parent[item]
            self._parent[item] = root
            item = parent
        return root

    def union(self, a: str, b: str) -> None:
        root_a, root_b = self.find(a), self.find(b)
        if root_a == root_b:
            return
        if root_b < root_a:
            root_a, root_b = root_b, root_a
        self._parent[root_b] = root_a


@dataclass(frozen=True)
class Group:
    """Guests who must share one table (a single guest is a group of one)."""

    group_id: str
    members: tuple[str, ...]
    warm_required: bool
    wheelchair_count: int
    eligible_tables: tuple[str, ...]

    @property
    def size(self) -> int:
        return len(self.members)


@dataclass(frozen=True)
class SoftRule:
    """A preferred rule, restricted to its confirmed guests."""

    constraint_id: str
    type: ConstraintType
    guest_ids: tuple[str, ...]
    weight: int


@dataclass
class Problem:
    event_id: str
    event_version: int
    guests: dict[str, Guest]  # confirmed guests only
    tables: dict[str, VenueTable]  # available tables only
    groups: list[Group]
    group_of: dict[str, str]  # guest_id -> group_id
    separate_pairs: list[tuple[str, str]]  # mandatory, sorted pairs
    soft_rules: list[SoftRule]
    locks: dict[str, str]  # guest_id -> table_id (confirmed guests only)
    errors: list[str] = field(default_factory=list)  # input is broken
    notes: list[str] = field(default_factory=list)  # rules skipped, locks ignored

    def label(self, guest_id: str) -> str:
        guest = self.guests.get(guest_id)
        return f"{guest.name} ({guest_id})" if guest else guest_id


def _index(items, id_attr: str, kind: str, event_id: str, errors: list[str]) -> dict:
    """Index records by ID. Duplicates and wrong-event records become errors."""
    indexed: dict = {}
    for item in items:
        item_id = getattr(item, id_attr)
        if item_id in indexed:
            errors.append(f"Duplicate {kind} ID: {item_id}")
            continue
        if item.event_id != event_id:
            errors.append(f"{kind.capitalize()} {item_id} belongs to a different event")
        indexed[item_id] = item
    return indexed


def _fits(table: VenueTable, size: int, warm: bool, wheelchairs: int) -> bool:
    return (
        table.capacity >= size
        and (not warm or table.zone == Zone.WARM)
        and table.wheelchair_spaces >= wheelchairs
    )


def build_problem(data: OptimizationInput) -> Problem:
    errors: list[str] = []
    notes: list[str] = []

    all_guests = _index(data.guests, "guest_id", "guest", data.event_id, errors)
    all_tables = _index(data.tables, "table_id", "table", data.event_id, errors)

    guests = {
        gid: g for gid, g in all_guests.items() if g.rsvp_status == RSVPStatus.CONFIRMED
    }
    tables = {tid: t for tid, t in all_tables.items() if t.available}

    # ---- rules -----------------------------------------------------------
    dsu = DisjointSet(guests)
    separate: set[tuple[str, str]] = set()
    soft_rules: list[SoftRule] = []
    seen_rules: set[str] = set()

    for rule in data.constraints:
        rid = rule.constraint_id
        if rid in seen_rules:
            errors.append(f"Duplicate rule ID: {rid}")
            continue
        seen_rules.add(rid)
        if rule.event_id != data.event_id:
            errors.append(f"Rule {rid} belongs to a different event")

        unknown = [gid for gid in rule.guest_ids if gid not in all_guests]
        if unknown:
            errors.append(f"Rule {rid} refers to unknown guest {', '.join(unknown)}")
            continue

        active = [gid for gid in rule.guest_ids if gid in guests]
        if len(active) < 2:
            notes.append(
                f"Rule {rid} ignored: fewer than two of its guests are confirmed."
            )
            continue

        if rule.priority == ConstraintPriority.MANDATORY:
            if rule.type == ConstraintType.TOGETHER:
                for gid in active[1:]:
                    dsu.union(active[0], gid)
            else:  # SEPARATE is always exactly two guests
                separate.add(tuple(sorted(active[:2])))
        else:
            soft_rules.append(
                SoftRule(rid, rule.type, tuple(active), rule.weight)
            )

    # ---- groups ----------------------------------------------------------
    members_by_root: dict[str, list[str]] = {}
    for gid in guests:
        members_by_root.setdefault(dsu.find(gid), []).append(gid)

    groups: list[Group] = []
    group_of: dict[str, str] = {}
    for members_list in members_by_root.values():
        members = tuple(sorted(members_list))
        warm = any(
            guests[m].requirements.warm_seating == WarmRequirement.REQUIRED
            for m in members
        )
        wheelchairs = sum(1 for m in members if guests[m].requirements.wheelchair_access)
        eligible = tuple(
            sorted(
                tid
                for tid, table in tables.items()
                if _fits(table, len(members), warm, wheelchairs)
            )
        )
        group_id = members[0]
        groups.append(Group(group_id, members, warm, wheelchairs, eligible))
        for m in members:
            group_of[m] = group_id
    groups.sort(key=lambda g: g.group_id)

    # ---- locks -----------------------------------------------------------
    locks: dict[str, str] = {}
    for lock in data.locked_assignments:
        if lock.guest_id not in all_guests:
            errors.append(f"Lock refers to unknown guest {lock.guest_id}")
        elif lock.guest_id not in guests:
            notes.append(
                f"Lock on {lock.guest_id} ignored: the guest is no longer confirmed."
            )
        elif locks.setdefault(lock.guest_id, lock.table_id) != lock.table_id:
            errors.append(
                f"Guest {lock.guest_id} has contradictory locks "
                f"({locks[lock.guest_id]} and {lock.table_id})"
            )

    return Problem(
        event_id=data.event_id,
        event_version=data.event_version,
        guests=guests,
        tables=tables,
        groups=groups,
        group_of=group_of,
        separate_pairs=sorted(separate),
        soft_rules=soft_rules,
        locks=locks,
        errors=errors,
        notes=notes,
    )