import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.api.seating import router as seating_router
from app.core.database import Base, get_db
from app.core.exceptions import DomainError
from app.models.wedding import (
    Guest,
    OptimizationJob,
    SeatingAssignment,
    SeatingPlan,
    VenueTable,
    WeddingEvent,
)
from app.repositories import seating_repository
from app.schemas.guest import Guest as GuestSchema
from app.schemas.seating import (
    OptimizationInput,
    OptimizationMode,
    OptimizationResult,
    SolverStatus,
    ValidationReport,
)
from app.schemas.seating import SeatingAssignment as SeatingAssignmentSchema
from app.schemas.venue import VenueTable as VenueTableSchema
from app.services import seating_service
from app.services.seating_service import get_job_executor


def _enable_foreign_keys(dbapi_connection, _connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def _session_factory(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'seating_jobs.db'}",
        connect_args={"check_same_thread": False},
    )
    event.listen(engine, "connect", _enable_foreign_keys)
    Base.metadata.create_all(engine)
    return engine, sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False
    )


class _SyncExecutor:
    def __init__(self):
        self.calls = []

    def submit(self, fn, *args, **kwargs):
        self.calls.append((fn, args, kwargs))
        return fn(*args, **kwargs)


def _make_client(session_factory, executor=None):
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
    if executor is not None:
        app.dependency_overrides[get_job_executor] = lambda: executor
    return TestClient(app)


def _seed_event(db, event_id="W001", version=1):
    db.add(WeddingEvent(event_id=event_id, name="Wedding", version=version))
    db.commit()


def _seed_wedding(db):
    db.add(WeddingEvent(event_id="W001", name="Wedding", version=1))
    db.flush()
    db.add(
        Guest(
            guest_id="G001",
            event_id="W001",
            name="Asha",
            rsvp_status="confirmed",
            requirements={},
            preferences={"preferred_zone": "warm"},
        )
    )
    db.add(
        VenueTable(
            table_id="T001",
            event_id="W001",
            name="Table 1",
            capacity=4,
            zone="warm",
            wheelchair_spaces=0,
            position={},
            available=True,
        )
    )
    db.commit()


def _small_input(event_version=1):
    return OptimizationInput(
        event_id="W001",
        event_version=event_version,
        guests=[
            GuestSchema(
                guest_id="G001",
                event_id="W001",
                name="Asha",
                rsvp_status="confirmed",
                preferences={"preferred_zone": "warm"},
            )
        ],
        tables=[
            VenueTableSchema(
                table_id="T001",
                event_id="W001",
                name="Table 1",
                capacity=4,
                zone="warm",
            )
        ],
    )


def _create_job(db, data):
    job = seating_repository.create_job(
        db,
        event_id=data.event_id,
        input_version=data.event_version,
        mode="generate",
        request_payload={
            "request": {
                "mode": "generate",
                "event_version": data.event_version,
                "previous_plan_id": None,
            },
            "input_snapshot": data.model_dump(mode="json"),
            "result": None,
        },
    )
    db.commit()
    return job.job_id


def _solver_result(
    status,
    assignments=None,
    diagnostics=None,
    preference_score=None,
    validation_valid=True,
    validation_violations=None,
):
    return OptimizationResult(
        solver_status=status,
        assignments=assignments or [],
        validation_report=ValidationReport(
            valid=validation_valid,
            violations=validation_violations or [],
        ),
        preference_score=preference_score,
        moved_guest_count=0,
        runtime_seconds=0.25,
        diagnostics=diagnostics or [],
    )


def _add_guest(
    db,
    guest_id,
    *,
    name=None,
    rsvp_status="confirmed",
    warm=False,
    preferred_zone=None,
):
    db.add(
        Guest(
            guest_id=guest_id,
            event_id="W001",
            name=name or f"Guest {guest_id}",
            rsvp_status=rsvp_status,
            requirements={"warm_seating": "required" if warm else "none"},
            preferences={"preferred_zone": preferred_zone},
        )
    )


def _add_table(
    db,
    table_id,
    capacity,
    *,
    zone="normal",
    available=True,
):
    db.add(
        VenueTable(
            table_id=table_id,
            event_id="W001",
            name=f"Table {table_id}",
            capacity=capacity,
            zone=zone,
            wheelchair_spaces=0,
            position={},
            available=available,
        )
    )


def _save_plan(db, assignments, names, *, input_version=1, score=None):
    plan = seating_repository.save_plan(
        db,
        event_id="W001",
        input_version=input_version,
        solver_status="OPTIMAL",
        preference_score=score,
        validation_report={"valid": True, "violations": []},
        input_snapshot={
            "event_id": "W001",
            "guests": [
                {"guest_id": guest_id, "name": name}
                for guest_id, name in names.items()
            ],
        },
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
            "assignments": [
                (item.guest_id, item.table_id, item.locked)
                for item in assignments
            ],
        }


def _create_and_poll_reflow(client, *, event_version, previous_plan_id):
    created = client.post(
        "/api/events/W001/optimization-jobs",
        json={
            "mode": "reflow",
            "event_version": event_version,
            "previous_plan_id": previous_plan_id,
        },
    )
    assert created.status_code == 202
    job_id = created.json()["job_id"]
    polled = client.get(f"/api/events/W001/optimization-jobs/{job_id}")
    assert polled.status_code == 200
    return polled.json()


def test_create_and_poll_job(tmp_path, monkeypatch):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_wedding(db)

    def fake_optimize(_data):
        return _solver_result(
            SolverStatus.OPTIMAL,
            assignments=[
                SeatingAssignmentSchema(guest_id="G001", table_id="T001")
            ],
            diagnostics=["solver finished"],
        )

    monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
    monkeypatch.setattr(seating_service, "optimize_seating", fake_optimize)

    with _make_client(session_factory, _SyncExecutor()) as client:
        created = client.post(
            "/api/events/W001/optimization-jobs",
            json={"mode": "generate", "event_version": 1},
        )
        assert created.status_code == 202
        body = created.json()
        assert body["status"] == "queued"
        job_id = body["job_id"]

        polled = client.get(f"/api/events/W001/optimization-jobs/{job_id}")
        assert polled.status_code == 200
        result = polled.json()
        assert result["status"] == "completed"
        assert result["plan_id"] is not None
        assert result["solver_status"] == "OPTIMAL"
        assert result["diagnostics"] == ["solver finished"]
    engine.dispose()


def test_plan_persisted_and_read_through_new_session(tmp_path, monkeypatch):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, "W001", version=1)
        job_id = _create_job(db, _small_input())
        snapshot = seating_repository.get_job_by_id(
            db, job_id
        ).request_payload["input_snapshot"]

    def fake_optimize(_data):
        return _solver_result(
            SolverStatus.FEASIBLE,
            assignments=[
                SeatingAssignmentSchema(guest_id="G001", table_id="T001")
            ],
            diagnostics=["plan ready"],
        )

    monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
    monkeypatch.setattr(seating_service, "optimize_seating", fake_optimize)
    seating_service.run_job(job_id)

    with session_factory() as db:
        job = seating_repository.get_job_by_id(db, job_id)
        plan_id = job.plan_id
    assert plan_id is not None

    with _make_client(session_factory) as client:
        listed = client.get("/api/events/W001/plans")
        assert listed.status_code == 200
        summaries = listed.json()
        assert len(summaries) == 1
        assert summaries[0]["plan_id"] == plan_id
        assert summaries[0]["status"] == "draft"
        assert summaries[0]["outdated"] is False

        detail = client.get(f"/api/events/W001/plans/{plan_id}")
        assert detail.status_code == 200
        body = detail.json()
        assert body["plan_id"] == plan_id
        assert body["event_id"] == "W001"
        assert body["input_version"] == 1
        assert body["outdated"] is False
        assert body["validation_report"] == {
            "valid": True,
            "violations": [],
        }
        assert body["assignments"] == [
            {"guest_id": "G001", "table_id": "T001", "locked": False}
        ]
        assert body["input_snapshot"] == snapshot

    with session_factory() as db:
        event = db.get(WeddingEvent, "W001")
        event.version += 1
        db.commit()

    with _make_client(session_factory) as client:
        listed = client.get("/api/events/W001/plans").json()
        assert listed[0]["outdated"] is True
        detail = client.get(f"/api/events/W001/plans/{plan_id}").json()
        assert detail["outdated"] is True
    engine.dispose()


def test_mid_solve_edit_marks_job_stale(tmp_path, monkeypatch):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, "W001", version=1)
        job_id = _create_job(db, _small_input())

    def fake_optimize(_data):
        with session_factory() as other:
            event = other.get(WeddingEvent, "W001")
            event.version += 1
            other.commit()
        return _solver_result(
            SolverStatus.OPTIMAL,
            assignments=[
                SeatingAssignmentSchema(guest_id="G001", table_id="T001")
            ],
            diagnostics=["solved before edit"],
        )

    monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
    monkeypatch.setattr(seating_service, "optimize_seating", fake_optimize)
    seating_service.run_job(job_id)

    with session_factory() as db:
        job = seating_repository.get_job_by_id(db, job_id)
        assert job.status == "stale"
        assert job.plan_id is None
        assert job.error is None
        result = job.request_payload["result"]
        assert result["solver_status"] == "OPTIMAL"
        assert result["diagnostics"] == ["solved before edit"]
        assert seating_repository.list_plans(db, "W001") == []
        assert db.scalars(select(SeatingAssignment)).all() == []
        assert db.get(WeddingEvent, "W001").version == 2
    engine.dispose()


def test_failure_after_plan_flush_leaves_no_plan_rows(
    tmp_path, monkeypatch
):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, "W001", version=1)
        job_id = _create_job(db, _small_input())

    saved = {"called": False}
    original_save_plan = seating_repository.save_plan

    def record_save_plan(*args, **kwargs):
        saved["called"] = True
        return original_save_plan(*args, **kwargs)

    original_update_job = seating_repository.update_job

    def fail_completion_update(db, job, data):
        if data.get("status") == "completed":
            raise RuntimeError("simulated failure after plan flush")
        return original_update_job(db, job, data)

    def fake_optimize(_data):
        return _solver_result(
            SolverStatus.OPTIMAL,
            assignments=[
                SeatingAssignmentSchema(guest_id="G001", table_id="T001")
            ],
        )

    monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
    monkeypatch.setattr(seating_service, "optimize_seating", fake_optimize)
    monkeypatch.setattr(
        seating_repository, "save_plan", record_save_plan
    )
    monkeypatch.setattr(
        seating_repository, "update_job", fail_completion_update
    )

    seating_service.run_job(job_id)

    assert saved["called"] is True
    with session_factory() as db:
        job = seating_repository.get_job_by_id(db, job_id)
        assert job.status == "failed"
        assert job.plan_id is None
        assert job.error == "Optimization job failed due to an internal error"
        assert db.scalars(select(SeatingPlan)).all() == []
        assert db.scalars(select(SeatingAssignment)).all() == []
        assert db.get(WeddingEvent, "W001").version == 1
    engine.dispose()


def test_corrupt_solver_result_is_rejected(tmp_path, monkeypatch):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, "W001", version=1)
        job_id = _create_job(db, _small_input())

    def fake_optimize(_data):
        return _solver_result(
            SolverStatus.OPTIMAL,
            assignments=[
                SeatingAssignmentSchema(guest_id="G001", table_id="T999")
            ],
            diagnostics=["solver claims valid"],
            validation_valid=True,
        )

    monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
    monkeypatch.setattr(seating_service, "optimize_seating", fake_optimize)
    seating_service.run_job(job_id)

    with session_factory() as db:
        job = seating_repository.get_job_by_id(db, job_id)
        assert job.status == "failed"
        assert job.plan_id is None
        assert "validation" in job.error.lower()
        result = job.request_payload["result"]
        assert result["solver_status"] == "OPTIMAL"
        assert result["validation_report"]["valid"] is False
        assert result["validation_report"]["violations"]
        assert seating_repository.list_plans(db, "W001") == []
    engine.dispose()


@pytest.mark.parametrize(
    "status", [SolverStatus.INFEASIBLE, SolverStatus.UNKNOWN]
)
def test_negative_outcome_completed_with_diagnostics(
    tmp_path, monkeypatch, status
):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, "W001", version=1)
        job_id = _create_job(db, _small_input())

    def fake_optimize(_data):
        return _solver_result(
            status,
            diagnostics=["solver could not publish a plan"],
            validation_valid=False,
            validation_violations=["no plan"],
        )

    monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
    monkeypatch.setattr(seating_service, "optimize_seating", fake_optimize)
    seating_service.run_job(job_id)

    with session_factory() as db:
        job = seating_repository.get_job_by_id(db, job_id)
        assert job.status == "completed"
        assert job.plan_id is None
        assert job.error is None
        result = job.request_payload["result"]
        assert result["solver_status"] == status.value
        assert result["diagnostics"] == ["solver could not publish a plan"]
        assert seating_repository.list_plans(db, "W001") == []

    with _make_client(session_factory) as client:
        response = client.get(
            f"/api/events/W001/optimization-jobs/{job_id}"
        )
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "completed"
        assert body["plan_id"] is None
        assert body["solver_status"] == status.value
        assert body["diagnostics"] == ["solver could not publish a plan"]
    engine.dispose()


def test_create_job_stale_version_returns_409(tmp_path):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, "W001", version=2)

    with _make_client(session_factory, _SyncExecutor()) as client:
        response = client.post(
            "/api/events/W001/optimization-jobs",
            json={"mode": "generate", "event_version": 1},
        )
        assert response.status_code == 409
        assert "version mismatch" in response.json()["detail"].lower()
    engine.dispose()


def test_wrong_event_plan_returns_404(tmp_path):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, "W001")
        _seed_event(db, "W002")
        plan = seating_repository.save_plan(
            db,
            event_id="W001",
            input_version=1,
            solver_status="OPTIMAL",
            preference_score=None,
            validation_report={"valid": True, "violations": []},
            input_snapshot={"event_id": "W001"},
            assignments=[],
            status="draft",
        )
        plan_id = plan.plan_id
        db.commit()

    with _make_client(session_factory) as client:
        response = client.get(f"/api/events/W002/plans/{plan_id}")
        assert response.status_code == 404
        assert response.json() == {"detail": "Plan not found"}
        own = client.get(f"/api/events/W001/plans/{plan_id}")
        assert own.status_code == 200
    engine.dispose()


def test_request_and_snapshot_unchanged_after_result_recorded(
    tmp_path, monkeypatch
):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, "W001", version=1)
        job_id = _create_job(db, _small_input())
        original = seating_repository.get_job_by_id(
            db, job_id
        ).request_payload
        original_request = original["request"]
        original_snapshot = original["input_snapshot"]

    def fake_optimize(_data):
        return _solver_result(
            SolverStatus.OPTIMAL,
            assignments=[
                SeatingAssignmentSchema(guest_id="G001", table_id="T001")
            ],
        )

    monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
    monkeypatch.setattr(seating_service, "optimize_seating", fake_optimize)
    seating_service.run_job(job_id)

    with session_factory() as db:
        job = seating_repository.get_job_by_id(db, job_id)
        assert job.request_payload["request"] == original_request
        assert job.request_payload["input_snapshot"] == original_snapshot
        assert job.request_payload["result"] is not None
        assert job.request_payload["result"]["solver_status"] == "OPTIMAL"
    engine.dispose()


def test_reflow_job_zero_move_insertion_and_original_plan_unchanged(
    tmp_path, monkeypatch
):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, "W001", version=2)
        _add_guest(
            db, "A", name="Asha", preferred_zone="warm"
        )
        _add_guest(
            db, "B", name="Rohan", preferred_zone="warm"
        )
        _add_guest(db, "NEW", name="Meera")
        _add_table(db, "T1", 3, zone="warm")
        previous_plan_id = _save_plan(
            db,
            [
                SeatingAssignmentSchema(guest_id="A", table_id="T1"),
                SeatingAssignmentSchema(guest_id="B", table_id="T1"),
            ],
            {"A": "Asha", "B": "Rohan"},
            input_version=1,
            score=100.0,
        )

    before = _plan_state(session_factory, previous_plan_id)
    monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
    with _make_client(session_factory, _SyncExecutor()) as client:
        job = _create_and_poll_reflow(
            client,
            event_version=2,
            previous_plan_id=previous_plan_id,
        )
        assert job["status"] == "completed"
        assert job["plan_id"] is not None
        assert job["solver_status"] in ("OPTIMAL", "FEASIBLE")
        plan_id = job["plan_id"]
        assert plan_id != previous_plan_id

        detail = client.get(
            f"/api/events/W001/plans/{plan_id}"
        ).json()
        assert detail["status"] == "draft"
        assert detail["input_version"] == 2
        assert detail["assignments"] == [
            {"guest_id": "A", "table_id": "T1", "locked": False},
            {"guest_id": "B", "table_id": "T1", "locked": False},
            {"guest_id": "NEW", "table_id": "T1", "locked": False},
        ]
        snapshot = detail["input_snapshot"]
        assert snapshot["mode"] == "reflow"
        assert snapshot["previous_assignments"] == [
            {"guest_id": "A", "table_id": "T1", "locked": False},
            {"guest_id": "B", "table_id": "T1", "locked": False},
        ]
        assert snapshot["locked_assignments"] == []

        response = client.get(
            f"/api/events/W001/plans/{plan_id}/diff",
            params={"previous_plan_id": previous_plan_id},
        )
        assert response.status_code == 200
        assert response.json() == {
            "retained": [
                {
                    "guest_id": "A",
                    "name": "Asha",
                    "old_table_id": "T1",
                    "new_table_id": "T1",
                },
                {
                    "guest_id": "B",
                    "name": "Rohan",
                    "old_table_id": "T1",
                    "new_table_id": "T1",
                },
            ],
            "moved": [],
            "new": [
                {
                    "guest_id": "NEW",
                    "name": "Meera",
                    "old_table_id": None,
                    "new_table_id": "T1",
                }
            ],
            "dropped": [],
            "score_delta": 0.0,
            "stability": 100.0,
        }

    with session_factory() as db:
        job_row = seating_repository.get_job_by_id(
            db, job["job_id"]
        )
        envelope = job_row.request_payload
        assert envelope["request"]["mode"] == "reflow"
        assert (
            envelope["request"]["previous_plan_id"]
            == previous_plan_id
        )
        assert envelope["result"]["moved_guest_count"] == 0
        assert envelope["input_snapshot"]["mode"] == "reflow"
    assert _plan_state(session_factory, previous_plan_id) == before
    engine.dispose()


def test_reflow_job_forced_warm_arrival_moves_one_guest(
    tmp_path, monkeypatch
):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, "W001", version=2)
        _add_guest(db, "A")
        _add_guest(db, "B")
        _add_guest(db, "NEW", warm=True)
        _add_table(db, "WARM", 2, zone="warm")
        _add_table(db, "NORMAL", 2)
        previous_plan_id = _save_plan(
            db,
            [
                SeatingAssignmentSchema(guest_id="A", table_id="WARM"),
                SeatingAssignmentSchema(guest_id="B", table_id="WARM"),
            ],
            {"A": "Guest A", "B": "Guest B"},
            input_version=1,
        )

    monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
    with _make_client(session_factory, _SyncExecutor()) as client:
        job = _create_and_poll_reflow(
            client,
            event_version=2,
            previous_plan_id=previous_plan_id,
        )
        assert job["status"] == "completed"
        assert job["plan_id"] is not None
        plan_id = job["plan_id"]
        detail = client.get(
            f"/api/events/W001/plans/{plan_id}"
        ).json()
        assignments = {
            item["guest_id"]: item["table_id"]
            for item in detail["assignments"]
        }
        assert assignments["NEW"] == "WARM"
        assert sorted([assignments["A"], assignments["B"]]) == [
            "NORMAL",
            "WARM",
        ]

        diff = client.get(
            f"/api/events/W001/plans/{plan_id}/diff",
            params={"previous_plan_id": previous_plan_id},
        ).json()
        assert len(diff["moved"]) == 1
        assert diff["moved"][0]["old_table_id"] == "WARM"
        assert diff["moved"][0]["new_table_id"] == "NORMAL"
        assert len(diff["retained"]) == 1
        assert diff["new"] == [
            {
                "guest_id": "NEW",
                "name": "Guest NEW",
                "old_table_id": None,
                "new_table_id": "WARM",
            }
        ]
        assert diff["dropped"] == []
        assert diff["score_delta"] is None
        assert diff["stability"] == 50.0

    with session_factory() as db:
        job_row = seating_repository.get_job_by_id(
            db, job["job_id"]
        )
        assert job_row.request_payload["result"][
            "moved_guest_count"
        ] == 1
    engine.dispose()


def test_reflow_job_full_venue_completes_infeasible(
    tmp_path, monkeypatch
):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, "W001", version=2)
        _add_guest(db, "A")
        _add_guest(db, "NEW")
        _add_table(db, "T1", 1)
        previous_plan_id = _save_plan(
            db,
            [SeatingAssignmentSchema(guest_id="A", table_id="T1")],
            {"A": "Guest A"},
            input_version=1,
        )

    monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
    with _make_client(session_factory, _SyncExecutor()) as client:
        job = _create_and_poll_reflow(
            client,
            event_version=2,
            previous_plan_id=previous_plan_id,
        )
        assert job["status"] == "completed"
        assert job["plan_id"] is None
        assert job["solver_status"] == "INFEASIBLE"
        assert job["diagnostics"]

    with session_factory() as db:
        plans = seating_repository.list_plans(db, "W001")
        assert [plan.plan_id for plan in plans] == [previous_plan_id]
    engine.dispose()


def test_reflow_job_cancelled_locked_guest_is_dropped_and_lock_ignored(
    tmp_path, monkeypatch
):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, "W001", version=2)
        _add_guest(db, "A", name="Asha")
        _add_guest(
            db, "GONE", name="Gone Guest", rsvp_status="declined"
        )
        _add_table(db, "T1", 4)
        previous_plan_id = _save_plan(
            db,
            [
                SeatingAssignmentSchema(guest_id="A", table_id="T1"),
                SeatingAssignmentSchema(
                    guest_id="GONE", table_id="T1", locked=True
                ),
            ],
            {"A": "Asha", "GONE": "Gone Guest"},
            input_version=1,
        )

    monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
    with _make_client(session_factory, _SyncExecutor()) as client:
        job = _create_and_poll_reflow(
            client,
            event_version=2,
            previous_plan_id=previous_plan_id,
        )
        assert job["status"] == "completed"
        assert job["plan_id"] is not None
        plan_id = job["plan_id"]
        detail = client.get(
            f"/api/events/W001/plans/{plan_id}"
        ).json()
        assert detail["assignments"] == [
            {"guest_id": "A", "table_id": "T1", "locked": False}
        ]
        snapshot = detail["input_snapshot"]
        assert snapshot["previous_assignments"] == [
            {"guest_id": "A", "table_id": "T1", "locked": False},
            {"guest_id": "GONE", "table_id": "T1", "locked": True},
        ]
        assert snapshot["locked_assignments"] == [
            {"guest_id": "GONE", "table_id": "T1", "locked": True}
        ]

        diff = client.get(
            f"/api/events/W001/plans/{plan_id}/diff",
            params={"previous_plan_id": previous_plan_id},
        ).json()
        assert set(diff) == {
            "retained",
            "moved",
            "new",
            "dropped",
            "score_delta",
            "stability",
        }
        assert diff["retained"] == [
            {
                "guest_id": "A",
                "name": "Asha",
                "old_table_id": "T1",
                "new_table_id": "T1",
            }
        ]
        assert diff["moved"] == []
        assert diff["new"] == []
        assert diff["dropped"] == [
            {
                "guest_id": "GONE",
                "name": "Gone Guest",
                "old_table_id": "T1",
                "new_table_id": None,
            }
        ]
        assert set(diff["dropped"][0]) == {
            "guest_id",
            "name",
            "old_table_id",
            "new_table_id",
        }
        assert diff["score_delta"] is None
        assert diff["stability"] == 100.0

    with session_factory() as db:
        job_row = seating_repository.get_job_by_id(
            db, job["job_id"]
        )
        result = job_row.request_payload["result"]
        assert result["moved_guest_count"] == 0
        assert any(
            "ignored" in item.lower()
            for item in result["diagnostics"]
        )
    engine.dispose()


def test_reflow_job_incompatible_active_lock_completes_infeasible(
    tmp_path, monkeypatch
):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, "W001", version=2)
        _add_guest(db, "A", name="Asha", warm=True)
        _add_table(db, "NORMAL", 2)
        _add_table(db, "WARM", 2, zone="warm")
        previous_plan_id = _save_plan(
            db,
            [
                SeatingAssignmentSchema(
                    guest_id="A", table_id="NORMAL", locked=True
                )
            ],
            {"A": "Asha"},
            input_version=1,
        )

    monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
    with _make_client(session_factory, _SyncExecutor()) as client:
        job = _create_and_poll_reflow(
            client,
            event_version=2,
            previous_plan_id=previous_plan_id,
        )
        assert job["status"] == "completed"
        assert job["plan_id"] is None
        assert job["solver_status"] == "INFEASIBLE"
        assert any(
            "locked" in item.lower() for item in job["diagnostics"]
        )

    with session_factory() as db:
        job_row = seating_repository.get_job_by_id(
            db, job["job_id"]
        )
        locked = job_row.request_payload["input_snapshot"][
            "locked_assignments"
        ]
        assert locked == [
            {"guest_id": "A", "table_id": "NORMAL", "locked": True}
        ]
        assert len(seating_repository.list_plans(db, "W001")) == 1
    engine.dispose()


def test_reflow_job_removed_table_moves_guests(tmp_path, monkeypatch):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, "W001", version=2)
        _add_guest(db, "A")
        _add_guest(db, "B")
        _add_table(db, "NEW", 2)
        previous_plan_id = _save_plan(
            db,
            [
                SeatingAssignmentSchema(guest_id="A", table_id="OLD"),
                SeatingAssignmentSchema(guest_id="B", table_id="OLD"),
            ],
            {"A": "Guest A", "B": "Guest B"},
            input_version=1,
        )

    monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
    with _make_client(session_factory, _SyncExecutor()) as client:
        job = _create_and_poll_reflow(
            client,
            event_version=2,
            previous_plan_id=previous_plan_id,
        )
        assert job["status"] == "completed"
        assert job["plan_id"] is not None
        plan_id = job["plan_id"]
        detail = client.get(
            f"/api/events/W001/plans/{plan_id}"
        ).json()
        assert detail["assignments"] == [
            {"guest_id": "A", "table_id": "NEW", "locked": False},
            {"guest_id": "B", "table_id": "NEW", "locked": False},
        ]

        diff = client.get(
            f"/api/events/W001/plans/{plan_id}/diff",
            params={"previous_plan_id": previous_plan_id},
        ).json()
        assert diff["retained"] == []
        assert diff["moved"] == [
            {
                "guest_id": "A",
                "name": "Guest A",
                "old_table_id": "OLD",
                "new_table_id": "NEW",
            },
            {
                "guest_id": "B",
                "name": "Guest B",
                "old_table_id": "OLD",
                "new_table_id": "NEW",
            },
        ]
        assert diff["new"] == []
        assert diff["dropped"] == []
        assert diff["score_delta"] is None
        assert diff["stability"] == 0.0

    with session_factory() as db:
        job_row = seating_repository.get_job_by_id(
            db, job["job_id"]
        )
        assert job_row.request_payload["result"][
            "moved_guest_count"
        ] == 2
    engine.dispose()


def test_reflow_job_mid_solve_edit_marks_job_stale(
    tmp_path, monkeypatch
):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, "W001", version=2)
        _add_guest(db, "A")
        _add_guest(db, "B")
        _add_table(db, "T1", 2)
        previous_plan_id = _save_plan(
            db,
            [
                SeatingAssignmentSchema(guest_id="A", table_id="T1"),
                SeatingAssignmentSchema(guest_id="B", table_id="T1"),
            ],
            {"A": "Guest A", "B": "Guest B"},
            input_version=1,
        )

    before = _plan_state(session_factory, previous_plan_id)
    called = []

    def fake_reflow(data):
        called.append(data)
        with session_factory() as other:
            event = other.get(WeddingEvent, "W001")
            event.version += 1
            other.commit()
        return _solver_result(
            SolverStatus.OPTIMAL,
            assignments=[
                SeatingAssignmentSchema(guest_id="A", table_id="T1"),
                SeatingAssignmentSchema(guest_id="B", table_id="T1"),
            ],
            diagnostics=["reflow solved before edit"],
        )

    def fail_generate(_data):
        raise AssertionError("generate solver called for reflow job")

    monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
    monkeypatch.setattr(seating_service, "reflow_seating", fake_reflow)
    monkeypatch.setattr(
        seating_service, "optimize_seating", fail_generate
    )
    with _make_client(session_factory, _SyncExecutor()) as client:
        job = _create_and_poll_reflow(
            client,
            event_version=2,
            previous_plan_id=previous_plan_id,
        )
        assert job["status"] == "stale"
        assert job["plan_id"] is None
        assert job["error"] is None
        assert job["solver_status"] == "OPTIMAL"
        assert job["diagnostics"] == ["reflow solved before edit"]

    assert len(called) == 1
    assert called[0].mode == OptimizationMode.REFLOW
    with session_factory() as db:
        plans = seating_repository.list_plans(db, "W001")
        assert [plan.plan_id for plan in plans] == [previous_plan_id]
        assert db.get(WeddingEvent, "W001").version == 3
    assert _plan_state(session_factory, previous_plan_id) == before
    engine.dispose()


def test_reflow_job_requires_same_event_previous_plan(
    tmp_path, monkeypatch
):
    engine, session_factory = _session_factory(tmp_path)
    with session_factory() as db:
        _seed_event(db, "W001", version=1)
        _seed_event(db, "W002", version=1)
        _add_guest(db, "A")
        db.commit()
        other_plan = seating_repository.save_plan(
            db,
            event_id="W002",
            input_version=1,
            solver_status="OPTIMAL",
            preference_score=None,
            validation_report={"valid": True, "violations": []},
            input_snapshot={"event_id": "W002", "guests": []},
            assignments=[],
            status="draft",
        )
        db.commit()
        other_plan_id = other_plan.plan_id

    monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
    with _make_client(session_factory, _SyncExecutor()) as client:
        missing = client.post(
            "/api/events/W001/optimization-jobs",
            json={"mode": "reflow", "event_version": 1},
        )
        assert missing.status_code == 422
        wrong = client.post(
            "/api/events/W001/optimization-jobs",
            json={
                "mode": "reflow",
                "event_version": 1,
                "previous_plan_id": other_plan_id,
            },
        )
        assert wrong.status_code == 404

    with session_factory() as db:
        assert db.scalars(select(OptimizationJob)).all() == []
    engine.dispose()
