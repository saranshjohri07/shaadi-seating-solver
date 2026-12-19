"""B8 end-to-end integration tests through the real app public API."""

import csv
import io
import time

from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.main import app
from app.models.wedding import (
    Constraint,
    Guest,
    SeatingPlan,
    VenueTable,
    WeddingEvent,
)
from app.repositories import seating_repository
from app.schemas.seating import SeatingAssignment as SeatingAssignmentSchema

CSV_HEADERS = [
    "name",
    "family_group",
    "rsvp_status",
    "warm_seating",
    "wheelchair_access",
    "preferred_zone",
]
DECLINED_NAME = "Declined Guest"
DEVANAGARI_NAME = "राधा देवी"
FORMULA_NAME = "=SUMPRODUCT(1,2)"


def _guests_csv() -> bytes:
    rows = [
        {
            "name": "Asha Sharma",
            "family_group": "",
            "rsvp_status": "confirmed",
            "warm_seating": "none",
            "wheelchair_access": "false",
            "preferred_zone": "warm",
        },
        {
            "name": DEVANAGARI_NAME,
            "family_group": "",
            "rsvp_status": "confirmed",
            "warm_seating": "none",
            "wheelchair_access": "false",
            "preferred_zone": "normal",
        },
        {
            "name": FORMULA_NAME,
            "family_group": "",
            "rsvp_status": "confirmed",
            "warm_seating": "none",
            "wheelchair_access": "false",
            "preferred_zone": "normal",
        },
        {
            "name": "Bala Kumar",
            "family_group": "",
            "rsvp_status": "confirmed",
            "warm_seating": "none",
            "wheelchair_access": "false",
            "preferred_zone": "normal",
        },
        {
            "name": "Chitra Rao",
            "family_group": "",
            "rsvp_status": "confirmed",
            "warm_seating": "required",
            "wheelchair_access": "false",
            "preferred_zone": "warm",
        },
        {
            "name": "Farah Khan",
            "family_group": "",
            "rsvp_status": "confirmed",
            "warm_seating": "none",
            "wheelchair_access": "false",
            "preferred_zone": "normal",
        },
        {
            "name": DECLINED_NAME,
            "family_group": "",
            "rsvp_status": "declined",
            "warm_seating": "none",
            "wheelchair_access": "false",
            "preferred_zone": "normal",
        },
    ]
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=CSV_HEADERS)
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode("utf-8")


def _create_event(client: TestClient) -> str:
    response = client.post("/api/events", json={"name": "B8 Integration Wedding"})
    assert response.status_code == 201, response.text
    return response.json()["event_id"]


def _get_event(client: TestClient, event_id: str) -> dict:
    response = client.get(f"/api/events/{event_id}")
    assert response.status_code == 200, response.text
    return response.json()


def _list_guests(client: TestClient, event_id: str) -> list[dict]:
    response = client.get(f"/api/events/{event_id}/guests")
    assert response.status_code == 200, response.text
    return response.json()


def _import_guests(client: TestClient, event_id: str) -> list[dict]:
    response = client.post(
        f"/api/events/{event_id}/guests/import",
        files={"file": ("guests.csv", _guests_csv(), "text/csv")},
    )
    assert response.status_code == 200, response.text
    assert response.json()["imported_count"] == 7, response.text
    assert response.json()["errors"] == []
    return _list_guests(client, event_id)


def _set_venue_and_constraints(
    client: TestClient, event_id: str, guests: list[dict]
) -> None:
    venue = client.put(
        f"/api/events/{event_id}/venue",
        json=[
            {"name": "Table 1", "capacity": 6, "zone": "normal"},
            {"name": "Table 2", "capacity": 6, "zone": "warm"},
        ],
    )
    assert venue.status_code == 200, venue.text
    assert len(venue.json()) == 2

    by_name = {guest["name"]: guest["guest_id"] for guest in guests}
    constraints = client.put(
        f"/api/events/{event_id}/constraints",
        json=[
            {
                "type": "together",
                "guest_ids": [by_name["Asha Sharma"], by_name["Bala Kumar"]],
                "priority": "mandatory",
                "weight": 1,
            }
        ],
    )
    assert constraints.status_code == 200, constraints.text
    assert len(constraints.json()) == 1


def _wait_for_job(client: TestClient, event_id: str, job_id: str) -> dict:
    deadline = time.monotonic() + 60.0
    while time.monotonic() < deadline:
        response = client.get(
            f"/api/events/{event_id}/optimization-jobs/{job_id}"
        )
        assert response.status_code == 200, response.text
        body = response.json()
        if body["status"] not in ("queued", "running"):
            return body
        time.sleep(0.05)
    raise AssertionError(f"Job {job_id} did not finish in time")


def _run_generate_job(client: TestClient, event_id: str) -> tuple[dict, dict]:
    event = _get_event(client, event_id)
    created = client.post(
        f"/api/events/{event_id}/optimization-jobs",
        json={"mode": "generate", "event_version": event["version"]},
    )
    assert created.status_code == 202, created.text
    job = _wait_for_job(client, event_id, created.json()["job_id"])
    assert job["status"] == "completed", job
    assert job["solver_status"] in ("OPTIMAL", "FEASIBLE"), job
    assert job["plan_id"] is not None, job
    return job, event


def _run_reflow_job(
    client: TestClient, event_id: str, previous_plan_id: str
) -> tuple[dict, dict]:
    event = _get_event(client, event_id)
    created = client.post(
        f"/api/events/{event_id}/optimization-jobs",
        json={
            "mode": "reflow",
            "event_version": event["version"],
            "previous_plan_id": previous_plan_id,
        },
    )
    assert created.status_code == 202, created.text
    job = _wait_for_job(client, event_id, created.json()["job_id"])
    assert job["status"] == "completed", job
    assert job["solver_status"] in ("OPTIMAL", "FEASIBLE"), job
    assert job["plan_id"] is not None, job
    return job, event


def _get_plan(client: TestClient, event_id: str, plan_id: str) -> dict:
    response = client.get(f"/api/events/{event_id}/plans/{plan_id}")
    assert response.status_code == 200, response.text
    return response.json()


def _preview_move(
    client: TestClient, event_id: str, plan_id: str, payload: dict
) -> dict:
    response = client.post(
        f"/api/events/{event_id}/plans/{plan_id}/preview-move",
        json=payload,
    )
    assert response.status_code == 200, response.text
    return response.json()


def _apply_one_valid_move(
    client: TestClient, event_id: str, plan_id: str
) -> str:
    event = _get_event(client, event_id)
    plan = _get_plan(client, event_id, plan_id)
    tables = client.get(f"/api/events/{event_id}/venue").json()
    table_ids = [table["table_id"] for table in tables]
    assert len(table_ids) >= 2

    for assignment in plan["assignments"]:
        for table_id in table_ids:
            if table_id == assignment["table_id"]:
                continue
            payload = {
                "guest_id": assignment["guest_id"],
                "table_id": table_id,
                "event_version": event["version"],
            }
            preview = _preview_move(client, event_id, plan_id, payload)
            if not preview["valid"]:
                continue
            applied = client.post(
                f"/api/events/{event_id}/plans/{plan_id}/moves",
                json=payload,
            )
            assert applied.status_code == 201, applied.text
            derived = applied.json()
            assert derived["plan_id"] != plan_id
            assert derived["status"] == "draft"
            assert _get_plan(client, event_id, plan_id) == plan
            return derived["plan_id"]

    raise AssertionError("No valid manual move candidate found")


def _finalize(client: TestClient, event_id: str, plan_id: str, version: int) -> dict:
    response = client.post(
        f"/api/events/{event_id}/plans/{plan_id}/finalize",
        json={"event_version": version},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "finalized"
    assert response.json()["finalized_at"] is not None
    return response.json()


def _export(client: TestClient, event_id: str, plan_id: str):
    return client.get(f"/api/events/{event_id}/plans/{plan_id}/export")


def _csv_rows(response) -> tuple[list[str], list[list[str]]]:
    assert response.content.startswith(b"\xef\xbb\xbf")
    decoded = response.content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(decoded)))
    return rows[0], rows[1:]


def _setup_through_finalize(client: TestClient) -> dict:
    event_id = _create_event(client)
    guests = _import_guests(client, event_id)
    _set_venue_and_constraints(client, event_id, guests)
    job, _event = _run_generate_job(client, event_id)
    source_plan_id = job["plan_id"]

    # Assertions for the generated plan and confirmed/declined setup.
    source_plan = _get_plan(client, event_id, source_plan_id)
    assert source_plan["status"] == "draft"
    assert source_plan["validation_report"]["valid"] is True
    confirmed = [g for g in guests if g["rsvp_status"] == "confirmed"]
    declined = [g for g in guests if g["rsvp_status"] == "declined"]
    assert len(confirmed) == 6
    assert len(declined) == 1
    seated_ids = [a["guest_id"] for a in source_plan["assignments"]]
    assert sorted(seated_ids) == sorted(g["guest_id"] for g in confirmed)
    assert all(
        g["guest_id"] not in seated_ids for g in declined
    )

    derived_plan_id = _apply_one_valid_move(client, event_id, source_plan_id)
    event_before_finalize = _get_event(client, event_id)
    finalized = _finalize(
        client, event_id, derived_plan_id, event_before_finalize["version"]
    )
    assert finalized["plan_id"] == derived_plan_id
    assert finalized["status"] == "finalized"

    # DB-level assertions for status columns.
    with SessionLocal() as db:
        plan_row = db.get(SeatingPlan, derived_plan_id)
        event_row = db.get(WeddingEvent, event_id)
        assert plan_row is not None
        assert plan_row.status == "finalized"
        assert event_row is not None
        assert event_row.status == event_before_finalize["status"]
        assert event_row.version == event_before_finalize["version"]

    event_after_finalize = _get_event(client, event_id)
    assert event_after_finalize["status"] == event_before_finalize["status"]
    assert event_after_finalize["version"] == event_before_finalize["version"]

    return {
        "event_id": event_id,
        "guests": guests,
        "confirmed": confirmed,
        "declined": declined,
        "source_plan_id": source_plan_id,
        "finalized_plan_id": derived_plan_id,
        "event": event_after_finalize,
    }


def test_full_flow_generate_move_finalize_export():
    with TestClient(app) as client:
        setup = _setup_through_finalize(client)
        event_id = setup["event_id"]
        finalized_plan_id = setup["finalized_plan_id"]

        response = _export(client, event_id, finalized_plan_id)
        assert response.status_code == 200, response.text
        assert response.content.startswith(b"\xef\xbb\xbf")

        header, rows = _csv_rows(response)
        assert header == ["table_id", "table_name", "guest_id", "guest_name"]
        assert len(rows) == len(setup["confirmed"])

        guest_names = {row[3] for row in rows}
        assert f"'{FORMULA_NAME}" in guest_names
        assert DEVANAGARI_NAME in guest_names
        assert DECLINED_NAME not in guest_names
        assert len({row[2] for row in rows}) == len(rows)


def test_stale_export_after_rsvp_change_then_reflow_recovery():
    with TestClient(app) as client:
        setup = _setup_through_finalize(client)
        event_id = setup["event_id"]
        finalized_plan_id = setup["finalized_plan_id"]

        first_export = _export(client, event_id, finalized_plan_id)
        assert first_export.status_code == 200, first_export.text

        by_name = {guest["name"]: guest for guest in setup["guests"]}
        changed_guest = by_name["Bala Kumar"]
        version_before = _get_event(client, event_id)["version"]
        patched = client.patch(
            f"/api/events/{event_id}/guests/{changed_guest['guest_id']}",
            json={"rsvp_status": "declined"},
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["rsvp_status"] == "declined"
        event_after_patch = _get_event(client, event_id)
        assert event_after_patch["version"] > version_before

        stale_export = _export(client, event_id, finalized_plan_id)
        assert stale_export.status_code == 409, stale_export.text
        assert "table_id,table_name,guest_id,guest_name" not in stale_export.text
        assert not stale_export.content.startswith(b"\xef\xbb\xbf")

        reflow_job, _event = _run_reflow_job(
            client, event_id, finalized_plan_id
        )
        new_plan_id = reflow_job["plan_id"]
        assert new_plan_id != finalized_plan_id
        assert _get_plan(client, event_id, new_plan_id)["status"] == "draft"
        assert (
            _get_plan(client, event_id, finalized_plan_id)["status"]
            == "finalized"
        )

        current_version = _get_event(client, event_id)["version"]
        _finalize(client, event_id, new_plan_id, current_version)

        recovered_export = _export(client, event_id, new_plan_id)
        assert recovered_export.status_code == 200, recovered_export.text
        _header, rows = _csv_rows(recovered_export)
        exported_guest_ids = {row[2] for row in rows}
        assert changed_guest["guest_id"] not in exported_guest_ids
        declined = setup["declined"][0]
        assert declined["guest_id"] not in exported_guest_ids
        assert len(rows) == len(setup["confirmed"]) - 1


def test_declined_guest_absent_from_export():
    with TestClient(app) as client:
        setup = _setup_through_finalize(client)
        event_id = setup["event_id"]
        response = _export(client, event_id, setup["finalized_plan_id"])
        assert response.status_code == 200, response.text
        _header, rows = _csv_rows(response)
        declined = setup["declined"][0]
        assert declined["guest_id"] not in {row[2] for row in rows}
        assert declined["name"] not in {row[3] for row in rows}


def test_two_finalized_plans_same_input_version_both_export():
    with TestClient(app) as client:
        setup = _setup_through_finalize(client)
        event_id = setup["event_id"]
        source_plan_id = setup["source_plan_id"]
        finalized_plan_id = setup["finalized_plan_id"]
        event = _get_event(client, event_id)

        _finalize(client, event_id, source_plan_id, event["version"])

        first_plan = _get_plan(client, event_id, finalized_plan_id)
        second_plan = _get_plan(client, event_id, source_plan_id)
        assert first_plan["status"] == "finalized"
        assert second_plan["status"] == "finalized"
        assert first_plan["input_version"] == second_plan["input_version"]
        assert first_plan["input_version"] == event["version"]
        assert _get_event(client, event_id)["version"] == event["version"]

        confirmed_ids = {g["guest_id"] for g in setup["confirmed"]}
        for plan_id in (finalized_plan_id, source_plan_id):
            response = _export(client, event_id, plan_id)
            assert response.status_code == 200, response.text
            header, rows = _csv_rows(response)
            assert header == [
                "table_id",
                "table_name",
                "guest_id",
                "guest_name",
            ]
            assert len(rows) == len(confirmed_ids)
            assert {row[2] for row in rows} == confirmed_ids


def test_pending_and_declined_guests_absent_from_export():
    with TestClient(app) as client:
        event_id = _create_event(client)
        guests = _import_guests(client, event_id)
        by_name = {guest["name"]: guest for guest in guests}
        pending_guest = by_name["Farah Khan"]
        patched = client.patch(
            f"/api/events/{event_id}/guests/{pending_guest['guest_id']}",
            json={"rsvp_status": "pending"},
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["rsvp_status"] == "pending"

        guests = _list_guests(client, event_id)
        confirmed = [g for g in guests if g["rsvp_status"] == "confirmed"]
        pending = [g for g in guests if g["rsvp_status"] == "pending"]
        declined = [g for g in guests if g["rsvp_status"] == "declined"]
        assert len(confirmed) == 5
        assert len(pending) == 1
        assert len(declined) == 1

        _set_venue_and_constraints(client, event_id, guests)
        job, _event = _run_generate_job(client, event_id)
        plan_id = job["plan_id"]
        version = _get_event(client, event_id)["version"]
        _finalize(client, event_id, plan_id, version)

        response = _export(client, event_id, plan_id)
        assert response.status_code == 200, response.text
        _header, rows = _csv_rows(response)
        exported_ids = {row[2] for row in rows}
        exported_names = {row[3] for row in rows}
        assert exported_ids == {g["guest_id"] for g in confirmed}
        assert len(rows) == len(confirmed)
        assert pending[0]["guest_id"] not in exported_ids
        assert pending[0]["name"] not in exported_names
        assert declined[0]["guest_id"] not in exported_ids
        assert declined[0]["name"] not in exported_names


def _seed_finalize_case(assignments, *, constraint=None) -> tuple[str, str]:
    """Seed an event, two confirmed guests, one table and a draft plan."""
    event_id = "W-SEED"
    guests = [
        {"guest_id": "G1", "name": "Asha"},
        {"guest_id": "G2", "name": "Bala"},
    ]
    snapshot_constraints = []
    with SessionLocal() as db:
        db.add(WeddingEvent(event_id=event_id, name="Seeded Wedding", version=1))
        db.flush()
        db.add(
            VenueTable(
                table_id="T1",
                event_id=event_id,
                name="Table 1",
                capacity=4,
                zone="normal",
                wheelchair_spaces=0,
                position={"x": 0, "y": 0},
                available=True,
            )
        )
        db.flush()
        for guest in guests:
            db.add(
                Guest(
                    guest_id=guest["guest_id"],
                    event_id=event_id,
                    name=guest["name"],
                    rsvp_status="confirmed",
                    requirements={
                        "warm_seating": "none",
                        "wheelchair_access": False,
                    },
                    preferences={"preferred_zone": "normal"},
                )
            )
        db.flush()
        if constraint is not None:
            rule = {
                "constraint_id": "C1",
                "event_id": event_id,
                "type": constraint["type"],
                "guest_ids": constraint["guest_ids"],
                "priority": "mandatory",
                "weight": 1,
            }
            db.add(Constraint(**rule))
            db.flush()
            snapshot_constraints.append(rule)
        snapshot = {
            "event_id": event_id,
            "event_version": 1,
            "mode": "generate",
            "guests": [
                {
                    "guest_id": guest["guest_id"],
                    "event_id": event_id,
                    "name": guest["name"],
                    "rsvp_status": "confirmed",
                    "requirements": {
                        "warm_seating": "none",
                        "wheelchair_access": False,
                    },
                    "preferences": {"preferred_zone": "normal"},
                }
                for guest in guests
            ],
            "tables": [
                {
                    "table_id": "T1",
                    "event_id": event_id,
                    "name": "Table 1",
                    "capacity": 4,
                    "zone": "normal",
                    "wheelchair_spaces": 0,
                    "position": {"x": 0, "y": 0},
                    "available": True,
                }
            ],
            "constraints": snapshot_constraints,
            "previous_assignments": [],
            "locked_assignments": [],
        }
        plan = seating_repository.save_plan(
            db,
            event_id=event_id,
            input_version=1,
            solver_status="OPTIMAL",
            preference_score=None,
            validation_report={"valid": True, "violations": []},
            input_snapshot=snapshot,
            assignments=[
                SeatingAssignmentSchema(guest_id=guest_id, table_id=table_id)
                for guest_id, table_id in assignments
            ],
            status="draft",
        )
        db.commit()
        return event_id, plan.plan_id


def _call_finalize(client: TestClient, event_id: str, plan_id: str):
    return client.post(
        f"/api/events/{event_id}/plans/{plan_id}/finalize",
        json={"event_version": 1},
    )


def _assert_plan_still_draft(plan_id: str) -> None:
    with SessionLocal() as db:
        plan = db.get(SeatingPlan, plan_id)
        assert plan is not None
        assert plan.status == "draft"
        assert plan.finalized_at is None


def test_finalize_rejects_confirmed_guest_missing_from_plan():
    event_id, plan_id = _seed_finalize_case([("G1", "T1")])
    with TestClient(app) as client:
        response = _call_finalize(client, event_id, plan_id)

    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    assert "Confirmed guest Bala (G2) has no table" in detail
    _assert_plan_still_draft(plan_id)


def test_finalize_rejects_hard_constraint_violation():
    event_id, plan_id = _seed_finalize_case(
        [("G1", "T1"), ("G2", "T1")],
        constraint={"type": "separate", "guest_ids": ["G1", "G2"]},
    )
    with TestClient(app) as client:
        response = _call_finalize(client, event_id, plan_id)

    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    assert (
        "Rule C1: Asha (G1) and Bala (G2) must sit apart but share Table 1"
        in detail
    )
    _assert_plan_still_draft(plan_id)


def test_finalize_accepts_valid_seeded_plan():
    event_id, plan_id = _seed_finalize_case(
        [("G1", "T1"), ("G2", "T1")],
        constraint={"type": "together", "guest_ids": ["G1", "G2"]},
    )
    with TestClient(app) as client:
        response = _call_finalize(client, event_id, plan_id)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["plan_id"] == plan_id
    assert body["status"] == "finalized"
    assert body["finalized_at"] is not None
    with SessionLocal() as db:
        plan = db.get(SeatingPlan, plan_id)
        assert plan is not None
        assert plan.status == "finalized"
        assert plan.finalized_at is not None