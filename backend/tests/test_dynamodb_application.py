import csv
import io

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.api import events, guests, venue
from app.core.config import settings
from app.core.dynamodb import (
    constraint_sk,
    create_test_tables,
    event_pk,
    get_dynamodb_client,
    serialize_item,
    snapshot_part_sk,
)
from app.core.exceptions import DomainError
from app.repositories.dynamodb_application_repository import ApplicationRepository
from app.schemas.guest import Guest
from app.services.dynamodb_snapshot_service import (
    SnapshotIntegrityError,
    build_optimization_input,
    create_snapshot,
    load_snapshot,
)

moto = pytest.importorskip("moto")


@pytest.fixture
def cloud(monkeypatch):
    with moto.mock_aws():
        monkeypatch.setattr(settings, "aws_region", "ap-south-1")
        monkeypatch.setattr(settings, "persistence_backend", "dynamodb")
        get_dynamodb_client.cache_clear()
        client = get_dynamodb_client()
        create_test_tables(client)

        app = FastAPI()
        for module in (events, guests, venue):
            app.include_router(module.router)

        @app.exception_handler(DomainError)
        async def domain_error(_request: Request, exc: DomainError):
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

        try:
            with TestClient(app) as api:
                yield api, client
        finally:
            get_dynamodb_client.cache_clear()


def _event(api):
    result = api.post("/api/events", json={"name": "Synthetic wedding", "expected_guests": 400})
    assert result.status_code == 201
    return result.json()["event_id"]


def _guest(api, event_id, name="Synthetic Guest"):
    result = api.post(f"/api/events/{event_id}/guests", json={
        "name": name, "rsvp_status": "confirmed"
    })
    assert result.status_code == 201
    return result.json()["guest_id"]


def test_application_crud_and_versions(cloud):
    api, _ = cloud
    event_id = _event(api)
    base = f"/api/events/{event_id}"
    assert len(api.get("/api/events").json()) == 1
    assert api.get(base).json()["version"] == 1
    assert api.patch(base, json={"name": "New name"}).json()["version"] == 1

    family = api.post(base + "/families", json={"name": "Family A"})
    assert family.status_code == 201
    family_id = family.json()["family_group_id"]
    assert api.get(base + "/families").json()[0]["family_group_id"] == family_id
    assert api.get(base).json()["version"] == 1

    guest_id = _guest(api, event_id)
    assert api.get(base).json()["version"] == 2
    path = base + f"/guests/{guest_id}"
    assert api.get(path).json()["name"] == "Synthetic Guest"
    assert api.patch(path, json={"family_group_id": family_id}).status_code == 200
    assert api.patch(path, json={"family_group_id": family_id}).status_code == 200
    assert api.get(base).json()["version"] == 3
    assert api.patch(path, json={"requirements": {"wheelchair_access": True}}).status_code == 200
    assert api.patch(path, json={"name": None}).status_code == 422
    assert len(api.get(base + "/guests", params={"search": "synthetic", "rsvp_status": "confirmed"}).json()) == 1

    result = api.put(base + "/venue", json=[{
        "name": "Table A", "capacity": 8, "zone": "warm", "wheelchair_spaces": 2,
    }])
    assert result.status_code == 200
    table = result.json()[0]
    assert api.get(base).json()["version"] == 5
    table["name"] = "New display name"
    assert api.put(base + "/venue", json=[table]).status_code == 200
    assert api.get(base).json()["version"] == 5
    assert api.get(base + "/venue").json()[0]["table_id"] == table["table_id"]
    summary = api.get(base + "/summary").json()
    assert summary["confirmed_guests"] == 1
    assert summary["available_seats"] == 8
    assert summary["wheelchair_spaces"] == 2
    assert api.delete(path).status_code == 204
    assert api.get(path).status_code == 404
    assert api.get(base).json()["version"] == 6


def test_cross_event_isolation_and_constraint_delete(cloud):
    api, client = cloud
    first = _event(api)
    second = _event(api)
    guest = _guest(api, first)
    assert api.get(f"/api/events/{second}/guests/{guest}").status_code == 404
    assert api.patch(f"/api/events/{second}/guests/{guest}", json={"name": "bad"}).status_code == 404
    meta = ApplicationRepository().get_meta(first)
    other = _guest(api, first, "Other")
    client.put_item(
        TableName=settings.constraints_table,
        Item=serialize_item({
            "pk": event_pk(first), "sk": constraint_sk(meta["ruleset_revision"], "C1"),
            "constraint_id": "C1", "event_id": first, "type": "together",
            "priority": "mandatory", "guest_ids": [guest, other], "weight": 1,
        }),
    )
    assert api.delete(f"/api/events/{first}/guests/{guest}").status_code == 409


def _csv(rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["name", "family_group", "rsvp_status", "warm_seating", "wheelchair_access", "preferred_zone"])
    writer.writerows(rows)
    return buffer.getvalue().encode()


def test_csv_atomic_400_guests(cloud):
    api, _ = cloud
    event_id = _event(api)
    base = f"/api/events/{event_id}"
    path = base + "/guests/import"
    invalid = _csv([["Good", "", "confirmed", "", "", ""], ["", "", "pending", "", "", ""]])
    assert api.post(path, files={"file": ("guests.csv", invalid, "text/csv")}).status_code == 422
    assert api.get(base + "/guests").json() == []
    assert api.get(base).json()["version"] == 1
    valid = _csv([[f"Guest {i}", "", "confirmed", "", "", ""] for i in range(400)])
    result = api.post(path, files={"file": ("guests.csv", valid, "text/csv")})
    assert result.status_code == 200
    assert result.json()["imported_count"] == 400
    assert result.json()["event_version"] == 2
    assert len(api.get(base + "/guests").json()) == 400


def test_conditional_revision_conflict(cloud):
    api, _ = cloud
    event_id = _event(api)
    repo = ApplicationRepository()
    first = repo.read_current(event_id, people=True)
    second = repo.read_current(event_id, people=True)
    first.guests.append(Guest(guest_id="g1", event_id=event_id, name="First"))
    second.guests.append(Guest(guest_id="g2", event_id=event_id, name="Second"))
    repo.publish_people(first, bump_version=True)
    with pytest.raises(DomainError, match="changed concurrently"):
        repo.publish_people(second, bump_version=True)
    assert [guest.guest_id for guest in repo.read_current(event_id, people=True).guests] == ["g1"]


def test_snapshot_roundtrip_and_corruption(cloud):
    api, client = cloud
    event_id = _event(api)
    _guest(api, event_id)
    data = build_optimization_input(event_id, 2)
    snapshot_id = create_snapshot(event_id, data)
    assert load_snapshot(event_id, snapshot_id) == data
    client.update_item(
        TableName=settings.snapshots_table,
        Key=serialize_item({"pk": event_pk(event_id), "sk": snapshot_part_sk(snapshot_id, 1)}),
        UpdateExpression="SET #data = :data",
        ExpressionAttributeNames={"#data": "data"},
        ExpressionAttributeValues=serialize_item({":data": "corrupted"}),
    )
    with pytest.raises(SnapshotIntegrityError):
        load_snapshot(event_id, snapshot_id)
    _guest(api, event_id, "Later")
    with pytest.raises(DomainError, match="version"):
        create_snapshot(event_id, data)


def test_snapshot_multiple_utf8_parts(cloud):
    api, _ = cloud
    event_id = _event(api)
    data = build_optimization_input(event_id)
    # Small individual JSON records; aggregate exceeds one part.
    data.guests = [
        Guest(event_id=event_id, guest_id=str(i), name="\u0928" * 1000)
        for i in range(100)
    ]
    snapshot_id = create_snapshot(event_id, data)
    assert load_snapshot(event_id, snapshot_id) == data
