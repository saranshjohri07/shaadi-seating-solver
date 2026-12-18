from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker

from app.api.seating import router as seating_router
from app.core.database import Base, get_db
from app.core.exceptions import DomainError
from app.models.wedding import (
    OptimizationJob,
    SeatingAssignment,
    SeatingPlan,
    WeddingEvent,
)
from app.repositories import seating_repository
from app.schemas.guest import Guest as GuestSchema
from app.schemas.seating import OptimizationInput
from app.schemas.seating import SeatingAssignment as SeatingAssignmentSchema
from app.schemas.venue import VenueTable as VenueTableSchema


def _enable_foreign_keys(dbapi_connection, _connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def _session_factory(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'seating_manual.db'}",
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


def _snapshot(event_version=1):
    data = OptimizationInput(
        event_id="W001",
        event_version=event_version,
        guests=[
            GuestSchema(
                guest_id="G1",
                event_id="W001",
                name="Asha",
                rsvp_status="confirmed",
                preferences={"preferred_zone": "warm"},
            ),
            GuestSchema(
                guest_id="G2",
                event_id="W001",
                name="Bala",
                rsvp_status="confirmed",
            ),
            GuestSchema(
                guest_id="G3",
                event_id="W001",
                name="Chitra",
                rsvp_status="confirmed",
            ),
        ],
        tables=[
            VenueTableSchema(
                table_id="T1",
                event_id="W001",
                name="Table 1",
                capacity=2,
                zone="normal",
            ),
            VenueTableSchema(
                table_id="T2",
                event_id="W001",
                name="Table 2",
                capacity=2,
                zone="warm",
            ),
        ],
    )
    return data.model_dump(mode="json")


def _initial_assignments():
    return [
        SeatingAssignmentSchema(guest_id="G1", table_id="T1"),
        SeatingAssignmentSchema(guest_id="G2", table_id="T1"),
        SeatingAssignmentSchema(guest_id="G3", table_id="T2"),
    ]


def _save_plan(
    db,
    assignments,
    *,
    input_version=1,
    score=None,
    validation_report=None,
):
    plan = seating_repository.save_plan(
        db,
        event_id="W001",
        input_version=input_version,
        solver_status="OPTIMAL",
        preference_score=score,
        validation_report=validation_report
        or {"valid": True, "violations": []},
        input_snapshot=_snapshot(input_version),
        assignments=assignments,
        status="draft",
    )
    db.commit()
    return plan.plan_id


def _plan_state(session_factory, plan_id):
    with session_factory() as db:
        plan = seating_repository.get_plan(db, "W001", plan_id)
        assignments = seating_repository.list_plan_assignments(
            db, "W001", plan_id
        )
        return {
            "input_version": plan.input_version,
            "status": plan.status,
            "solver_status": plan.solver_status,
            "preference_score": plan.preference_score,
            "validation_report": plan.validation_report,
            "input_snapshot": plan.input_snapshot,
            "finalized_at": plan.finalized_at,
            "assignments": [
                (item.guest_id, item.table_id, item.locked)
                for item in assignments
            ],
        }


def _db_state(session_factory):
    with session_factory() as db:
        event_row = db.get(WeddingEvent, "W001")
        event_state = (
            event_row.version,
            event_row.status,
            event_row.name,
        )
        plan_ids = [
            plan.plan_id
            for plan in db.scalars(
                select(SeatingPlan).order_by(SeatingPlan.plan_id)
            ).all()
        ]
        assignment_count = db.scalar(
            select(func.count()).select_from(SeatingAssignment)
        )
        job_count = db.scalar(select(func.count()).select_from(OptimizationJob))
        return {
            "event": event_state,
            "plan_ids": plan_ids,
            "plans": [_plan_state(session_factory, pid) for pid in plan_ids],
            "assignment_count": assignment_count,
            "job_count": job_count,
        }


def _assert_snapshot_locks_match_assignments(plan_body):
    locked_from_flags = [
        {
            "guest_id": item["guest_id"],
            "table_id": item["table_id"],
            "locked": True,
        }
        for item in plan_body["assignments"]
        if item["locked"]
    ]
    assert (
        plan_body["input_snapshot"]["locked_assignments"]
        == locked_from_flags
    )


def test_preview_has_no_side_effects_and_reports_score_delta(tmp_path):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db)
        plan_id = _save_plan(db, _initial_assignments(), score=0.0)

    before = _db_state(session_factory)
    with _make_client(session_factory) as client:
        valid = client.post(
            f"/api/events/W001/plans/{plan_id}/preview-move",
            json={"guest_id": "G1", "table_id": "T2", "event_version": 1},
        )
        assert valid.status_code == 200
        assert valid.json() == {
            "valid": True,
            "violations": [],
            "score_delta": 100.0,
        }

        invalid = client.post(
            f"/api/events/W001/plans/{plan_id}/preview-move",
            json={"guest_id": "G3", "table_id": "T1", "event_version": 1},
        )
        assert invalid.status_code == 200
        body = invalid.json()
        assert body["valid"] is False
        assert body["violations"]
        assert body["score_delta"] is None

    assert _db_state(session_factory) == before
    engine.dispose()


def test_invalid_move_apply_writes_nothing(tmp_path):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db)
        plan_id = _save_plan(db, _initial_assignments(), score=0.0)

    before = _db_state(session_factory)
    source_before = _plan_state(session_factory, plan_id)
    with _make_client(session_factory) as client:
        response = client.post(
            f"/api/events/W001/plans/{plan_id}/moves",
            json={"guest_id": "G3", "table_id": "T1", "event_version": 1},
        )
        assert response.status_code == 409
        assert response.json()["detail"].startswith("Invalid move:")

    assert _db_state(session_factory) == before
    assert _plan_state(session_factory, plan_id) == source_before
    engine.dispose()


def test_valid_apply_saves_derived_draft_and_preserves_source(tmp_path):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db)
        source_id = _save_plan(db, _initial_assignments(), score=0.0)

    source_before = _plan_state(session_factory, source_id)
    with _make_client(session_factory) as client:
        response = client.post(
            f"/api/events/W001/plans/{source_id}/moves",
            json={"guest_id": "G1", "table_id": "T2", "event_version": 1},
        )
        assert response.status_code == 201
        body = response.json()
        derived_id = body["plan_id"]
        assert derived_id != source_id
        assert body["status"] == "draft"
        assert body["input_version"] == 1
        assert body["preference_score"] == 100.0
        assert body["validation_report"] == {
            "valid": True,
            "violations": [],
        }
        assert body["assignments"] == [
            {"guest_id": "G1", "table_id": "T2", "locked": False},
            {"guest_id": "G2", "table_id": "T1", "locked": False},
            {"guest_id": "G3", "table_id": "T2", "locked": False},
        ]
        assert body["finalized_at"] is None
        _assert_snapshot_locks_match_assignments(body)

    assert _plan_state(session_factory, source_id) == source_before
    with session_factory() as db:
        assert len(seating_repository.list_plans(db, "W001")) == 2
    engine.dispose()


def test_stale_apply_is_rejected_for_each_version_check(tmp_path, monkeypatch):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db)
        plan_id = _save_plan(db, _initial_assignments(), score=0.0)

    before = _db_state(session_factory)
    with _make_client(session_factory) as client:
        wrong_version = client.post(
            f"/api/events/W001/plans/{plan_id}/moves",
            json={"guest_id": "G1", "table_id": "T2", "event_version": 2},
        )
        assert wrong_version.status_code == 409
        assert "version mismatch" in wrong_version.json()["detail"].lower()

        monkeypatch.setattr(
            seating_repository,
            "lock_event_version",
            lambda _db, _event_id, _version: False,
        )
        wrong_lock = client.post(
            f"/api/events/W001/plans/{plan_id}/moves",
            json={"guest_id": "G1", "table_id": "T2", "event_version": 1},
        )
        assert wrong_lock.status_code == 409
        assert "concurrently" in wrong_lock.json()["detail"].lower()
        monkeypatch.undo()

        with session_factory() as db:
            event = db.get(WeddingEvent, "W001")
            event.version = 2
            db.commit()
        outdated = client.post(
            f"/api/events/W001/plans/{plan_id}/moves",
            json={"guest_id": "G1", "table_id": "T2", "event_version": 2},
        )
        assert outdated.status_code == 409
        assert "outdated" in outdated.json()["detail"].lower()

        stale_preview = client.post(
            f"/api/events/W001/plans/{plan_id}/preview-move",
            json={"guest_id": "G1", "table_id": "T2", "event_version": 2},
        )
        assert stale_preview.status_code == 409

    with session_factory() as db:
        assert len(seating_repository.list_plans(db, "W001")) == 1
    assert _plan_state(session_factory, plan_id) == before["plans"][0]
    engine.dispose()


def test_stale_and_invalid_finalize_are_rejected(tmp_path):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db)
        valid_plan_id = _save_plan(db, _initial_assignments(), score=0.0)
        invalid_plan_id = _save_plan(
            db,
            [
                SeatingAssignmentSchema(guest_id="G1", table_id="T1"),
                SeatingAssignmentSchema(guest_id="G2", table_id="T1"),
            ],
            score=0.0,
        )

    before = _db_state(session_factory)
    with _make_client(session_factory) as client:
        wrong_version = client.post(
            f"/api/events/W001/plans/{valid_plan_id}/finalize",
            json={"event_version": 2},
        )
        assert wrong_version.status_code == 409

        invalid = client.post(
            f"/api/events/W001/plans/{invalid_plan_id}/finalize",
            json={"event_version": 1},
        )
        assert invalid.status_code == 409
        assert "invalid" in invalid.json()["detail"].lower()

        with session_factory() as db:
            event = db.get(WeddingEvent, "W001")
            event.version = 2
            db.commit()
        stale = client.post(
            f"/api/events/W001/plans/{valid_plan_id}/finalize",
            json={"event_version": 2},
        )
        assert stale.status_code == 409
        assert "outdated" in stale.json()["detail"].lower()

    with session_factory() as db:
        for plan_id in (valid_plan_id, invalid_plan_id):
            plan = seating_repository.get_plan(db, "W001", plan_id)
            assert plan.status == "draft"
            assert plan.finalized_at is None
        assert len(seating_repository.list_plans(db, "W001")) == 2
    assert _db_state(session_factory)["plans"][0]["assignments"] == (
        before["plans"][0]["assignments"]
    )
    engine.dispose()


def test_lock_then_unlock_round_trip_keeps_snapshot_consistent(tmp_path):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db)
        source_id = _save_plan(db, _initial_assignments(), score=0.0)

    source_before = _plan_state(session_factory, source_id)
    with _make_client(session_factory) as client:
        locked = client.patch(
            f"/api/events/W001/plans/{source_id}"
            "/assignments/G1/lock",
            json={"locked": True, "event_version": 1},
        )
        assert locked.status_code == 200
        locked_body = locked.json()
        locked_id = locked_body["plan_id"]
        assert locked_id != source_id
        assert next(
            item
            for item in locked_body["assignments"]
            if item["guest_id"] == "G1"
        )["locked"] is True
        _assert_snapshot_locks_match_assignments(locked_body)
        assert locked_body["input_snapshot"]["locked_assignments"] == [
            {"guest_id": "G1", "table_id": "T1", "locked": True}
        ]

        locked_move = client.post(
            f"/api/events/W001/plans/{locked_id}/moves",
            json={"guest_id": "G1", "table_id": "T2", "event_version": 1},
        )
        assert locked_move.status_code == 409

        unlocked = client.patch(
            f"/api/events/W001/plans/{locked_id}"
            "/assignments/G1/lock",
            json={"locked": False, "event_version": 1},
        )
        assert unlocked.status_code == 200
        unlocked_body = unlocked.json()
        assert unlocked_body["plan_id"] != locked_id
        assert all(
            item["locked"] is False
            for item in unlocked_body["assignments"]
        )
        assert unlocked_body["input_snapshot"]["locked_assignments"] == []
        _assert_snapshot_locks_match_assignments(unlocked_body)

        unknown = client.patch(
            f"/api/events/W001/plans/{unlocked_body['plan_id']}"
            "/assignments/NOPE/lock",
            json={"locked": True, "event_version": 1},
        )
        assert unknown.status_code == 409

    assert _plan_state(session_factory, source_id) == source_before
    with session_factory() as db:
        assert len(seating_repository.list_plans(db, "W001")) == 3
    engine.dispose()


def test_finalize_keeps_earlier_finalized_and_latest_is_deterministic(
    tmp_path,
):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db)
        first_id = _save_plan(db, _initial_assignments(), score=0.0)
        second_id = _save_plan(
            db,
            [
                SeatingAssignmentSchema(guest_id="G1", table_id="T2"),
                SeatingAssignmentSchema(guest_id="G2", table_id="T1"),
                SeatingAssignmentSchema(guest_id="G3", table_id="T2"),
            ],
            score=100.0,
        )

    with _make_client(session_factory) as client:
        no_finalized = client.get("/api/events/W001/plans/latest-finalized")
        assert no_finalized.status_code == 404

        first = client.post(
            f"/api/events/W001/plans/{first_id}/finalize",
            json={"event_version": 1},
        )
        assert first.status_code == 200
        first_body = first.json()
        assert first_body["status"] == "finalized"
        assert first_body["finalized_at"] is not None
        first_finalized_at = first_body["finalized_at"]

        with session_factory() as db:
            event = db.get(WeddingEvent, "W001")
            assert event.status == "draft"
            assert event.version == 1
            assert seating_repository.get_plan(
                db, "W001", second_id
            ).status == "draft"

        second = client.post(
            f"/api/events/W001/plans/{second_id}/finalize",
            json={"event_version": 1},
        )
        assert second.status_code == 200
        assert second.json()["status"] == "finalized"

        first_after = client.get(f"/api/events/W001/plans/{first_id}").json()
        assert first_after["status"] == "finalized"
        assert first_after["finalized_at"] == first_finalized_at

        latest = client.get("/api/events/W001/plans/latest-finalized")
        assert latest.status_code == 200
        assert latest.json()["plan_id"] == second_id

        repeat = client.post(
            f"/api/events/W001/plans/{first_id}/finalize",
            json={"event_version": 1},
        )
        assert repeat.status_code == 200
        assert repeat.json()["finalized_at"] == first_finalized_at
        with session_factory() as db:
            assert len(seating_repository.list_plans(db, "W001")) == 2

        tied_at = datetime(2026, 1, 1)
        with session_factory() as db:
            for plan_id in (first_id, second_id):
                plan = seating_repository.get_plan(db, "W001", plan_id)
                seating_repository.update_plan(
                    db, plan, {"finalized_at": tied_at}
                )
            db.commit()
            expected = seating_repository.get_latest_finalized_plan(
                db, "W001"
            ).plan_id
            assert expected == max(first_id, second_id)
            assert (
                seating_repository.get_latest_finalized_plan(
                    db, "W001"
                ).plan_id
                == expected
            )

    engine.dispose()
