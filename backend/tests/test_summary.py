from fastapi.testclient import TestClient

from app.core.database import init_db
from app.main import app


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


def _create_venue_table(
    client: TestClient,
    event_id: str,
    name: str = "Table 1",
    capacity: int = 8,
    zone: str = "normal",
    wheelchair_spaces: int = 0,
    available: bool = True,
) -> str:
    payload = {
        "name": name,
        "capacity": capacity,
        "zone": zone,
        "wheelchair_spaces": wheelchair_spaces,
        "available": available,
    }
    response = client.put(f"/api/events/{event_id}/venue", json=[payload])
    assert response.status_code == 200
    return response.json()[0]["table_id"]


# ============ Empty Event Tests ============

def test_summary_empty_event():
    """Empty event returns zero counts."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        response = client.get(f"/api/events/{event_id}/summary")
        assert response.status_code == 200
        data = response.json()
        assert data["event_id"] == event_id
        assert data["version"] == 1
        assert data["total_guests"] == 0
        assert data["confirmed_guests"] == 0
        assert data["pending_guests"] == 0
        assert data["declined_guests"] == 0
        assert data["table_count"] == 0
        assert data["available_seats"] == 0
        assert data["warm_seats"] == 0
        assert data["wheelchair_spaces"] == 0


def test_summary_event_not_found():
    """Summary for nonexistent event returns 404."""
    init_db()
    with TestClient(app) as client:
        response = client.get("/api/events/nonexistent/summary")
        assert response.status_code == 404


# ============ Guest Count Tests ============

def test_summary_guest_counts():
    """Summary correctly counts guests by RSVP status."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        _create_guest(client, event_id, "Guest 1", rsvp_status="confirmed")
        _create_guest(client, event_id, "Guest 2", rsvp_status="confirmed")
        _create_guest(client, event_id, "Guest 3", rsvp_status="pending")
        _create_guest(client, event_id, "Guest 4", rsvp_status="declined")
        _create_guest(client, event_id, "Guest 5", rsvp_status="declined")
        _create_guest(client, event_id, "Guest 6", rsvp_status="declined")

        response = client.get(f"/api/events/{event_id}/summary")
        assert response.status_code == 200
        data = response.json()
        assert data["total_guests"] == 6
        assert data["confirmed_guests"] == 2
        assert data["pending_guests"] == 1
        assert data["declined_guests"] == 3


def test_summary_rsvp_changes_reflected():
    """Summary reflects RSVP changes."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id = _create_guest(client, event_id, "Guest", rsvp_status="pending")

        # Initial summary
        response = client.get(f"/api/events/{event_id}/summary")
        data = response.json()
        assert data["pending_guests"] == 1
        assert data["confirmed_guests"] == 0

        # Change RSVP
        client.patch(f"/api/events/{event_id}/guests/{guest_id}", json={"rsvp_status": "confirmed"})

        # Updated summary
        response = client.get(f"/api/events/{event_id}/summary")
        data = response.json()
        assert data["pending_guests"] == 0
        assert data["confirmed_guests"] == 1


# ============ Venue Capacity Tests ============

def test_summary_table_count():
    """Summary counts all configured tables."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        tables = [
            {"name": "Table 1", "capacity": 8},
            {"name": "Table 2", "capacity": 6},
            {"name": "Table 3", "capacity": 4},
        ]
        client.put(f"/api/events/{event_id}/venue", json=tables)

        response = client.get(f"/api/events/{event_id}/summary")
        assert response.status_code == 200
        data = response.json()
        assert data["table_count"] == 3


def test_summary_available_seats_only_available_tables():
    """Available seats only counts available tables."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        tables = [
            {"name": "Table 1", "capacity": 8, "available": True},
            {"name": "Table 2", "capacity": 6, "available": True},
            {"name": "Table 3", "capacity": 4, "available": False},  # Unavailable
        ]
        client.put(f"/api/events/{event_id}/venue", json=tables)

        response = client.get(f"/api/events/{event_id}/summary")
        assert response.status_code == 200
        data = response.json()
        # Only Table 1 and Table 2 are available
        assert data["available_seats"] == 14
        assert data["table_count"] == 3  # Total tables still 3


def test_summary_warm_seats_only_warm_zone():
    """Warm seats only counts available tables in warm zone."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        tables = [
            {"name": "Warm Table 1", "capacity": 8, "zone": "warm", "available": True},
            {"name": "Warm Table 2", "capacity": 6, "zone": "warm", "available": True},
            {"name": "Normal Table", "capacity": 4, "zone": "normal", "available": True},
            {"name": "Draught Table", "capacity": 2, "zone": "draught", "available": True},
            {"name": "Unavailable Warm", "capacity": 10, "zone": "warm", "available": False},
        ]
        client.put(f"/api/events/{event_id}/venue", json=tables)

        response = client.get(f"/api/events/{event_id}/summary")
        assert response.status_code == 200
        data = response.json()
        # Only Warm Table 1 and 2 (available + warm zone)
        assert data["warm_seats"] == 14
        assert data["available_seats"] == 20  # 8+6+4+2 (excludes unavailable)


def test_summary_wheelchair_spaces_only_available():
    """Wheelchair spaces only counts available tables."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        tables = [
            {"name": "Table 1", "capacity": 8, "wheelchair_spaces": 2, "available": True},
            {"name": "Table 2", "capacity": 6, "wheelchair_spaces": 1, "available": True},
            {"name": "Table 3", "capacity": 4, "wheelchair_spaces": 1, "available": False},
        ]
        client.put(f"/api/events/{event_id}/venue", json=tables)

        response = client.get(f"/api/events/{event_id}/summary")
        assert response.status_code == 200
        data = response.json()
        # Only available tables' wheelchair spaces
        assert data["wheelchair_spaces"] == 3


# ============ Event Isolation Tests ============

def test_summary_event_isolation():
    """Summary is isolated per event."""
    init_db()
    with TestClient(app) as client:
        event_id_1 = _create_event(client, "Wedding 1")
        event_id_2 = _create_event(client, "Wedding 2")

        _create_guest(client, event_id_1, "Guest 1", rsvp_status="confirmed")
        _create_guest(client, event_id_2, "Guest 2", rsvp_status="pending")
        _create_guest(client, event_id_2, "Guest 3", rsvp_status="declined")

        # Venue tables for event 1
        tables1 = [{"name": "Table 1", "capacity": 8}]
        client.put(f"/api/events/{event_id_1}/venue", json=tables1)

        # Venue tables for event 2
        tables2 = [
            {"name": "Table 2", "capacity": 6},
            {"name": "Table 3", "capacity": 4},
        ]
        client.put(f"/api/events/{event_id_2}/venue", json=tables2)

        # Summary for event 1
        response = client.get(f"/api/events/{event_id_1}/summary")
        data1 = response.json()
        assert data1["total_guests"] == 1
        assert data1["confirmed_guests"] == 1
        assert data1["table_count"] == 1
        assert data1["available_seats"] == 8

        # Summary for event 2
        response = client.get(f"/api/events/{event_id_2}/summary")
        data2 = response.json()
        assert data2["total_guests"] == 2
        assert data2["pending_guests"] == 1
        assert data2["declined_guests"] == 1
        assert data2["table_count"] == 2
        assert data2["available_seats"] == 10


# ============ Read-Only Behavior Tests ============

def test_summary_no_version_increment():
    """Summary endpoint does not increment event version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        # Get initial version
        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        # Call summary multiple times
        client.get(f"/api/events/{event_id}/summary")
        client.get(f"/api/events/{event_id}/summary")
        client.get(f"/api/events/{event_id}/summary")

        # Version should not change
        event_resp = client.get(f"/api/events/{event_id}")
        assert event_resp.json()["version"] == initial_version


def test_summary_version_reflects_current_event_version():
    """Summary returns the current event version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        # Bump version by creating a guest
        _create_guest(client, event_id, "Guest 1")

        event_resp = client.get(f"/api/events/{event_id}")
        current_version = event_resp.json()["version"]

        response = client.get(f"/api/events/{event_id}/summary")
        data = response.json()
        assert data["version"] == current_version