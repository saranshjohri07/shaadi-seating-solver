"""Tests for A7: seating plan CSV export."""

import csv
import io
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker

from app.api.seating import router as seating_router
from app.core.database import Base, get_db
from app.core.exceptions import DomainError
from app.models.wedding import (
    Guest,
    SeatingAssignment,
    SeatingPlan,
    VenueTable,
    WeddingEvent,
)
from app.repositories import seating_repository
from app.schemas.seating import SeatingAssignment as SeatingAssignmentSchema
from app.services.export_service import (
    _escape_formula,
    _safe_filename,
    generate_seating_csv,
)


def _enable_foreign_keys(dbapi_connection, _connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def _session_factory(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'export.db'}",
        connect_args={"check_same_thread": False},
    )
    event.listen(engine, "connect", _enable_foreign_keys)
    Base.metadata.create_all(engine)
    return engine, sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False
    )


def _make_client(session_factory):
    app = FastAPI()
    app.include_router(seating_router)

    @app.exception_handler(DomainError)
    async def _handle_domain_error(_request: Request, exc: DomainError):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message},
        )

    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


def _seed_event(db, version=1):
    db.add(WeddingEvent(event_id="W001", name="Wedding", version=version))
    db.commit()


def _add_guest(db, guest_id, name="Guest", rsvp_status="confirmed", **kwargs):
    guest = Guest(
        guest_id=guest_id,
        event_id="W001",
        name=name,
        rsvp_status=rsvp_status,
        requirements=kwargs.get("requirements", {}),
        preferences=kwargs.get("preferences", {}),
    )
    db.add(guest)
    return guest


def _add_table(db, table_id, capacity=4, zone="normal", available=True, name=None):
    table = VenueTable(
        table_id=table_id,
        event_id="W001",
        name=name or f"Table {table_id}",
        capacity=capacity,
        zone=zone,
        wheelchair_spaces=0,
        position={},
        available=available,
    )
    db.add(table)
    return table


def _save_plan(
    db,
    assignments,
    *,
    input_version=1,
    status="draft",
    score=None,
    validation_report=None,
    solver_status="OPTIMAL",
    finalized_at=None,
):
    snapshot = {
        "event_id": "W001",
        "event_version": input_version,
        "guests": [
            {"guest_id": g.guest_id, "name": g.name}
            for g in db.query(Guest).filter(Guest.event_id == "W001").all()
        ],
        "tables": [
            {"table_id": t.table_id, "name": t.name}
            for t in db.query(VenueTable).filter(VenueTable.event_id == "W001").all()
        ],
        "constraints": [],
    }
    plan = seating_repository.save_plan(
        db,
        event_id="W001",
        input_version=input_version,
        solver_status=solver_status,
        preference_score=score,
        validation_report=validation_report or {"valid": True, "violations": []},
        input_snapshot=snapshot,
        assignments=assignments,
        status=status,
    )
    if finalized_at:
        plan.finalized_at = finalized_at
    db.commit()
    return plan.plan_id


def _plan_detail(session_factory, plan_id):
    with session_factory() as db:
        from app.services.seating_service import get_plan
        return get_plan(db, "W001", plan_id)


# ============ Unit Tests for Export Service ============

def test_escape_formula_empty():
    assert _escape_formula("") == ""
    assert _escape_formula(None) is None


def test_escape_formula_dangerous_chars():
    assert _escape_formula("=1+1") == "'=1+1"
    assert _escape_formula("+SUM(A1:A2)") == "'+SUM(A1:A2)"
    assert _escape_formula("-2") == "'-2"
    assert _escape_formula("@user") == "'@user"
    assert _escape_formula("\tcell") == "'\tcell"
    assert _escape_formula("\nnewline") == "'\nnewline"


def test_escape_formula_safe_chars():
    assert _escape_formula("normal text") == "normal text"
    assert _escape_formula("123") == "123"
    assert _escape_formula("A1") == "A1"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("=1+1", "'=1+1"),
        ("+SUM(A1:A2)", "'+SUM(A1:A2)"),
        ("-2", "'-2"),
        ("@user", "'@user"),
        ("\tcell", "'\tcell"),
        ("\rreturn", "'\rreturn"),
        ("\nnewline", "'\nnewline"),
        ("Anand", "Anand"),
        ("O'Brien", "O'Brien"),
    ],
)
def test_escape_formula_leading_chars_and_safe_names(raw, expected):
    assert _escape_formula(raw) == expected


def test_safe_filename_format():
    filename = _safe_filename("W001", "P123")
    assert filename.startswith("seating_W001_P123_")
    assert filename.endswith(".csv")
    assert len(filename) > 20  # includes timestamp


def test_generate_seating_csv_basic(tmp_path):
    """Generate CSV for a simple finalized plan."""
    from app.schemas.seating import (
        SeatingAssignment,
        SeatingPlanDetail,
        ValidationReport,
    )

    plan = SeatingPlanDetail(
        plan_id="P123",
        event_id="W001",
        input_version=1,
        status="finalized",
        solver_status="OPTIMAL",
        preference_score=100.0,
        outdated=False,
        finalized_at=datetime.now(UTC).replace(tzinfo=None),
        validation_report=ValidationReport(valid=True, violations=[]),
        assignments=[
            SeatingAssignment(guest_id="G1", table_id="T1"),
            SeatingAssignment(guest_id="G2", table_id="T1"),
            SeatingAssignment(guest_id="G3", table_id="T2"),
        ],
        input_snapshot={
            "guests": [
                {"guest_id": "G1", "name": "Asha"},
                {"guest_id": "G2", "name": "Bala"},
                {"guest_id": "G3", "name": "Chitra"},
            ],
            "tables": [
                {"table_id": "T1", "name": "Table One"},
                {"table_id": "T2", "name": "Table Two"},
            ],
        },
    )

    csv_bytes, filename = generate_seating_csv(plan)

    # Check BOM
    assert csv_bytes.startswith("\ufeff".encode("utf-8"))

    # Decode and parse - use splitlines() to handle both \n and \r\n
    csv_str = csv_bytes.decode("utf-8-sig")
    lines = csv_str.strip().splitlines()

    # Check header
    assert lines[0] == "table_id,table_name,guest_id,guest_name"

    # Check rows (sorted by table_id, then guest_id)
    assert lines[1] == "T1,Table One,G1,Asha"
    assert lines[2] == "T1,Table One,G2,Bala"
    assert lines[3] == "T2,Table Two,G3,Chitra"

    # Check filename
    assert filename.startswith("seating_W001_P123_")
    assert filename.endswith(".csv")


def test_generate_seating_csv_unicode_names(tmp_path):
    """CSV handles Unicode names correctly."""
    from app.schemas.seating import (
        SeatingAssignment,
        SeatingPlanDetail,
        ValidationReport,
    )

    plan = SeatingPlanDetail(
        plan_id="P123",
        event_id="W001",
        input_version=1,
        status="finalized",
        solver_status="OPTIMAL",
        preference_score=100.0,
        outdated=False,
        finalized_at=datetime.now(UTC).replace(tzinfo=None),
        validation_report=ValidationReport(valid=True, violations=[]),
        assignments=[
            SeatingAssignment(guest_id="G1", table_id="T1"),
        ],
        input_snapshot={
            "guests": [
                {"guest_id": "G1", "name": "Shanti Devi \u0936\u093e\u0902\u0924\u093f"},
            ],
            "tables": [
                {"table_id": "T1", "name": "Table \u00e9"},
            ],
        },
    )

    csv_bytes, _ = generate_seating_csv(plan)
    csv_str = csv_bytes.decode("utf-8-sig")

    assert "Shanti Devi \u0936\u093e\u0902\u0924\u093f" in csv_str
    assert "Table \u00e9" in csv_str


def test_generate_seating_csv_formula_injection(tmp_path):
    """CSV escapes formula injection in names."""
    from app.schemas.seating import (
        SeatingAssignment,
        SeatingPlanDetail,
        ValidationReport,
    )

    plan = SeatingPlanDetail(
        plan_id="P123",
        event_id="W001",
        input_version=1,
        status="finalized",
        solver_status="OPTIMAL",
        preference_score=100.0,
        outdated=False,
        finalized_at=datetime.now(UTC).replace(tzinfo=None),
        validation_report=ValidationReport(valid=True, violations=[]),
        assignments=[
            SeatingAssignment(guest_id="G1", table_id="T1"),
            SeatingAssignment(guest_id="G2", table_id="T1"),
        ],
        input_snapshot={
            "guests": [
                {"guest_id": "G1", "name": "=1+1"},
                {"guest_id": "G2", "name": "Normal Name"},
            ],
            "tables": [
                {"table_id": "T1", "name": "@table"},
            ],
        },
    )

    csv_bytes, _ = generate_seating_csv(plan)
    csv_str = csv_bytes.decode("utf-8-sig")

    # Formula injection prefixed with '
    assert "'=1+1" in csv_str
    assert "Normal Name" in csv_str  # unchanged
    assert "'@table" in csv_str


def test_generate_seating_csv_round_trip_with_csv_reader(tmp_path):
    """CSV round-trips through csv.reader with commas, quotes and newlines."""
    from app.schemas.seating import (
        SeatingAssignment,
        SeatingPlanDetail,
        ValidationReport,
    )

    plan = SeatingPlanDetail(
        plan_id="P123",
        event_id="W001",
        input_version=1,
        status="finalized",
        solver_status="OPTIMAL",
        preference_score=100.0,
        outdated=False,
        finalized_at=datetime.now(UTC).replace(tzinfo=None),
        validation_report=ValidationReport(valid=True, violations=[]),
        assignments=[
            SeatingAssignment(guest_id="G1", table_id="T1"),
            SeatingAssignment(guest_id="G2", table_id="T1"),
            SeatingAssignment(guest_id="G3", table_id="T1"),
        ],
        input_snapshot={
            "guests": [
                {"guest_id": "G1", "name": "Kumar, Asha"},
                {"guest_id": "G2", "name": 'He said "Hi"'},
                {"guest_id": "G3", "name": "Line\nBreak"},
            ],
            "tables": [
                {"table_id": "T1", "name": "Table One"},
            ],
        },
    )

    csv_bytes, _ = generate_seating_csv(plan)
    csv_str = csv_bytes.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(csv_str, newline="")))

    assert rows == [
        ["table_id", "table_name", "guest_id", "guest_name"],
        ["T1", "Table One", "G1", "Kumar, Asha"],
        ["T1", "Table One", "G2", 'He said "Hi"'],
        ["T1", "Table One", "G3", "Line\nBreak"],
    ]


def test_generate_seating_csv_missing_snapshot_refs(tmp_path):
    """CSV handles missing guest/table references gracefully (empty name)."""
    from app.schemas.seating import (
        SeatingAssignment,
        SeatingPlanDetail,
        ValidationReport,
    )

    plan = SeatingPlanDetail(
        plan_id="P123",
        event_id="W001",
        input_version=1,
        status="finalized",
        solver_status="OPTIMAL",
        preference_score=100.0,
        outdated=False,
        finalized_at=datetime.now(UTC).replace(tzinfo=None),
        validation_report=ValidationReport(valid=True, violations=[]),
        assignments=[
            SeatingAssignment(guest_id="G1", table_id="T1"),
            SeatingAssignment(guest_id="G999", table_id="T999"),  # missing refs
        ],
        input_snapshot={
            "guests": [
                {"guest_id": "G1", "name": "Asha"},
            ],
            "tables": [
                {"table_id": "T1", "name": "Table One"},
            ],
        },
    )

    csv_bytes, _ = generate_seating_csv(plan)
    csv_str = csv_bytes.decode("utf-8-sig")
    lines = csv_str.strip().splitlines()

    # Missing references should have empty names, not crash
    assert lines[1] == "T1,Table One,G1,Asha"
    assert lines[2] == "T999,,G999,"


def test_generate_seating_csv_deterministic_ordering(tmp_path):
    """CSV rows are sorted by table_id then guest_id."""
    from app.schemas.seating import (
        SeatingAssignment,
        SeatingPlanDetail,
        ValidationReport,
    )

    plan = SeatingPlanDetail(
        plan_id="P123",
        event_id="W001",
        input_version=1,
        status="finalized",
        solver_status="OPTIMAL",
        preference_score=100.0,
        outdated=False,
        finalized_at=datetime.now(UTC).replace(tzinfo=None),
        validation_report=ValidationReport(valid=True, violations=[]),
        # Intentionally unsorted
        assignments=[
            SeatingAssignment(guest_id="G3", table_id="T2"),
            SeatingAssignment(guest_id="G1", table_id="T1"),
            SeatingAssignment(guest_id="G2", table_id="T1"),
        ],
        input_snapshot={
            "guests": [
                {"guest_id": "G1", "name": "A"},
                {"guest_id": "G2", "name": "B"},
                {"guest_id": "G3", "name": "C"},
            ],
            "tables": [
                {"table_id": "T1", "name": "Table 1"},
                {"table_id": "T2", "name": "Table 2"},
            ],
        },
    )

    csv_bytes, _ = generate_seating_csv(plan)
    csv_str = csv_bytes.decode("utf-8-sig")
    lines = csv_str.strip().splitlines()

    assert lines[1] == "T1,Table 1,G1,A"
    assert lines[2] == "T1,Table 1,G2,B"
    assert lines[3] == "T2,Table 2,G3,C"


# ============ Integration Tests ============

def test_export_success_finalized_plan(tmp_path):
    """Export returns CSV for valid finalized plan."""
    _engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, version=1)
        _add_guest(db, "G1", "Asha")
        _add_guest(db, "G2", "Bala")
        _add_table(db, "T1", 4, name="Table 1")
        _add_table(db, "T2", 4, name="Table 2")
        db.commit()

        plan_id = _save_plan(
            db,
            [
                SeatingAssignmentSchema(guest_id="G1", table_id="T1"),
                SeatingAssignmentSchema(guest_id="G2", table_id="T2"),
            ],
            status="finalized",
            score=100.0,
            finalized_at=datetime.now(UTC).replace(tzinfo=None),
        )

    with _make_client(session_factory) as client:
        response = client.get(f"/api/events/W001/plans/{plan_id}/export")

    assert response.status_code == 200
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert "attachment; filename=" in response.headers["content-disposition"]

    csv_str = response.content.decode("utf-8-sig")
    lines = csv_str.strip().splitlines()
    assert lines[0] == "table_id,table_name,guest_id,guest_name"
    assert "T1,Table 1,G1,Asha" in lines
    assert "T2,Table 2,G2,Bala" in lines


def test_export_rejects_outdated_plan(tmp_path):
    """Export returns 409 for outdated plan (event version changed)."""
    _engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, version=1)
        _add_guest(db, "G1", "Asha")
        _add_table(db, "T1", 4)
        db.commit()

        plan_id = _save_plan(
            db,
            [SeatingAssignmentSchema(guest_id="G1", table_id="T1")],
            status="finalized",
            score=100.0,
            finalized_at=datetime.now(UTC).replace(tzinfo=None),
        )

        # Bump event version
        db.query(WeddingEvent).filter(WeddingEvent.event_id == "W001").update({WeddingEvent.version: 2})
        db.commit()

    with _make_client(session_factory) as client:
        response = client.get(f"/api/events/W001/plans/{plan_id}/export")

    assert response.status_code == 409
    assert "outdated" in response.json()["detail"].lower()


def test_export_rejects_invalid_plan(tmp_path):
    """Export returns 409 for invalid plan (validation_report.valid = false)."""
    _engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, version=1)
        _add_guest(db, "G1", "Asha")
        _add_table(db, "T1", 4)
        db.commit()

        plan_id = _save_plan(
            db,
            [SeatingAssignmentSchema(guest_id="G1", table_id="T1")],
            status="finalized",
            score=100.0,
            validation_report={"valid": False, "violations": ["capacity exceeded"]},
            finalized_at=datetime.now(UTC).replace(tzinfo=None),
        )

    with _make_client(session_factory) as client:
        response = client.get(f"/api/events/W001/plans/{plan_id}/export")

    assert response.status_code == 409
    assert "invalid" in response.json()["detail"].lower()


def test_export_rejects_unfinalized_plan(tmp_path):
    """Export returns 409 for draft plan (not finalized)."""
    _engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, version=1)
        _add_guest(db, "G1", "Asha")
        _add_table(db, "T1", 4)
        db.commit()

        plan_id = _save_plan(
            db,
            [SeatingAssignmentSchema(guest_id="G1", table_id="T1")],
            status="draft",
            score=100.0,
        )

    with _make_client(session_factory) as client:
        response = client.get(f"/api/events/W001/plans/{plan_id}/export")

    assert response.status_code == 409
    assert "finalized" in response.json()["detail"].lower()


def test_export_cross_event_isolation(tmp_path):
    """Export returns 404 for plan from different event."""
    _engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, version=1)
        db.add(WeddingEvent(event_id="W002", name="Wedding 2", version=1))
        _add_guest(db, "G1", "Asha")
        _add_table(db, "T1", 4)
        db.commit()

        plan_id = _save_plan(
            db,
            [SeatingAssignmentSchema(guest_id="G1", table_id="T1")],
            status="finalized",
            score=100.0,
            finalized_at=datetime.now(UTC).replace(tzinfo=None),
        )

    with _make_client(session_factory) as client:
        response = client.get(f"/api/events/W002/plans/{plan_id}/export")

    assert response.status_code == 404
    assert "not found" in response.json()["detail"].lower()


def test_export_missing_plan(tmp_path):
    """Export returns 404 for nonexistent plan."""
    _engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, version=1)
        _add_guest(db, "G1", "Asha")
        _add_table(db, "T1", 4)
        db.commit()

    with _make_client(session_factory) as client:
        response = client.get("/api/events/W001/plans/nonexistent/export")

    assert response.status_code == 404
    assert "not found" in response.json()["detail"].lower()


def test_export_special_characters_in_names(tmp_path):
    """Export handles Unicode and special characters in names."""
    _engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, version=1)
        _add_guest(db, "G1", "Shanti \u0926\u0947\u0935\u093f")
        _add_table(db, "T1", 4, name="Table \u00e9")
        db.commit()

        plan_id = _save_plan(
            db,
            [SeatingAssignmentSchema(guest_id="G1", table_id="T1")],
            status="finalized",
            score=100.0,
            finalized_at=datetime.now(UTC).replace(tzinfo=None),
        )

    with _make_client(session_factory) as client:
        response = client.get(f"/api/events/W001/plans/{plan_id}/export")

    assert response.status_code == 200
    csv_str = response.content.decode("utf-8-sig")
    assert "Shanti \u0926\u0947\u0935\u093f" in csv_str
    assert "Table \u00e9" in csv_str


def test_export_formula_injection_escaped(tmp_path):
    """Export escapes formula injection in guest and table names."""
    _engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, version=1)
        _add_guest(db, "G1", "=1+1")
        _add_table(db, "T1", 4, name="@table")
        db.commit()

        plan_id = _save_plan(
            db,
            [SeatingAssignmentSchema(guest_id="G1", table_id="T1")],
            status="finalized",
            score=100.0,
            finalized_at=datetime.now(UTC).replace(tzinfo=None),
        )

    with _make_client(session_factory) as client:
        response = client.get(f"/api/events/W001/plans/{plan_id}/export")

    assert response.status_code == 200
    csv_str = response.content.decode("utf-8-sig")
    assert "'=1+1" in csv_str
    assert "'@table" in csv_str


def test_export_read_only_no_mutation(tmp_path):
    """Export does not modify database or increment version."""
    _engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, version=1)
        _add_guest(db, "G1", "Asha")
        _add_table(db, "T1", 4)
        db.commit()

        plan_id = _save_plan(
            db,
            [SeatingAssignmentSchema(guest_id="G1", table_id="T1")],
            status="finalized",
            score=100.0,
            finalized_at=datetime.now(UTC).replace(tzinfo=None),
        )

        # Capture state before export
        with session_factory() as db:
            event_before = db.get(WeddingEvent, "W001").version
            plan_count_before = db.scalar(select(func.count()).select_from(SeatingPlan))
            assignment_count_before = db.scalar(select(func.count()).select_from(SeatingAssignment))

    with _make_client(session_factory) as client:
        # Call export multiple times
        for _ in range(3):
            response = client.get(f"/api/events/W001/plans/{plan_id}/export")
            assert response.status_code == 200

    with session_factory() as db:
        event_after = db.get(WeddingEvent, "W001").version
        plan_count_after = db.scalar(select(func.count()).select_from(SeatingPlan))
        assignment_count_after = db.scalar(select(func.count()).select_from(SeatingAssignment))

    # No mutations
    assert event_after == event_before
    assert plan_count_after == plan_count_before
    assert assignment_count_after == assignment_count_before


def test_export_event_not_found(tmp_path):
    """Export returns 404 for nonexistent event."""
    _engine, session_factory = _session_factory(tmp_path)

    with _make_client(session_factory) as client:
        response = client.get("/api/events/UNKNOWN/plans/P123/export")

    assert response.status_code == 404
    assert "not found" in response.json()["detail"].lower()


def test_export_csv_contains_only_specified_columns(tmp_path):
    """Export CSV contains exactly the 4 specified columns in correct order."""
    _engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, version=1)
        _add_guest(db, "G1", "Asha")
        _add_table(db, "T1", 4, name="Table 1")
        db.commit()

        plan_id = _save_plan(
            db,
            [SeatingAssignmentSchema(guest_id="G1", table_id="T1")],
            status="finalized",
            score=100.0,
            finalized_at=datetime.now(UTC).replace(tzinfo=None),
        )

    with _make_client(session_factory) as client:
        response = client.get(f"/api/events/W001/plans/{plan_id}/export")

    assert response.status_code == 200
    csv_str = response.content.decode("utf-8-sig")
    lines = csv_str.strip().splitlines()

    # Only 4 columns
    header = lines[0].split(",")
    assert header == ["table_id", "table_name", "guest_id", "guest_name"]

    # Data row has 4 fields
    data = lines[1].split(",")
    assert len(data) == 4
    assert data[0] == "T1"
    assert data[1] == "Table 1"
    assert data[2] == "G1"
    assert data[3] == "Asha"