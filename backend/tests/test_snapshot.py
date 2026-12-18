from fastapi.testclient import TestClient

from app.core.database import init_db
from app.main import app
from app.schemas.seating import OptimizationMode


def _create_event(client: TestClient, name: str = "Test Wedding") -> str:
    response = client.post("/api/events", json={"name": name})
    assert response.status_code == 201
    return response.json()["event_id"]


def _create_family(client: TestClient, event_id: str, name: str = "Sharma Family") -> str:
    response = client.post(f"/api/events/{event_id}/families", json={"name": name})
    assert response.status_code == 201
    return response.json()["family_group_id"]


def _create_guest(
    client: TestClient,
    event_id: str,
    name: str = "Test Guest",
    family_group_id: str | None = None,
    rsvp_status: str = "pending",
) -> str:
    payload = {"name": name, "rsvp_status": rsvp_status}
    if family_group_id:
        payload["family_group_id"] = family_group_id
    response = client.post(f"/api/events/{event_id}/guests", json=payload)
    assert response.status_code == 201
    return response.json()["guest_id"]


def _get_venue(client: TestClient, event_id: str) -> list[dict]:
    response = client.get(f"/api/events/{event_id}/venue")
    assert response.status_code == 200
    return response.json()


def _put_venue(client: TestClient, event_id: str, tables: list[dict]) -> list[dict]:
    response = client.put(f"/api/events/{event_id}/venue", json=tables)
    assert response.status_code == 200
    return response.json()


def _create_venue_table(
    client: TestClient,
    event_id: str,
    name: str = "Table 1",
    capacity: int = 8,
    zone: str = "normal",
    wheelchair_spaces: int = 0,
    available: bool = True,
) -> str:
    """Add a table to the venue using full-replacement PUT."""
    tables = _get_venue(client, event_id)
    tables.append({
        "name": name,
        "capacity": capacity,
        "zone": zone,
        "wheelchair_spaces": wheelchair_spaces,
        "available": available,
    })
    _put_venue(client, event_id, tables)
    # Return the ID of the newly added table (last one)
    new_tables = _get_venue(client, event_id)
    return new_tables[-1]["table_id"]


def _get_constraints(client: TestClient, event_id: str) -> list[dict]:
    response = client.get(f"/api/events/{event_id}/constraints")
    assert response.status_code == 200
    return response.json()


def _put_constraints(client: TestClient, event_id: str, constraints: list[dict]) -> list[dict]:
    response = client.put(f"/api/events/{event_id}/constraints", json=constraints)
    assert response.status_code == 200
    return response.json()


def _create_constraint(
    client: TestClient,
    event_id: str,
    constraint_type: str,
    guest_ids: list[str],
    priority: str = "mandatory",
    weight: int = 1,
) -> str:
    """Add a constraint using full-replacement PUT."""
    constraints = _get_constraints(client, event_id)
    constraints.append({
        "type": constraint_type,
        "guest_ids": guest_ids,
        "priority": priority,
        "weight": weight,
    })
    _put_constraints(client, event_id, constraints)
    new_constraints = _get_constraints(client, event_id)
    return new_constraints[-1]["constraint_id"]


def _get_event_version(client: TestClient, event_id: str) -> int:
    response = client.get(f"/api/events/{event_id}")
    assert response.status_code == 200
    return response.json()["version"]


def _fresh_snapshot(db_factory, event_id: str):
    """Create a fresh session and get snapshot to avoid stale data."""
    db = db_factory()
    try:
        from app.repositories.wedding_repository import get_optimization_input
        snapshot = get_optimization_input(db, event_id)
        db.expunge_all()  # Detach all objects
        return snapshot
    finally:
        db.close()


# ============ Snapshot Consistency Tests ============

def test_snapshot_empty_event():
    """Snapshot of empty event returns empty lists."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        from app.core.database import SessionLocal
        snapshot = _fresh_snapshot(SessionLocal, event_id)

        assert snapshot is not None
        assert snapshot["event"].event_id == event_id
        assert snapshot["event"].version == 1
        assert snapshot["guests"] == []
        assert snapshot["tables"] == []
        assert snapshot["constraints"] == []


def test_snapshot_with_guests():
    """Snapshot includes all guests with their data."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        family_id = _create_family(client, event_id, "Sharma")
        _create_guest(client, event_id, "John", family_id, "confirmed")
        _create_guest(client, event_id, "Jane", rsvp_status="pending")

        from app.core.database import SessionLocal
        snapshot = _fresh_snapshot(SessionLocal, event_id)

        assert snapshot is not None
        assert len(snapshot["guests"]) == 2
        guest_names = {g.name for g in snapshot["guests"]}
        assert guest_names == {"John", "Jane"}

        # Check RSVP statuses preserved
        guest_by_name = {g.name: g for g in snapshot["guests"]}
        assert guest_by_name["John"].rsvp_status == "confirmed"
        assert guest_by_name["Jane"].rsvp_status == "pending"

        # Check family mapping
        assert guest_by_name["John"].family_group_id == family_id
        assert guest_by_name["Jane"].family_group_id is None


def test_snapshot_with_venue_tables():
    """Snapshot includes all venue tables with their properties."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        _create_venue_table(client, event_id, "Table 1", 8, "warm", 1, True)
        _create_venue_table(client, event_id, "Table 2", 6, "normal", 0, False)

        from app.core.database import SessionLocal
        snapshot = _fresh_snapshot(SessionLocal, event_id)

        assert snapshot is not None
        assert len(snapshot["tables"]) == 2

        table_names = {t.name for t in snapshot["tables"]}
        assert table_names == {"Table 1", "Table 2"}

        table_by_name = {t.name: t for t in snapshot["tables"]}
        assert table_by_name["Table 1"].capacity == 8
        assert table_by_name["Table 1"].zone == "warm"
        assert table_by_name["Table 1"].wheelchair_spaces == 1
        assert table_by_name["Table 1"].available is True
        assert table_by_name["Table 2"].capacity == 6
        assert table_by_name["Table 2"].zone == "normal"
        assert table_by_name["Table 2"].wheelchair_spaces == 0
        assert table_by_name["Table 2"].available is False


def test_snapshot_with_constraints():
    """Snapshot includes all constraints."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id_1 = _create_guest(client, event_id, "John")
        guest_id_2 = _create_guest(client, event_id, "Jane")
        guest_id_3 = _create_guest(client, event_id, "Bob")

        _create_constraint(client, event_id, "together", [guest_id_1, guest_id_2])
        _create_constraint(client, event_id, "separate", [guest_id_1, guest_id_3], "preferred", 5)

        from app.core.database import SessionLocal
        snapshot = _fresh_snapshot(SessionLocal, event_id)

        assert snapshot is not None
        assert len(snapshot["constraints"]) == 2

        constraint_types = {c.type for c in snapshot["constraints"]}
        assert constraint_types == {"together", "separate"}

        # Check constraint details
        together_c = next(c for c in snapshot["constraints"] if c.type == "together")
        assert set(together_c.guest_ids) == {guest_id_1, guest_id_2}
        assert together_c.priority == "mandatory"
        assert together_c.weight == 1


def test_snapshot_complete_consistency():
    """Snapshot captures all data consistently in one transaction."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        family_id = _create_family(client, event_id, "Sharma")
        guest_id_1 = _create_guest(client, event_id, "John", family_id, "confirmed")
        guest_id_2 = _create_guest(client, event_id, "Jane", rsvp_status="pending")
        _create_venue_table(client, event_id, "Table 1", 8, "warm", 1)
        _create_constraint(client, event_id, "together", [guest_id_1, guest_id_2])

        from app.core.database import SessionLocal
        snapshot = _fresh_snapshot(SessionLocal, event_id)

        # Version should be 1 (event) + 2 (guests) + 1 (venue) + 1 (constraint) = 5
        assert snapshot["event"].version == 5
        assert len(snapshot["guests"]) == 2
        assert len(snapshot["tables"]) == 1
        assert len(snapshot["constraints"]) == 1

        # Verify data integrity - all references valid
        guest_ids = {g.guest_id for g in snapshot["guests"]}

        for constraint in snapshot["constraints"]:
            for guest_id in constraint.guest_ids:
                assert guest_id in guest_ids


# ============ Event Isolation Tests ============

def test_snapshot_event_isolation():
    """Snapshots are isolated per event."""
    init_db()
    with TestClient(app) as client:
        event_id_1 = _create_event(client, "Wedding 1")
        event_id_2 = _create_event(client, "Wedding 2")

        _create_guest(client, event_id_1, "John", rsvp_status="confirmed")
        _create_guest(client, event_id_2, "Jane", rsvp_status="pending")
        _create_venue_table(client, event_id_1, "Table 1", 8)
        _create_venue_table(client, event_id_2, "Table 2", 6)

        from app.core.database import SessionLocal
        snapshot_1 = _fresh_snapshot(SessionLocal, event_id_1)
        snapshot_2 = _fresh_snapshot(SessionLocal, event_id_2)

        assert snapshot_1 is not None
        assert snapshot_2 is not None

        assert len(snapshot_1["guests"]) == 1
        assert len(snapshot_1["tables"]) == 1
        assert snapshot_1["guests"][0].name == "John"

        assert len(snapshot_2["guests"]) == 1
        assert len(snapshot_2["tables"]) == 1
        assert snapshot_2["guests"][0].name == "Jane"


# ============ Missing/Cross-Event Tests ============

def test_snapshot_missing_event():
    """Snapshot returns None for nonexistent event."""
    init_db()
    from app.core.database import SessionLocal
    snapshot = _fresh_snapshot(SessionLocal, "nonexistent")
    assert snapshot is None


# ============ Service Layer Tests ============

def test_get_optimization_input_service_valid():
    """Service layer returns OptimizationInput for valid event/version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        _create_guest(client, event_id, "John", rsvp_status="confirmed")
        _create_venue_table(client, event_id, "Table 1", 8)

        # Get current version after setup
        version = _get_event_version(client, event_id)

        from app.core.database import SessionLocal
        from app.services.event_service import get_optimization_input_service

        db = SessionLocal()
        try:
            opt_input = get_optimization_input_service(db, event_id, version)
        finally:
            db.close()

        assert opt_input.event_id == event_id
        assert opt_input.event_version == version
        assert opt_input.mode == OptimizationMode.GENERATE
        assert len(opt_input.guests) == 1
        assert len(opt_input.tables) == 1
        assert len(opt_input.constraints) == 0
        assert opt_input.guests[0].name == "John"
        assert opt_input.guests[0].rsvp_status.value == "confirmed"


def test_get_optimization_input_service_version_mismatch():
    """Service rejects stale event version (409)."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        from app.core.database import SessionLocal
        from app.core.exceptions import DomainError
        from app.services.event_service import get_optimization_input_service

        db = SessionLocal()
        try:
            try:
                get_optimization_input_service(db, event_id, 999)
                assert False, "Should have raised DomainError"
            except DomainError as e:
                assert e.status_code == 409
                assert "version mismatch" in e.message.lower()
        finally:
            db.close()


def test_get_optimization_input_service_missing_event():
    """Service returns 404 for missing event."""
    init_db()
    from app.core.database import SessionLocal
    from app.core.exceptions import DomainError
    from app.services.event_service import get_optimization_input_service

    db = SessionLocal()
    try:
        try:
            get_optimization_input_service(db, "nonexistent", 1)
            assert False, "Should have raised DomainError"
        except DomainError as e:
            assert e.status_code == 404
    finally:
        db.close()


# ============ Version Consistency Tests ============

def test_snapshot_version_consistency():
    """Snapshot event version matches current event version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        from app.core.database import SessionLocal
        snapshot = _fresh_snapshot(SessionLocal, event_id)
        assert snapshot["event"].version == 1

        # Bump version by creating a guest
        _create_guest(client, event_id, "John")

        # New snapshot should have version 2
        snapshot = _fresh_snapshot(SessionLocal, event_id)
        assert snapshot["event"].version == 2


def test_snapshot_after_guest_changes():
    """Snapshot reflects latest guest data after changes."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id = _create_guest(client, event_id, "John", rsvp_status="pending")

        from app.core.database import SessionLocal

        # Initial snapshot
        snapshot = _fresh_snapshot(SessionLocal, event_id)
        assert len(snapshot["guests"]) == 1
        assert snapshot["guests"][0].rsvp_status == "pending"

        # Update guest RSVP via API
        client.patch(f"/api/events/{event_id}/guests/{guest_id}", json={"rsvp_status": "confirmed"})

        # New snapshot should reflect change
        snapshot = _fresh_snapshot(SessionLocal, event_id)
        assert len(snapshot["guests"]) == 1
        assert snapshot["guests"][0].rsvp_status == "confirmed"


def test_snapshot_after_venue_changes():
    """Snapshot reflects latest venue data after changes."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        from app.core.database import SessionLocal

        # Initial snapshot - empty venue
        snapshot = _fresh_snapshot(SessionLocal, event_id)
        assert len(snapshot["tables"]) == 0

        # Add tables
        _create_venue_table(client, event_id, "Table 1", 8)
        _create_venue_table(client, event_id, "Table 2", 6)

        # New snapshot should reflect tables
        snapshot = _fresh_snapshot(SessionLocal, event_id)
        assert len(snapshot["tables"]) == 2


def test_snapshot_after_constraint_changes():
    """Snapshot reflects latest constraints after changes."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id_1 = _create_guest(client, event_id, "John")
        guest_id_2 = _create_guest(client, event_id, "Jane")

        from app.core.database import SessionLocal

        # Initial snapshot - no constraints
        snapshot = _fresh_snapshot(SessionLocal, event_id)
        assert len(snapshot["constraints"]) == 0

        # Add constraint
        _create_constraint(client, event_id, "together", [guest_id_1, guest_id_2])

        # New snapshot should reflect constraint
        snapshot = _fresh_snapshot(SessionLocal, event_id)
        assert len(snapshot["constraints"]) == 1


# ============ Snapshot Immutability Tests ============

def test_snapshot_immutability():
    """Captured snapshot remains immutable after external changes."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        _create_guest(client, event_id, "John", rsvp_status="confirmed")

        from app.core.database import SessionLocal

        # Capture snapshot
        snapshot = _fresh_snapshot(SessionLocal, event_id)
        original_guest_count = len(snapshot["guests"])
        original_guest_name = snapshot["guests"][0].name

        # Make external changes
        _create_guest(client, event_id, "Jane", rsvp_status="pending")

        # Original snapshot should be unchanged (immutable)
        assert len(snapshot["guests"]) == original_guest_count
        assert snapshot["guests"][0].name == original_guest_name

        # New snapshot should reflect changes
        new_snapshot = _fresh_snapshot(SessionLocal, event_id)
        assert len(new_snapshot["guests"]) == 2


def test_snapshot_transaction_consistency():
    """All snapshot components read from same consistent transaction state."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        _create_guest(client, event_id, "John", rsvp_status="confirmed")
        _create_venue_table(client, event_id, "Table 1", 8)
        _create_guest(client, event_id, "Jane", rsvp_status="pending")

        from app.core.database import SessionLocal
        snapshot = _fresh_snapshot(SessionLocal, event_id)

        # All components should be from same version
        event_version = snapshot["event"].version
        assert event_version > 1  # Should be 3 (event + 2 guests + venue)

        # All guests, tables, constraints should belong to same event
        for guest in snapshot["guests"]:
            assert guest.event_id == event_id
        for table in snapshot["tables"]:
            assert table.event_id == event_id
        for constraint in snapshot["constraints"]:
            assert constraint.event_id == event_id


def test_snapshot_read_only_no_side_effects():
    """Snapshot read does not modify database or increment version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        _create_guest(client, event_id, "John")

        from app.core.database import SessionLocal

        # Get initial version
        version_before = _get_event_version(client, event_id)

        # Read snapshot multiple times
        for _ in range(3):
            snapshot = _fresh_snapshot(SessionLocal, event_id)
            assert snapshot["event"].version == version_before

        # Version should be unchanged
        version_after = _get_event_version(client, event_id)
        assert version_after == version_before