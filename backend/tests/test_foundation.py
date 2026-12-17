from pathlib import Path

from fastapi.testclient import TestClient
from ortools.sat.python import cp_model  # type: ignore
from sqlalchemy import inspect, text

from app.core.database import engine, init_db
from app.main import app
from app.schemas.seating import OptimizationInput


def test_health_endpoint():
    with TestClient(app) as client:
        response = client.get("/api/health")

        assert response.status_code == 200
        assert response.json()["status"] == "healthy"


def test_database_connection():
    init_db()

    with engine.connect() as connection:
        result = connection.execute(text("SELECT 1"))

        assert result.scalar() == 1

        foreign_keys = connection.execute(text("PRAGMA foreign_keys")).scalar()

        assert foreign_keys == 1


def test_database_tables():
    init_db()

    tables = inspect(engine).get_table_names()

    expected_tables = {
        "events",
        "families",
        "guests",
        "venue_tables",
        "constraints",
        "seating_plans",
        "seating_assignments",
        "optimization_jobs",
    }

    assert expected_tables.issubset(set(tables))


def test_shared_input_contract():
    fixture = Path(__file__).parent / "fixtures" / "small_wedding.json"

    data = OptimizationInput.model_validate_json(fixture.read_text(encoding="utf-8"))

    assert len(data.guests) == 4
    assert len(data.tables) == 2
    assert len(data.constraints) == 2


def test_ortools_runtime():
    model = cp_model.CpModel()

    x = model.new_bool_var("x")
    model.add(x == 1)

    solver = cp_model.CpSolver()
    status = solver.solve(model)

    assert status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    assert solver.value(x) == 1
