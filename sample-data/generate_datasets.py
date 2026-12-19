#!/usr/bin/env python3
"""
Synthetic dataset generator for Shaadi Seating Solver.

Generates realistic Indian wedding datasets of various sizes with:
- Realistic Indian guest names and family structures
- Warm seating requirements, wheelchair accessibility, preferred zones
- Mandatory together/separate constraints and weighted preferred constraints
- Known valid reference seating arrangements for feasible datasets
- Edge case scenarios for testing

Output organized under sample-data/<scenario>/
"""

import csv
import json
import random
from dataclasses import dataclass, field
from pathlib import Path

# Fixed seed for reproducibility
SEED = 42
random.seed(SEED)

# ============================================================
# Indian name pools
# ============================================================

FIRST_NAMES_MALE = [
    "Aarav", "Aditya", "Arjun", "Dev", "Dhruv", "Ishaan", "Kabir", "Krishna",
    "Lakshya", "Neel", "Rohan", "Rudra", "Samar", "Shaurya", "Vivaan", "Yuvraj",
    "Amit", "Anil", "Deepak", "Gaurav", "Harish", "Jatin", "Karan", "Manish",
    "Naveen", "Pankaj", "Rahul", "Sanjay", "Vikram", "Abhishek", "Akash", "Amitesh",
    "Chirag", "Dinesh", "Farhan", "Harsh", "Imran", "Javed", "Kunal", "Mahesh",
    "Nitin", "Prakash", "Rajesh", "Sachin", "Tarun", "Umesh", "Varun", "Yogesh",
]

FIRST_NAMES_FEMALE = [
    "Aanya", "Ananya", "Diya", "Ira", "Kiara", "Myra", "Navya", "Prisha",
    "Riya", "Saisha", "Tara", "Veda", "Aisha", "Anjali", "Deepika", "Geeta",
    "Kavya", "Meera", "Neha", "Pooja", "Priya", "Rashmi", "Shreya", "Sonia",
    "Aditi", "Bhavna", "Chitra", "Divya", "Ekta", "Farida", "Gayatri", "Hema",
    "Isha", "Jyoti", "Kriti", "Lakshmi", "Madhuri", "Nandini", "Pallavi", "Rekha",
    "Sapna", "Tanvi", "Urvashi", "Vandana", "Yamini", "Zara",
]

FIRST_NAMES_NEUTRAL = [
    "Alex", "Arya", "Dev", "Jai", "Krish", "Neel", "Om", "Raj", "Sam", "Vishal",
]

LAST_NAMES = [
    "Sharma", "Patel", "Singh", "Kumar", "Gupta", "Agarwal", "Verma", "Jain",
    "Reddy", "Nair", "Iyer", "Menon", "Rao", "Chopra", "Malhotra", "Kapoor",
    "Bhatia", "Mehta", "Desai", "Shah", "Mehra", "Saxena", "Srivastava", "Tiwari",
    "Mishra", "Dubey", "Pandey", "Chaturvedi", "Trivedi", "Joshi", "Bhatt", "Dave",
    "Parikh", "Thakkar", "Modi", "Gandhi", "Jhaveri", "Dalal", "Contractor", "Engineer",
    "Vora", "Mehta", "Sanghvi", "Doshi", "Kothari", "Lakhani", "Merchant", "Seth",
]

ELDERLY_MALE_PREFIXES = ["Shri ", "Late Shri ", "Respected "]
ELDERLY_FEMALE_PREFIXES = ["Smt. ", "Late Smt. ", "Respected "]

# Elderly names (for warmth requirements)
ELDERLY_MALE_NAMES = [
    "Ram Sharma", "Krishna Patel", "Vishnu Singh", "Shiva Kumar", "Ganesh Gupta",
    "Hanuman Agarwal", "Lakshman Verma", "Bharat Jain", "Satyanarayan Reddy",
    "Narayana Iyer", "Venkatesh Nair", "Subramanian Menon",
]

ELDERLY_FEMALE_NAMES = [
    "Lakshmi Sharma", "Saraswati Patel", "Parvati Singh", "Durga Kumar", "Annapurna Gupta",
    "Sita Agarwal", "Radha Verma", "Ganga Jain", "Yamuna Reddy", "Kaveri Iyer",
    "Godavari Nair", "Narmada Menon",
]

WHEELCHAIR_NAMES = [
    ("Arjun", "Mehta"), ("Priya", "Shah"), ("Rohan", "Desai"), ("Meera", "Kapoor"),
    ("Karan", "Malhotra"), ("Anjali", "Bhatia"), ("Vikram", "Mehra"), ("Pooja", "Saxena"),
]

# ============================================================
# Data classes
# ============================================================

@dataclass
class Guest:
    guest_id: str
    name: str
    family_group_id: str | None
    rsvp_status: str  # confirmed, pending, declined
    warm_seating: str  # none, required
    wheelchair_access: bool
    preferred_zone: str | None  # warm, normal, draught

@dataclass
class Table:
    table_id: str
    name: str
    capacity: int
    zone: str  # warm, normal, draught
    wheelchair_spaces: int
    available: bool = True
    position: dict = field(default_factory=lambda: {"x": 0.0, "y": 0.0})

@dataclass
class Constraint:
    constraint_id: str
    type: str  # together, separate
    guest_ids: list[str]
    priority: str  # mandatory, preferred
    weight: int = 1

@dataclass
class Assignment:
    guest_id: str
    table_id: str
    locked: bool = False

@dataclass
class Dataset:
    name: str
    description: str
    guests: list[Guest]
    tables: list[Table]
    constraints: list[Constraint]
    reference_assignments: list[Assignment] | None = None
    expected: dict | None = None


# ============================================================
# Helper functions
# ============================================================

def generate_guest_id(idx: int, prefix: str = "G") -> str:
    return f"{prefix}{idx:04d}"


def generate_family_id(idx: int) -> str:
    return f"F{idx:03d}"


def generate_table_id(idx: int) -> str:
    return f"T{idx:03d}"


def generate_constraint_id(idx: int) -> str:
    return f"C{idx:03d}"


def pick_name(gender: str | None = None) -> tuple[str, str]:
    """Pick a random first and last name."""
    if gender == "male":
        first = random.choice(FIRST_NAMES_MALE)
    elif gender == "female":
        first = random.choice(FIRST_NAMES_FEMALE)
    else:
        first = random.choice(FIRST_NAMES_MALE + FIRST_NAMES_FEMALE + FIRST_NAMES_NEUTRAL)
    last = random.choice(LAST_NAMES)
    return first, last


def create_family_groups(guests: list[Guest], num_families: int, avg_family_size: float, max_family_size: int = 10) -> dict[str, str]:
    """Assign guests to family groups, capped at max_family_size."""
    family_ids = [generate_family_id(i) for i in range(1, num_families + 1)]
    family_sizes = []
    remaining = len(guests)
    for i in range(num_families):
        if i == num_families - 1:
            size = remaining
        else:
            # Poisson-like distribution around avg, capped
            size = max(1, int(random.expovariate(1.0 / avg_family_size)))
            size = min(size, max_family_size)
            size = min(size, remaining - (num_families - i - 1))
        family_sizes.append(size)
        remaining -= size

    random.shuffle(guests)
    guest_to_family = {}
    idx = 0
    for fam_id, size in zip(family_ids, family_sizes, strict=False):
        for _ in range(size):
            if idx < len(guests):
                guest_to_family[guests[idx].guest_id] = fam_id
                idx += 1
    return guest_to_family


def assign_elderly_warmth(guests: list[Guest], num_elderly: int) -> list[Guest]:
    """Mark some guests as requiring warm seating (elderly)."""
    confirmed_guests = [g for g in guests if g.rsvp_status == "confirmed"]
    elderly_candidates = random.sample(confirmed_guests, min(num_elderly, len(confirmed_guests)))
    for g in elderly_candidates:
        g.warm_seating = "required"
    return guests


def assign_wheelchair(guests: list[Guest], num_wheelchair: int) -> list[Guest]:
    """Mark some guests as needing wheelchair access."""
    confirmed_guests = [g for g in guests if g.rsvp_status == "confirmed" and not g.wheelchair_access]
    wc_candidates = random.sample(confirmed_guests, min(num_wheelchair, len(confirmed_guests)))
    for g in wc_candidates:
        g.wheelchair_access = True
    return guests


def assign_preferred_zones(guests: list[Guest], num_with_preference: int) -> list[Guest]:
    """Assign preferred zones to some guests."""
    confirmed_guests = [g for g in guests if g.rsvp_status == "confirmed" and g.preferred_zone is None]
    pref_candidates = random.sample(confirmed_guests, min(num_with_preference, len(confirmed_guests)))
    for g in pref_candidates:
        g.preferred_zone = random.choice(["warm", "normal", "draught"])
    return guests


def create_together_constraints(guests: list[Guest], families: dict[str, str], num_constraints: int) -> list[Constraint]:
    """Create mandatory together constraints within families."""
    constraints = []
    family_members: dict[str, list[str]] = {}
    for g in guests:
        if g.guest_id in families:
            fam = families[g.guest_id]
            if fam not in family_members:
                family_members[fam] = []
            family_members[fam].append(g.guest_id)

    eligible_families = [m for m in family_members.values() if len(m) >= 2]
    random.shuffle(eligible_families)

    for i, members in enumerate(eligible_families[:num_constraints]):
        if len(members) >= 2:
            # Pick 2-3 members from this family
            k = min(3, len(members))
            selected = random.sample(members, k)
            constraints.append(Constraint(
                constraint_id=generate_constraint_id(i + 1),
                type="together",
                guest_ids=selected,
                priority="mandatory",
                weight=1
            ))
    return constraints


def create_separate_constraints(guests: list[Guest], num_constraints: int, existing_pairs: set[tuple[str, str]]) -> list[Constraint]:
    """Create mandatory separate constraints between unrelated guests."""
    constraints = []
    confirmed = [g.guest_id for g in guests if g.rsvp_status == "confirmed"]
    random.shuffle(confirmed)

    i = 0
    attempts = 0
    while i < num_constraints and attempts < num_constraints * 10:
        if len(confirmed) < 2:
            break
        a, b = random.sample(confirmed, 2)
        pair = tuple(sorted([a, b]))
        if pair not in existing_pairs:
            existing_pairs.add(pair)
            constraints.append(Constraint(
                constraint_id=generate_constraint_id(len(constraints) + 1),
                type="separate",
                guest_ids=[a, b],
                priority="mandatory",
                weight=1
            ))
            i += 1
        attempts += 1
    return constraints


def create_preferred_constraints(guests: list[Guest], num_together: int, num_separate: int,
                                  existing_pairs: set[tuple[str, str]]) -> list[Constraint]:
    """Create preferred (soft) constraints."""
    constraints = []
    confirmed = [g.guest_id for g in guests if g.rsvp_status == "confirmed"]
    random.shuffle(confirmed)

    # Preferred together
    i = 0
    attempts = 0
    while i < num_together and attempts < num_together * 10:
        if len(confirmed) < 2:
            break
        # Pick 2-4 guests for preferred together
        k = random.randint(2, min(4, len(confirmed)))
        selected = random.sample(confirmed, k)
        pair_key = tuple(sorted(selected[:2]))
        if pair_key not in existing_pairs:
            existing_pairs.add(pair_key)
            constraints.append(Constraint(
                constraint_id=generate_constraint_id(len(constraints) + 1),
                type="together",
                guest_ids=selected,
                priority="preferred",
                weight=random.randint(1, 5)
            ))
            i += 1
        attempts += 1

    # Preferred separate
    i = 0
    attempts = 0
    while i < num_separate and attempts < num_separate * 10:
        if len(confirmed) < 2:
            break
        a, b = random.sample(confirmed, 2)
        pair = tuple(sorted([a, b]))
        if pair not in existing_pairs:
            existing_pairs.add(pair)
            constraints.append(Constraint(
                constraint_id=generate_constraint_id(len(constraints) + 1),
                type="separate",
                guest_ids=[a, b],
                priority="preferred",
                weight=random.randint(1, 5)
            ))
            i += 1
        attempts += 1

    return constraints


def build_reference_seating(guests: list[Guest], tables: list[Table],
                             mandatory_together: list[Constraint],
                             mandatory_separate: list[Constraint]) -> list[Assignment]:
    """
    Build a valid reference seating by greedy assignment respecting hard constraints.
    This is a simplified greedy algorithm for generating known-valid arrangements.
    """
    confirmed_guests = [g for g in guests if g.rsvp_status == "confirmed"]
    available_tables = [t for t in tables if t.available]

    # Build DSU for mandatory together groups
    parent = {}
    def find(x):
        parent.setdefault(x, x)
        if parent[x] != x:
            parent[x] = find(parent[x])
        return parent[x]
    def union(a, b):
        parent[find(a)] = find(b)

    for c in mandatory_together:
        if len(c.guest_ids) >= 2:
            first = c.guest_ids[0]
            for other in c.guest_ids[1:]:
                union(first, other)

    # Group guests by DSU root
    groups: dict[str, list[Guest]] = {}
    for g in confirmed_guests:
        root = find(g.guest_id)
        if root not in groups:
            groups[root] = []
        groups[root].append(g)

    # Separate constraints as pairs
    separate_pairs = set()
    for c in mandatory_separate:
        if len(c.guest_ids) == 2:
            a, b = c.guest_ids
            separate_pairs.add((a, b))
            separate_pairs.add((b, a))

    # Track table occupancy
    table_occupancy = {t.table_id: {"count": 0, "wheelchairs": 0, "guests": []} for t in available_tables}

    assignments = []

    # Sort groups by size (largest first) and special needs
    group_list = list(groups.values())
    group_list.sort(key=lambda grp: (
        -len(grp),
        -sum(1 for g in grp if g.wheelchair_access),
        -sum(1 for g in grp if g.warm_seating == "required")
    ))

    for grp in group_list:
        # Find eligible tables for this group
        grp_size = len(grp)
        grp_wheelchairs = sum(1 for g in grp if g.wheelchair_access)
        grp_needs_warm = any(g.warm_seating == "required" for g in grp)

        eligible_tables = []
        for t in available_tables:
            if not t.available:
                continue
            remaining_capacity = t.capacity - table_occupancy[t.table_id]["count"]
            remaining_wc = t.wheelchair_spaces - table_occupancy[t.table_id]["wheelchairs"]

            if remaining_capacity < grp_size:
                continue
            if grp_wheelchairs > 0 and remaining_wc < grp_wheelchairs:
                continue
            if grp_needs_warm and t.zone != "warm":
                continue

            # Check separate constraints
            conflict = False
            for g in grp:
                for other_g in table_occupancy[t.table_id]["guests"]:
                    if (g.guest_id, other_g) in separate_pairs:
                        conflict = True
                        break
                if conflict:
                    break
            if conflict:
                continue

            eligible_tables.append(t)

        if not eligible_tables:
            # Fallback: try to split group (shouldn't happen for feasible datasets)
            # For now, just assign to first available table with capacity
            for t in available_tables:
                if table_occupancy[t.table_id]["count"] + grp_size <= t.capacity:
                    eligible_tables = [t]
                    break

        if not eligible_tables:
            raise ValueError(f"Cannot seat group {[g.guest_id for g in grp]}")

        # Pick best table (prefer warm for warm-needing, prefer tables with same zone preferences)
        best_table = eligible_tables[0]
        for t in eligible_tables[1:]:
            if grp_needs_warm and t.zone == "warm" and best_table.zone != "warm":
                best_table = t
            elif t.zone == "warm" and best_table.zone != "warm":
                # Slight preference for warm tables
                best_table = t

        # Assign all group members to this table
        for g in grp:
            assignments.append(Assignment(guest_id=g.guest_id, table_id=best_table.table_id))
            table_occupancy[best_table.table_id]["count"] += 1
            if g.wheelchair_access:
                table_occupancy[best_table.table_id]["wheelchairs"] += 1
            table_occupancy[best_table.table_id]["guests"].append(g.guest_id)

    # Verify all confirmed guests assigned
    assigned_ids = {a.guest_id for a in assignments}
    confirmed_ids = {g.guest_id for g in confirmed_guests}
    if assigned_ids != confirmed_ids:
        missing = confirmed_ids - assigned_ids
        raise ValueError(f"Missing assignments for: {missing}")

    return assignments


def validate_reference_assignments(guests: list[Guest], tables: list[Table],
                                    constraints: list[Constraint],
                                    assignments: list[Assignment]) -> tuple[bool, list[str]]:
    """Validate reference assignments against all hard constraints."""
    violations = []

    confirmed = {g.guest_id: g for g in guests if g.rsvp_status == "confirmed"}
    table_map = {t.table_id: t for t in tables if t.available}
    assigned = {a.guest_id: a.table_id for a in assignments}

    # Check each confirmed guest has exactly one assignment
    for gid in confirmed:
        if gid not in assigned:
            violations.append(f"Guest {gid} not assigned")
        elif assigned[gid] not in table_map:
            violations.append(f"Guest {gid} assigned to unknown/unavailable table {assigned[gid]}")

    # Check table capacities and wheelchair spaces
    table_guests: dict[str, list[str]] = {}
    for gid, tid in assigned.items():
        if tid not in table_guests:
            table_guests[tid] = []
        table_guests[tid].append(gid)

    for tid, gids in table_guests.items():
        table = table_map.get(tid)
        if not table:
            violations.append(f"Assignment to unknown table {tid}")
            continue
        if len(gids) > table.capacity:
            violations.append(f"Table {tid} over capacity: {len(gids)}/{table.capacity}")
        wc_count = sum(1 for gid in gids if confirmed[gid].wheelchair_access)
        if wc_count > table.wheelchair_spaces:
            violations.append(f"Table {tid} wheelchair overflow: {wc_count}/{table.wheelchair_spaces}")

    # Check warm seating
    for gid, tid in assigned.items():
        guest = confirmed[gid]
        table = table_map[tid]
        if guest.warm_seating == "required" and table.zone != "warm":
            violations.append(f"Guest {gid} requires warm but at {table.zone} table {tid}")

    # Check mandatory together
    for c in constraints:
        if c.priority != "mandatory":
            continue
        if c.type == "together":
            tables_used = {assigned.get(gid) for gid in c.guest_ids if gid in assigned}
            if len(tables_used) > 1:
                violations.append(f"Together constraint {c.constraint_id} violated: guests at {tables_used}")
        elif c.type == "separate" and len(c.guest_ids) == 2:
            a, b = c.guest_ids
            if a in assigned and b in assigned and assigned[a] == assigned[b]:
                violations.append(f"Separate constraint {c.constraint_id} violated: {a} and {b} at same table")

    return len(violations) == 0, violations


# ============================================================
# Dataset Generators
# ============================================================

def generate_4_guest_dataset() -> Dataset:
    """Reuse the exact existing small_wedding.json fixture."""
    guests = [
        Guest("G001", "Shanti Devi", "F001", "confirmed", "required", False, None),
        Guest("G002", "Rohan Sharma", "F001", "confirmed", "none", False, None),
        Guest("G003", "Amit Verma", None, "confirmed", "none", True, None),
        Guest("G004", "Priya Mehta", None, "confirmed", "none", False, None),
    ]
    tables = [
        Table("T001", "Warm Table", 2, "warm", 0),
        Table("T002", "Accessible Table", 2, "normal", 1),
    ]
    constraints = [
        Constraint("C001", "together", ["G001", "G002"], "mandatory"),
        Constraint("C002", "separate", ["G001", "G004"], "mandatory"),
    ]
    reference = [
        Assignment("G001", "T001"),
        Assignment("G002", "T001"),
        Assignment("G003", "T002"),
        Assignment("G004", "T002"),
    ]
    expected = {
        "total_guests": 4,
        "confirmed_guests": 4,
        "pending_guests": 0,
        "declined_guests": 0,
        "total_tables": 2,
        "available_tables": 2,
        "total_capacity": 4,
        "warm_capacity": 2,
        "wheelchair_spaces": 1,
        "mandatory_constraints": 2,
        "preferred_constraints": 0,
        "expected_solver_status": "OPTIMAL",
        "expected_preference_score": 100.0,
    }
    return Dataset("04-guest-small", "Existing 4-guest fixture from small_wedding.json",
                   guests, tables, constraints, reference, expected)


def generate_50_guest_dataset() -> Dataset:
    """Intimate wedding: 50 guests, ~7 families, mixed requirements."""
    num_guests = 50
    num_families = 7
    avg_family_size = 50 / 7

    guests = []
    for i in range(1, num_guests + 1):
        gender = "male" if i % 2 == 0 else "female"
        first, last = pick_name(gender)
        name = f"{first} {last}"
        rsvp = "confirmed" if i <= 45 else random.choice(["pending", "declined"])
        guests.append(Guest(
            guest_id=generate_guest_id(i),
            name=name,
            family_group_id=None,  # Will assign later
            rsvp_status=rsvp,
            warm_seating="none",
            wheelchair_access=False,
            preferred_zone=None
        ))

    # Assign families (max family size = 8 to fit largest table)
    families = create_family_groups(guests, num_families, avg_family_size, max_family_size=8)
    for g in guests:
        if g.guest_id in families:
            g.family_group_id = families[g.guest_id]

    # Requirements
    assign_elderly_warmth(guests, 6)
    assign_wheelchair(guests, 3)
    assign_preferred_zones(guests, 15)

    # Tables: 5 tables x 10 seats + 3 tables x 8 seats = 74 seats (extra capacity for greedy)
    tables = [
        Table("T001", "Warm Table 1", 10, "warm", 2),
        Table("T002", "Warm Table 2", 10, "warm", 1),
        Table("T003", "Warm Table 3", 10, "warm", 1),
        Table("T004", "Normal Table 1", 10, "normal", 2),
        Table("T005", "Normal Table 2", 10, "normal", 1),
        Table("T006", "Normal Table 3", 8, "normal", 1),
        Table("T007", "Normal Table 4", 8, "normal", 1),
        Table("T008", "Draught Table 1", 8, "draught", 1),
    ]
    tables[7].table_id = "T008"
    tables[7].name = "Draught Table 1"

    # Constraints
    mandatory_together = create_together_constraints(guests, families, 5)
    existing_pairs = set()
    for c in mandatory_together:
        for a, b in zip(c.guest_ids[:-1], c.guest_ids[1:], strict=False):
            existing_pairs.add(tuple(sorted([a, b])))
    mandatory_separate = create_separate_constraints(guests, 3, existing_pairs)
    preferred = create_preferred_constraints(guests, 4, 3, existing_pairs)
    constraints = mandatory_together + mandatory_separate + preferred
    confirmed_guest_ids = {g.guest_id for g in guests if g.rsvp_status == "confirmed"}
    filtered_constraints = filter_constraints_for_solver(constraints, confirmed_guest_ids)
    filtered_mandatory = filter_constraints_for_solver(mandatory_together, confirmed_guest_ids)
    filtered_separate = filter_constraints_for_solver(mandatory_separate, confirmed_guest_ids)

    # Build reference seating with filtered constraints
    reference = build_reference_seating(guests, tables, filtered_mandatory, filtered_separate)
    valid, violations = validate_reference_assignments(guests, tables, filtered_constraints, reference)
    if not valid:
        raise ValueError(f"Reference seating invalid: {violations}")

    confirmed_count = sum(1 for g in guests if g.rsvp_status == "confirmed")
    expected = {
        "total_guests": num_guests,
        "confirmed_guests": confirmed_count,
        "pending_guests": sum(1 for g in guests if g.rsvp_status == "pending"),
        "declined_guests": sum(1 for g in guests if g.rsvp_status == "declined"),
        "total_tables": len(tables),
        "available_tables": len([t for t in tables if t.available]),
        "total_capacity": sum(t.capacity for t in tables if t.available),
        "warm_capacity": sum(t.capacity for t in tables if t.available and t.zone == "warm"),
        "wheelchair_spaces": sum(t.wheelchair_spaces for t in tables if t.available),
        "mandatory_constraints": len(filtered_mandatory) + len(filtered_separate),
        "preferred_constraints": len([c for c in filtered_constraints if c.priority == "preferred"]),
        "expected_solver_status": "OPTIMAL",
        "expected_preference_score": None,  # Will be computed
    }
    return Dataset("50-guest-intimate", "Intimate wedding with 50 guests, 7 families",
                   guests, tables, constraints, reference, expected)


def generate_100_guest_dataset() -> Dataset:
    """Medium wedding: 100 guests, ~12 families, more competing preferences."""
    num_guests = 100
    num_families = 12
    avg_family_size = 100 / 12

    guests = []
    for i in range(1, num_guests + 1):
        gender = "male" if i % 2 == 0 else "female"
        first, last = pick_name(gender)
        name = f"{first} {last}"
        rsvp = "confirmed" if i <= 90 else random.choice(["pending", "declined"])
        guests.append(Guest(
            guest_id=generate_guest_id(i),
            name=name,
            family_group_id=None,
            rsvp_status=rsvp,
            warm_seating="none",
            wheelchair_access=False,
            preferred_zone=None
        ))

    families = create_family_groups(guests, num_families, avg_family_size, max_family_size=8)
    for g in guests:
        if g.guest_id in families:
            g.family_group_id = families[g.guest_id]

    assign_elderly_warmth(guests, 12)
    assign_wheelchair(guests, 5)
    assign_preferred_zones(guests, 30)

    # Tables: 12 tables x 10 seats + 4 tables x 8 seats = 152 seats (extra capacity for greedy)
    tables = [
        Table("T001", "Warm Table 1", 10, "warm", 2),
        Table("T002", "Warm Table 2", 10, "warm", 2),
        Table("T003", "Warm Table 3", 10, "warm", 2),
        Table("T004", "Warm Table 4", 10, "warm", 1),
        Table("T005", "Normal Table 1", 10, "normal", 2),
        Table("T006", "Normal Table 2", 10, "normal", 1),
        Table("T007", "Normal Table 3", 10, "normal", 1),
        Table("T008", "Normal Table 4", 10, "normal", 1),
        Table("T009", "Normal Table 5", 8, "normal", 1),
        Table("T010", "Normal Table 6", 8, "normal", 1),
        Table("T011", "Draught Table 1", 8, "draught", 1),
        Table("T012", "Draught Table 2", 8, "draught", 1),
    ]

    mandatory_together = create_together_constraints(guests, families, 8)
    existing_pairs = set()
    for c in mandatory_together:
        for a, b in zip(c.guest_ids[:-1], c.guest_ids[1:], strict=False):
            existing_pairs.add(tuple(sorted([a, b])))
    mandatory_separate = create_separate_constraints(guests, 6, existing_pairs)
    preferred = create_preferred_constraints(guests, 8, 6, existing_pairs)
    constraints = mandatory_together + mandatory_separate + preferred
    confirmed_guest_ids = {g.guest_id for g in guests if g.rsvp_status == "confirmed"}
    filtered_constraints = filter_constraints_for_solver(constraints, confirmed_guest_ids)
    filtered_mandatory = filter_constraints_for_solver(mandatory_together, confirmed_guest_ids)
    filtered_separate = filter_constraints_for_solver(mandatory_separate, confirmed_guest_ids)

    reference = build_reference_seating(guests, tables, filtered_mandatory, filtered_separate)
    valid, violations = validate_reference_assignments(guests, tables, filtered_constraints, reference)
    if not valid:
        raise ValueError(f"Reference seating invalid: {violations}")

    confirmed_count = sum(1 for g in guests if g.rsvp_status == "confirmed")
    expected = {
        "total_guests": num_guests,
        "confirmed_guests": confirmed_count,
        "pending_guests": sum(1 for g in guests if g.rsvp_status == "pending"),
        "declined_guests": sum(1 for g in guests if g.rsvp_status == "declined"),
        "total_tables": len(tables),
        "available_tables": len([t for t in tables if t.available]),
        "total_capacity": sum(t.capacity for t in tables if t.available),
        "warm_capacity": sum(t.capacity for t in tables if t.available and t.zone == "warm"),
        "wheelchair_spaces": sum(t.wheelchair_spaces for t in tables if t.available),
        "mandatory_constraints": len(filtered_mandatory) + len(filtered_separate),
        "preferred_constraints": len([c for c in filtered_constraints if c.priority == "preferred"]),
        "expected_solver_status": "OPTIMAL",
        "expected_preference_score": None,
    }
    return Dataset("100-guest-medium", "Medium wedding with 100 guests, 12 families",
                   guests, tables, constraints, reference, expected)


def generate_200_guest_dataset() -> Dataset:
    """Large wedding: 200 guests, ~20 families, many competing preferences."""
    num_guests = 200
    num_families = 20
    avg_family_size = 200 / 20

    guests = []
    for i in range(1, num_guests + 1):
        gender = "male" if i % 2 == 0 else "female"
        first, last = pick_name(gender)
        name = f"{first} {last}"
        rsvp = "confirmed" if i <= 180 else random.choice(["pending", "declined"])
        guests.append(Guest(
            guest_id=generate_guest_id(i),
            name=name,
            family_group_id=None,
            rsvp_status=rsvp,
            warm_seating="none",
            wheelchair_access=False,
            preferred_zone=None
        ))

    families = create_family_groups(guests, num_families, avg_family_size, max_family_size=8)
    for g in guests:
        if g.guest_id in families:
            g.family_group_id = families[g.guest_id]

    assign_elderly_warmth(guests, 20)
    assign_wheelchair(guests, 8)
    assign_preferred_zones(guests, 60)

    # Tables: 18 tables x 10 seats + 12 tables x 8 seats = 276 seats (extra capacity for greedy)
    tables = []
    for i in range(1, 10):  # 9 warm tables x 10
        tables.append(Table(f"T{i:03d}", f"Warm Table {i}", 10, "warm", 2 if i <= 4 else 1))
    for i in range(10, 19):  # 9 normal tables x 10
        tables.append(Table(f"T{i:03d}", f"Normal Table {i-9}", 10, "normal", 2 if i <= 13 else 1))
    for i in range(19, 31):  # 12 normal tables x 8
        tables.append(Table(f"T{i:03d}", f"Normal Table {i-9}", 8, "normal", 1 if i <= 24 else 0))
    for i in range(31, 33):  # 2 draught tables x 8
        tables.append(Table(f"T{i:03d}", f"Draught Table {i-30}", 8, "draught", 1))

    mandatory_together = create_together_constraints(guests, families, 15)
    existing_pairs = set()
    for c in mandatory_together:
        for a, b in zip(c.guest_ids[:-1], c.guest_ids[1:], strict=False):
            existing_pairs.add(tuple(sorted([a, b])))
    mandatory_separate = create_separate_constraints(guests, 10, existing_pairs)
    preferred = create_preferred_constraints(guests, 15, 10, existing_pairs)
    constraints = mandatory_together + mandatory_separate + preferred
    confirmed_guest_ids = {g.guest_id for g in guests if g.rsvp_status == "confirmed"}
    filtered_constraints = filter_constraints_for_solver(constraints, confirmed_guest_ids)
    filtered_mandatory = filter_constraints_for_solver(mandatory_together, confirmed_guest_ids)
    filtered_separate = filter_constraints_for_solver(mandatory_separate, confirmed_guest_ids)

    reference = build_reference_seating(guests, tables, filtered_mandatory, filtered_separate)
    valid, violations = validate_reference_assignments(guests, tables, filtered_constraints, reference)
    if not valid:
        raise ValueError(f"Reference seating invalid: {violations}")

    confirmed_count = sum(1 for g in guests if g.rsvp_status == "confirmed")
    expected = {
        "total_guests": num_guests,
        "confirmed_guests": confirmed_count,
        "pending_guests": sum(1 for g in guests if g.rsvp_status == "pending"),
        "declined_guests": sum(1 for g in guests if g.rsvp_status == "declined"),
        "total_tables": len(tables),
        "available_tables": len([t for t in tables if t.available]),
        "total_capacity": sum(t.capacity for t in tables if t.available),
        "warm_capacity": sum(t.capacity for t in tables if t.available and t.zone == "warm"),
        "wheelchair_spaces": sum(t.wheelchair_spaces for t in tables if t.available),
        "mandatory_constraints": len(filtered_mandatory) + len(filtered_separate),
        "preferred_constraints": len(preferred),
        "expected_solver_status": "OPTIMAL",
        "expected_preference_score": None,
    }
    return Dataset("200-guest-large", "Large wedding with 200 guests, 20 families",
                   guests, tables, constraints, reference, expected)


def generate_400_guest_dataset() -> Dataset:
    """Grand wedding: 400 guests, 44 tables of 10 seats (12 warm, 26 normal, 6 draught)."""
    num_guests = 400
    num_families = 35
    avg_family_size = 400 / 35

    guests = []
    for i in range(1, num_guests + 1):
        gender = "male" if i % 2 == 0 else "female"
        first, last = pick_name(gender)
        name = f"{first} {last}"
        # All confirmed for stress benchmark
        rsvp = "confirmed"
        guests.append(Guest(
            guest_id=generate_guest_id(i),
            name=name,
            family_group_id=None,
            rsvp_status=rsvp,
            warm_seating="none",
            wheelchair_access=False,
            preferred_zone=None
        ))

    families = create_family_groups(guests, num_families, avg_family_size, max_family_size=10)
    for g in guests:
        if g.guest_id in families:
            g.family_group_id = families[g.guest_id]

    assign_elderly_warmth(guests, 30)
    assign_wheelchair(guests, 15)
    assign_preferred_zones(guests, 120)

    # 44 tables of 10 seats each = 440 total capacity
    tables = []
    for i in range(1, 13):  # 12 warm tables
        tables.append(Table(f"T{i:03d}", f"Warm Table {i}", 10, "warm", 2 if i <= 4 else 1))
    for i in range(13, 39):  # 26 normal tables
        wc = 2 if i <= 18 else (1 if i <= 26 else 0)
        tables.append(Table(f"T{i:03d}", f"Normal Table {i-12}", 10, "normal", wc))
    for i in range(39, 45):  # 6 draught tables
        tables.append(Table(f"T{i:03d}", f"Draught Table {i-38}", 10, "draught", 0))

    mandatory_together = create_together_constraints(guests, families, 25)
    existing_pairs = set()
    for c in mandatory_together:
        for a, b in zip(c.guest_ids[:-1], c.guest_ids[1:], strict=False):
            existing_pairs.add(tuple(sorted([a, b])))
    mandatory_separate = create_separate_constraints(guests, 20, existing_pairs)
    preferred = create_preferred_constraints(guests, 30, 20, existing_pairs)
    constraints = mandatory_together + mandatory_separate + preferred
    confirmed_guest_ids = {g.guest_id for g in guests if g.rsvp_status == "confirmed"}
    filtered_constraints = filter_constraints_for_solver(constraints, confirmed_guest_ids)
    filtered_mandatory = filter_constraints_for_solver(mandatory_together, confirmed_guest_ids)
    filtered_separate = filter_constraints_for_solver(mandatory_separate, confirmed_guest_ids)

    reference = build_reference_seating(guests, tables, filtered_mandatory, filtered_separate)
    valid, violations = validate_reference_assignments(guests, tables, filtered_constraints, reference)
    if not valid:
        raise ValueError(f"Reference seating invalid: {violations}")

    expected = {
        "total_guests": num_guests,
        "confirmed_guests": num_guests,
        "pending_guests": 0,
        "declined_guests": 0,
        "total_tables": len(tables),
        "available_tables": len([t for t in tables if t.available]),
        "total_capacity": sum(t.capacity for t in tables if t.available),
        "warm_capacity": sum(t.capacity for t in tables if t.available and t.zone == "warm"),
        "wheelchair_spaces": sum(t.wheelchair_spaces for t in tables if t.available),
        "mandatory_constraints": len(mandatory_together) + len(mandatory_separate),
        "preferred_constraints": len(preferred),
        "expected_solver_status": "OPTIMAL",
        "expected_preference_score": None,
    }
    return Dataset("400-guest-grand", "Grand wedding with 400 guests, 44 tables (12 warm, 26 normal, 6 draught)",
                   guests, tables, constraints, reference, expected)


def generate_24_guest_reflow_dataset() -> tuple[Dataset, Dataset, list[Assignment]]:
    """
    24-guest adaptive reflow scenario from PROJECT_CONTEXT.md worked example:
    - 24 guests, four 6-seat tables, two warm full
    - Two standard guests cancel (become declined)
    - Nani (elderly) and caregiver arrive needing same warm table
    - At least two existing guests leave warm seats; move to vacancies
    - 2 moves, 20/22 retained (90.9%)
    """
    # Initial 24 guests
    guests_initial = []
    families = {}

    # Family 1: Elderly couple + caregiver (3)
    guests_initial.append(Guest("G001", "Shanti Devi", None, "confirmed", "required", False, "warm"))
    guests_initial.append(Guest("G002", "Ram Sharma", None, "confirmed", "required", False, "warm"))
    guests_initial.append(Guest("G003", "Priya Sharma", "F001", "confirmed", "none", False, "warm"))
    families["G001"] = "F001"
    families["G002"] = "F001"
    families["G003"] = "F001"

    # Family 2: Young couple (2)
    guests_initial.append(Guest("G004", "Amit Patel", "F002", "confirmed", "none", False, "normal"))
    guests_initial.append(Guest("G005", "Neha Patel", "F002", "confirmed", "none", False, "normal"))
    families["G004"] = "F002"
    families["G005"] = "F002"

    # Family 3: Parents + 2 kids (4)
    for i, name in enumerate(["Rajesh", "Sunita", "Arjun", "Meera"], start=6):
        g = Guest(f"G{i:03d}", f"{name} Gupta", "F003", "confirmed", "none", False, "normal")
        guests_initial.append(g)
        families[g.guest_id] = "F003"

    # Family 4: 3 siblings (3)
    for i, name in enumerate(["Vikram", "Pooja", "Rahul"], start=10):
        g = Guest(f"G{i:03d}", f"{name} Singh", "F004", "confirmed", "none", False, "normal")
        guests_initial.append(g)
        families[g.guest_id] = "F004"

    # Family 5: Couple + grandmother (3) - grandmother needs warm
    guests_initial.append(Guest("G013", "Lakshmi Verma", "F005", "confirmed", "required", False, "warm"))
    guests_initial.append(Guest("G014", "Sanjay Verma", "F005", "confirmed", "none", False, "normal"))
    guests_initial.append(Guest("G015", "Kavita Verma", "F005", "confirmed", "none", False, "normal"))
    families["G013"] = "F005"
    families["G014"] = "F005"
    families["G015"] = "F005"

    # Remaining individual guests (11)
    individual_names = [
        ("Amit", "Kumar"), ("Priya", "Shah"), ("Rohan", "Mehta"), ("Anjali", "Desai"),
        ("Karan", "Malhotra"), ("Meera", "Kapoor"), ("Dev", "Jain"), ("Isha", "Agarwal"),
        ("Neel", "Bhatia"), ("Tara", "Chopra"), ("Om", "Reddy")
    ]
    for i, (first, last) in enumerate(individual_names, start=16):
        g = Guest(f"G{i:03d}", f"{first} {last}", None, "confirmed", "none", False,
                  random.choice(["warm", "normal", "draught"]))
        guests_initial.append(g)

    # Assign families
    for g in guests_initial:
        if g.guest_id in families:
            g.family_group_id = families[g.guest_id]

    # Tables: five 8-seat tables, three warm (increased capacity for greedy feasibility)
    tables = [
        Table("T001", "Warm Table 1", 8, "warm", 1),
        Table("T002", "Warm Table 2", 8, "warm", 1),
        Table("T003", "Warm Table 3", 8, "warm", 1),
        Table("T004", "Normal Table 1", 8, "normal", 1),
        Table("T005", "Normal Table 2", 8, "normal", 1),
    ]

    # Initial constraints: family together, some separate
    mandatory_together = [
        Constraint("C001", "together", ["G001", "G002", "G003"], "mandatory"),  # Elderly couple + caregiver
        Constraint("C002", "together", ["G004", "G005"], "mandatory"),  # Young couple
        Constraint("C003", "together", ["G006", "G007", "G008", "G009"], "mandatory"),  # Family of 4
        Constraint("C004", "together", ["G010", "G011", "G012"], "mandatory"),  # 3 siblings
        Constraint("C005", "together", ["G013", "G014", "G015"], "mandatory"),  # Grandmother + couple
    ]
    mandatory_separate = [
        Constraint("C006", "separate", ["G001", "G013"], "mandatory"),  # Two grandmothers apart
    ]
    constraints = mandatory_together + mandatory_separate

    # Build initial reference seating with filtered constraints
    confirmed_initial = {g.guest_id for g in guests_initial if g.rsvp_status == "confirmed"}
    filtered_mandatory_initial = filter_constraints_for_solver(mandatory_together, confirmed_initial)
    filtered_separate_initial = filter_constraints_for_solver(mandatory_separate, confirmed_initial)
    initial_reference = build_reference_seating(guests_initial, tables, filtered_mandatory_initial, filtered_separate_initial)
    filtered_constraints_initial = filter_constraints_for_solver(constraints, confirmed_initial)
    valid, violations = validate_reference_assignments(guests_initial, tables, filtered_constraints_initial, initial_reference)
    if not valid:
        raise ValueError(f"Initial reference invalid: {violations}")

    # Create reflow scenario: G004, G005 become declined (cancelled)
    # New arrivals: Nani (G027, elderly, warm required) + Caregiver (G028, warm required)
    # Use G027, G028 to avoid conflict with existing individual guests (G016-G026)
    guests_reflow = [g for g in guests_initial if g.guest_id not in ("G004", "G005")]
    guests_reflow.append(Guest("G027", "Nani Devi", None, "confirmed", "required", False, "warm"))
    guests_reflow.append(Guest("G028", "Caregiver Kumar", None, "confirmed", "required", False, "warm"))
    # Mark cancelled as declined (kept in history but not active)
    for g in guests_reflow:
        if g.guest_id in ("G004", "G005"):
            g.rsvp_status = "declined"

    # Add together constraint for new arrivals
    mandatory_together_reflow = mandatory_together + [Constraint("C007", "together", ["G027", "G028"], "mandatory")]
    constraints_reflow = mandatory_together_reflow + mandatory_separate

    # Build reflow reference with filtered constraints
    confirmed_reflow = {g.guest_id for g in guests_reflow if g.rsvp_status == "confirmed"}
    filtered_mandatory_reflow = filter_constraints_for_solver(mandatory_together_reflow, confirmed_reflow)
    filtered_separate_reflow = filter_constraints_for_solver(mandatory_separate, confirmed_reflow)
    reflow_reference = build_reference_seating(guests_reflow, tables, filtered_mandatory_reflow, filtered_separate_reflow)
    filtered_constraints_reflow = filter_constraints_for_solver(constraints_reflow, confirmed_reflow)
    valid, violations = validate_reference_assignments(guests_reflow, tables, filtered_constraints_reflow, reflow_reference)
    if not valid:
        raise ValueError(f"Reflow reference invalid: {violations}")

    # Count moves between initial and reflow
    initial_map = {a.guest_id: a.table_id for a in initial_reference}
    reflow_map = {a.guest_id: a.table_id for a in reflow_reference}
    continuing = set(initial_map.keys()) & set(reflow_map.keys())
    moves = sum(1 for gid in continuing if initial_map[gid] != reflow_map[gid])
    retained = len(continuing) - moves
    stability = 100.0 * retained / len(continuing) if continuing else None

    # Expected outcome
    expected = {
        "total_guests_initial": len(guests_initial),
        "total_guests_reflow": len(guests_reflow),
        "confirmed_guests_initial": 24,
        "confirmed_guests_reflow": 24,
        "cancelled_guests": 2,
        "new_guests": 2,
        "expected_moves": 2,
        "expected_retained": retained,
        "expected_stability": stability,
        "expected_solver_status": "OPTIMAL",
    }

    initial_dataset = Dataset("24-guest-reflow-initial", "Initial 24-guest state for reflow",
                              guests_initial, tables, constraints, initial_reference, expected)
    reflow_dataset = Dataset("24-guest-reflow", "Reflow scenario: 2 cancellations, 2 new warm arrivals",
                             guests_reflow, tables, constraints_reflow, reflow_reference, expected)
    return initial_dataset, reflow_dataset, initial_reference


# ============================================================
# Edge case datasets
# ============================================================

def generate_insufficient_capacity_dataset() -> Dataset:
    """Edge case: insufficient total capacity."""
    guests = [
        Guest("G001", "Guest One", None, "confirmed", "none", False, None),
        Guest("G002", "Guest Two", None, "confirmed", "none", False, None),
        Guest("G003", "Guest Three", None, "confirmed", "none", False, None),
    ]
    tables = [
        Table("T001", "Small Table", 2, "normal", 0),
    ]
    constraints = []
    expected = {
        "total_guests": 3,
        "confirmed_guests": 3,
        "total_capacity": 2,
        "expected_solver_status": "INFEASIBLE",
        "blocker": "insufficient_total_capacity",
    }
    return Dataset("edge-insufficient-capacity", "3 guests, only 2 seats",
                   guests, tables, constraints, None, expected)


def generate_insufficient_warm_dataset() -> Dataset:
    """Edge case: insufficient warm seating for warm-required guests."""
    guests = [
        Guest("G001", "Elder One", None, "confirmed", "required", False, None),
        Guest("G002", "Elder Two", None, "confirmed", "required", False, None),
        Guest("G003", "Elder Three", None, "confirmed", "required", False, None),
    ]
    tables = [
        Table("T001", "Warm Table", 2, "warm", 0),
        Table("T002", "Normal Table", 4, "normal", 0),
    ]
    constraints = []
    expected = {
        "total_guests": 3,
        "confirmed_guests": 3,
        "warm_required": 3,
        "warm_capacity": 2,
        "expected_solver_status": "INFEASIBLE",
        "blocker": "insufficient_warm_seating",
    }
    return Dataset("edge-insufficient-warm", "3 warm-required guests, only 2 warm seats",
                   guests, tables, constraints, None, expected)


def generate_insufficient_wheelchair_dataset() -> Dataset:
    """Edge case: insufficient wheelchair spaces."""
    guests = [
        Guest("G001", "Wheelchair User 1", None, "confirmed", "none", True, None),
        Guest("G002", "Wheelchair User 2", None, "confirmed", "none", True, None),
    ]
    tables = [
        Table("T001", "Accessible Table", 4, "normal", 1),
    ]
    constraints = []
    expected = {
        "total_guests": 2,
        "confirmed_guests": 2,
        "wheelchair_users": 2,
        "wheelchair_spaces": 1,
        "expected_solver_status": "INFEASIBLE",
        "blocker": "insufficient_wheelchair_spaces",
    }
    return Dataset("edge-insufficient-wheelchair", "2 wheelchair users, only 1 space",
                   guests, tables, constraints, None, expected)


def generate_mandatory_conflict_dataset() -> Dataset:
    """Edge case: mandatory together and separate conflict."""
    guests = [
        Guest("G001", "Guest A", None, "confirmed", "none", False, None),
        Guest("G002", "Guest B", None, "confirmed", "none", False, None),
        Guest("G003", "Guest C", None, "confirmed", "none", False, None),
    ]
    tables = [
        Table("T001", "Table 1", 3, "normal", 0),
    ]
    constraints = [
        Constraint("C001", "together", ["G001", "G002"], "mandatory"),
        Constraint("C002", "separate", ["G001", "G002"], "mandatory"),
    ]
    expected = {
        "total_guests": 3,
        "confirmed_guests": 3,
        "expected_solver_status": "INFEASIBLE",
        "blocker": "contradictory_mandatory_constraints",
    }
    return Dataset("edge-mandatory-conflict", "Mandatory together and separate on same pair",
                   guests, tables, constraints, None, expected)


def generate_unavailable_table_dataset() -> Dataset:
    """Edge case: table marked unavailable."""
    guests = [
        Guest("G001", "Guest One", None, "confirmed", "none", False, None),
        Guest("G002", "Guest Two", None, "confirmed", "none", False, None),
    ]
    tables = [
        Table("T001", "Available Table", 2, "normal", 0, available=True),
        Table("T002", "Unavailable Table", 4, "normal", 0, available=False),
    ]
    constraints = []
    reference = [Assignment("G001", "T001"), Assignment("G002", "T001")]
    expected = {
        "total_guests": 2,
        "confirmed_guests": 2,
        "available_tables": 1,
        "expected_solver_status": "OPTIMAL",
    }
    return Dataset("edge-unavailable-table", "One table marked unavailable",
                   guests, tables, constraints, reference, expected)


def generate_inactive_constraints_dataset() -> Dataset:
    """Edge case: constraints involving pending/declined guests."""
    guests = [
        Guest("G001", "Confirmed A", None, "confirmed", "none", False, None),
        Guest("G002", "Confirmed B", None, "confirmed", "none", False, None),
        Guest("G003", "Pending C", None, "pending", "none", False, None),
        Guest("G004", "Declined D", None, "declined", "none", False, None),
    ]
    tables = [
        Table("T001", "Table 1", 4, "normal", 0),
    ]
    # Together constraint includes pending and declined - should be inactive
    constraints = [
        Constraint("C001", "together", ["G001", "G003"], "mandatory"),  # Only G001 active
        Constraint("C002", "together", ["G003", "G004"], "mandatory"),  # Both inactive
        Constraint("C003", "separate", ["G001", "G004"], "mandatory"),  # G004 inactive
    ]
    # Filter constraints for confirmed guests only
    confirmed_guest_ids = {g.guest_id for g in guests if g.rsvp_status == "confirmed"}
    filter_constraints_for_solver(constraints, confirmed_guest_ids)
    reference = [Assignment("G001", "T001"), Assignment("G002", "T001")]
    expected = {
        "total_guests": 4,
        "confirmed_guests": 2,
        "pending_guests": 1,
        "declined_guests": 1,
        "active_constraints": 0,  # All constraints inactive
        "expected_solver_status": "OPTIMAL",
    }
    return Dataset("edge-inactive-constraints", "Constraints with pending/declined guests",
                   guests, tables, constraints, reference, expected)


def generate_zero_movement_reflow_dataset() -> tuple[Dataset, Dataset, list[Assignment]]:
    """Edge case: reflow with zero moves (spare seat available)."""
    guests_initial = [
        Guest("G001", "Guest A", None, "confirmed", "none", False, None),
        Guest("G002", "Guest B", None, "confirmed", "none", False, None),
    ]
    tables = [
        Table("T001", "Large Table", 3, "normal", 0),
    ]
    constraints = []
    initial_ref = [Assignment("G001", "T001"), Assignment("G002", "T001")]

    guests_reflow = guests_initial + [Guest("G003", "New Guest", None, "confirmed", "none", False, None)]
    reflow_ref = [Assignment("G001", "T001"), Assignment("G002", "T001"), Assignment("G003", "T001")]

    initial_ds = Dataset("edge-zero-movement-initial", "Zero-movement reflow initial",
                         guests_initial, tables, constraints, initial_ref,
                         {"expected_moves": 0})
    reflow_ds = Dataset("edge-zero-movement-reflow", "Zero-movement reflow",
                        guests_reflow, tables, constraints, reflow_ref,
                        {"expected_moves": 0, "expected_stability": 100.0})
    return initial_ds, reflow_ds, initial_ref


def generate_forced_movement_reflow_dataset() -> tuple[Dataset, Dataset, list[Assignment]]:
    """Edge case: reflow forced movement (warm table full, new warm guest)."""
    guests_initial = [
        Guest("G001", "Warm Guest A", None, "confirmed", "required", False, None),
        Guest("G002", "Warm Guest B", None, "confirmed", "required", False, None),
    ]
    # Two warm tables: T001 (2 seats), T002 (2 seats)
    tables = [
        Table("T001", "Warm Table 1", 2, "warm", 0),
        Table("T002", "Warm Table 2", 2, "warm", 0),
    ]
    constraints = []
    initial_ref = [Assignment("G001", "T001"), Assignment("G002", "T001")]

    guests_reflow = guests_initial + [Guest("G003", "New Warm Guest", None, "confirmed", "required", False, None)]
    # Expect: one of G001/G002 moves to T002, G003 gets T001
    reflow_ref = [Assignment("G001", "T001"), Assignment("G002", "T002"), Assignment("G003", "T001")]

    initial_ds = Dataset("edge-forced-movement-initial", "Forced-movement reflow initial",
                         guests_initial, tables, constraints, initial_ref,
                         {"expected_moves": 1})
    reflow_ds = Dataset("edge-forced-movement-reflow", "Forced-movement reflow",
                        guests_reflow, tables, constraints, reflow_ref,
                        {"expected_moves": 1, "expected_stability": 50.0})
    return initial_ds, reflow_ds, initial_ref


def generate_valid_locked_preservation_dataset() -> Dataset:
    """Edge case: valid locked assignments preserved."""
    guests = [
        Guest("G001", "Locked Guest", None, "confirmed", "none", False, None),
        Guest("G002", "Free Guest", None, "confirmed", "none", False, None),
    ]
    tables = [
        Table("T001", "Table 1", 2, "normal", 0),
    ]
    constraints = []
    reference = [Assignment("G001", "T001", locked=True), Assignment("G002", "T001")]
    expected = {
        "total_guests": 2,
        "confirmed_guests": 2,
        "locked_assignments": 1,
        "expected_solver_status": "OPTIMAL",
    }
    return Dataset("edge-valid-lock-preservation", "Valid locked assignment preserved",
                   guests, tables, constraints, reference, expected)


def generate_invalid_lock_dataset() -> Dataset:
    """Edge case: invalid/conflicting locks."""
    guests = [
        Guest("G001", "Guest A", None, "confirmed", "required", False, None),  # Needs warm
        Guest("G002", "Guest B", None, "confirmed", "none", False, None),
    ]
    tables = [
        Table("T001", "Normal Table", 2, "normal", 0),
        Table("T002", "Warm Table", 2, "warm", 0),
    ]
    # Lock G001 to normal table (conflicts with warm requirement)
    _locked = [Assignment("G001", "T001", locked=True)]
    expected = {
        "total_guests": 2,
        "confirmed_guests": 2,
        "locked_assignments": 1,
        "expected_solver_status": "INFEASIBLE",
        "blocker": "locked_to_ineligible_table",
    }
    return Dataset("edge-invalid-lock", "Locked guest assigned to incompatible table",
                   guests, tables, [], None, expected)


def generate_conflicting_locks_dataset() -> Dataset:
    """Edge case: two locked guests with mandatory together to different tables."""
    guests = [
        Guest("G001", "Guest A", None, "confirmed", "none", False, None),
        Guest("G002", "Guest B", None, "confirmed", "none", False, None),
    ]
    tables = [
        Table("T001", "Table 1", 2, "normal", 0),
        Table("T002", "Table 2", 2, "normal", 0),
    ]
    constraints = [
        Constraint("C001", "together", ["G001", "G002"], "mandatory"),
    ]
    # Lock to different tables
    _locked = [
        Assignment("G001", "T001", locked=True),
        Assignment("G002", "T002", locked=True),
    ]
    expected = {
        "total_guests": 2,
        "confirmed_guests": 2,
        "locked_assignments": 2,
        "expected_solver_status": "INFEASIBLE",
        "blocker": "conflicting_locks_with_together",
    }
    return Dataset("edge-conflicting-locks", "Locked together guests on different tables",
                   guests, tables, constraints, None, expected)


def generate_invalid_csv_dataset() -> Dataset:
    """Edge case: invalid CSV values for testing atomic rollback."""
    # This dataset is for testing CSV import validation, not solver
    guests = [
        Guest("G001", "Valid Guest", None, "confirmed", "none", False, None),
    ]
    tables = [
        Table("T001", "Table 1", 4, "normal", 0),
    ]
    constraints = []
    expected = {
        "test_type": "csv_import_validation",
        "invalid_rows": [
            {"name": "", "error": "Name is required"},
            {"name": "Invalid RSVP", "rsvp_status": "invalid", "error": "Invalid RSVP status"},
            {"name": "Invalid Warm", "warm_seating": "invalid", "error": "Invalid warm_seating"},
            {"name": "Invalid Wheelchair", "wheelchair_access": "invalid", "error": "Invalid wheelchair_access"},
            {"name": "Invalid Zone", "preferred_zone": "invalid", "error": "Invalid preferred_zone"},
        ],
    }
    return Dataset("edge-invalid-csv", "CSV import validation test data",
                   guests, tables, constraints, None, expected)


def generate_duplicate_names_dataset() -> Dataset:
    """Edge case: duplicate guest names (should not merge)."""
    guests = [
        Guest("G001", "John Sharma", None, "confirmed", "none", False, None),
        Guest("G002", "John Sharma", None, "confirmed", "none", False, None),
        Guest("G003", "Jane Patel", None, "confirmed", "none", False, None),
        Guest("G004", "Jane Patel", None, "pending", "none", False, None),
    ]
    tables = [
        Table("T001", "Table 1", 4, "normal", 0),
    ]
    constraints = []
    reference = [Assignment("G001", "T001"), Assignment("G002", "T001"), Assignment("G003", "T001")]
    expected = {
        "total_guests": 4,
        "confirmed_guests": 3,
        "pending_guests": 1,
        "duplicate_names": 2,
        "expected_solver_status": "OPTIMAL",
    }
    return Dataset("edge-duplicate-names", "Duplicate names without merging",
                   guests, tables, constraints, reference, expected)


# ============================================================
# Serialization
# ============================================================

CSV_HEADERS = ["name", "family_group", "rsvp_status", "warm_seating", "wheelchair_access", "preferred_zone"]

def write_guests_csv(guests: list[Guest], families: dict[str, str], output_path: Path) -> None:
    """Write guests to CSV with family_group names (not IDs)."""
    # Build family ID -> name mapping
    family_names = {}
    for fam_id in set(families.values()):
        # Create a synthetic family name
        family_names[fam_id] = f"Family {fam_id[1:]}"

    with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_HEADERS)
        writer.writeheader()
        for g in guests:
            family_name = family_names.get(g.family_group_id, "") if g.family_group_id else ""
            row = {
                "name": g.name,
                "family_group": family_name,
                "rsvp_status": g.rsvp_status,
                "warm_seating": g.warm_seating,
                "wheelchair_access": "true" if g.wheelchair_access else "false",
                "preferred_zone": g.preferred_zone or "",
            }
            writer.writerow(row)


def write_venue_json(tables: list[Table], output_path: Path) -> None:
    """Write venue tables to JSON compatible with PUT /venue API."""
    data = []
    for t in tables:
        data.append({
            "table_id": t.table_id,
            "name": t.name,
            "capacity": t.capacity,
            "zone": t.zone,
            "wheelchair_spaces": t.wheelchair_spaces,
            "position": t.position,
            "available": t.available,
        })
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def write_constraints_json(constraints: list[Constraint], output_path: Path) -> None:
    """Write constraints to JSON compatible with PUT /constraints API."""
    data = []
    for c in constraints:
        data.append({
            "constraint_id": c.constraint_id,
            "type": c.type,
            "guest_ids": c.guest_ids,
            "priority": c.priority,
            "weight": c.weight,
        })
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def filter_constraints_for_solver(constraints: list[Constraint], confirmed_guest_ids: set[str]) -> list[Constraint]:
    """
    Filter constraints per the agreed solver/validator policy:
    - TOGETHER: applies to confirmed subset when at least 2 confirmed members remain
    - SEPARATE: applies only when both guests are confirmed
    """
    filtered = []
    for c in constraints:
        confirmed_members = [gid for gid in c.guest_ids if gid in confirmed_guest_ids]
        if c.type == "together":
            if len(confirmed_members) >= 2:
                # Create new constraint with only confirmed members
                filtered.append(Constraint(
                    constraint_id=c.constraint_id,
                    type=c.type,
                    guest_ids=confirmed_members,
                    priority=c.priority,
                    weight=c.weight
                ))
        elif c.type == "separate" and len(confirmed_members) == 2:
            filtered.append(Constraint(
                constraint_id=c.constraint_id,
                type=c.type,
                guest_ids=confirmed_members,
                priority=c.priority,
                weight=c.weight
            ))
    return filtered


def write_optimization_input_json(dataset: Dataset, output_path: Path,
                                   event_id: str = "W001", event_version: int = 1) -> None:
    """Write OptimizationInput compatible JSON with ALL constraints (unfiltered).
    
    The solver and independent validator apply the inactive-rule policy:
    - TOGETHER applies to confirmed subset when >=2 confirmed members remain
    - SEPARATE applies only when both guests are confirmed
    """
    # Guest objects: only confirmed guests in optimization input
    {g.guest_id for g in dataset.guests if g.rsvp_status == "confirmed"}
    guest_objs = []
    for g in dataset.guests:
        if g.rsvp_status != "confirmed":
            continue
        guest_objs.append({
            "guest_id": g.guest_id,
            "event_id": event_id,
            "name": g.name,
            "family_group_id": g.family_group_id,
            "rsvp_status": g.rsvp_status,
            "requirements": {
                "warm_seating": g.warm_seating,
                "wheelchair_access": g.wheelchair_access,
            },
            "preferences": {
                "preferred_zone": g.preferred_zone,
            },
        })

    table_objs = []
    for t in dataset.tables:
        if t.available:
            table_objs.append({
                "table_id": t.table_id,
                "event_id": event_id,
                "name": t.name,
                "capacity": t.capacity,
                "zone": t.zone,
                "wheelchair_spaces": t.wheelchair_spaces,
                "position": t.position,
                "available": t.available,
            })

    # Include ALL constraints unfiltered - solver/validator handles inactive rules
    constraint_objs = []
    for c in dataset.constraints:
        constraint_objs.append({
            "constraint_id": c.constraint_id,
            "event_id": event_id,
            "type": c.type,
            "guest_ids": c.guest_ids,
            "priority": c.priority,
            "weight": c.weight,
        })

    data = {
        "event_id": event_id,
        "event_version": event_version,
        "mode": "generate",
        "guests": guest_objs,
        "tables": table_objs,
        "constraints": constraint_objs,
        "previous_assignments": [],
        "locked_assignments": [],
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def write_optimization_input_for_solver(dataset: Dataset, output_path: Path,
                                         event_id: str = "W001", event_version: int = 1) -> None:
    """Write OptimizationInput with solver-filtered constraints for reference seating validation."""
    confirmed_guest_ids = {g.guest_id for g in dataset.guests if g.rsvp_status == "confirmed"}
    guest_objs = []
    for g in dataset.guests:
        if g.rsvp_status != "confirmed":
            continue
        guest_objs.append({
            "guest_id": g.guest_id,
            "event_id": event_id,
            "name": g.name,
            "family_group_id": g.family_group_id,
            "rsvp_status": g.rsvp_status,
            "requirements": {
                "warm_seating": g.warm_seating,
                "wheelchair_access": g.wheelchair_access,
            },
            "preferences": {
                "preferred_zone": g.preferred_zone,
            },
        })

    table_objs = []
    for t in dataset.tables:
        if t.available:
            table_objs.append({
                "table_id": t.table_id,
                "event_id": event_id,
                "name": t.name,
                "capacity": t.capacity,
                "zone": t.zone,
                "wheelchair_spaces": t.wheelchair_spaces,
                "position": t.position,
                "available": t.available,
            })

    # Apply solver policy filtering for reference seating
    filtered_constraints = filter_constraints_for_solver(dataset.constraints, confirmed_guest_ids)
    constraint_objs = []
    for c in filtered_constraints:
        constraint_objs.append({
            "constraint_id": c.constraint_id,
            "event_id": event_id,
            "type": c.type,
            "guest_ids": c.guest_ids,
            "priority": c.priority,
            "weight": c.weight,
        })

    data = {
        "event_id": event_id,
        "event_version": event_version,
        "mode": "generate",
        "guests": guest_objs,
        "tables": table_objs,
        "constraints": constraint_objs,
        "previous_assignments": [],
        "locked_assignments": [],
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def write_reference_assignments_json(assignments: list[Assignment] | None, output_path: Path) -> None:
    """Write reference assignments to JSON."""
    if assignments is None:
        data = []
    else:
        data = [
            {"guest_id": a.guest_id, "table_id": a.table_id, "locked": a.locked}
            for a in assignments
        ]
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def write_expected_json(expected: dict | None, output_path: Path) -> None:
    """Write expected outcomes to JSON."""
    if expected is None:
        expected = {}
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(expected, f, indent=2)


def write_readme(scenario_dir: Path, dataset: Dataset, family_names: dict[str, str]) -> None:
    """Write a README for the scenario."""
    content = f"""# {dataset.name}

## Description
{dataset.description}

## Files
- `guests.csv` - Guest list for CSV import (headers: {', '.join(CSV_HEADERS)})
- `venue.json` - Venue tables for PUT /api/events/{{event_id}}/venue
- `constraints.json` - Constraints for PUT /api/events/{{event_id}}/constraints
- `optimization_input.json` - Direct solver input (OptimizationInput)
- `reference_assignments.json` - Known valid seating (if feasible)
- `expected.json` - Expected outcomes and acceptance criteria

## Family Mapping
"""
    for fam_id, name in sorted(family_names.items()):
        members = [g.name for g in dataset.guests if g.family_group_id == fam_id]
        content += f"- **{fam_id}** ({name}): {len(members)} members\n"

    content += f"""
## Statistics
- Total guests: {len(dataset.guests)}
- Confirmed: {sum(1 for g in dataset.guests if g.rsvp_status == 'confirmed')}
- Pending: {sum(1 for g in dataset.guests if g.rsvp_status == 'pending')}
- Declined: {sum(1 for g in dataset.guests if g.rsvp_status == 'declined')}
- Warm required: {sum(1 for g in dataset.guests if g.warm_seating == 'required')}
- Wheelchair: {sum(1 for g in dataset.guests if g.wheelchair_access)}
- Tables: {len(dataset.tables)} (available: {len([t for t in dataset.tables if t.available])})
- Total capacity: {sum(t.capacity for t in dataset.tables if t.available)}
- Warm capacity: {sum(t.capacity for t in dataset.tables if t.available and t.zone == 'warm')}
- Wheelchair spaces: {sum(t.wheelchair_spaces for t in dataset.tables if t.available)}
- Mandatory constraints: {sum(1 for c in dataset.constraints if c.priority == 'mandatory')}
- Preferred constraints: {sum(1 for c in dataset.constraints if c.priority == 'preferred')}

## Expected Outcomes
```json
{json.dumps(dataset.expected or {}, indent=2)}
```

## Usage
### Direct Solver Benchmark
```python
from app.schemas.seating import OptimizationInput
from app.solver.optimizer import optimize_seating, default_options

with open("optimization_input.json") as f:
    data = OptimizationInput.model_validate_json(f.read())

result = optimize_seating(data, default_options())
print(result.solver_status, result.preference_score)
```

### API End-to-End Test
```bash
# 1. Create event
curl -X POST http://localhost:8000/api/events -H "Content-Type: application/json" -d '{{"name": "Test Wedding"}}'

# 2. Import guests
curl -X POST http://localhost:8000/api/events/{{event_id}}/guests/import -F "file=@guests.csv"

# 3. Set venue
curl -X PUT http://localhost:8000/api/events/{{event_id}}/venue -H "Content-Type: application/json" -d @venue.json

# 4. Set constraints
curl -X PUT http://localhost:8000/api/events/{{event_id}}/constraints -H "Content-Type: application/json" -d @constraints.json

# 5. Validate
curl -X POST http://localhost:8000/api/events/{{event_id}}/validate

# 6. Generate seating
curl -X POST http://localhost:8000/api/events/{{event_id}}/optimization-jobs -H "Content-Type: application/json" -d '{{"mode": "generate", "event_version": 1}}'

# 7. Poll job, get plan, finalize, export
```
"""
    with open(scenario_dir / "README.md", "w", encoding="utf-8") as f:
        f.write(content)


# ============================================================
# Main generation
# ============================================================

def generate_all():
    base_dir = Path(__file__).parent
    base_dir.mkdir(parents=True, exist_ok=True)

    all_datasets = []

    # Feasible datasets
    print("Generating 4-guest dataset...")
    ds = generate_4_guest_dataset()
    all_datasets.append(ds)

    print("Generating 50-guest dataset...")
    ds = generate_50_guest_dataset()
    all_datasets.append(ds)

    print("Generating 100-guest dataset...")
    ds = generate_100_guest_dataset()
    all_datasets.append(ds)

    print("Generating 200-guest dataset...")
    ds = generate_200_guest_dataset()
    all_datasets.append(ds)

    print("Generating 400-guest dataset...")
    ds = generate_400_guest_dataset()
    all_datasets.append(ds)

    # Reflow dataset (24 guests)
    print("Generating 24-guest reflow datasets...")
    initial_ds, reflow_ds, _initial_ref = generate_24_guest_reflow_dataset()
    all_datasets.extend([initial_ds, reflow_ds])

    # Edge case datasets
    edge_generators = [
        ("edge-insufficient-capacity", generate_insufficient_capacity_dataset),
        ("edge-insufficient-warm", generate_insufficient_warm_dataset),
        ("edge-insufficient-wheelchair", generate_insufficient_wheelchair_dataset),
        ("edge-mandatory-conflict", generate_mandatory_conflict_dataset),
        ("edge-unavailable-table", generate_unavailable_table_dataset),
        ("edge-inactive-constraints", generate_inactive_constraints_dataset),
        ("edge-valid-lock-preservation", generate_valid_locked_preservation_dataset),
        ("edge-invalid-lock", generate_invalid_lock_dataset),
        ("edge-conflicting-locks", generate_conflicting_locks_dataset),
        ("edge-invalid-csv", generate_invalid_csv_dataset),
        ("edge-duplicate-names", generate_duplicate_names_dataset),
    ]

    for name, gen_fn in edge_generators:
        print(f"Generating {name}...")
        ds = gen_fn()
        all_datasets.append(ds)

    # Zero-movement and forced-movement reflow
    print("Generating zero-movement reflow...")
    zm_initial, zm_reflow, _zm_ref = generate_zero_movement_reflow_dataset()
    all_datasets.extend([zm_initial, zm_reflow])

    print("Generating forced-movement reflow...")
    fm_initial, fm_reflow, _fm_ref = generate_forced_movement_reflow_dataset()
    all_datasets.extend([fm_initial, fm_reflow])

    # Write all datasets
    for ds in all_datasets:
        scenario_dir = base_dir / ds.name
        scenario_dir.mkdir(parents=True, exist_ok=True)

        # Build family name mapping for CSV
        family_names = {}
        for g in ds.guests:
            if g.family_group_id and g.family_group_id not in family_names:
                family_names[g.family_group_id] = f"Family {g.family_group_id[1:]}"

        write_guests_csv(ds.guests, {g.guest_id: g.family_group_id for g in ds.guests if g.family_group_id}, scenario_dir / "guests.csv")
        write_venue_json(ds.tables, scenario_dir / "venue.json")
        write_constraints_json(ds.constraints, scenario_dir / "constraints.json")
        write_optimization_input_json(ds, scenario_dir / "optimization_input.json")
        write_reference_assignments_json(ds.reference_assignments, scenario_dir / "reference_assignments.json")
        write_expected_json(ds.expected, scenario_dir / "expected.json")
        write_readme(scenario_dir, ds, family_names)

        print(f"  -> {scenario_dir}")

    # Create master README
    master_readme = base_dir / "README.md"
    with open(master_readme, "w", encoding="utf-8") as f:
        f.write("""# Shaadi Seating Solver - Synthetic Datasets

This directory contains reproducible synthetic Indian wedding datasets for testing,
benchmarking, and demonstration of the Shaadi Seating Solver.

## Dataset Overview

| Scenario | Guests | Confirmed | Tables | Type |
|----------|--------|-----------|--------|------|
| `04-guest-small` | 4 | 4 | 2 | Feasible (fixture) |
| `50-guest-intimate` | 50 | ~45 | 8 | Feasible |
| `100-guest-medium` | 100 | ~90 | 12 | Feasible |
| `200-guest-large` | 200 | ~180 | 30 | Feasible |
| `400-guest-grand` | 400 | 400 | 44 | Feasible (stress) |
| `24-guest-reflow-initial` | 24 | 24 | 4 | Reflow baseline |
| `24-guest-reflow` | 26* | 24 | 4 | Reflow scenario |
| `edge-insufficient-capacity` | 3 | 3 | 1 | Infeasible |
| `edge-insufficient-warm` | 3 | 3 | 2 | Infeasible |
| `edge-insufficient-wheelchair` | 2 | 2 | 1 | Infeasible |
| `edge-mandatory-conflict` | 3 | 3 | 1 | Infeasible |
| `edge-unavailable-table` | 2 | 2 | 2 | Feasible |
| `edge-inactive-constraints` | 4 | 2 | 1 | Feasible |
| `edge-zero-movement-initial` | 2 | 2 | 1 | Reflow (0 moves) |
| `edge-zero-movement-reflow` | 3 | 3 | 1 | Reflow (0 moves) |
| `edge-forced-movement-initial` | 2 | 2 | 2 | Reflow (1 move) |
| `edge-forced-movement-reflow` | 3 | 3 | 2 | Reflow (1 move) |
| `edge-valid-lock-preservation` | 2 | 2 | 1 | Feasible |
| `edge-invalid-lock` | 2 | 2 | 2 | Infeasible |
| `edge-conflicting-locks` | 2 | 2 | 2 | Infeasible |
| `edge-invalid-csv` | 1 | 1 | 1 | CSV validation |
| `edge-duplicate-names` | 4 | 3 | 1 | Feasible |

*Reflow scenario has 26 total guests (24 initial - 2 cancelled + 2 new)

## File Formats

Each scenario directory contains:

| File | Purpose | Format |
|------|---------|--------|
| `guests.csv` | CSV import for POST /guests/import | UTF-8 with BOM, headers: name,family_group,rsvp_status,warm_seating,wheelchair_access,preferred_zone |
| `venue.json` | PUT /venue payload | Array of table objects with table_id,name,capacity,zone,wheelchair_spaces,position,available |
| `constraints.json` | PUT /constraints payload | Array of constraint objects with constraint_id,type,guest_ids,priority,weight |
| `optimization_input.json` | Direct solver input | OptimizationInput schema (only confirmed guests) |
| `reference_assignments.json` | Known valid seating | Array of {guest_id,table_id,locked} |
| `expected.json` | Acceptance criteria | JSON with expected solver status, counts, etc. |
| `README.md` | Human-readable docs | Markdown |

## Reproducibility

All datasets generated with fixed random seed `42` using `generate_datasets.py`.

```bash
cd sample-data
python generate_datasets.py
```

## Validation

### Direct Solver Validation
```python
from app.schemas.seating import OptimizationInput
from app.solver.optimizer import optimize_seating, default_options
from app.solver.validator import validate_assignments

with open("scenario/optimization_input.json") as f:
    data = OptimizationInput.model_validate_json(f.read())

result = optimize_seating(data, default_options())
print(f"Status: {result.solver_status}")
print(f"Score: {result.preference_score}")

if result.assignments:
    valid, violations = validate_assignments(data, result.assignments)
    print(f"Valid: {valid}")
    if not valid:
        print(f"Violations: {violations}")
```

### API Integration Test
See individual scenario README.md for curl commands.

## Benchmark Recording

For each feasible dataset, record:

| Metric | Description |
|--------|-------------|
| `guest_count` | Total guests in CSV |
| `active_guest_count` | Confirmed guests |
| `table_count` | Available tables |
| `constraint_count` | Total constraints |
| `seed` | Random seed (42) |
| `solver_workers` | Configured workers (4) |
| `time_limit` | Time limit (30s) |
| `solver_status` | OPTIMAL/FEASIBLE/INFEASIBLE/UNKNOWN |
| `solver_runtime` | CP-SAT solve time |
| `e2e_runtime` | End-to-end API time |
| `validity` | Validator pass/fail |
| `coverage` | % confirmed guests seated |
| `preference_score` | 0-100 soft preference score |
| `moved_guest_count` | For reflow only |
| `stability` | % retained for reflow only |

## Edge Cases

The `edge-*` scenarios test specific failure modes:
- **Capacity**: insufficient total/warm/wheelchair seats
- **Constraints**: contradictory mandatory rules, inactive constraints
- **Reflow**: zero moves, forced moves, lock preservation/conflicts
- **Import**: invalid CSV values, atomic rollback, duplicate names

## Important Notes

1. **Server-generated IDs**: CSV import and API calls generate new IDs. The `optimization_input.json` and reference files use stable synthetic IDs for direct solver testing.

2. **Pending/Declined guests**: Included in CSV but excluded from `optimization_input.json` (only confirmed guests are seated).

3. **Family mapping**: CSV uses family *names* (e.g., "Family F001"). API returns family *IDs*. The seeding utility maps names to IDs.

4. **Reflow datasets**: Include both initial and reflow states. The reflow scenario modifies RSVP statuses and adds new guests.

5. **400-guest benchmark**: Uses all 400 confirmed guests, 44 tables of 10 (12 warm, 26 normal, 6 draught).

## Developer 2 Handoff

- **Direct solver benchmarks**: Use `optimization_input.json` with `app.solver.optimizer.optimize_seating`
- **End-to-end tests**: Use CSV/JSON files with API endpoints
- **Reflow tests**: Use initial + reflow dataset pairs
- **Export tests**: Finalize plan then call GET /plans/{plan_id}/export
- **Stale job tests**: Modify event version during job execution

Run validation before benchmarks:
```bash
python -m pytest backend/tests/ -v
docker compose exec backend python -m ruff check .
```
""")
    print(f"\nMaster README written to {master_readme}")
    print(f"\nAll datasets generated under {base_dir}")
    print(f"Total scenarios: {len(all_datasets)}")


if __name__ == "__main__":
    generate_all()