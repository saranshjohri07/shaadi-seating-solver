from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.database import engine, init_db
from app.main import app
from app.models.wedding import WeddingEvent


def test_create_event():
    init_db()
    with TestClient(app) as client:
        response = client.post(
            "/api/events",
            json={"name": "Test Wedding", "wedding_date": "2026-12-25", "expected_guests": 100},
        )
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Test Wedding"
        assert data["wedding_date"] == "2026-12-25"
        assert data["expected_guests"] == 100
        assert data["status"] == "draft"
        assert data["version"] == 1
        assert "event_id" in data


def test_create_event_minimal():
    init_db()
    with TestClient(app) as client:
        response = client.post("/api/events", json={"name": "Minimal Wedding"})
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Minimal Wedding"
        assert data["wedding_date"] is None
        assert data["expected_guests"] == 0
        assert data["version"] == 1


def test_create_event_invalid_empty_name():
    init_db()
    with TestClient(app) as client:
        response = client.post("/api/events", json={"name": "   "})
        assert response.status_code == 422


def test_create_event_invalid_negative_guests():
    init_db()
    with TestClient(app) as client:
        response = client.post("/api/events", json={"name": "Test", "expected_guests": -5})
        assert response.status_code == 422


def test_list_events():
    init_db()
    with TestClient(app) as client:
        client.post("/api/events", json={"name": "Wedding 1"})
        client.post("/api/events", json={"name": "Wedding 2"})

        response = client.get("/api/events")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2
        names = {e["name"] for e in data}
        assert names == {"Wedding 1", "Wedding 2"}


def test_get_event():
    init_db()
    with TestClient(app) as client:
        create_resp = client.post("/api/events", json={"name": "Single Wedding"})
        event_id = create_resp.json()["event_id"]

        response = client.get(f"/api/events/{event_id}")
        assert response.status_code == 200
        assert response.json()["name"] == "Single Wedding"


def test_get_event_not_found():
    init_db()
    with TestClient(app) as client:
        response = client.get("/api/events/nonexistent-id")
        assert response.status_code == 404


def test_update_event_partial_name():
    init_db()
    with TestClient(app) as client:
        create_resp = client.post("/api/events", json={"name": "Original Name"})
        event_id = create_resp.json()["event_id"]

        response = client.patch(f"/api/events/{event_id}", json={"name": "Updated Name"})
        assert response.status_code == 200
        assert response.json()["name"] == "Updated Name"
        assert response.json()["version"] == 1


def test_update_event_partial_date():
    init_db()
    with TestClient(app) as client:
        create_resp = client.post("/api/events", json={"name": "Test Wedding"})
        event_id = create_resp.json()["event_id"]

        response = client.patch(f"/api/events/{event_id}", json={"wedding_date": "2027-01-01"})
        assert response.status_code == 200
        assert response.json()["wedding_date"] == "2027-01-01"


def test_update_event_partial_expected_guests():
    init_db()
    with TestClient(app) as client:
        create_resp = client.post("/api/events", json={"name": "Test", "expected_guests": 50})
        event_id = create_resp.json()["event_id"]

        response = client.patch(f"/api/events/{event_id}", json={"expected_guests": 75})
        assert response.status_code == 200
        assert response.json()["expected_guests"] == 75


def test_update_event_omit_field_preserves_value():
    init_db()
    with TestClient(app) as client:
        create_resp = client.post(
            "/api/events", json={"name": "Test", "wedding_date": "2026-12-25", "expected_guests": 100}
        )
        event_id = create_resp.json()["event_id"]

        response = client.patch(f"/api/events/{event_id}", json={"name": "New Name"})
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "New Name"
        assert data["wedding_date"] == "2026-12-25"
        assert data["expected_guests"] == 100


def test_update_event_null_wedding_date():
    init_db()
    with TestClient(app) as client:
        create_resp = client.post(
            "/api/events", json={"name": "Test", "wedding_date": "2026-12-25"}
        )
        event_id = create_resp.json()["event_id"]

        response = client.patch(f"/api/events/{event_id}", json={"wedding_date": None})
        assert response.status_code == 200
        assert response.json()["wedding_date"] is None


def test_update_event_invalid_whitespace_name():
    init_db()
    with TestClient(app) as client:
        create_resp = client.post("/api/events", json={"name": "Valid"})
        event_id = create_resp.json()["event_id"]

        response = client.patch(f"/api/events/{event_id}", json={"name": "   "})
        assert response.status_code == 422


def test_update_event_invalid_negative_guests():
    init_db()
    with TestClient(app) as client:
        create_resp = client.post("/api/events", json={"name": "Test", "expected_guests": 50})
        event_id = create_resp.json()["event_id"]

        response = client.patch(f"/api/events/{event_id}", json={"expected_guests": -10})
        assert response.status_code == 422


def test_update_event_not_found():
    init_db()
    with TestClient(app) as client:
        response = client.patch("/api/events/nonexistent", json={"name": "New Name"})
        assert response.status_code == 404


def test_version_defaults_to_one():
    init_db()
    with engine.connect() as conn:
        conn.execute(text("INSERT INTO events (event_id, name, version) VALUES ('e1', 'Test', 1)"))
        conn.commit()

    with TestClient(app) as client:
        response = client.get("/api/events/e1")
        assert response.status_code == 200
        assert response.json()["version"] == 1