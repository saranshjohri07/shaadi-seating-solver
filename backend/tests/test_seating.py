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
        f"sqlite:///{tmp_path / 'seating.db'}",
        connect_args={"check_same_thread": False},
    )
    event.listen(engine, "connect", _enable_foreign_keys)
    Base.metadata.create_all(engine)
    return engine, sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False
    )


def _seed_event(db, event_id="W001", version=1):
    db.add(WeddingEvent(event_id=event_id, name="Wedding", version=version))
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


class _SyncExecutor:
    def __init__(self):
        self.calls = []

    def submit(self, fn, *args, **kwargs):
        self.calls.append((fn, args, kwargs))
        return fn(*args, **kwargs)


def _make_client(db_session, executor=None):
    app = FastAPI()
    app.include_router(seating_router)

    @app.exception_handler(DomainError)
    async def _handle_domain_error(_request: Request, exc: DomainError):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message},
        )

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    if executor is not None:
        app.dependency_overrides[get_job_executor] = lambda: executor
    return TestClient(app)


def test_job_create_get_update_and_event_scope(tmp_path):
    engine, session_factory = _session_factory(tmp_path)
    db = session_factory()
    try:
        _seed_event(db, "W001")
        _seed_event(db, "W002")
        job = seating_repository.create_job(
            db,
            event_id="W001",
            input_version=1,
            mode="generate",
            request_payload={"request": {}, "input_snapshot": None, "result": None},
        )
        db.commit()

        assert job.status == "queued"
        assert job.job_id
        found = seating_repository.get_job(db, "W001", job.job_id)
        assert found is not None
        assert found.input_version == 1
        assert seating_repository.get_job(db, "W002", job.job_id) is None

        updated = seating_repository.update_job(
            db, job, {"status": "running", "error": None}
        )
        db.commit()
        assert updated.status == "running"
    finally:
        db.close()
        engine.dispose()


def test_save_plan_with_assignments_list_and_get_plans(tmp_path):
    engine, session_factory = _session_factory(tmp_path)
    db = session_factory()
    try:
        _seed_event(db)
        plan = seating_repository.save_plan(
            db,
            event_id="W001",
            input_version=1,
            solver_status="FEASIBLE",
            preference_score=72.5,
            validation_report={"valid": True, "violations": []},
            input_snapshot={"event_id": "W001", "event_version": 1},
            assignments=[
                SeatingAssignmentSchema(
                    guest_id="G001", table_id="T001", locked=True
                ),
                SeatingAssignmentSchema(
                    guest_id="G002", table_id="T001", locked=False
                ),
            ],
        )
        db.commit()

        assert plan.plan_id
        plans = seating_repository.list_plans(db, "W001")
        assert [item.plan_id for item in plans] == [plan.plan_id]
        loaded = seating_repository.get_plan(db, "W001", plan.plan_id)
        assert loaded is not None
        assert loaded.preference_score == 72.5
        assert seating_repository.get_plan(db, "W002", plan.plan_id) is None

        assignments = seating_repository.list_plan_assignments(
            db, "W001", plan.plan_id
        )
        assert [item.guest_id for item in assignments] == ["G001", "G002"]
        assert assignments[0].locked is True
    finally:
        db.close()
        engine.dispose()


def test_lock_event_version_matches_and_mismatches(tmp_path):
    engine, session_factory = _session_factory(tmp_path)
    db = session_factory()
    try:
        _seed_event(db, "W001", version=3)
        assert seating_repository.lock_event_version(db, "W001", 2) is False
        assert seating_repository.lock_event_version(db, "W001", 3) is True
        assert seating_repository.lock_event_version(db, "W002", 3) is False
        db.rollback()

        event = db.get(WeddingEvent, "W001")
        assert event.version == 3
    finally:
        db.close()
        engine.dispose()


def test_readiness_endpoint_returns_blockers_and_writes_nothing(tmp_path):
    engine, session_factory = _session_factory(tmp_path)
    db = session_factory()
    try:
        _seed_event(db, "W001")
        db.add(Guest(guest_id="G001", event_id="W001", name="Asha", rsvp_status="confirmed"))
        db.commit()

        with _make_client(db) as client:
            response = client.post("/api/events/W001/validate")

        assert response.status_code == 200
        body = response.json()
        assert body["ready"] is False
        assert body["event_version"] == 1
        assert body["blockers"]
        assert body["warnings"] == []
        assert db.scalars(select(SeatingPlan)).all() == []
        assert db.scalars(select(OptimizationJob)).all() == []
        assert db.scalars(select(SeatingAssignment)).all() == []
        assert db.get(WeddingEvent, "W001").version == 1
    finally:
        db.close()
        engine.dispose()


def test_readiness_endpoint_returns_warnings_for_ready_event(tmp_path):
    engine, session_factory = _session_factory(tmp_path)
    db = session_factory()
    try:
        _seed_event(db, "W001")
        db.add(Guest(guest_id="G001", event_id="W001", name="Asha", rsvp_status="confirmed"))
        db.add(VenueTable(table_id="T001", event_id="W001", name="Table 1", capacity=4))
        db.commit()

        with _make_client(db) as client:
            response = client.post(
                "/api/events/W001/validate", json={"event_version": 1}
            )

        assert response.status_code == 200
        body = response.json()
        assert body["ready"] is True
        assert body["event_version"] == 1
        assert body["blockers"] == []
        assert body["warnings"]
    finally:
        db.close()
        engine.dispose()


def test_readiness_endpoint_rejects_stale_version(tmp_path):
    engine, session_factory = _session_factory(tmp_path)
    db = session_factory()
    try:
        _seed_event(db, "W001", version=4)

        with _make_client(db) as client:
            response = client.post(
                "/api/events/W001/validate", json={"event_version": 3}
            )

        assert response.status_code == 409
        assert "version mismatch" in response.json()["detail"].lower()
        assert db.get(WeddingEvent, "W001").version == 4
    finally:
        db.close()
        engine.dispose()


def test_readiness_endpoint_returns_404_for_unknown_event(tmp_path):
    engine, session_factory = _session_factory(tmp_path)
    db = session_factory()
    try:
        with _make_client(db) as client:
            response = client.post("/api/events/UNKNOWN/validate")

        assert response.status_code == 404
        assert response.json() == {"detail": "Event not found"}
    finally:
        db.close()
        engine.dispose()


def test_create_job_returns_202_persists_payload_and_dispatches(
    tmp_path, monkeypatch
):
    engine, session_factory = _session_factory(tmp_path)
    db = session_factory()
    try:
        _seed_event(db, "W001", version=2)
        db.add(
            Guest(
                guest_id="G001",
                event_id="W001",
                name="Asha",
                rsvp_status="confirmed",
            )
        )
        db.add(
            VenueTable(
                table_id="T001",
                event_id="W001",
                name="Table 1",
                capacity=4,
            )
        )
        db.commit()

        calls = []

        def fake_run_job(job_id):
            calls.append(job_id)
            with session_factory() as check_db:
                job = seating_repository.get_job_by_id(check_db, job_id)
                assert job is not None
                assert job.status == "queued"
                assert job.event_id == "W001"

        monkeypatch.setattr(seating_service, "run_job", fake_run_job)
        executor = _SyncExecutor()
        with _make_client(db, executor) as client:
            response = client.post(
                "/api/events/W001/optimization-jobs",
                json={"mode": "generate", "event_version": 2},
            )

        assert response.status_code == 202
        body = response.json()
        assert body["job_id"]
        assert body["event_id"] == "W001"
        assert body["input_version"] == 2
        assert body["mode"] == "generate"
        assert body["status"] == "queued"
        assert body["plan_id"] is None
        assert body["error"] is None
        assert body["solver_status"] is None
        assert body["diagnostics"] == []
        assert calls == [body["job_id"]]
        assert len(executor.calls) == 1

        job = seating_repository.get_job(db, "W001", body["job_id"])
        assert job is not None
        assert set(job.request_payload) == {
            "request",
            "input_snapshot",
            "result",
        }
        assert job.request_payload["request"] == {
            "mode": "generate",
            "event_version": 2,
            "previous_plan_id": None,
        }
        snapshot = job.request_payload["input_snapshot"]
        assert snapshot["event_id"] == "W001"
        assert snapshot["event_version"] == 2
        assert len(snapshot["guests"]) == 1
        assert len(snapshot["tables"]) == 1
        assert job.request_payload["result"] is None
    finally:
        db.close()
        engine.dispose()


def test_create_job_missing_event_returns_404(tmp_path):
    engine, session_factory = _session_factory(tmp_path)
    db = session_factory()
    try:
        with _make_client(db, _SyncExecutor()) as client:
            response = client.post(
                "/api/events/UNKNOWN/optimization-jobs",
                json={"mode": "generate", "event_version": 1},
            )

        assert response.status_code == 404
        assert response.json() == {"detail": "Event not found"}
    finally:
        db.close()
        engine.dispose()


def test_create_job_stale_version_returns_409_without_job(tmp_path):
    engine, session_factory = _session_factory(tmp_path)
    db = session_factory()
    try:
        _seed_event(db, "W001", version=2)
        with _make_client(db, _SyncExecutor()) as client:
            response = client.post(
                "/api/events/W001/optimization-jobs",
                json={"mode": "generate", "event_version": 1},
            )

        assert response.status_code == 409
        assert "version mismatch" in response.json()["detail"].lower()
        assert db.scalars(select(OptimizationJob)).all() == []
    finally:
        db.close()
        engine.dispose()



def test_recover_interrupted_jobs_marks_queued_and_running_failed(tmp_path):
    engine, session_factory = _session_factory(tmp_path)
    db = session_factory()
    try:
        _seed_event(db, "W001")
        jobs = {}
        for status in ("queued", "running", "completed", "failed", "stale"):
            job = seating_repository.create_job(
                db,
                event_id="W001",
                input_version=1,
                mode="generate",
                request_payload={
                    "request": {},
                    "input_snapshot": {},
                    "result": None,
                },
            )
            job.status = status
            if status == "failed":
                job.error = "old error"
            jobs[status] = job.job_id
        db.commit()

        count = seating_service.recover_interrupted_jobs(db)

        assert count == 2
        db.expire_all()
        for status in ("queued", "running"):
            job = db.get(OptimizationJob, jobs[status])
            assert job.status == "failed"
            assert job.error == "interrupted by restart"
        for status in ("completed", "failed", "stale"):
            job = db.get(OptimizationJob, jobs[status])
            assert job.status == status
        assert db.get(OptimizationJob, jobs["failed"]).error == "old error"
    finally:
        db.close()
        engine.dispose()


def test_startup_marks_interrupted_jobs_failed(tmp_path, monkeypatch):
    engine, session_factory = _session_factory(tmp_path)
    db = session_factory()
    try:
        _seed_event(db, "W001")
        job = seating_repository.create_job(
            db,
            event_id="W001",
            input_version=1,
            mode="generate",
            request_payload={
                "request": {},
                "input_snapshot": {},
                "result": None,
            },
        )
        job_id = job.job_id
        db.commit()
    finally:
        db.close()

    import app.main as main_module

    monkeypatch.setattr(main_module, "SessionLocal", session_factory)
    monkeypatch.setattr(main_module, "init_db", lambda: None)
    with TestClient(main_module.app):
        pass

    db = session_factory()
    try:
        job = db.get(OptimizationJob, job_id)
        assert job.status == "failed"
        assert job.error == "interrupted by restart"
    finally:
        db.close()
        engine.dispose()


def test_run_job_success_saves_validated_plan_and_result(tmp_path, monkeypatch):
    engine, session_factory = _session_factory(tmp_path)
    db = session_factory()
    try:
        _seed_event(db, "W001", version=1)
        data = _small_input()
        job_id = _create_job(db, data)
        original = seating_repository.get_job_by_id(db, job_id).request_payload
        db.rollback()
        observed = {}

        def fake_optimize(_data):
            with session_factory() as check_db:
                running = seating_repository.get_job_by_id(check_db, job_id)
                observed["status"] = running.status
            return _solver_result(
                SolverStatus.FEASIBLE,
                assignments=[
                    SeatingAssignmentSchema(guest_id="G001", table_id="T001")
                ],
                diagnostics=["solver finished"],
                preference_score=1.0,
                validation_valid=False,
                validation_violations=["wrong solver flag"],
            )

        monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
        monkeypatch.setattr(seating_service, "optimize_seating", fake_optimize)

        seating_service.run_job(job_id)

        db.expire_all()
        job = seating_repository.get_job_by_id(db, job_id)
        assert observed["status"] == "running"
        assert job.status == "completed"
        assert job.plan_id is not None
        assert job.error is None

        plan = seating_repository.get_plan(db, "W001", job.plan_id)
        assert plan is not None
        assert plan.status == "draft"
        assert plan.input_version == 1
        assert plan.solver_status == "FEASIBLE"
        assert plan.preference_score == 100.0
        assert plan.validation_report == {"valid": True, "violations": []}
        assert plan.input_snapshot == original["input_snapshot"]

        assignments = seating_repository.list_plan_assignments(
            db, "W001", plan.plan_id
        )
        assert [
            (item.guest_id, item.table_id, item.locked)
            for item in assignments
        ] == [("G001", "T001", False)]

        assert job.request_payload["request"] == original["request"]
        assert (
            job.request_payload["input_snapshot"]
            == original["input_snapshot"]
        )
        result = job.request_payload["result"]
        assert result["solver_status"] == "FEASIBLE"
        assert result["diagnostics"] == ["solver finished"]
        assert result["runtime_seconds"] == 0.25
        assert result["preference_score"] == 100.0
        assert result["validation_report"] == {
            "valid": True,
            "violations": [],
        }
        assert result["moved_guest_count"] == 0
        assert db.get(WeddingEvent, "W001").version == 1
    finally:
        db.close()
        engine.dispose()


def test_run_job_marks_stale_when_event_version_changed(
    tmp_path, monkeypatch
):
    engine, session_factory = _session_factory(tmp_path)
    db = session_factory()
    try:
        _seed_event(db, "W001", version=1)
        data = _small_input()
        job_id = _create_job(db, data)
        original = seating_repository.get_job_by_id(db, job_id).request_payload
        db.rollback()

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
                diagnostics=["valid plan before edit"],
            )

        monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
        monkeypatch.setattr(seating_service, "optimize_seating", fake_optimize)

        seating_service.run_job(job_id)

        db.expire_all()
        job = seating_repository.get_job_by_id(db, job_id)
        assert job.status == "stale"
        assert job.plan_id is None
        assert job.error is None
        assert job.request_payload["request"] == original["request"]
        assert (
            job.request_payload["input_snapshot"]
            == original["input_snapshot"]
        )
        result = job.request_payload["result"]
        assert result["solver_status"] == "OPTIMAL"
        assert result["diagnostics"] == ["valid plan before edit"]
        assert result["preference_score"] == 100.0
        assert seating_repository.list_plans(db, "W001") == []
        assert db.scalars(select(SeatingAssignment)).all() == []
        assert db.get(WeddingEvent, "W001").version == 2
    finally:
        db.close()
        engine.dispose()


@pytest.mark.parametrize(
    "status", [SolverStatus.INFEASIBLE, SolverStatus.UNKNOWN]
)
def test_run_job_completes_negative_outcome_without_plan(
    tmp_path, monkeypatch, status
):
    engine, session_factory = _session_factory(tmp_path)
    db = session_factory()
    try:
        _seed_event(db, "W001", version=1)
        job_id = _create_job(db, _small_input())
        db.rollback()

        def fake_optimize(_data):
            return _solver_result(
                status,
                diagnostics=["real solver reason"],
                validation_valid=False,
                validation_violations=["no accepted plan"],
            )

        monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
        monkeypatch.setattr(seating_service, "optimize_seating", fake_optimize)

        seating_service.run_job(job_id)

        db.expire_all()
        job = seating_repository.get_job_by_id(db, job_id)
        assert job.status == "completed"
        assert job.plan_id is None
        assert job.error is None
        result = job.request_payload["result"]
        assert result["solver_status"] == status.value
        assert result["diagnostics"] == ["real solver reason"]
        assert result["preference_score"] is None
        assert result["validation_report"] == {
            "valid": False,
            "violations": ["no accepted plan"],
        }
        assert seating_repository.list_plans(db, "W001") == []
        assert db.get(WeddingEvent, "W001").version == 1
    finally:
        db.close()
        engine.dispose()


def test_run_job_fails_model_invalid_with_sanitized_error(
    tmp_path, monkeypatch
):
    engine, session_factory = _session_factory(tmp_path)
    db = session_factory()
    try:
        _seed_event(db, "W001", version=1)
        job_id = _create_job(db, _small_input())
        db.rollback()

        def fake_optimize(_data):
            return _solver_result(
                SolverStatus.MODEL_INVALID,
                diagnostics=["bad model"],
                validation_valid=False,
            )

        monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
        monkeypatch.setattr(seating_service, "optimize_seating", fake_optimize)

        seating_service.run_job(job_id)

        db.expire_all()
        job = seating_repository.get_job_by_id(db, job_id)
        assert job.status == "failed"
        assert job.plan_id is None
        assert "invalid" in job.error.lower()
        result = job.request_payload["result"]
        assert result["solver_status"] == "MODEL_INVALID"
        assert result["diagnostics"] == ["bad model"]
        assert seating_repository.list_plans(db, "W001") == []
    finally:
        db.close()
        engine.dispose()


def test_run_job_fails_exception_with_sanitized_error(tmp_path, monkeypatch):
    engine, session_factory = _session_factory(tmp_path)
    db = session_factory()
    try:
        _seed_event(db, "W001", version=1)
        job_id = _create_job(db, _small_input())
        db.rollback()

        def fake_optimize(_data):
            raise RuntimeError("secret database path")

        monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
        monkeypatch.setattr(seating_service, "optimize_seating", fake_optimize)

        seating_service.run_job(job_id)

        db.expire_all()
        job = seating_repository.get_job_by_id(db, job_id)
        assert job.status == "failed"
        assert job.plan_id is None
        assert job.error == "Optimization job failed due to an internal error"
        assert "secret" not in job.error.lower()
        assert job.request_payload["result"] is None
        assert seating_repository.list_plans(db, "W001") == []
    finally:
        db.close()
        engine.dispose()


def test_run_job_rejects_solver_plan_failing_independent_validation(
    tmp_path, monkeypatch
):
    engine, session_factory = _session_factory(tmp_path)
    db = session_factory()
    try:
        _seed_event(db, "W001", version=1)
        job_id = _create_job(db, _small_input())
        db.rollback()

        def fake_optimize(_data):
            return _solver_result(
                SolverStatus.OPTIMAL,
                assignments=[
                    SeatingAssignmentSchema(guest_id="G001", table_id="T999")
                ],
                diagnostics=["solver says valid"],
                validation_valid=True,
            )

        monkeypatch.setattr(seating_service, "SessionLocal", session_factory)
        monkeypatch.setattr(seating_service, "optimize_seating", fake_optimize)

        seating_service.run_job(job_id)

        db.expire_all()
        job = seating_repository.get_job_by_id(db, job_id)
        assert job.status == "failed"
        assert job.plan_id is None
        assert "validation" in job.error.lower()
        result = job.request_payload["result"]
        assert result["solver_status"] == "OPTIMAL"
        assert result["validation_report"]["valid"] is False
        assert result["validation_report"]["violations"]
        assert result["preference_score"] is None
        assert seating_repository.list_plans(db, "W001") == []
    finally:
        db.close()
        engine.dispose()
