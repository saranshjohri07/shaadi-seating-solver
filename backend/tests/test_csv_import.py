import csv
import io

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


def _make_csv_content(rows: list[dict], headers: list[str] | None = None) -> bytes:
    """Create CSV content from list of row dicts."""
    if headers is None:
        headers = ["name", "family_group", "rsvp_status", "warm_seating", "wheelchair_access", "preferred_zone"]
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=headers)
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return output.getvalue().encode("utf-8")


def _make_csv_with_bom(rows: list[dict], headers: list[str] | None = None) -> bytes:
    """Create CSV content with UTF-8 BOM."""
    content = _make_csv_content(rows, headers)
    return b"\xef\xbb\xbf" + content


# ============ Valid Import Tests ============

def test_import_guests_valid_minimal():
    """Import valid CSV with minimal required columns (name only)."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        rows = [
            {"name": "John Doe"},
            {"name": "Jane Smith"},
        ]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["imported_count"] == 2
        assert data["errors"] == []
        assert data["event_version"] == 2  # version bumped once for batch

        # Verify guests were created
        guests_response = client.get(f"/api/events/{event_id}/guests")
        assert len(guests_response.json()) == 2


def test_import_guests_valid_all_columns():
    """Import valid CSV with all columns populated."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        family_id = _create_family(client, event_id, "Sharma Family")

        rows = [
            {
                "name": "John Doe",
                "family_group": "Sharma Family",
                "rsvp_status": "confirmed",
                "warm_seating": "required",
                "wheelchair_access": "true",
                "preferred_zone": "warm",
            },
            {
                "name": "Jane Smith",
                "family_group": "Sharma Family",
                "rsvp_status": "pending",
                "warm_seating": "none",
                "wheelchair_access": "false",
                "preferred_zone": "normal",
            },
        ]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["imported_count"] == 2
        assert data["errors"] == []

        # Verify guest data
        guests_response = client.get(f"/api/events/{event_id}/guests")
        guests = guests_response.json()
        assert len(guests) == 2

        john = next(g for g in guests if g["name"] == "John Doe")
        assert john["family_group_id"] == family_id
        assert john["rsvp_status"] == "confirmed"
        assert john["requirements"]["warm_seating"] == "required"
        assert john["requirements"]["wheelchair_access"] is True
        assert john["preferences"]["preferred_zone"] == "warm"


def test_import_guests_utf8_bom():
    """Import CSV with UTF-8 BOM."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        rows = [{"name": "John Doe"}]
        csv_content = _make_csv_with_bom(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 200
        assert response.json()["imported_count"] == 1


def test_import_guests_400_rows():
    """Import 400 synthetic guests."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        rows = [{"name": f"Guest {i}"} for i in range(400)]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["imported_count"] == 400
        assert data["event_version"] == 2


# ============ Invalid Header Tests ============

def test_import_guests_missing_required_columns():
    """Import fails when required columns are missing."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        # Missing all columns except name
        rows = [{"name": "John"}]
        csv_content = _make_csv_content(rows, headers=["name"])

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 422
        data = response.json()
        assert "detail" in data
        detail = data["detail"]
        assert "family_group" in detail.lower()
        assert "rsvp_status" in detail.lower()
        assert "warm_seating" in detail.lower()
        assert "wheelchair_access" in detail.lower()
        assert "preferred_zone" in detail.lower()


def test_import_guests_extra_columns():
    """Import fails when extra columns are present."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        rows = [{"name": "John", "extra_col": "value"}]
        csv_content = _make_csv_content(rows, headers=["name", "extra_col"])

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 422
        data = response.json()
        assert "detail" in data
        detail = data["detail"]
        assert "extra_col" in detail.lower()


def test_import_guests_empty_file():
    """Import fails on empty CSV file."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        csv_content = b"name,family_group,rsvp_status,warm_seating,wheelchair_access,preferred_zone\n"

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 422
        data = response.json()
        assert "empty" in data["detail"].lower() or "no data" in data["detail"].lower()


def test_import_guests_not_csv_file():
    """Import fails when file is not CSV."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.txt", b"some text", "text/plain")},
        )
        assert response.status_code == 422


def test_import_guests_invalid_encoding():
    """Import fails on invalid file encoding."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        # Invalid UTF-8 sequence
        csv_content = b"name,family_group,rsvp_status,warm_seating,wheelchair_access,preferred_zone\n\xff\xfe"

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 422


# ============ Enum and Boolean Validation Tests ============

def test_import_guests_invalid_rsvp_status():
    """Import fails on invalid RSVP status."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        rows = [{"name": "John", "rsvp_status": "invalid"}]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 422
        data = response.json()
        assert "detail" in data
        detail = data["detail"]
        assert "rsvp_status" in detail.lower()
        assert "invalid" in detail.lower()


def test_import_guests_invalid_warm_seating():
    """Import fails on invalid warm_seating value."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        rows = [{"name": "John", "warm_seating": "invalid"}]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 422
        data = response.json()
        assert "detail" in data
        detail = data["detail"]
        assert "warm_seating" in detail.lower()
        assert "invalid" in detail.lower()


def test_import_guests_invalid_wheelchair_access():
    """Import fails on invalid wheelchair_access value."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        rows = [{"name": "John", "wheelchair_access": "invalid"}]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 422
        data = response.json()
        assert "detail" in data
        detail = data["detail"]
        assert "wheelchair_access" in detail.lower()
        assert "invalid" in detail.lower()


def test_import_guests_invalid_preferred_zone():
    """Import fails on invalid preferred_zone value."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        rows = [{"name": "John", "preferred_zone": "invalid"}]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 422
        data = response.json()
        assert "detail" in data
        detail = data["detail"]
        assert "preferred_zone" in detail.lower()
        assert "invalid" in detail.lower()


def test_import_guests_case_insensitive_enums():
    """Import accepts case-insensitive enum values."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        rows = [
            {"name": "John", "rsvp_status": "CONFIRMED", "warm_seating": "REQUIRED", "wheelchair_access": "TRUE", "preferred_zone": "WARM"},
            {"name": "Jane", "rsvp_status": "Pending", "warm_seating": "None", "wheelchair_access": "False", "preferred_zone": "Normal"},
        ]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 200
        assert response.json()["imported_count"] == 2


def test_import_guests_boolean_variants():
    """Import accepts various boolean representations."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        rows = [
            {"name": "John", "wheelchair_access": "true"},
            {"name": "Jane", "wheelchair_access": "1"},
            {"name": "Bob", "wheelchair_access": "yes"},
            {"name": "Alice", "wheelchair_access": "y"},
            {"name": "Charlie", "wheelchair_access": "false"},
            {"name": "Diana", "wheelchair_access": "0"},
            {"name": "Eve", "wheelchair_access": "no"},
            {"name": "Frank", "wheelchair_access": "n"},
        ]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 200
        assert response.json()["imported_count"] == 8


# ============ Duplicate Handling Tests ============

def test_import_guests_rejects_exact_duplicate_rows():
    """Import rejects exact duplicate rows within the same batch."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        rows = [
            {"name": "John Doe", "rsvp_status": "confirmed"},
            {"name": "John Doe", "rsvp_status": "confirmed"},  # Exact duplicate
        ]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 422
        data = response.json()
        assert "detail" in data
        detail = data["detail"]
        assert "duplicate" in detail.lower()
        assert "row 1" in detail.lower() or "row 2" in detail.lower()


def test_import_guests_allows_same_name_different_data():
    """Import allows guests with same name but different data (not exact duplicates)."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        rows = [
            {"name": "John Doe", "rsvp_status": "confirmed"},
            {"name": "John Doe", "rsvp_status": "pending"},  # Different RSVP - not exact duplicate
        ]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 200
        assert response.json()["imported_count"] == 2


# ============ Family Mapping Tests ============

def test_import_guests_family_mapping_valid():
    """Import maps family_group name to existing family group ID."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        family_id = _create_family(client, event_id, "Sharma Family")

        rows = [{"name": "John Doe", "family_group": "Sharma Family"}]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["imported_count"] == 1

        guests_response = client.get(f"/api/events/{event_id}/guests")
        assert guests_response.json()[0]["family_group_id"] == family_id


def test_import_guests_family_mapping_missing():
    """Import fails when family_group name doesn't exist."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        rows = [{"name": "John Doe", "family_group": "NonExistent Family"}]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 422
        data = response.json()
        assert "detail" in data
        detail = data["detail"]
        assert "family_group" in detail.lower()
        assert "nonexistent" in detail.lower() or "not found" in detail.lower()


def test_import_guests_family_mapping_ambiguous():
    """Import fails when family_group name is ambiguous (multiple families with same name)."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)
        _create_family(client, event_id, "Sharma Family")
        _create_family(client, event_id, "Sharma Family")  # Duplicate family name

        rows = [{"name": "John Doe", "family_group": "Sharma Family"}]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 422
        data = response.json()
        assert "detail" in data
        detail = data["detail"]
        assert "family_group" in detail.lower()
        assert "ambiguous" in detail.lower() or "not found" in detail.lower()


def test_import_guests_family_mapping_cross_event():
    """Import fails when family_group name exists in different event."""
    init_db()
    with TestClient(app) as client:
        event_id_1 = _create_event(client, "Wedding 1")
        event_id_2 = _create_event(client, "Wedding 2")
        _create_family(client, event_id_1, "Sharma Family")

        rows = [{"name": "John Doe", "family_group": "Sharma Family"}]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id_2}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 422
        data = response.json()
        assert "detail" in data
        detail = data["detail"]
        assert "family_group" in detail.lower()
        assert "not found" in detail.lower() or "ambiguous" in detail.lower()


def test_import_guests_no_family_group():
    """Import works without family_group column (optional)."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        rows = [{"name": "John Doe"}]  # No family_group
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 200
        assert response.json()["imported_count"] == 1


# ============ Event Isolation Tests ============

def test_import_guests_event_isolation():
    """Guests imported to one event don't appear in another."""
    init_db()
    with TestClient(app) as client:
        event_id_1 = _create_event(client, "Wedding 1")
        event_id_2 = _create_event(client, "Wedding 2")

        rows = [{"name": "John Doe"}]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id_1}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 200

        # Check event 1 has guest
        guests1 = client.get(f"/api/events/{event_id_1}/guests").json()
        assert len(guests1) == 1

        # Check event 2 has no guests
        guests2 = client.get(f"/api/events/{event_id_2}/guests").json()
        assert len(guests2) == 0


# ============ Atomic Rollback Tests ============

def test_import_guests_atomic_rollback_on_validation_error():
    """Failed import rolls back completely - no partial guests persisted."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        # Mix of valid and invalid rows
        rows = [
            {"name": "Valid Guest"},
            {"name": "Invalid Guest", "rsvp_status": "invalid"},  # Invalid
        ]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 422

        # No guests should be persisted
        guests_response = client.get(f"/api/events/{event_id}/guests")
        assert len(guests_response.json()) == 0

        # Event version should not change
        event_response = client.get(f"/api/events/{event_id}")
        assert event_response.json()["version"] == 1


def test_import_guests_version_bump_on_success():
    """Successful import increments event version once."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        rows = [{"name": "John"}, {"name": "Jane"}]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["event_version"] == 2

        # Verify event version
        event_response = client.get(f"/api/events/{event_id}")
        assert event_response.json()["version"] == 2


def test_import_guests_no_version_bump_on_failure():
    """Failed import does not increment event version."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        rows = [{"name": "John", "rsvp_status": "invalid"}]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 422

        # Event version should not change
        event_response = client.get(f"/api/events/{event_id}")
        assert event_response.json()["version"] == 1


# ============ Error Response Format Tests ============

def test_import_guests_error_response_structure():
    """Error response includes row, field, and message in detail string."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        rows = [{"name": "John", "rsvp_status": "invalid"}]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 422
        data = response.json()
        assert "detail" in data
        detail = data["detail"]
        # Check that detail contains row, field, and message info
        assert "row 1" in detail.lower()
        assert "rsvp_status" in detail.lower()
        assert "invalid" in detail.lower()


def test_import_guests_multiple_errors_reported():
    """Multiple validation errors are all reported in detail string."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        rows = [
            {"name": "", "rsvp_status": "invalid"},  # Empty name + invalid RSVP
            {"name": "Jane", "warm_seating": "invalid"},  # Invalid warm_seating
        ]
        csv_content = _make_csv_content(rows)

        response = client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", csv_content, "text/csv")},
        )
        assert response.status_code == 422
        data = response.json()
        detail = data["detail"]
        # Both errors should be mentioned
        assert "name" in detail.lower()
        assert "rsvp_status" in detail.lower()
        assert "warm_seating" in detail.lower()
        # Should mention both rows
        assert "row 1" in detail.lower() or "row 2" in detail.lower()


# ============ RSVP via PATCH (reuse existing endpoint) ============

def test_rsvp_change_via_patch():
    """RSVP changes use existing PATCH endpoint."""
    init_db()
    with TestClient(app) as client:
        event_id = _create_event(client)

        # Create guest
        guest_response = client.post(
            f"/api/events/{event_id}/guests",
            json={"name": "John Doe", "rsvp_status": "pending"},
        )
        guest_id = guest_response.json()["guest_id"]

        # Capture version after guest creation
        event_response = client.get(f"/api/events/{event_id}")
        version_after_create = event_response.json()["version"]

        # Change RSVP via PATCH
        response = client.patch(
            f"/api/events/{event_id}/guests/{guest_id}",
            json={"rsvp_status": "confirmed"},
        )
        assert response.status_code == 200
        assert response.json()["rsvp_status"] == "confirmed"

        # Version should increment by exactly one from the version after creation
        event_response = client.get(f"/api/events/{event_id}")
        assert event_response.json()["version"] == version_after_create + 1