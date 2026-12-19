"""End-to-end benchmark harness for the seating solver.

Runs the real FastAPI app through TestClient. It seeds each scenario through
the public API, creates optimization jobs, polls them, and runs one reflow
after a late RSVP family is added. Results go to benchmarks/results.csv and
benchmarks/SUMMARY.md. Run with RUN_BENCHMARK=1 from the backend directory.
"""

import csv
import io
import json
import math
import os
import random
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if "DATABASE_URL" not in os.environ:
    _fd, _db_path = tempfile.mkstemp(prefix="shaadi_benchmark_", suffix=".db")
    os.close(_fd)
    os.unlink(_db_path)
    os.environ["DATABASE_URL"] = f"sqlite:///{_db_path}"
os.environ["SOLVER_TIME_LIMIT_SECONDS"] = "30"
os.environ["SOLVER_NUM_WORKERS"] = "4"

from fastapi.testclient import TestClient

from app.core.database import Base, SessionLocal, engine, init_db
from app.main import app
from app.models.wedding import OptimizationJob

BENCHMARK_DIR = ROOT / "benchmarks"
RESULTS_PATH = BENCHMARK_DIR / "results.csv"
SUMMARY_PATH = BENCHMARK_DIR / "SUMMARY.md"
SAMPLE_DATA_DIR = ROOT.parent / "sample-data"
SEED = 42
RUNS = 3
TIME_LIMIT = 30
WORKERS = 4
POLL_DEADLINE_SECONDS = 120.0

CSV_FIELDS = [
    "scenario",
    "label",
    "size",
    "run",
    "seed",
    "solver_workers",
    "time_limit_seconds",
    "guest_count",
    "confirmed_guests",
    "table_count",
    "constraint_count",
    "solver_status",
    "solver_runtime_seconds",
    "e2e_runtime_seconds",
    "valid",
    "coverage",
    "preference_score",
    "reflow_status",
    "reflow_solver_runtime_seconds",
    "reflow_e2e_runtime_seconds",
    "reflow_valid",
    "reflow_coverage",
    "reflow_preference_score",
    "moved_guests",
    "stability",
]


@dataclass
class GuestRef:
    ref: str
    name: str
    family: str
    rsvp_status: str
    warm_seating: str
    wheelchair_access: bool
    preferred_zone: str | None


@dataclass
class Scenario:
    scenario: str
    label: str
    size: int
    families: list[str]
    guest_refs: list[GuestRef]
    csv_bytes: bytes
    tables: list[dict]
    constraints: list[dict]
    time_limit_seconds: int = TIME_LIMIT


def _guest_key(
    name: str,
    family: str,
    rsvp_status: str,
    warm_seating: str,
    wheelchair_access: bool,
    preferred_zone: str | None,
) -> tuple:
    pref = preferred_zone.strip() if preferred_zone else ""
    return (
        name,
        family,
        rsvp_status,
        warm_seating,
        bool(wheelchair_access),
        pref or None,
    )


def _csv_bytes(guest_refs: list[GuestRef]) -> bytes:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "name",
            "family_group",
            "rsvp_status",
            "warm_seating",
            "wheelchair_access",
            "preferred_zone",
        ]
    )
    for guest in guest_refs:
        writer.writerow(
            [
                guest.name,
                guest.family,
                guest.rsvp_status,
                guest.warm_seating,
                "true" if guest.wheelchair_access else "false",
                guest.preferred_zone or "",
            ]
        )
    return output.getvalue().encode("utf-8")


def _family_names(n: int, rng: random.Random) -> list[str]:
    names = []
    index = 1
    remaining = n
    while remaining > 0:
        size = min(remaining, rng.randint(1, 6))
        names.append(f"Family {index:03d}")
        index += 1
        remaining -= size
    return names


def build_synthetic_scenario(size: int, seed: int = SEED) -> Scenario:
    """Planted feasible synthetic wedding, seeded as requested."""
    rng = random.Random(seed)
    n = size
    n_tables = max(2, math.ceil(n * 1.15 / 10))
    tables = [
        {
            "name": f"Table {i + 1}",
            "capacity": 10,
            "zone": "warm" if i % 4 == 0 else "normal",
            "wheelchair_spaces": 2 if i % 3 == 0 else 0,
            "position": {"x": 0, "y": 0},
            "available": True,
        }
        for i in range(n_tables)
    ]

    n_warm = max(1, n // 10)
    n_wheel = max(1, n // 25)
    n_pending = n // 20
    picked = rng.sample(range(n), min(n, n_warm + n_wheel + n_pending))
    warm_ids = set(picked[:n_warm])
    wheel_ids = set(picked[n_warm : n_warm + n_wheel])
    pending_ids = set(picked[n_warm + n_wheel :])

    families: list[str] = []
    remaining = n
    family_index = 1
    while remaining > 0:
        chunk = min(remaining, rng.randint(1, 6))
        families.extend([f"Family {family_index:03d}"] * chunk)
        family_index += 1
        remaining -= chunk

    guest_refs: list[GuestRef] = []
    for i in range(n):
        guest_refs.append(
            GuestRef(
                ref=f"Guest {i + 1:04d}",
                name=f"Guest {i + 1:04d}",
                family=families[i],
                rsvp_status="pending" if i in pending_ids else "confirmed",
                warm_seating="required" if i in warm_ids else "none",
                wheelchair_access=i in wheel_ids,
                preferred_zone=rng.choice(["warm", "normal", "draught", "normal"]),
            )
        )

    room = [table["capacity"] for table in tables]
    wheel_room = [table["wheelchair_spaces"] for table in tables]
    planted: dict[int, int] = {}
    confirmed_indices = [
        i
        for i, guest in enumerate(guest_refs)
        if guest.rsvp_status == "confirmed"
    ]
    confirmed_indices.sort(
        key=lambda i: not (
            guest_refs[i].warm_seating == "required"
            or guest_refs[i].wheelchair_access
        )
    )
    for i in confirmed_indices:
        guest = guest_refs[i]
        needs_warm = guest.warm_seating == "required"
        needs_wheel = guest.wheelchair_access
        options = [
            t_index
            for t_index, table in enumerate(tables)
            if room[t_index] > 0
            and (not needs_warm or table["zone"] == "warm")
            and (not needs_wheel or wheel_room[t_index] > 0)
        ]
        if not options:
            raise RuntimeError(f"Could not plant guest {guest.name}")
        chosen = rng.choice(options)
        planted[i] = chosen
        room[chosen] -= 1
        if needs_wheel:
            wheel_room[chosen] -= 1

    constraints: list[dict] = []
    used_keys: set[tuple[str, frozenset[str]]] = set()
    by_table: dict[int, list[int]] = defaultdict(list)
    for guest_index, table_index in planted.items():
        by_table[table_index].append(guest_index)
    for table_index in sorted(by_table):
        occupants = sorted(by_table[table_index])
        rng.shuffle(occupants)
        if len(occupants) >= 3 and rng.random() < 0.6:
            count = rng.choice([2, 3])
            members = [guest_refs[i].ref for i in sorted(occupants[:count])]
            key = ("together", frozenset(members))
            if len(members) >= 2 and key not in used_keys:
                used_keys.add(key)
                constraints.append(
                    {
                        "type": "together",
                        "guest_refs": members,
                        "priority": "mandatory",
                        "weight": 1,
                    }
                )

    pair_target = max(1, n // 10) if len(confirmed_indices) > 1 else 0
    pairs: set[tuple[str, str]] = set()
    attempts = 0
    while len(pairs) < pair_target and attempts < 1000:
        attempts += 1
        a, b = sorted(rng.sample(confirmed_indices, 2))
        if planted[a] != planted[b]:
            pairs.add((guest_refs[a].ref, guest_refs[b].ref))
    for a_ref, b_ref in sorted(pairs):
        constraints.append(
            {
                "type": "separate",
                "guest_refs": [a_ref, b_ref],
                "priority": "mandatory",
                "weight": 1,
            }
        )

    soft_target = max(1, n // 20)
    all_refs = [guest.ref for guest in guest_refs]
    soft_added = 0
    attempts = 0
    while soft_added < soft_target and len(all_refs) > 1 and attempts < 1000:
        attempts += 1
        a_ref, b_ref = sorted(rng.sample(all_refs, 2))
        kind = rng.choice(["together", "separate"])
        key = (kind, frozenset([a_ref, b_ref]))
        if key in used_keys:
            continue
        used_keys.add(key)
        constraints.append(
            {
                "type": kind,
                "guest_refs": [a_ref, b_ref],
                "priority": "preferred",
                "weight": rng.randint(1, 100),
            }
        )
        soft_added += 1

    return Scenario(
        scenario=f"synthetic-{size}",
        label=f"Synthetic planted wedding ({size} guests, seed {seed})",
        size=size,
        families=sorted(set(families)),
        guest_refs=guest_refs,
        csv_bytes=_csv_bytes(guest_refs),
        tables=tables,
        constraints=constraints,
    )


def load_sample_scenario(
    directory_name: str, scenario: str, label: str, size: int
) -> Scenario:
    scenario_dir = SAMPLE_DATA_DIR / directory_name
    csv_path = scenario_dir / "guests.csv"
    raw_bytes = csv_path.read_bytes()

    csv_rows = list(
        csv.DictReader(io.StringIO(raw_bytes.decode("utf-8-sig")))
    )
    families = sorted(
        {
            row["family_group"].strip()
            for row in csv_rows
            if row.get("family_group", "").strip()
        }
    )
    tables = json.loads((scenario_dir / "venue.json").read_text("utf-8"))
    for table in tables:
        table.pop("table_id", None)

    opt_input = json.loads(
        (scenario_dir / "optimization_input.json").read_text("utf-8")
    )
    guest_refs: list[GuestRef] = []
    for guest in opt_input["guests"]:
        family_id = guest.get("family_group_id")
        family_name = (
            f"Family {int(family_id[1:]):03d}" if family_id else ""
        )
        guest_refs.append(
            GuestRef(
                ref=guest["guest_id"],
                name=guest["name"],
                family=family_name,
                rsvp_status=guest["rsvp_status"],
                warm_seating=guest["requirements"]["warm_seating"],
                wheelchair_access=bool(
                    guest["requirements"]["wheelchair_access"]
                ),
                preferred_zone=(
                    guest.get("preferences", {}).get("preferred_zone") or None
                ),
            )
        )

    seen_keys: Counter = Counter()
    for guest in guest_refs:
        key = _guest_key(
            guest.name,
            guest.family,
            guest.rsvp_status,
            guest.warm_seating,
            guest.wheelchair_access,
            guest.preferred_zone,
        )
        seen_keys[key] += 1
        if seen_keys[key] > 1:
            guest.name = f"{guest.name} ({seen_keys[key]})"
    if any(count > 1 for count in seen_keys.values()):
        raw_bytes = _csv_bytes(guest_refs)

    raw_constraints = json.loads(
        (scenario_dir / "constraints.json").read_text("utf-8")
    )
    constraints = [
        {
            "type": item["type"],
            "guest_refs": list(item["guest_ids"]),
            "priority": item["priority"],
            "weight": item.get("weight", 1),
        }
        for item in raw_constraints
    ]
    return Scenario(
        scenario=scenario,
        label=label,
        size=size,
        families=families,
        guest_refs=guest_refs,
        csv_bytes=raw_bytes,
        tables=tables,
        constraints=constraints,
    )


def _require_ok(response, expected=(200,), context=""):
    if response.status_code not in expected:
        raise RuntimeError(
            f"{context}: HTTP {response.status_code}: {response.text[:500]}"
        )
    return response


def _reset_database() -> None:
    """Drop and recreate all tables so runs do not accumulate state."""
    Base.metadata.drop_all(bind=engine)
    init_db()


def seed_event(client: TestClient, scenario: Scenario):
    created = _require_ok(
        client.post(
            "/api/events",
            json={"name": f"Benchmark {scenario.scenario}"},
        ),
        (201,),
        "create event",
    )
    event_id = created.json()["event_id"]

    for family_name in scenario.families:
        _require_ok(
            client.post(
                f"/api/events/{event_id}/families",
                json={"name": family_name},
            ),
            (201,),
            f"create family {family_name}",
        )

    imported = _require_ok(
        client.post(
            f"/api/events/{event_id}/guests/import",
            files={"file": ("guests.csv", scenario.csv_bytes, "text/csv")},
        ),
        (200,),
        "import guests",
    )
    import_body = imported.json()
    if import_body["imported_count"] != len(scenario.guest_refs):
        raise RuntimeError(
            f"{scenario.scenario}: imported {import_body['imported_count']} "
            f"of {len(scenario.guest_refs)} guests"
        )
    if import_body["errors"]:
        raise RuntimeError(f"{scenario.scenario}: import errors")

    venue = _require_ok(
        client.put(f"/api/events/{event_id}/venue", json=scenario.tables),
        (200,),
        "set venue",
    )
    if len(venue.json()) != len(scenario.tables):
        raise RuntimeError(f"{scenario.scenario}: table count mismatch")

    families_body = _require_ok(
        client.get(f"/api/events/{event_id}/families"),
        (200,),
        "list families",
    ).json()
    family_name_by_id = {
        family["family_group_id"]: family["name"] for family in families_body
    }
    guests_body = _require_ok(
        client.get(f"/api/events/{event_id}/guests"),
        (200,),
        "list guests",
    ).json()

    actual_by_key: dict[tuple, deque] = defaultdict(deque)
    for guest in guests_body:
        requirements = guest.get("requirements") or {}
        preferences = guest.get("preferences") or {}
        key = _guest_key(
            guest["name"],
            family_name_by_id.get(guest.get("family_group_id"), ""),
            guest["rsvp_status"],
            requirements.get("warm_seating", "none"),
            bool(requirements.get("wheelchair_access", False)),
            preferences.get("preferred_zone"),
        )
        actual_by_key[key].append(guest["guest_id"])

    ref_to_actual: dict[str, str] = {}
    for guest in scenario.guest_refs:
        key = _guest_key(
            guest.name,
            guest.family,
            guest.rsvp_status,
            guest.warm_seating,
            guest.wheelchair_access,
            guest.preferred_zone,
        )
        if not actual_by_key[key]:
            raise RuntimeError(
                f"{scenario.scenario}: no actual guest for {guest.ref} {key}"
            )
        ref_to_actual[guest.ref] = actual_by_key[key].popleft()

    if scenario.constraints:
        payload = []
        for constraint in scenario.constraints:
            payload.append(
                {
                    "type": constraint["type"],
                    "guest_ids": [
                        ref_to_actual[ref]
                        for ref in constraint["guest_refs"]
                    ],
                    "priority": constraint["priority"],
                    "weight": constraint["weight"],
                }
            )
        _require_ok(
            client.put(
                f"/api/events/{event_id}/constraints", json=payload
            ),
            (200,),
            "set constraints",
        )

    event = _require_ok(
        client.get(f"/api/events/{event_id}"), (200,), "get event"
    ).json()
    return event_id, event["version"], ref_to_actual


def _wait_for_job(client: TestClient, event_id: str, job_id: str) -> dict:
    deadline = time.monotonic() + POLL_DEADLINE_SECONDS
    while time.monotonic() < deadline:
        response = _require_ok(
            client.get(
                f"/api/events/{event_id}/optimization-jobs/{job_id}"
            ),
            (200,),
            "poll job",
        )
        body = response.json()
        if body["status"] not in ("queued", "running"):
            return body
        time.sleep(0.02)
    raise RuntimeError(f"Job {job_id} did not finish in time")


def _job_result(job_id: str) -> dict:
    with SessionLocal() as db:
        job = db.get(OptimizationJob, job_id)
        if job is None:
            return {}
        payload = job.request_payload or {}
        return payload.get("result") or {}


def _run_job(
    client: TestClient,
    event_id: str,
    payload: dict,
) -> tuple[dict, float, dict]:
    started = time.perf_counter()
    created = _require_ok(
        client.post(
            f"/api/events/{event_id}/optimization-jobs", json=payload
        ),
        (202,),
        "create job",
    )
    job = _wait_for_job(client, event_id, created.json()["job_id"])
    elapsed = time.perf_counter() - started
    return job, elapsed, _job_result(job["job_id"])


def _plan_metrics(client: TestClient, event_id: str, plan_id: str | None):
    if not plan_id:
        return {
            "valid": "",
            "coverage": 0.0,
            "preference_score": "",
            "solver_status": None,
            "confirmed": None,
        }
    plan = _require_ok(
        client.get(f"/api/events/{event_id}/plans/{plan_id}"),
        (200,),
        "get plan",
    ).json()
    snapshot = plan.get("input_snapshot") or {}
    confirmed_ids = {
        guest["guest_id"]
        for guest in snapshot.get("guests", [])
        if guest.get("rsvp_status") == "confirmed"
    }
    seated_ids = {item["guest_id"] for item in plan.get("assignments", [])}
    coverage = (
        100.0 * len(seated_ids & confirmed_ids) / len(confirmed_ids)
        if confirmed_ids
        else 100.0
    )
    score = plan.get("preference_score")
    return {
        "valid": plan["validation_report"]["valid"],
        "coverage": round(coverage, 3),
        "preference_score": (
            round(score, 4) if score is not None else ""
        ),
        "solver_status": plan.get("solver_status"),
        "confirmed": len(confirmed_ids),
    }


def _add_late_rsvp_family(
    client: TestClient,
    event_id: str,
    family_size: int,
    run_index: int,
    warm: bool = False,
) -> None:
    family_name = f"Late Family {run_index + 1}"
    family = _require_ok(
        client.post(
            f"/api/events/{event_id}/families",
            json={"name": family_name},
        ),
        (201,),
        "create late family",
    ).json()
    for member in range(family_size):
        _require_ok(
            client.post(
                f"/api/events/{event_id}/guests",
                json={
                    "name": f"Late Guest {run_index + 1}-{member + 1}",
                    "family_group_id": family["family_group_id"],
                    "rsvp_status": "confirmed",
                    "requirements": {
                        "warm_seating": "required" if warm else "none",
                        "wheelchair_access": False,
                    },
                    "preferences": {
                        "preferred_zone": "warm" if warm else "normal"
                    },
                },
            ),
            (201,),
            "create late guest",
        )


def run_one(
    client: TestClient, scenario: Scenario, run_index: int
) -> dict:
    os.environ["SOLVER_TIME_LIMIT_SECONDS"] = str(scenario.time_limit_seconds)
    time.sleep(0.1)
    _reset_database()
    event_id, version, _mapping = seed_event(client, scenario)

    job, elapsed, result = _run_job(
        client,
        event_id,
        {"mode": "generate", "event_version": version},
    )
    plan_id = job.get("plan_id")
    metrics = _plan_metrics(client, event_id, plan_id)
    solver_status = job.get("solver_status") or result.get("solver_status")

    row = {
        "scenario": scenario.scenario,
        "label": scenario.label,
        "size": scenario.size,
        "run": run_index + 1,
        "seed": SEED,
        "solver_workers": WORKERS,
        "time_limit_seconds": scenario.time_limit_seconds,
        "guest_count": len(scenario.guest_refs),
        "confirmed_guests": metrics["confirmed"],
        "table_count": len(scenario.tables),
        "constraint_count": len(scenario.constraints),
        "solver_status": solver_status or "",
        "solver_runtime_seconds": (
            round(float(result["runtime_seconds"]), 4)
            if result.get("runtime_seconds") is not None
            else ""
        ),
        "e2e_runtime_seconds": round(elapsed, 4),
        "valid": metrics["valid"],
        "coverage": metrics["coverage"],
        "preference_score": metrics["preference_score"],
        "reflow_status": "",
        "reflow_solver_runtime_seconds": "",
        "reflow_e2e_runtime_seconds": "",
        "reflow_valid": "",
        "reflow_coverage": "",
        "reflow_preference_score": "",
        "moved_guests": "",
        "stability": "",
    }

    if not plan_id:
        return row

    if scenario.scenario == "forced-displacement":
        family_size = 1
        _add_late_rsvp_family(
            client, event_id, family_size, run_index, warm=True
        )
    else:
        family_size = 4 + (run_index % 3)
        _add_late_rsvp_family(client, event_id, family_size, run_index)
    event = _require_ok(
        client.get(f"/api/events/{event_id}"), (200,), "get event"
    ).json()
    reflow_job, reflow_elapsed, reflow_result = _run_job(
        client,
        event_id,
        {
            "mode": "reflow",
            "event_version": event["version"],
            "previous_plan_id": plan_id,
        },
    )
    reflow_plan_id = reflow_job.get("plan_id")
    reflow_metrics = _plan_metrics(client, event_id, reflow_plan_id)
    reflow_status = (
        reflow_job.get("solver_status")
        or reflow_result.get("solver_status")
    )
    row["reflow_status"] = reflow_status or ""
    row["reflow_solver_runtime_seconds"] = (
        round(float(reflow_result["runtime_seconds"]), 4)
        if reflow_result.get("runtime_seconds") is not None
        else ""
    )
    row["reflow_e2e_runtime_seconds"] = round(reflow_elapsed, 4)
    row["reflow_valid"] = reflow_metrics["valid"]
    row["reflow_coverage"] = reflow_metrics["coverage"]
    row["reflow_preference_score"] = reflow_metrics["preference_score"]

    if reflow_plan_id:
        diff = _require_ok(
            client.get(
                f"/api/events/{event_id}/plans/{reflow_plan_id}/diff",
                params={"previous_plan_id": plan_id},
            ),
            (200,),
            "get diff",
        ).json()
        row["moved_guests"] = len(diff["moved"])
        row["stability"] = (
            round(diff["stability"], 4)
            if diff["stability"] is not None
            else ""
        )
    return row


def _write_results(rows: list[dict]) -> None:
    BENCHMARK_DIR.mkdir(parents=True, exist_ok=True)
    with RESULTS_PATH.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=CSV_FIELDS, lineterminator="\n"
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _num(value) -> float | None:
    if value == "" or value is None:
        return None
    return float(value)


def _median(values) -> str:
    numbers = [value for value in values if value is not None]
    if not numbers:
        return ""
    return f"{statistics.median(numbers):.2f}"


def _worst(values) -> str:
    numbers = [value for value in values if value is not None]
    if not numbers:
        return ""
    return f"{max(numbers):.2f}"


def _status_counts(rows: list[dict], key: str) -> str:
    counts = Counter(row[key] for row in rows if row[key] != "")
    if not counts:
        return ""
    return ", ".join(f"{name} x{count}" for name, count in counts.items())


def _valid_counts(rows: list[dict], key: str) -> str:
    counts = Counter(str(row[key]) for row in rows if row[key] != "")
    if not counts:
        return ""
    return ", ".join(f"{name} x{count}" for name, count in counts.items())


def run_seed7_benchmark() -> tuple[list[str], int]:
    env = os.environ.copy()
    env["RUN_BENCHMARK"] = "1"
    env["SOLVER_TIME_LIMIT_SECONDS"] = str(TIME_LIMIT)
    env["SOLVER_NUM_WORKERS"] = str(WORKERS)
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-s",
            "tests/test_solver.py",
            "-k",
            "benchmark",
            "-q",
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    lines = []
    for line in proc.stdout.replace("\r", "\n").splitlines():
        if "BENCH " in line:
            lines.append(line[line.index("BENCH ") :].strip())
    return lines, proc.returncode


def _parse_bench_line(line: str) -> dict:
    parsed = {}
    for token in line.split()[1:]:
        if "=" in token:
            key, value = token.split("=", 1)
            parsed[key] = value
    return parsed


def _write_summary(rows: list[dict], seed7_lines: list[str], seed7_rc: int):
    order: list[str] = []
    by_scenario: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        if row["scenario"] not in by_scenario:
            order.append(row["scenario"])
        by_scenario[row["scenario"]].append(row)

    lines = [
        "# Benchmark summary",
        "",
        f"- Dataset seed: {SEED}",
        f"- Runs per size: {RUNS}",
        f"- Solver time limit: {TIME_LIMIT} s",
        f"- Solver workers: {WORKERS}",
        (
            "- App path: real FastAPI app through TestClient "
            "(create event, import guests, set venue and constraints, "
            "create job, poll until done)."
        ),
        (
            "- Reflow: after each solve, one late RSVP family of 4, 5 or 6 "
            "guests is added, then a reflow job runs against the previous "
            "plan."
        ),
        "",
        "## Seed-42 end-to-end results",
        "",
        (
            "| Scenario | Size (guests) | Runs | Median e2e (s) | "
            "Worst e2e (s) | Median solver (s) | Worst solver (s) | "
            "Median reflow e2e (s) | Worst reflow e2e (s) | Statuses | "
            "Valid | Coverage median | Score median | Moved median | "
            "Stability median |"
        ),
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---:|",
    ]
    for scenario_id in order:
        group = by_scenario[scenario_id]
        first = group[0]
        e2e = [_num(row["e2e_runtime_seconds"]) for row in group]
        solver = [_num(row["solver_runtime_seconds"]) for row in group]
        reflow_e2e = [
            _num(row["reflow_e2e_runtime_seconds"]) for row in group
        ]
        coverage = [_num(row["coverage"]) for row in group]
        score = [_num(row["preference_score"]) for row in group]
        moved = [_num(row["moved_guests"]) for row in group]
        stability = [_num(row["stability"]) for row in group]
        lines.append(
            "| "
            + " | ".join(
                [
                    scenario_id,
                    str(first["size"]),
                    str(len(group)),
                    _median(e2e),
                    _worst(e2e),
                    _median(solver),
                    _worst(solver),
                    _median(reflow_e2e),
                    _worst(reflow_e2e),
                    _status_counts(group, "solver_status"),
                    _valid_counts(group, "valid"),
                    _median(coverage),
                    _median(score),
                    _median(moved),
                    _median(stability),
                ]
            )
            + " |"
        )

    lines.extend(
        [
            "",
            "Notes:",
            "- Coverage is the percentage of confirmed guests seated.",
            "- Score is the stored 0-100 preference score.",
            "- Moved and stability come from the plan diff endpoint.",
            (
                "- Blank reflow move or stability values mean the reflow "
                "produced no plan; the reflow status column in results.csv "
                "shows why."
            ),
            (
                "- forced-displacement adds one warm late guest to a full warm "
                "table, so at least one continuing guest must move."
            ),
            (
                "- synthetic-400-5s/10s/30s are an optional time-limit sweep "
                "of the 400-guest planted wedding (one run each)."
            ),
            "",
            "## Old seed-7 results (existing direct-solver benchmark test)",
            "",
            (
                "These rows come from the existing "
                "`test_benchmark_synthetic_wedding` test in "
                "`tests/test_solver.py` (seed 7, direct optimizer call). "
                "They are kept separate and are not mixed with the seed-42 "
                "end-to-end runs above."
            ),
            "",
        ]
    )
    if seed7_lines:
        parsed_rows = [_parse_bench_line(line) for line in seed7_lines]
        columns = [
            "guests",
            "confirmed",
            "tables",
            "rules",
            "seed",
            "workers",
            "limit",
            "status",
            "runtime",
            "valid",
            "seated",
        ]
        lines.append("| " + " | ".join(columns) + " |")
        lines.append("|" + "|".join(["---"] * len(columns)) + "|")
        for parsed in parsed_rows:
            lines.append(
                "| "
                + " | ".join(parsed.get(column, "") for column in columns)
                + " |"
            )
    else:
        lines.append(
            f"No seed-7 lines were captured (pytest exit code {seed7_rc})."
        )
    lines.append("")
    SUMMARY_PATH.write_text("\n".join(lines), encoding="utf-8")


def build_forced_displacement_scenario() -> Scenario:
    guest_refs = [
        GuestRef(
            ref="Guest 0001",
            name="Guest 0001",
            family="Family 001",
            rsvp_status="confirmed",
            warm_seating="none",
            wheelchair_access=False,
            preferred_zone="warm",
        ),
        GuestRef(
            ref="Guest 0002",
            name="Guest 0002",
            family="Family 001",
            rsvp_status="confirmed",
            warm_seating="none",
            wheelchair_access=False,
            preferred_zone="warm",
        ),
    ]
    tables = [
        {
            "name": "Warm Table",
            "capacity": 2,
            "zone": "warm",
            "wheelchair_spaces": 0,
            "position": {"x": 0, "y": 0},
            "available": True,
        },
        {
            "name": "Normal Table",
            "capacity": 2,
            "zone": "normal",
            "wheelchair_spaces": 0,
            "position": {"x": 0, "y": 0},
            "available": True,
        },
    ]
    return Scenario(
        scenario="forced-displacement",
        label="Forced displacement: late warm arrival moves a continuing guest",
        size=2,
        families=["Family 001"],
        guest_refs=guest_refs,
        csv_bytes=_csv_bytes(guest_refs),
        tables=tables,
        constraints=[],
    )


def main() -> int:
    if not os.environ.get("RUN_BENCHMARK"):
        print("Set RUN_BENCHMARK=1 to run this benchmark.")
        return 2

    scenarios = [build_synthetic_scenario(size) for size in (4, 50, 100, 200, 400)]
    scenarios.append(build_forced_displacement_scenario())
    scenarios.extend(
        [
            load_sample_scenario(
                "04-guest-small",
                "sample-tight-capacity",
                "Sample: 04-guest-small (tight capacity, 4 seats for 4 guests)",
                4,
            ),
            load_sample_scenario(
                "24-guest-reflow-initial",
                "sample-contested-warm",
                "Sample: 24-guest-reflow-initial (contested warm tables)",
                26,
            ),
            load_sample_scenario(
                "400-guest-grand",
                "sample-400-grand",
                "Sample: 400-guest-grand (400-guest set; exact duplicate "
                "CSV rows given unique names for import)",
                400,
            ),
        ]
    )

    # Optional 400-guest sweep at 5, 10 and 30 seconds (one run each).
    for time_limit in (5, 10, 30):
        sweep_scenario = build_synthetic_scenario(400)
        sweep_scenario.scenario = f"synthetic-400-{time_limit}s"
        sweep_scenario.label = (
            f"Synthetic planted wedding (400 guests, seed 42, "
            f"{time_limit}s limit)"
        )
        sweep_scenario.time_limit_seconds = time_limit
        scenarios.append(sweep_scenario)

    rows: list[dict] = []
    with TestClient(app) as client:
        for scenario in scenarios:
            scenario_runs = (
                1 if scenario.scenario.startswith("synthetic-400-") else RUNS
            )
            for run_index in range(scenario_runs):
                print(
                    f"RUN {scenario.scenario} run {run_index + 1}/{scenario_runs}",
                    flush=True,
                )
                row = run_one(client, scenario, run_index)
                rows.append(row)
                print(
                    f"DONE {scenario.scenario} run {run_index + 1}: "
                    f"{row['solver_status']} e2e={row['e2e_runtime_seconds']}s "
                    f"reflow={row['reflow_status']}",
                    flush=True,
                )
    _write_results(rows)

    print("Running existing seed-7 benchmark test...", flush=True)
    seed7_lines, seed7_rc = run_seed7_benchmark()
    _write_summary(rows, seed7_lines, seed7_rc)
    print(
        f"Wrote {RESULTS_PATH.relative_to(ROOT)} and "
        f"{SUMMARY_PATH.relative_to(ROOT)}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
