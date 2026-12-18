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
        # Create events with unique names to avoid interference from other tests
        resp1 = client.post("/api/events", json={"name": "Wedding 1 List Test Unique"})
        resp2 = client.post("/api/events", json={"name": "Wedding 2 List Test Unique"})
        assert resp1.status_code == 201
        assert resp2.status_code == 201

        response = client.get("/api/events")
        assert response.status_code == 200
        data = response.json()
        # Find our specific events
        our_events = [e for e in data if e["name"] in {"Wedding 1 List Test Unique", "Wedding 2 List Test Unique"}]
        assert len(our_events) == 2
        names = {e["name"] for e in our_events}
        assert names == {"Wedding 1 List Test Unique", "Wedding 2 List Test Unique"}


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
    with TestClient(app) as client:
        # Create event through API (uses ORM defaults)
        create_resp = client.post("/api/events", json={"name": "Version Test Event"})
        assert create_resp.status_code == 201
        event_id = create_resp.json()["event_id"]
        
        # Verify version is 1 via GET
        response = client.get(f"/api/events/{event_id}")
        assert response.status_code == 200
        assert response.json()["version"] == 1


def test_bump_event_version_atomic_increment():
    """Test that bump_event_version atomically increments version at DB level."""
    from app.repositories.wedding_repository import bump_event_version
    from app.core.database import SessionLocal

    init_db()
    with TestClient(app) as client:
        # Create event via API
        response = client.post("/api/events", json={"name": "Atomic Bump Test"})
        event_id = response.json()["event_id"]

    # Use repository directly to test atomic increment
    db = SessionLocal()
    try:
        # Initial version should be 1
        event = db.query(WeddingEvent).filter(WeddingEvent.event_id == event_id).first()
        assert event.version == 1

        # First bump - atomic UPDATE
        new_version = bump_event_version(db, event_id)
        assert new_version == 2
        db.commit()

        # Verify in DB using fresh query (expire to avoid stale session state)
        db.expire_all()
        event = db.query(WeddingEvent).filter(WeddingEvent.event_id == event_id).first()
        assert event.version == 2

        # Second bump
        new_version = bump_event_version(db, event_id)
        assert new_version == 3
        db.commit()

        db.expire_all()
        event = db.query(WeddingEvent).filter(WeddingEvent.event_id == event_id).first()
        assert event.version == 3
    finally:
        db.close()


def test_bump_event_version_not_found():
    """Test that bump_event_version raises ValueError for nonexistent event."""
    from app.repositories.wedding_repository import bump_event_version
    from app.core.database import SessionLocal

    init_db()
    db = SessionLocal()
    try:
        try:
            bump_event_version(db, "nonexistent")
            assert False, "Should have raised ValueError"
        except ValueError as e:
            assert "not found" in str(e)
        db.rollback()
    finally:
        db.close()


def test_bump_event_version_rollback_on_failure():
    """Test that version bump rolls back with transaction on failure."""
    from app.repositories.wedding_repository import bump_event_version
    from app.core.database import SessionLocal

    init_db()
    with TestClient(app) as client:
        response = client.post("/api/events", json={"name": "Test Wedding"})
        event_id = response.json()["event_id"]

    db = SessionLocal()
    try:
        # Bump version but don't commit
        bump_event_version(db, event_id)
        # Simulate failure by rolling back
        db.rollback()

        # Version should be back to 1
        event = db.query(WeddingEvent).filter(WeddingEvent.event_id == event_id).first()
        assert event.version == 1
    finally:
        db.close()


def test_update_event_no_op_no_version_bump():
    """Test that no-op PATCH (empty payload) does not increment version."""
    init_db()
    with TestClient(app) as client:
        create_resp = client.post("/api/events", json={"name": "Test Wedding"})
        event_id = create_resp.json()["event_id"]

        # Initial version
        resp = client.get(f"/api/events/{event_id}")
        assert resp.json()["version"] == 1

        # No-op update - send empty object (PATCH with no fields)
        # Note: FastAPI may not allow empty PATCH body, so we test via service layer
        from app.services.event_service import update_event_service
        from app.schemas.event import EventUpdate
        from app.core.database import SessionLocal

        db = SessionLocal()
        try:
            # Empty update data
            update_data = EventUpdate()
            result = update_event_service(db, event_id, update_data)
            assert result.version == 1
            # Should not have committed (version unchanged)
        finally:
            db.close()


def test_update_event_metadata_no_version_bump():
    """Test that metadata-only updates (name/date/expected_guests) do not increment version per agreed policy."""
    init_db()
    with TestClient(app) as client:
        create_resp = client.post("/api/events", json={"name": "Original", "expected_guests": 50})
        event_id = create_resp.json()["event_id"]

        # Update name only (metadata)
        resp = client.patch(f"/api/events/{event_id}", json={"name": "Updated Name"})
        assert resp.status_code == 200
        # Per agreed policy: wedding metadata edits do not bump version
        assert resp.json()["version"] == 1

        # Update expected_guests only (metadata)
        resp = client.patch(f"/api/events/{event_id}", json={"expected_guests": 75})
        assert resp.status_code == 200
        assert resp.json()["version"] == 1

        # Update wedding_date only (metadata)
        resp = client.patch(f"/api/events/{event_id}", json={"wedding_date": "2027-01-01"})
        assert resp.status_code == 200
        assert resp.json()["version"] == 1