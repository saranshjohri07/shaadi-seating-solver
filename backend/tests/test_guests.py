from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.database import engine, init_db
from app.main import app
from app.models.wedding import Constraint, Guest, WeddingEvent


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
    warm_seating: str = "none",
    wheelchair_access: bool = False,
    preferred_zone: str | None = None,
) -> str:
    payload = {"name": name, "rsvp_status": rsvp_status}
    if family_group_id:
        payload["family_group_id"] = family_group_id
    if warm_seating != "none" or wheelchair_access:
        payload["requirements"] = {"warm_seating": warm_seating, "wheelchair_access": wheelchair_access}
    if preferred_zone:
        payload["preferences"] = {"preferred_zone": preferred_zone}
    response = client.post(f"/api/events/{event_id}/guests", json=payload)
    assert response.status_code == 201
    return response.json()["guest_id"]


# ============ Family Group Tests ============

def test_create_family_group():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        response = client.post(f"/api/events/{event_id}/families", json={"name": "Sharma Family"})
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Sharma Family"
        assert data["event_id"] == event_id
        assert "family_group_id" in data


def test_create_family_group_invalid_empty_name():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        response = client.post(f"/api/events/{event_id}/families", json={"name": "   "})
        assert response.status_code == 422


def test_create_family_group_event_not_found():
    init_db()
    with TestClient(app) as client:
        response = client.post("/api/events/nonexistent/families", json={"name": "Test"})
        assert response.status_code == 404


def test_list_family_groups():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        _create_family(client, event_id, "Family 1")
        _create_family(client, event_id, "Family 2")

        response = client.get(f"/api/events/{event_id}/families")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2
        names = {f["name"] for f in data}
        assert names == {"Family 1", "Family 2"}


def test_list_family_groups_event_not_found():
    init_db()
    with TestClient(app) as client:
        response = client.get("/api/events/nonexistent/families")
        assert response.status_code == 404


# ============ Guest Create Tests ============

def test_create_guest():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        response = client.post(f"/api/events/{event_id}/guests", json={"name": "John Doe"})
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "John Doe"
        assert data["event_id"] == event_id
        assert data["rsvp_status"] == "pending"
        assert data["requirements"]["warm_seating"] == "none"
        assert data["requirements"]["wheelchair_access"] is False
        assert data["preferences"]["preferred_zone"] is None
        assert "guest_id" in data


def test_create_guest_with_family():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        family_id = _create_family(client, event_id, "Sharma Family")
        response = client.post(
            f"/api/events/{event_id}/guests", json={"name": "John Doe", "family_group_id": family_id}
        )
        assert response.status_code == 201
        assert response.json()["family_group_id"] == family_id


def test_create_guest_with_requirements():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        response = client.post(
            f"/api/events/{event_id}/guests",
            json={
                "name": "Grandma",
                "requirements": {"warm_seating": "required", "wheelchair_access": True},
                "preferences": {"preferred_zone": "warm"},
            },
        )
        assert response.status_code == 201
        data = response.json()
        assert data["requirements"]["warm_seating"] == "required"
        assert data["requirements"]["wheelchair_access"] is True
        assert data["preferences"]["preferred_zone"] == "warm"


def test_create_guest_invalid_empty_name():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        response = client.post(f"/api/events/{event_id}/guests", json={"name": "   "})
        assert response.status_code == 422


def test_create_guest_cross_event_family_returns_404():
    """Cross-event family reference returns 404 (mismatched event-scoped resource)."""
    init_db()
    with TestClient(app) as client:
        event_id_1 = _create_event(client, "Wedding 1")
        event_id_2 = _create_event(client, "Wedding 2")
        family_id = _create_family(client, event_id_1, "Family 1")

        response = client.post(
            f"/api/events/{event_id_2}/guests", json={"name": "John", "family_group_id": family_id}
        )
        assert response.status_code == 404


def test_create_guest_invalid_rsvp_status():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        response = client.post(f"/api/events/{event_id}/guests", json={"name": "John", "rsvp_status": "invalid"})
        assert response.status_code == 422


def test_create_guest_invalid_warm_seating_enum():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        response = client.post(
            f"/api/events/{event_id}/guests", json={"name": "John", "requirements": {"warm_seating": "invalid"}}
        )
        assert response.status_code == 422


# ============ Guest List Tests ============

def test_list_guests():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        _create_guest(client, event_id, "John Doe")
        _create_guest(client, event_id, "Jane Smith")

        response = client.get(f"/api/events/{event_id}/guests")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2
        names = {g["name"] for g in data}
        assert names == {"John Doe", "Jane Smith"}


def test_list_guests_search():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        _create_guest(client, event_id, "John Doe")
        _create_guest(client, event_id, "Jane Smith")
        _create_guest(client, event_id, "Bob Johnson")

        response = client.get(f"/api/events/{event_id}/guests?search=John")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2
        names = {g["name"] for g in data}
        assert names == {"John Doe", "Bob Johnson"}


def test_list_guests_rsvp_filter():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        _create_guest(client, event_id, "John", rsvp_status="confirmed")
        _create_guest(client, event_id, "Jane", rsvp_status="pending")
        _create_guest(client, event_id, "Bob", rsvp_status="declined")

        response = client.get(f"/api/events/{event_id}/guests?rsvp_status=confirmed")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["name"] == "John"


def test_list_guests_family_filter():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        family_id = _create_family(client, event_id, "Sharma")
        _create_guest(client, event_id, "John", family_group_id=family_id)
        _create_guest(client, event_id, "Jane", family_group_id=family_id)
        _create_guest(client, event_id, "Bob")

        response = client.get(f"/api/events/{event_id}/guests?family_group_id={family_id}")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2
        names = {g["name"] for g in data}
        assert names == {"John", "Jane"}


def test_list_guests_invalid_rsvp_filter():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        response = client.get(f"/api/events/{event_id}/guests?rsvp_status=invalid")
        assert response.status_code == 422


def test_list_guests_cross_event_family_filter_returns_404():
    """Filter by cross-event family returns 404 (mismatched event-scoped resource)."""
    init_db()
    with TestClient(app) as client:
        event_id_1 = _create_event(client, "Wedding 1")
        event_id_2 = _create_event(client, "Wedding 2")
        family_id = _create_family(client, event_id_1, "Family 1")

        response = client.get(f"/api/events/{event_id_2}/guests?family_group_id={family_id}")
        assert response.status_code == 404


# ============ Guest Get Tests ============

def test_get_guest():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id = _create_guest(client, event_id, "John Doe")

        response = client.get(f"/api/events/{event_id}/guests/{guest_id}")
        assert response.status_code == 200
        assert response.json()["name"] == "John Doe"


def test_get_guest_not_found():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        response = client.get(f"/api/events/{event_id}/guests/nonexistent")
        assert response.status_code == 404


def test_get_guest_wrong_event():
    init_db()
    with TestClient(app) as client:
        event_id_1 = _create_event(client, "Wedding 1")
        event_id_2 = _create_event(client, "Wedding 2")
        guest_id = _create_guest(client, event_id_1, "John")

        response = client.get(f"/api/events/{event_id_2}/guests/{guest_id}")
        assert response.status_code == 404


# ============ Guest Update Tests ============

def test_update_guest_partial_name():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id = _create_guest(client, event_id, "Original Name")

        response = client.patch(f"/api/events/{event_id}/guests/{guest_id}", json={"name": "Updated Name"})
        assert response.status_code == 200
        assert response.json()["name"] == "Updated Name"


def test_update_guest_partial_rsvp():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id = _create_guest(client, event_id, "John", rsvp_status="pending")

        response = client.patch(f"/api/events/{event_id}/guests/{guest_id}", json={"rsvp_status": "confirmed"})
        assert response.status_code == 200
        assert response.json()["rsvp_status"] == "confirmed"


def test_update_guest_partial_family():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        family_id = _create_family(client, event_id, "Sharma")
        guest_id = _create_guest(client, event_id, "John")

        response = client.patch(f"/api/events/{event_id}/guests/{guest_id}", json={"family_group_id": family_id})
        assert response.status_code == 200
        assert response.json()["family_group_id"] == family_id


def test_update_guest_partial_requirements_merge():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id = _create_guest(client, event_id, "John", warm_seating="required", wheelchair_access=False)

        # Update only wheelchair_access, warm_seating should be preserved
        response = client.patch(
            f"/api/events/{event_id}/guests/{guest_id}",
            json={"requirements": {"wheelchair_access": True}},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["requirements"]["wheelchair_access"] is True
        assert data["requirements"]["warm_seating"] == "required"


def test_update_guest_partial_preferences_merge():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id = _create_guest(client, event_id, "John", preferred_zone="warm")

        # Update to remove preferred_zone
        response = client.patch(
            f"/api/events/{event_id}/guests/{guest_id}",
            json={"preferences": {"preferred_zone": None}},
        )
        assert response.status_code == 200
        assert response.json()["preferences"]["preferred_zone"] is None


def test_update_guest_omit_field_preserves_value():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        family_id = _create_family(client, event_id, "Test Family")
        guest_id = _create_guest(
            client,
            event_id,
            "John",
            family_group_id=family_id,
            rsvp_status="confirmed",
            warm_seating="required",
            wheelchair_access=True,
            preferred_zone="warm",
        )

        response = client.patch(f"/api/events/{event_id}/guests/{guest_id}", json={"name": "New Name"})
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "New Name"
        assert data["family_group_id"] == family_id
        assert data["rsvp_status"] == "confirmed"
        assert data["requirements"]["warm_seating"] == "required"
        assert data["requirements"]["wheelchair_access"] is True
        assert data["preferences"]["preferred_zone"] == "warm"


def test_update_guest_invalid_whitespace_name():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id = _create_guest(client, event_id, "Valid Name")

        response = client.patch(f"/api/events/{event_id}/guests/{guest_id}", json={"name": "   "})
        assert response.status_code == 422


def test_update_guest_invalid_rsvp_status():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id = _create_guest(client, event_id, "John")

        response = client.patch(f"/api/events/{event_id}/guests/{guest_id}", json={"rsvp_status": "invalid"})
        assert response.status_code == 422


def test_update_guest_cross_event_family_returns_404():
    """Cross-event family reference on update returns 404."""
    init_db()
    with TestClient(app) as client:
        event_id_1 = _create_event(client, "Wedding 1")
        event_id_2 = _create_event(client, "Wedding 2")
        family_id = _create_family(client, event_id_1, "Family 1")
        guest_id = _create_guest(client, event_id_2, "John")

        response = client.patch(
            f"/api/events/{event_id_2}/guests/{guest_id}", json={"family_group_id": family_id}
        )
        assert response.status_code == 404


def test_update_guest_no_op_no_version_bump():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id = _create_guest(client, event_id, "John")

        # Get initial version
        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        # No-op update (empty payload)
        response = client.patch(f"/api/events/{event_id}/guests/{guest_id}", json={})
        assert response.status_code == 200

        # Version should not change
        event_resp = client.get(f"/api/events/{event_id}")
        assert event_resp.json()["version"] == initial_version


def test_update_guest_not_found():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        response = client.patch(f"/api/events/{event_id}/guests/nonexistent", json={"name": "New"})
        assert response.status_code == 404


def test_update_guest_wrong_event():
    init_db()
    with TestClient(app) as client:
        event_id_1 = _create_event(client, "Wedding 1")
        event_id_2 = _create_event(client, "Wedding 2")
        guest_id = _create_guest(client, event_id_1, "John")

        response = client.patch(f"/api/events/{event_id_2}/guests/{guest_id}", json={"name": "New"})
        assert response.status_code == 404


# ============ Guest Delete Tests ============

def test_delete_guest():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id = _create_guest(client, event_id, "John")

        response = client.delete(f"/api/events/{event_id}/guests/{guest_id}")
        assert response.status_code == 204

        # Verify guest is gone
        response = client.get(f"/api/events/{event_id}/guests/{guest_id}")
        assert response.status_code == 404


def test_delete_guest_not_found():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        response = client.delete(f"/api/events/{event_id}/guests/nonexistent")
        assert response.status_code == 404


def test_delete_guest_wrong_event():
    init_db()
    with TestClient(app) as client:
        event_id_1 = _create_event(client, "Wedding 1")
        event_id_2 = _create_event(client, "Wedding 2")
        guest_id = _create_guest(client, event_id_1, "John")

        response = client.delete(f"/api/events/{event_id_2}/guests/{guest_id}")
        assert response.status_code == 404


def test_delete_guest_referenced_by_constraint_returns_409():
    """Guest referenced by constraint cannot be deleted (409)."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id_1 = _create_guest(client, event_id, "John")
        guest_id_2 = _create_guest(client, event_id, "Jane")

        # Insert a constraint referencing guest_id_1 directly in DB
        from app.core.database import SessionLocal
        from app.models.wedding import Constraint
        db = SessionLocal()
        try:
            constraint = Constraint(
                event_id=event_id,
                type="together",
                guest_ids=[guest_id_1, guest_id_2],
                priority="mandatory",
                weight=1,
            )
            db.add(constraint)
            db.commit()
        finally:
            db.close()

        # Attempt to delete guest_id_1 - should return 409
        response = client.delete(f"/api/events/{event_id}/guests/{guest_id_1}")
        assert response.status_code == 409
        assert "referenced by existing constraints" in response.json()["detail"].lower()

        # Guest should still exist
        response = client.get(f"/api/events/{event_id}/guests/{guest_id_1}")
        assert response.status_code == 200


def test_delete_guest_not_referenced_succeeds():
    """Guest not referenced by any constraint can be deleted."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id_1 = _create_guest(client, event_id, "John")
        guest_id_2 = _create_guest(client, event_id, "Jane")

        # Insert a constraint referencing only guest_id_2
        from app.core.database import SessionLocal
        from app.models.wedding import Constraint
        db = SessionLocal()
        try:
            constraint = Constraint(
                event_id=event_id,
                type="separate",
                guest_ids=[guest_id_2, "some-other-guest"],
                priority="preferred",
                weight=1,
            )
            db.add(constraint)
            db.commit()
        finally:
            db.close()

        # Attempt to delete guest_id_1 - should succeed (not referenced)
        response = client.delete(f"/api/events/{event_id}/guests/{guest_id_1}")
        assert response.status_code == 204


# ============ Repeated Names Tests ============

def test_repeated_guest_names_preserved():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id_1 = _create_guest(client, event_id, "John Doe")
        guest_id_2 = _create_guest(client, event_id, "John Doe")

        assert guest_id_1 != guest_id_2

        response = client.get(f"/api/events/{event_id}/guests")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2
        assert data[0]["guest_id"] != data[1]["guest_id"]


# ============ Version Bump Tests ============

def test_version_bump_on_guest_create():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        _create_guest(client, event_id, "John")

        event_resp = client.get(f"/api/events/{event_id}")
        assert event_resp.json()["version"] == initial_version + 1


def test_version_bump_on_guest_update():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id = _create_guest(client, event_id, "John")

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        client.patch(f"/api/events/{event_id}/guests/{guest_id}", json={"name": "Jane"})

        event_resp = client.get(f"/api/events/{event_id}")
        assert event_resp.json()["version"] == initial_version + 1


def test_version_bump_on_guest_update_rsvp():
    """RSVP change increments version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id = _create_guest(client, event_id, "John", rsvp_status="pending")

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        client.patch(f"/api/events/{event_id}/guests/{guest_id}", json={"rsvp_status": "confirmed"})

        event_resp = client.get(f"/api/events/{event_id}")
        assert event_resp.json()["version"] == initial_version + 1


def test_version_bump_on_guest_update_requirements():
    """Requirements change increments version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id = _create_guest(client, event_id, "John")

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        client.patch(f"/api/events/{event_id}/guests/{guest_id}", json={"requirements": {"warm_seating": "required"}})

        event_resp = client.get(f"/api/events/{event_id}")
        assert event_resp.json()["version"] == initial_version + 1


def test_version_bump_on_guest_update_preferences():
    """Preferences change increments version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id = _create_guest(client, event_id, "John")

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        client.patch(f"/api/events/{event_id}/guests/{guest_id}", json={"preferences": {"preferred_zone": "warm"}})

        event_resp = client.get(f"/api/events/{event_id}")
        assert event_resp.json()["version"] == initial_version + 1


def test_version_bump_on_guest_update_family():
    """Family membership change increments version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        family_id = _create_family(client, event_id, "Sharma")
        guest_id = _create_guest(client, event_id, "John")

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        client.patch(f"/api/events/{event_id}/guests/{guest_id}", json={"family_group_id": family_id})

        event_resp = client.get(f"/api/events/{event_id}")
        assert event_resp.json()["version"] == initial_version + 1


def test_version_bump_on_guest_delete():
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id = _create_guest(client, event_id, "John")

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        client.delete(f"/api/events/{event_id}/guests/{guest_id}")

        event_resp = client.get(f"/api/events/{event_id}")
        assert event_resp.json()["version"] == initial_version + 1


def test_version_no_bump_on_family_create():
    """Family creation does not increment event version per agreed policy."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        _create_family(client, event_id, "Sharma")

        event_resp = client.get(f"/api/events/{event_id}")
        # Per agreed policy: empty family creation does not bump version
        assert event_resp.json()["version"] == initial_version


# ============ Rollback and Transaction Tests ============

def test_guest_create_rollback_on_failure():
    """Failed guest creation (validation) does not persist partial data or bump version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        # Attempt to create guest with invalid data
        response = client.post(f"/api/events/{event_id}/guests", json={"name": "   "})
        assert response.status_code == 422

        # Version unchanged
        event_resp = client.get(f"/api/events/{event_id}")
        assert event_resp.json()["version"] == initial_version

        # No guest persisted
        response = client.get(f"/api/events/{event_id}/guests")
        assert len(response.json()) == 0


def test_guest_update_rollback_on_failure():
    """Failed guest update rolls back changes and does not bump version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id = _create_guest(client, event_id, "Original", warm_seating="required")

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        # Attempt invalid update
        response = client.patch(f"/api/events/{event_id}/guests/{guest_id}", json={"name": "   "})
        assert response.status_code == 422

        # Version unchanged
        event_resp = client.get(f"/api/events/{event_id}")
        assert event_resp.json()["version"] == initial_version

        # Guest data unchanged
        response = client.get(f"/api/events/{event_id}/guests/{guest_id}")
        assert response.json()["name"] == "Original"
        assert response.json()["requirements"]["warm_seating"] == "required"


def test_guest_delete_rollback_on_constraint():
    """Guest deletion blocked by constraint rolls back and does not bump version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        guest_id_1 = _create_guest(client, event_id, "John")
        guest_id_2 = _create_guest(client, event_id, "Jane")

        # Insert constraint referencing guest_id_1
        from app.core.database import SessionLocal
        from app.models.wedding import Constraint
        db = SessionLocal()
        try:
            constraint = Constraint(
                event_id=event_id,
                type="together",
                guest_ids=[guest_id_1, guest_id_2],
                priority="mandatory",
                weight=1,
            )
            db.add(constraint)
            db.commit()
        finally:
            db.close()

        event_resp = client.get(f"/api/events/{event_id}")
        initial_version = event_resp.json()["version"]

        # Attempt delete - should fail
        response = client.delete(f"/api/events/{event_id}/guests/{guest_id_1}")
        assert response.status_code == 409

        # Version unchanged
        event_resp = client.get(f"/api/events/{event_id}")
        assert event_resp.json()["version"] == initial_version

        # Guest still exists
        response = client.get(f"/api/events/{event_id}/guests/{guest_id_1}")
        assert response.status_code == 200


# ============ Event Isolation Tests ============

def test_guest_event_isolation():
    """Guests from different events are isolated."""
    init_db()
    with TestClient(app) as client:
        event_id_1 = _create_event(client, "Wedding 1")
        event_id_2 = _create_event(client, "Wedding 2")

        guest_id_1 = _create_guest(client, event_id_1, "John")
        guest_id_2 = _create_guest(client, event_id_2, "Jane")

        # List guests for event 1
        response = client.get(f"/api/events/{event_id_1}/guests")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["guest_id"] == guest_id_1

        # List guests for event 2
        response = client.get(f"/api/events/{event_id_2}/guests")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["guest_id"] == guest_id_2


def test_family_event_isolation():
    """Families from different events are isolated."""
    init_db()
    with TestClient(app) as client:
        event_id_1 = _create_event(client, "Wedding 1")
        event_id_2 = _create_event(client, "Wedding 2")

        family_id_1 = _create_family(client, event_id_1, "Sharma")
        family_id_2 = _create_family(client, event_id_2, "Verma")

        # List families for event 1
        response = client.get(f"/api/events/{event_id_1}/families")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["family_group_id"] == family_id_1

        # List families for event 2
        response = client.get(f"/api/events/{event_id_2}/families")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["family_group_id"] == family_id_2