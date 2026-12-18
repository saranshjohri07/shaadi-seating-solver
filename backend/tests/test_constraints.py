"""Tests for B1: constraint schema, repository, service and API."""

from typing import ClassVar

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, event, select, update
from sqlalchemy.orm import sessionmaker

from app.api.constraints import router as constraints_router
from app.core.database import Base, get_db
from app.core.exceptions import DomainError
from app.models.wedding import Constraint as ConstraintModel
from app.models.wedding import Guest, WeddingEvent
from app.repositories import wedding_repository
from app.schemas.constraint import (
    Constraint,
    ConstraintCreate,
    ConstraintPriority,
    ConstraintReplaceItem,
    ConstraintType,
)
from app.services import constraint_service


def _enable_foreign_keys(dbapi_connection, _connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def _test_bump_event_version(db, event_id):
    """Test-only double for A's shared version helper.

    The real helper lives in app/repositories/wedding_repository.py and is
    owned by Developer 1. This double has the agreed signature and behavior:
    atomic database increment, no commit.
    """
    result = db.execute(
        update(WeddingEvent)
        .where(WeddingEvent.event_id == event_id)
        .values(version=WeddingEvent.version + 1)
        .returning(WeddingEvent.version)
    )
    return result.scalar_one()


@pytest.fixture(autouse=True)
def version_helper(monkeypatch):
    monkeypatch.setattr(
        wedding_repository,
        "bump_event_version",
        _test_bump_event_version,
        raising=False,
    )


@pytest.fixture()
def db_session(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'constraints.db'}",
        connect_args={"check_same_thread": False},
    )
    event.listen(engine, "connect", _enable_foreign_keys)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = session_factory()
    session.add_all(
        [
            WeddingEvent(event_id="W001", name="Wedding One", version=1),
            WeddingEvent(event_id="W002", name="Wedding Two", version=1),
        ]
    )
    session.flush()
    session.add_all(
        [
            Guest(guest_id="G001", event_id="W001", name="Guest One"),
            Guest(guest_id="G002", event_id="W001", name="Guest Two"),
            Guest(guest_id="G003", event_id="W001", name="Guest Three"),
            Guest(guest_id="G004", event_id="W001", name="Guest Four"),
            Guest(guest_id="G005", event_id="W002", name="Other Guest One"),
            Guest(guest_id="G006", event_id="W002", name="Other Guest Two"),
        ]
    )
    session.commit()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(db_session):
    app = FastAPI()
    app.include_router(constraints_router)

    @app.exception_handler(DomainError)
    async def _handle_domain_error(_request: Request, exc: DomainError):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message},
        )

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client


def _event_version(session, event_id="W001"):
    session.expire_all()
    return session.get(WeddingEvent, event_id).version


def _constraint_count(session, event_id="W001"):
    session.expire_all()
    rows = session.scalars(
        select(ConstraintModel).where(ConstraintModel.event_id == event_id)
    ).all()
    return len(rows)


def test_schema_rejects_duplicate_guest_ids():
    with pytest.raises(
        ValidationError, match="Constraint contains duplicate guest IDs"
    ):
        ConstraintCreate(
            type=ConstraintType.TOGETHER,
            guest_ids=["G001", "G001"],
            priority=ConstraintPriority.MANDATORY,
        )


def test_schema_rejects_separation_with_three_guests():
    with pytest.raises(
        ValidationError, match="A separation rule requires exactly two guests"
    ):
        ConstraintCreate(
            type=ConstraintType.SEPARATE,
            guest_ids=["G001", "G002", "G003"],
            priority=ConstraintPriority.MANDATORY,
        )


@pytest.mark.parametrize("guest_ids", [[], ["G001"]])
def test_schema_requires_at_least_two_guests(guest_ids):
    with pytest.raises(ValidationError):
        ConstraintCreate(
            type=ConstraintType.TOGETHER,
            guest_ids=guest_ids,
            priority=ConstraintPriority.MANDATORY,
        )


@pytest.mark.parametrize("weight", [0, 101, -5])
def test_schema_rejects_weight_out_of_range(weight):
    with pytest.raises(ValidationError):
        ConstraintCreate(
            type=ConstraintType.TOGETHER,
            guest_ids=["G001", "G002"],
            priority=ConstraintPriority.MANDATORY,
            weight=weight,
        )


@pytest.mark.parametrize(
    "payload",
    [
        {"type": "nearby", "guest_ids": ["G001", "G002"], "priority": "mandatory"},
        {"type": "together", "guest_ids": ["G001", "G002"], "priority": "urgent"},
    ],
)
def test_schema_rejects_invalid_enums(payload):
    with pytest.raises(ValidationError):
        ConstraintCreate(**payload)


def test_schema_defaults_weight_and_parses_orm_attributes():
    created = ConstraintCreate(
        type=ConstraintType.TOGETHER,
        guest_ids=["G001", "G002"],
        priority=ConstraintPriority.PREFERRED,
    )
    assert created.weight == 1

    class _Row:
        constraint_id = "C001"
        event_id = "W001"
        type = "together"
        guest_ids: ClassVar[list[str]] = ["G001", "G002"]
        priority = "preferred"
        weight = 1

    parsed = Constraint.model_validate(_Row())
    assert parsed.constraint_id == "C001"
    assert parsed.event_id == "W001"
    assert parsed.type is ConstraintType.TOGETHER
    assert parsed.priority is ConstraintPriority.PREFERRED


def test_api_get_unknown_event_returns_404(client):
    response = client.get("/api/events/UNKNOWN/constraints")
    assert response.status_code == 404
    assert response.json() == {"detail": "Event not found"}


def test_api_put_unknown_event_returns_404(client):
    response = client.put("/api/events/UNKNOWN/constraints", json=[])
    assert response.status_code == 404
    assert response.json() == {"detail": "Event not found"}


def test_api_get_empty_constraints(client):
    response = client.get("/api/events/W001/constraints")
    assert response.status_code == 200
    assert response.json() == []


def test_api_put_creates_constraints_and_increments_version_once(client, db_session):
    payload = [
        {
            "type": "together",
            "guest_ids": ["G001", "G002"],
            "priority": "mandatory",
        },
        {
            "type": "separate",
            "guest_ids": ["G001", "G004"],
            "priority": "preferred",
            "weight": 5,
        },
    ]
    response = client.put("/api/events/W001/constraints", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 2
    assert all(item["event_id"] == "W001" for item in body)
    assert all(item["constraint_id"] for item in body)
    assert body[0]["constraint_id"] != body[1]["constraint_id"]
    assert body[0]["type"] == "together"
    assert body[0]["weight"] == 1
    assert body[1]["type"] == "separate"
    assert body[1]["weight"] == 5
    assert _event_version(db_session) == 2
    assert _constraint_count(db_session) == 2

    listed = client.get("/api/events/W001/constraints")
    assert listed.status_code == 200
    assert sorted(item["constraint_id"] for item in listed.json()) == sorted(
        item["constraint_id"] for item in body
    )


def test_api_put_calls_version_helper_once(client, monkeypatch):
    calls = []
    original = wedding_repository.bump_event_version

    def spy(db, event_id):
        calls.append(event_id)
        return original(db, event_id)

    monkeypatch.setattr(wedding_repository, "bump_event_version", spy)
    response = client.put(
        "/api/events/W001/constraints",
        json=[
            {
                "type": "together",
                "guest_ids": ["G001", "G002"],
                "priority": "mandatory",
            }
        ],
    )
    assert response.status_code == 200
    assert calls == ["W001"]


def test_api_put_replaces_retains_supplied_id_and_deletes_removed(client, db_session):
    first = client.put(
        "/api/events/W001/constraints",
        json=[
            {
                "type": "together",
                "guest_ids": ["G001", "G002"],
                "priority": "mandatory",
            },
            {
                "type": "separate",
                "guest_ids": ["G001", "G004"],
                "priority": "preferred",
                "weight": 3,
            },
        ],
    )
    assert first.status_code == 200
    together_id = first.json()[0]["constraint_id"]
    separate_id = first.json()[1]["constraint_id"]
    assert _event_version(db_session) == 2

    second = client.put(
        "/api/events/W001/constraints",
        json=[
            {
                "constraint_id": together_id,
                "type": "together",
                "guest_ids": ["G001", "G002"],
                "priority": "mandatory",
                "weight": 7,
            },
            {
                "type": "together",
                "guest_ids": ["G003", "G004"],
                "priority": "preferred",
            },
        ],
    )
    assert second.status_code == 200
    body = second.json()
    assert len(body) == 2
    assert body[0]["constraint_id"] == together_id
    assert body[0]["weight"] == 7
    assert body[1]["constraint_id"] not in {together_id, separate_id}
    assert _event_version(db_session) == 3
    assert _constraint_count(db_session) == 2
    stored_ids = set(
        db_session.scalars(
            select(ConstraintModel.constraint_id).where(
                ConstraintModel.event_id == "W001"
            )
        ).all()
    )
    assert stored_ids == {body[0]["constraint_id"], body[1]["constraint_id"]}
    assert separate_id not in stored_ids


def test_api_put_same_rules_is_noop(client, db_session, monkeypatch):
    created = client.put(
        "/api/events/W001/constraints",
        json=[
            {
                "type": "together",
                "guest_ids": ["G001", "G002"],
                "priority": "mandatory",
            }
        ],
    )
    assert created.status_code == 200
    constraint_id = created.json()[0]["constraint_id"]
    assert _event_version(db_session) == 2

    calls = []
    original = wedding_repository.bump_event_version

    def spy(db, event_id):
        calls.append(event_id)
        return original(db, event_id)

    monkeypatch.setattr(wedding_repository, "bump_event_version", spy)
    same = client.put(
        "/api/events/W001/constraints",
        json=[
            {
                "constraint_id": constraint_id,
                "type": "together",
                "guest_ids": ["G001", "G002"],
                "priority": "mandatory",
                "weight": 1,
            }
        ],
    )
    assert same.status_code == 200
    assert same.json()[0]["constraint_id"] == constraint_id
    assert _event_version(db_session) == 2
    assert calls == []

    reordered = client.put(
        "/api/events/W001/constraints",
        json=[
            {
                "constraint_id": constraint_id,
                "type": "together",
                "guest_ids": ["G002", "G001"],
                "priority": "mandatory",
            }
        ],
    )
    assert reordered.status_code == 200
    assert reordered.json()[0]["constraint_id"] == constraint_id
    assert _event_version(db_session) == 2
    assert _constraint_count(db_session) == 1
    assert calls == []


def test_api_put_empty_list_clears_rules_and_empty_noop_does_not_bump(
    client, db_session
):
    created = client.put(
        "/api/events/W001/constraints",
        json=[
            {
                "type": "together",
                "guest_ids": ["G001", "G002"],
                "priority": "mandatory",
            }
        ],
    )
    assert created.status_code == 200
    assert _event_version(db_session) == 2

    cleared = client.put("/api/events/W001/constraints", json=[])
    assert cleared.status_code == 200
    assert cleared.json() == []
    assert _event_version(db_session) == 3
    assert _constraint_count(db_session) == 0

    no_op = client.put("/api/events/W001/constraints", json=[])
    assert no_op.status_code == 200
    assert no_op.json() == []
    assert _event_version(db_session) == 3


def test_api_put_rejects_missing_and_cross_event_guests_without_writes(
    client, db_session
):
    existing = client.put(
        "/api/events/W001/constraints",
        json=[
            {
                "type": "together",
                "guest_ids": ["G001", "G002"],
                "priority": "mandatory",
            }
        ],
    )
    assert existing.status_code == 200
    existing_id = existing.json()[0]["constraint_id"]
    assert _event_version(db_session) == 2

    for bad_guest in ("G005", "G999"):
        response = client.put(
            "/api/events/W001/constraints",
            json=[
                {
                    "constraint_id": existing_id,
                    "type": "together",
                    "guest_ids": ["G001", "G002"],
                    "priority": "mandatory",
                },
                {
                    "type": "together",
                    "guest_ids": ["G001", bad_guest],
                    "priority": "preferred",
                },
            ],
        )
        assert response.status_code == 404
        assert "not found in event" in response.json()["detail"]
        assert _event_version(db_session) == 2
        assert _constraint_count(db_session) == 1

    listed = client.get("/api/events/W001/constraints").json()
    assert [item["constraint_id"] for item in listed] == [existing_id]


@pytest.mark.parametrize(
    "payload",
    [
        [
            {
                "type": "together",
                "guest_ids": ["G001", "G002"],
                "priority": "preferred",
            },
            {
                "type": "together",
                "guest_ids": ["G002", "G001"],
                "priority": "preferred",
            },
        ],
        [
            {
                "type": "separate",
                "guest_ids": ["G001", "G004"],
                "priority": "preferred",
            },
            {
                "type": "separate",
                "guest_ids": ["G004", "G001"],
                "priority": "preferred",
            },
        ],
    ],
)
def test_api_put_rejects_duplicate_rules_with_canonical_order(
    client, db_session, payload
):
    response = client.put("/api/events/W001/constraints", json=payload)
    assert response.status_code == 422
    assert "Duplicate constraint rule" in response.json()["detail"]
    assert _event_version(db_session) == 1
    assert _constraint_count(db_session) == 0


@pytest.mark.parametrize(
    "payload",
    [
        [
            {
                "type": "together",
                "guest_ids": ["G001", "G002"],
                "priority": "mandatory",
            },
            {
                "type": "separate",
                "guest_ids": ["G001", "G002"],
                "priority": "mandatory",
            },
        ],
        [
            {
                "type": "together",
                "guest_ids": ["G001", "G002"],
                "priority": "mandatory",
            },
            {
                "type": "together",
                "guest_ids": ["G002", "G003"],
                "priority": "mandatory",
            },
            {
                "type": "separate",
                "guest_ids": ["G001", "G003"],
                "priority": "mandatory",
            },
        ],
    ],
)
def test_api_put_rejects_contradictory_mandatory_rules(client, db_session, payload):
    response = client.put("/api/events/W001/constraints", json=payload)
    assert response.status_code == 422
    assert "Contradictory mandatory constraints" in response.json()["detail"]
    assert _event_version(db_session) == 1
    assert _constraint_count(db_session) == 0


def test_api_put_allows_preferred_separate_with_mandatory_together(client, db_session):
    response = client.put(
        "/api/events/W001/constraints",
        json=[
            {
                "type": "together",
                "guest_ids": ["G001", "G002"],
                "priority": "mandatory",
            },
            {
                "type": "separate",
                "guest_ids": ["G001", "G002"],
                "priority": "preferred",
            },
        ],
    )
    assert response.status_code == 200
    assert len(response.json()) == 2
    assert _event_version(db_session) == 2


def test_api_put_rejects_duplicate_and_unknown_constraint_ids(client, db_session):
    created = client.put(
        "/api/events/W001/constraints",
        json=[
            {
                "type": "together",
                "guest_ids": ["G001", "G002"],
                "priority": "mandatory",
            }
        ],
    )
    assert created.status_code == 200
    constraint_id = created.json()[0]["constraint_id"]
    assert _event_version(db_session) == 2

    duplicate_ids = client.put(
        "/api/events/W001/constraints",
        json=[
            {
                "constraint_id": constraint_id,
                "type": "together",
                "guest_ids": ["G001", "G002"],
                "priority": "mandatory",
            },
            {
                "constraint_id": constraint_id,
                "type": "together",
                "guest_ids": ["G003", "G004"],
                "priority": "preferred",
            },
        ],
    )
    assert duplicate_ids.status_code == 422
    assert "Duplicate constraint IDs" in duplicate_ids.json()["detail"]
    assert _event_version(db_session) == 2
    assert _constraint_count(db_session) == 1

    unknown_id = client.put(
        "/api/events/W001/constraints",
        json=[
            {
                "constraint_id": "C-DOES-NOT-EXIST",
                "type": "together",
                "guest_ids": ["G001", "G002"],
                "priority": "mandatory",
            }
        ],
    )
    assert unknown_id.status_code == 404
    assert "Constraint not found" in unknown_id.json()["detail"]
    assert _event_version(db_session) == 2
    assert _constraint_count(db_session) == 1

    listed = client.get("/api/events/W001/constraints").json()
    assert [item["constraint_id"] for item in listed] == [constraint_id]


def test_api_put_rejects_cross_event_constraint_id(client, db_session):
    db_session.add(
        ConstraintModel(
            constraint_id="C-OTHER",
            event_id="W002",
            type="together",
            guest_ids=["G005", "G006"],
            priority="mandatory",
            weight=1,
        )
    )
    db_session.commit()

    response = client.put(
        "/api/events/W001/constraints",
        json=[
            {
                "constraint_id": "C-OTHER",
                "type": "together",
                "guest_ids": ["G001", "G002"],
                "priority": "mandatory",
            }
        ],
    )
    assert response.status_code == 404
    assert "Constraint not found" in response.json()["detail"]
    assert _event_version(db_session) == 1
    assert _constraint_count(db_session) == 0
    assert _constraint_count(db_session, "W002") == 1


@pytest.mark.parametrize(
    "item",
    [
        {
            "type": "together",
            "guest_ids": ["G001", "G002"],
            "priority": "mandatory",
            "weight": 101,
        },
        {
            "type": "separate",
            "guest_ids": ["G001", "G002", "G003"],
            "priority": "mandatory",
        },
        {"type": "together", "guest_ids": ["G001", "G001"], "priority": "mandatory"},
        {"type": "nearby", "guest_ids": ["G001", "G002"], "priority": "mandatory"},
    ],
)
def test_api_put_rejects_invalid_shape_without_writes(client, db_session, item):
    response = client.put("/api/events/W001/constraints", json=[item])
    assert response.status_code == 422
    assert _event_version(db_session) == 1
    assert _constraint_count(db_session) == 0


def test_get_returns_stored_contradictory_rules_without_downgrade(client, db_session):
    db_session.add_all(
        [
            ConstraintModel(
                constraint_id="C-TOG",
                event_id="W001",
                type="together",
                guest_ids=["G001", "G002"],
                priority="mandatory",
                weight=1,
            ),
            ConstraintModel(
                constraint_id="C-SEP",
                event_id="W001",
                type="separate",
                guest_ids=["G001", "G002"],
                priority="mandatory",
                weight=1,
            ),
        ]
    )
    db_session.commit()

    response = client.get("/api/events/W001/constraints")
    assert response.status_code == 200
    body = response.json()
    assert {item["constraint_id"] for item in body} == {"C-TOG", "C-SEP"}
    assert {item["priority"] for item in body} == {"mandatory"}
    assert _event_version(db_session) == 1


def test_service_list_unknown_event_raises_domain_error(db_session):
    with pytest.raises(DomainError) as exc_info:
        constraint_service.list_constraints(db_session, "UNKNOWN")
    assert exc_info.value.status_code == 404


def test_service_rolls_back_when_version_bump_fails(db_session, monkeypatch):
    items = [
        ConstraintReplaceItem(
            type=ConstraintType.TOGETHER,
            guest_ids=["G001", "G002"],
            priority=ConstraintPriority.MANDATORY,
        )
    ]
    saved = constraint_service.replace_constraints(db_session, "W001", items)
    assert len(saved) == 1
    original_id = saved[0].constraint_id
    assert _event_version(db_session) == 2

    def _fail_bump(_db, _event_id):
        raise RuntimeError("version helper failed")

    with monkeypatch.context() as patch:
        patch.setattr(wedding_repository, "bump_event_version", _fail_bump)
        with pytest.raises(RuntimeError, match="version helper failed"):
            constraint_service.replace_constraints(
                db_session,
                "W001",
                [
                    ConstraintReplaceItem(
                        type=ConstraintType.SEPARATE,
                        guest_ids=["G001", "G004"],
                        priority=ConstraintPriority.PREFERRED,
                    )
                ],
            )

    stored = constraint_service.list_constraints(db_session, "W001")
    assert [item.constraint_id for item in stored] == [original_id]
    assert _event_version(db_session) == 2
    assert _constraint_count(db_session) == 1
