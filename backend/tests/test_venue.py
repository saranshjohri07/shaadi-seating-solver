from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.database import engine, init_db
from app.main import app
from app.models.wedding import VenueTable, WeddingEvent


def _create_event(client: TestClient, name: str = "Test Wedding") -> str:
    response = client.post("/api/events", json={"name": name})
    assert response.status_code == 201
    return response.json()["event_id"]


def _get_venue(client: TestClient, event_id: str) -> list[dict]:
    response = client.get(f"/api/events/{event_id}/venue")
    assert response.status_code == 200
    return response.json()


def _put_venue(client: TestClient, event_id: str, tables: list[dict]) -> list[dict]:
    response = client.put(f"/api/events/{event_id}/venue", json=tables)
    assert response.status_code == 200
    return response.json()


# ============ GET /venue Tests ============

def test_get_venue_empty():
    """Empty venue returns empty list."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        venue = _get_venue(client, event_id)
        assert venue == []


def test_get_venue_not_found():
    """GET venue for nonexistent event returns 404."""
    init_db()
    with TestClient(app) as client:
        response = client.get("/api/events/nonexistent/venue")
        assert response.status_code == 404


def test_get_venue_with_tables():
    """GET venue returns all tables with correct fields."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        tables = [
            {
                "name": "Table 1",
                "capacity": 8,
                "zone": "warm",
                "wheelchair_spaces": 1,
                "position": {"x": 1.0, "y": 2.0},
                "available": True,
            },
            {
                "name": "Table 2",
                "capacity": 6,
                "zone": "normal",
                "wheelchair_spaces": 0,
                "position": {"x": 3.0, "y": 4.0},
                "available": False,
            },
        ]
        _put_venue(client, event_id, tables)

        venue = _get_venue(client, event_id)
        assert len(venue) == 2

        # Check all fields present
        for table in venue:
            assert "table_id" in table
            assert "event_id" in table
            assert table["event_id"] == event_id
            assert "name" in table
            assert "capacity" in table
            assert "zone" in table
            assert "wheelchair_spaces" in table
            assert "position" in table
            assert "available" in table


# ============ PUT /venue Tests ============

def test_put_venue_creates_tables():
    """PUT venue creates new tables with generated IDs."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        tables = [
            {"name": "Table 1", "capacity": 8},
            {"name": "Table 2", "capacity": 6, "zone": "warm"},
        ]
        result = _put_venue(client, event_id, tables)

        assert len(result) == 2
        for table in result:
            assert "table_id" in table
            assert table["table_id"] is not None
            assert len(table["table_id"]) > 0


def test_put_venue_preserves_provided_table_ids():
    """PUT venue preserves client-provided table_ids for new tables."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        tables = [
            {"table_id": "custom-id-1", "name": "Table 1", "capacity": 8},
            {"table_id": "custom-id-2", "name": "Table 2", "capacity": 6},
        ]
        result = _put_venue(client, event_id, tables)

        assert len(result) == 2
        table_ids = {t["table_id"] for t in result}
        assert table_ids == {"custom-id-1", "custom-id-2"}


def test_put_venue_preserves_existing_table_ids():
    """PUT venue preserves existing table IDs when supplied."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        # Initial tables
        tables1 = [
            {"name": "Table 1", "capacity": 8},
            {"name": "Table 2", "capacity": 6},
        ]
        result1 = _put_venue(client, event_id, tables1)
        table_id_1 = result1[0]["table_id"]
        table_id_2 = result1[1]["table_id"]

        # Update with same IDs
        tables2 = [
            {"table_id": table_id_1, "name": "Table 1 Updated", "capacity": 10},
            {"table_id": table_id_2, "name": "Table 2", "capacity": 6},
        ]
        result2 = _put_venue(client, event_id, tables2)

        assert len(result2) == 2
        returned_ids = {t["table_id"] for t in result2}
        assert returned_ids == {table_id_1, table_id_2}
        # Check name was updated
        updated_table = next(t for t in result2 if t["table_id"] == table_id_1)
        assert updated_table["name"] == "Table 1 Updated"


def test_put_venue_removes_omitted_tables():
    """PUT venue removes tables not present in the new list."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        # Create 3 tables
        tables1 = [
            {"name": "Table 1", "capacity": 8},
            {"name": "Table 2", "capacity": 6},
            {"name": "Table 3", "capacity": 4},
        ]
        _put_venue(client, event_id, tables1)
        venue1 = _get_venue(client, event_id)
        assert len(venue1) == 3

        # Replace with 2 tables (omit Table 3)
        tables2 = [
            {"name": "Table 1", "capacity": 8},
            {"name": "Table 2", "capacity": 6},
        ]
        _put_venue(client, event_id, tables2)
        venue2 = _get_venue(client, event_id)
        assert len(venue2) == 2


def test_put_venue_empty_venue_allowed():
    """PUT venue with empty list is allowed (feasibility is Dev 2's concern)."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        # Create some tables first
        tables = [{"name": "Table 1", "capacity": 8}]
        _put_venue(client, event_id, tables)

        # Replace with empty venue
        result = _put_venue(client, event_id, [])
        assert result == []


def test_put_venue_validates_positive_capacity():
    """PUT venue rejects zero or negative capacity."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        tables = [{"name": "Table 1", "capacity": 0}]
        response = client.put(f"/api/events/{event_id}/venue", json=tables)
        assert response.status_code == 422

        tables = [{"name": "Table 1", "capacity": -5}]
        response = client.put(f"/api/events/{event_id}/venue", json=tables)
        assert response.status_code == 422


def test_put_venue_validates_wheelchair_spaces_within_capacity():
    """PUT venue rejects wheelchair_spaces > capacity."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        tables = [{"name": "Table 1", "capacity": 4, "wheelchair_spaces": 5}]
        response = client.put(f"/api/events/{event_id}/venue", json=tables)
        assert response.status_code == 422


def test_put_venue_validates_negative_wheelchair_spaces():
    """PUT venue rejects negative wheelchair_spaces."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        tables = [{"name": "Table 1", "capacity": 8, "wheelchair_spaces": -1}]
        response = client.put(f"/api/events/{event_id}/venue", json=tables)
        assert response.status_code == 422


def test_put_venue_validates_finite_coordinates():
    """PUT venue rejects non-finite position coordinates."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        # Use JSON-compatible "Infinity" string - backend should reject non-finite values
        tables = [{"name": "Table 1", "capacity": 8, "position": {"x": "Infinity", "y": 0}}]
        response = client.put(f"/api/events/{event_id}/venue", json=tables)
        assert response.status_code == 422

        tables = [{"name": "Table 1", "capacity": 8, "position": {"x": 1, "y": "NaN"}}]
        response = client.put(f"/api/events/{event_id}/venue", json=tables)
        assert response.status_code == 422


def test_put_venue_rejects_duplicate_table_ids_in_request():
    """PUT venue rejects duplicate table_ids within the same request."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        tables = [
            {"table_id": "same-id", "name": "Table 1", "capacity": 8},
            {"table_id": "same-id", "name": "Table 2", "capacity": 6},
        ]
        response = client.put(f"/api/events/{event_id}/venue", json=tables)
        assert response.status_code == 422


def test_put_venue_rejects_cross_event_table_id():
    """PUT venue rejects table_id that belongs to a different event (404)."""
    init_db()
    with TestClient(app) as client:
        event_id_1 = _create_event(client, "Wedding 1")
        event_id_2 = _create_event(client, "Wedding 2")

        # Create table in event 1
        tables1 = [{"table_id": "cross-event-id", "name": "Table 1", "capacity": 8}]
        _put_venue(client, event_id_1, tables1)

        # Try to use same ID in event 2
        tables2 = [{"table_id": "cross-event-id", "name": "Table 2", "capacity": 6}]
        response = client.put(f"/api/events/{event_id_2}/venue", json=tables2)
        assert response.status_code == 404


def test_put_venue_rejects_existing_table_id_for_new_table():
    """PUT venue rejects client-provided ID that already exists in the same event."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        # Create table with specific ID
        tables1 = [{"table_id": "existing-id", "name": "Table 1", "capacity": 8}]
        _put_venue(client, event_id, tables1)

        # Try to create another table with same ID (not updating, but as new)
        # This should fail because the ID already exists and we're not updating it
        tables2 = [
            {"table_id": "existing-id", "name": "Table 1 Updated", "capacity": 8},
            {"table_id": "existing-id", "name": "Table 2", "capacity": 6},  # duplicate in request
        ]
        response = client.put(f"/api/events/{event_id}/venue", json=tables2)
        assert response.status_code == 422


def test_put_venue_event_not_found():
    """PUT venue for nonexistent event returns 404."""
    init_db()
    with TestClient(app) as client:
        tables = [{"name": "Table 1", "capacity": 8}]
        response = client.put("/api/events/nonexistent/venue", json=tables)
        assert response.status_code == 404


def test_put_venue_validates_zone_enum():
    """PUT venue accepts valid zone values."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        for zone in ["warm", "normal", "draught"]:
            tables = [{"name": f"Table {zone}", "capacity": 8, "zone": zone}]
            result = _put_venue(client, event_id, tables)
            assert result[0]["zone"] == zone


# ============ Transaction Rollback Tests ============

def test_put_venue_rollback_on_validation_failure():
    """PUT venue rolls back on validation failure; original tables preserved."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        # Create initial tables
        tables1 = [{"name": "Table 1", "capacity": 8}]
        _put_venue(client, event_id, tables1)

        # Attempt invalid replacement (zero capacity)
        tables2 = [{"name": "Table 1", "capacity": 0}, {"name": "Table 2", "capacity": 6}]
        response = client.put(f"/api/events/{event_id}/venue", json=tables2)
        assert response.status_code == 422

        # Original table should still exist
        venue = _get_venue(client, event_id)
        assert len(venue) == 1
        assert venue[0]["name"] == "Table 1"
        assert venue[0]["capacity"] == 8


# ============ Version Bump Tests ============

def test_put_venue_version_bump_on_table_added():
    """Adding a table increments event version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        # Initial venue
        _put_venue(client, event_id, [{"name": "Table 1", "capacity": 8}])

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        # Add a table
        _put_venue(client, event_id, [
            {"name": "Table 1", "capacity": 8},
            {"name": "Table 2", "capacity": 6},
        ])

        event_resp = client.get(f"/api/events/{event_id}")
        assert event_resp.json()["version"] == initial_version + 1


def test_put_venue_version_bump_on_table_removed():
    """Removing a table increments event version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        # Initial venue with 2 tables
        _put_venue(client, event_id, [
            {"name": "Table 1", "capacity": 8},
            {"name": "Table 2", "capacity": 6},
        ])

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        # Remove a table
        _put_venue(client, event_id, [{"name": "Table 1", "capacity": 8}])

        event_resp = client.get(f"/api/events/{event_id}")
        assert event_resp.json()["version"] == initial_version + 1


def test_put_venue_version_bump_on_capacity_change():
    """Changing table capacity increments event version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        _put_venue(client, event_id, [{"name": "Table 1", "capacity": 8}])

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        # Change capacity
        _put_venue(client, event_id, [{"name": "Table 1", "capacity": 10}])

        event_resp = client.get(f"/api/events/{event_id}")
        assert event_resp.json()["version"] == initial_version + 1


def test_put_venue_version_bump_on_zone_change():
    """Changing table zone increments event version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        _put_venue(client, event_id, [{"name": "Table 1", "capacity": 8, "zone": "normal"}])

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        # Change zone
        _put_venue(client, event_id, [{"name": "Table 1", "capacity": 8, "zone": "warm"}])

        event_resp = client.get(f"/api/events/{event_id}")
        assert event_resp.json()["version"] == initial_version + 1


def test_put_venue_version_bump_on_wheelchair_change():
    """Changing wheelchair_spaces increments event version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        _put_venue(client, event_id, [{"name": "Table 1", "capacity": 8, "wheelchair_spaces": 0}])

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        # Change wheelchair spaces
        _put_venue(client, event_id, [{"name": "Table 1", "capacity": 8, "wheelchair_spaces": 1}])

        event_resp = client.get(f"/api/events/{event_id}")
        assert event_resp.json()["version"] == initial_version + 1


def test_put_venue_version_bump_on_availability_change():
    """Changing table availability increments event version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        _put_venue(client, event_id, [{"name": "Table 1", "capacity": 8, "available": True}])

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        # Change availability
        _put_venue(client, event_id, [{"name": "Table 1", "capacity": 8, "available": False}])

        event_resp = client.get(f"/api/events/{event_id}")
        assert event_resp.json()["version"] == initial_version + 1


def test_put_venue_no_version_bump_on_unchanged_replacement():
    """Identical venue replacement does not increment version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        tables = [{"name": "Table 1", "capacity": 8, "zone": "warm", "wheelchair_spaces": 1}]
        result = _put_venue(client, event_id, tables)
        table_id = result[0]["table_id"]

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        # Replace with identical data including the same table_id
        tables_with_id = [{"table_id": table_id, "name": "Table 1", "capacity": 8, "zone": "warm", "wheelchair_spaces": 1}]
        _put_venue(client, event_id, tables_with_id)

        event_resp = client.get(f"/api/events/{event_id}")
        assert event_resp.json()["version"] == initial_version


def test_put_venue_no_version_bump_on_name_change_only():
    """Changing only table name (display metadata) does not increment version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        result = _put_venue(client, event_id, [{"name": "Table 1", "capacity": 8}])
        table_id = result[0]["table_id"]

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        # Change only name, preserving table_id
        _put_venue(client, event_id, [{"table_id": table_id, "name": "Table 1 Renamed", "capacity": 8}])

        event_resp = client.get(f"/api/events/{event_id}")
        # Name is display-only metadata, not seating-relevant
        assert event_resp.json()["version"] == initial_version


def test_put_venue_no_version_bump_on_position_change_only():
    """Changing only table position (display metadata) does not increment version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        result = _put_venue(client, event_id, [{"name": "Table 1", "capacity": 8, "position": {"x": 0, "y": 0}}])
        table_id = result[0]["table_id"]

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        # Change only position, preserving table_id
        _put_venue(client, event_id, [{"table_id": table_id, "name": "Table 1", "capacity": 8, "position": {"x": 5, "y": 10}}])

        event_resp = client.get(f"/api/events/{event_id}")
        # Position is display-only metadata, not seating-relevant
        assert event_resp.json()["version"] == initial_version


def test_put_venue_replaces_table_with_different_id_increments_version():
    """Replacing an existing table with a new table of identical capacity but different generated ID increments version and removes old table."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        # Create initial table
        result1 = _put_venue(client, event_id, [{"name": "Table 1", "capacity": 8}])
        old_table_id = result1[0]["table_id"]

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        # Replace with new table (no table_id provided = new generated ID) but same capacity
        result2 = _put_venue(client, event_id, [{"name": "Table 1 New", "capacity": 8}])
        new_table_id = result2[0]["table_id"]

        # Version should increment (table replaced, even though capacity same)
        event_resp = client.get(f"/api/events/{event_id}")
        assert event_resp.json()["version"] == initial_version + 1

        # Old table should be removed, new table should exist
        assert new_table_id != old_table_id
        venue = _get_venue(client, event_id)
        assert len(venue) == 1
        assert venue[0]["table_id"] == new_table_id
        assert venue[0]["name"] == "Table 1 New"


def test_put_venue_confirms_omitted_tables_removed_from_current_venue():
    """Omitted tables are actually removed from current venue; historical plans preserved."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        # Create 3 tables
        tables1 = [
            {"name": "Table 1", "capacity": 8},
            {"name": "Table 2", "capacity": 6},
            {"name": "Table 3", "capacity": 4},
        ]
        _put_venue(client, event_id, tables1)
        venue1 = _get_venue(client, event_id)

        # Map names to table_ids for the tables we want to keep
        table_id_map = {t["name"]: t["table_id"] for t in venue1}
        table_ids_before = set(table_id_map.values())
        assert len(table_ids_before) == 3

        # Replace with only 2 tables (omit Table 3), preserving table_ids for Table 1 and Table 2
        tables2 = [
            {"table_id": table_id_map["Table 1"], "name": "Table 1", "capacity": 8},
            {"table_id": table_id_map["Table 2"], "name": "Table 2", "capacity": 6},
        ]
        _put_venue(client, event_id, tables2)
        venue2 = _get_venue(client, event_id)
        table_ids_after = {t["table_id"] for t in venue2}
        assert len(table_ids_after) == 2

        # The omitted table (Table 3) should no longer be in current venue
        omitted_ids = table_ids_before - table_ids_after
        assert len(omitted_ids) == 1
        omitted_id = omitted_ids.pop()

        # Verify omitted table is not in current venue
        for table in venue2:
            assert table["table_id"] != omitted_id

        # Verify the two remaining tables have their original IDs preserved
        assert table_ids_after == {table_id_map["Table 1"], table_id_map["Table 2"]}

        # Verify the two remaining tables are still there with correct names
        remaining_names = {t["name"] for t in venue2}
        assert remaining_names == {"Table 1", "Table 2"}


# ============ Event Isolation Tests ============

def test_venue_event_isolation():
    """Venue tables are isolated per event."""
    init_db()
    with TestClient(app) as client:
        event_id_1 = _create_event(client, "Wedding 1")
        event_id_2 = _create_event(client, "Wedding 2")

        _put_venue(client, event_id_1, [{"name": "Table 1", "capacity": 8}])
        _put_venue(client, event_id_2, [{"name": "Table 2", "capacity": 6}])

        venue1 = _get_venue(client, event_id_1)
        venue2 = _get_venue(client, event_id_2)

        assert len(venue1) == 1
        assert len(venue2) == 1
        assert venue1[0]["name"] == "Table 1"
        assert venue2[0]["name"] == "Table 2"