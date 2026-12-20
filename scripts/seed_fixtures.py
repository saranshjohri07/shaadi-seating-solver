#!/usr/bin/env python3
"""Seed synthetic Shaadi Seating Solver fixtures through the public HTTP API only.

Usage (stdlib only):
  python seed_fixtures.py health
  python seed_fixtures.py a                      # recording baseline (no generate)
  python seed_fixtures.py a --test-copy          # mutable copy, timestamped name
  python seed_fixtures.py a --generate           # also validate + solve + show tables
  python seed_fixtures.py b --dry-run            # write CSV + print counts only
  python seed_fixtures.py b [--generate]         # 400-guest benchmark
  python seed_fixtures.py c                      # warm-shortage fixture

First run: use --base http://localhost:8000 and read the "shape:" lines, which list the
keys the API actually returned, to confirm the field names this script assumes.

Safety: every run creates a NEW event; nothing is edited or deleted. Event IDs are printed
the moment they are created, and again if the run fails part-way. A fixture whose event
name already exists is refused unless --allow-duplicate is given.
"""
import argparse
import csv
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone

DEFAULT_BASE = "https://5wmkkg9oq7.execute-api.ap-south-1.amazonaws.com"
BASE = DEFAULT_BASE
CREATED_EVENTS = []   # printed again on failure so no event is ever orphaned
_SHAPES_SEEN = set()
CHECK_FAILURES = []


class ApiError(Exception):
    pass


# ---------------------------------------------------------------- helpers
def get(d, key, default=None):
    return d.get(key, default) if isinstance(d, dict) else default


def as_list(x):
    if isinstance(x, list):
        return x
    if isinstance(x, dict):  # tolerate wrapped / paginated shapes
        for k in ("items", "data", "results"):
            if isinstance(x.get(k), list):
                return x[k]
    return []


def shape(label, obj):
    """Print the keys of the first response of each kind, to confirm assumed field names."""
    if label in _SHAPES_SEEN:
        return
    _SHAPES_SEEN.add(label)
    if isinstance(obj, list):
        first = obj[0] if obj else None
        keys = sorted(first) if isinstance(first, dict) else type(first).__name__
        print(f"  shape: {label} -> list[{len(obj)}] of {keys}")
    elif isinstance(obj, dict):
        print(f"  shape: {label} -> {sorted(obj)}")
    else:
        print(f"  shape: {label} -> {type(obj).__name__}: {obj!r}")


def check(ok, msg):
    print(f"  [{'PASS' if ok else 'FAIL'}] {msg}")
    if not ok:
        CHECK_FAILURES.append(msg)
    return ok


def call(method, path, body=None, raw=None, content_type="application/json"):
    data = raw if raw is not None else (
        json.dumps(body).encode("utf-8") if body is not None else None)
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", content_type)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            text = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        raise ApiError(f"HTTP {e.code} on {method} {path}: "
                       f"{e.read().decode('utf-8', 'replace')}") from None
    except urllib.error.URLError as e:
        raise ApiError(f"Network error on {method} {path}: {e.reason}") from None
    try:
        return json.loads(text) if text else None
    except json.JSONDecodeError:
        return {"_non_json_body": text[:500]}


def upload_csv(path, csv_path):
    boundary = uuid.uuid4().hex
    with open(csv_path, "rb") as f:
        content = f.read()
    raw = (f"--{boundary}\r\n"
           'Content-Disposition: form-data; name="file"; filename="demo-guests.csv"\r\n'
           "Content-Type: text/csv\r\n\r\n").encode() + content + \
          f"\r\n--{boundary}--\r\n".encode()
    return call("POST", path, raw=raw,
                content_type=f"multipart/form-data; boundary={boundary}")


def ensure_unique_name(name, allow_duplicate):
    existing = [get(e, "name") for e in as_list(call("GET", "/api/events"))]
    if name in existing and not allow_duplicate:
        raise ApiError(f"An event named {name!r} already exists. Use --test-copy (fixture A) "
                       f"or --allow-duplicate if you really want another one.")


def create_event(name, wedding_date, expected, allow_duplicate):
    ensure_unique_name(name, allow_duplicate)
    ev = call("POST", "/api/events",
              {"name": name, "wedding_date": wedding_date, "expected_guests": expected})
    shape("POST /events", ev)
    event_id = get(ev, "event_id")
    if not event_id:
        raise ApiError(f"Event created but no event_id in response: {ev!r}")
    CREATED_EVENTS.append(event_id)
    print(f"EVENT CREATED: event_id={event_id}  name={name!r}", flush=True)
    return f"/api/events/{event_id}", event_id


def poll_job(E, job_id, timeout=300, every=2):
    """Returns (job_or_None, seconds, outcome) with outcome in terminal|timeout|error."""
    print(f"polling job_id={job_id} (timeout {timeout}s)", flush=True)
    start = time.monotonic()
    job = None
    while True:
        try:
            job = call("GET", f"{E}/optimization-jobs/{job_id}")
        except ApiError as e:
            return job, time.monotonic() - start, f"error: {e}"
        shape("GET job", job)
        if get(job, "status") in ("completed", "failed", "stale"):
            return job, time.monotonic() - start, "terminal"
        if time.monotonic() - start > timeout:
            return job, time.monotonic() - start, "timeout"
        time.sleep(every)


def generate(E, timeout=300):
    """Validate, submit, poll. Returns plan dict or None. Never loses the job_id."""
    ev = call("GET", E)
    version = get(ev, "version")
    if version is None:
        print(f"  WARNING: no 'version' in event response {ev!r}; cannot submit a job.")
        return None
    rep = call("POST", f"{E}/validate", {"event_version": version})
    shape("POST validate", rep)
    print(f"readiness: ready={get(rep, 'ready')} blockers={get(rep, 'blockers')} "
          f"warnings={get(rep, 'warnings')}")
    if get(rep, "ready") is not True:
        print("Not ready (or 'ready' missing); skipping job submission.")
        return None
    job = call("POST", f"{E}/optimization-jobs", {"mode": "generate", "event_version": version})
    shape("POST job", job)
    job_id = get(job, "job_id")
    if not job_id:
        print(f"  WARNING: no job_id in response {job!r}")
        return None
    job, secs, outcome = poll_job(E, job_id, timeout)
    if outcome != "terminal":
        print(f"JOB NOT TERMINAL ({outcome}) after {secs:.1f}s. job_id={job_id}, "
              f"last status={get(job, 'status')}. Not a failure verdict: poll "
              f"GET {E}/optimization-jobs/{job_id} manually.")
        return None
    print(f"job {job_id}: status={get(job, 'status')} solver_status={get(job, 'solver_status')} "
          f"plan_id={get(job, 'plan_id')} wall_seconds={secs:.1f} "
          f"(submit->terminal, includes polling/network)")
    if get(job, "diagnostics"):
        print("diagnostics:", get(job, "diagnostics"))
    if get(job, "error"):
        print("error:", get(job, "error"))
    plan_id = get(job, "plan_id")
    if not plan_id:
        return None
    plan = call("GET", f"{E}/plans/{plan_id}")
    shape("GET plan", plan)
    vr = get(plan, "validation_report", {})
    assigns = as_list(get(plan, "assignments", []))
    shape("plan.assignments", assigns)
    print(f"plan {plan_id}: assignments={len(assigns)} valid={get(vr, 'valid')} "
          f"violations={get(vr, 'violations')} score={get(plan, 'preference_score')}")
    return plan


# ---------------------------------------------------------------- Fixture A
A_GUESTS = [
    ("Asha Sharma", "Sharma", "confirmed", "required", True, "warm"),
    ("Vijay Sharma", "Sharma", "confirmed", "required", False, "warm"),
    ("Leela Sharma", "Sharma", "confirmed", "required", False, "warm"),
    ("Riya Kapoor", "Kapoor", "confirmed", "none", False, "warm"),
    ("Kunal Mehta", "Mehta", "confirmed", "none", False, "normal"),
    ("Neha Mehta", "Mehta", "confirmed", "none", False, "normal"),
    ("Priya Mehta", "Mehta", "confirmed", "none", False, "normal"),
    ("Arjun Kapoor", "Kapoor", "confirmed", "none", False, "normal"),
    ("Kabir Singh", "Singh", "confirmed", "none", False, "draught"),
    ("Dev Singh", "Singh", "confirmed", "none", False, "draught"),
    ("Maya Sharma", "Sharma", "pending", "required", False, "warm"),
    ("Tara Kapoor", "Kapoor", "declined", "none", False, None),
]
A_TABLES = [
    ("T01", 4, "warm", 2, 100, 100, True),
    ("T02", 4, "normal", 1, 300, 100, True),
    ("T03", 4, "draught", 0, 500, 100, True),
    ("T04", 4, "normal", 0, 300, 300, False),
]


def guest_body(name, family_id, rsvp, warm, wheelchair, zone):
    return {"name": name, "family_group_id": family_id, "rsvp_status": rsvp,
            "requirements": {"warm_seating": warm, "wheelchair_access": wheelchair},
            "preferences": {"preferred_zone": zone}}


def table_body(name, cap, zone, wc, x, y, avail):
    return {"name": name, "capacity": cap, "zone": zone, "wheelchair_spaces": wc,
            "position": {"x": x, "y": y}, "available": avail}


def seed_a(test_copy, allow_dup, do_generate):
    name = "Aditi & Rohan \u2014 Winter Wedding (Demo)"
    if test_copy:
        name += " [A-test " + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "]"
    E, event_id = create_event(name, "2026-12-27", 12, allow_dup)
    fam = {}
    for n in ("Sharma", "Kapoor", "Mehta", "Singh"):
        r = call("POST", f"{E}/families", {"name": n})
        shape("POST family", r)
        fam[n] = get(r, "family_group_id")
    gid = {}
    for name_, family, rsvp, warm, wc, zone in A_GUESTS:
        r = call("POST", f"{E}/guests", guest_body(name_, fam[family], rsvp, warm, wc, zone))
        shape("POST guest", r)
        gid[name_] = get(r, "guest_id")
    print(f"maya_guest_id={gid['Maya Sharma']}", flush=True)
    call("PUT", f"{E}/venue", [table_body(*t) for t in A_TABLES])
    call("PUT", f"{E}/constraints", [
        {"type": "together", "guest_ids": [gid["Asha Sharma"], gid["Vijay Sharma"]],
         "priority": "mandatory", "weight": 1},
        {"type": "separate", "guest_ids": [gid["Kunal Mehta"], gid["Kabir Singh"]],
         "priority": "mandatory", "weight": 1},
        {"type": "together", "guest_ids": [gid["Neha Mehta"], gid["Priya Mehta"]],
         "priority": "preferred", "weight": 5},
    ])
    s = call("GET", f"{E}/summary")
    shape("GET summary", s)
    print("summary:", s)
    check(get(s, "total_guests") == 12, "summary total_guests == 12")
    check(get(s, "confirmed_guests") == 10, "summary confirmed_guests == 10")
    check(get(s, "pending_guests") == 1, "summary pending_guests == 1")
    check(get(s, "declined_guests") == 1, "summary declined_guests == 1")
    check(get(s, "available_seats") == 12, "summary available_seats == 12 (T04 unavailable)")
    if do_generate:
        plan = generate(E)
        if plan:
            venue = as_list(call("GET", f"{E}/venue"))
            shape("GET venue", venue)
            tname = {get(t, "table_id"): get(t, "name") for t in venue}
            by_id = {v: k for k, v in gid.items()}
            occ = {}
            for a in as_list(get(plan, "assignments", [])):
                t = tname.get(get(a, "table_id"), get(a, "table_id"))
                occ.setdefault(t, []).append(by_id.get(get(a, "guest_id"), get(a, "guest_id")))
            for t in sorted(occ, key=str):
                print(f"  {t}: {', '.join(map(str, occ[t]))}")
            print("Check T01 holds the 3 warm-required guests + 1 flexible guest before "
                  "scripting the demo.")
    else:
        print("Next (manual): validate, generate, inspect T01, optional lock Asha, finalize.")
    return event_id


# ---------------------------------------------------------------- Fixture B
def build_b():
    rows = []
    for f in range(1, 41):
        for g in range(1, 11):
            rows.append({
                "name": f"Demo F{f:02d} G{g:02d}",
                "family_group": f"Demo Family {f:02d}",
                "rsvp_status": "confirmed",
                "warm_seating": "required" if (f <= 10 and g <= 4) else "none",
                "wheelchair_access": "true" if (f <= 8 and g <= 2) else "false",
                "preferred_zone": "warm" if f <= 10 else "normal",
            })
    tables = []
    for i in range(1, 43):
        zone = "warm" if i <= 10 else "normal"
        col, row = (i - 1) % 7, (i - 1) // 7
        tables.append(table_body(f"B{i:02d}", 10, zone, 2 if i <= 10 else 0,
                                 100 + col * 150, 100 + row * 150, True))

    def n(f, g):
        return f"Demo F{f:02d} G{g:02d}"
    rules = []
    for f in range(1, 11):
        rules.append(("together", "mandatory", [n(f, 5), n(f, 6)], 1))
    for f in range(1, 40):
        rules.append(("separate", "mandatory", [n(f, 7), n(f + 1, 7)], 1))
    for f in range(11, 16):
        rules.append(("together", "preferred", [n(f, 8), n(f, 9)], 5))
    return rows, tables, rules


def seed_b(do_generate, dry_run, csv_path, allow_dup):
    rows, tables, rules = build_b()
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["name", "family_group", "rsvp_status", "warm_seating",
                                          "wheelchair_access", "preferred_zone"],
                           lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {csv_path}: guests={len(rows)} "
          f"warm_required={sum(r['warm_seating'] == 'required' for r in rows)} "
          f"wheelchair={sum(r['wheelchair_access'] == 'true' for r in rows)} "
          f"tables={len(tables)} seats={sum(t['capacity'] for t in tables)} rules={len(rules)}")
    if dry_run:
        return None
    E, event_id = create_event("Winter Wedding \u2014 400 Guest Benchmark", "2026-12-27", 400,
                               allow_dup)
    for f in range(1, 41):
        call("POST", f"{E}/families", {"name": f"Demo Family {f:02d}"})
    # ONE import only. Whatever comes back is printed raw, never trusted for keys.
    t0 = time.monotonic()
    try:
        res = upload_csv(f"{E}/guests/import", csv_path)
    except ApiError as e:
        print(f"CSV import FAILED: {e}\nDo NOT re-import blindly. Inspect first: "
              f"GET {E}/guests and GET {E}/summary (event_id={event_id}).")
        raise
    print(f"CSV import (NOT solver time): {time.monotonic() - t0:.2f}s raw response: "
          f"{json.dumps(res)[:400]}")
    shape("POST import", res)
    print(f"  imported_count={get(res, 'imported_count')} errors={get(res, 'errors')} "
          f"event_version={get(res, 'event_version')}")
    call("PUT", f"{E}/venue", tables)
    guests = as_list(call("GET", f"{E}/guests"))
    gid = {get(g, "name"): get(g, "guest_id") for g in guests}
    missing = [n for _, _, names, _ in rules for n in names if n not in gid]
    if missing:
        print(f"Cannot build rules: {len(set(missing))} rule guests missing from GET /guests "
              f"(got {len(guests)} guests; list may be paginated). event_id={event_id}")
        CHECK_FAILURES.append("rule guests missing from guest list")
        return event_id
    call("PUT", f"{E}/constraints", [
        {"type": t, "priority": p, "guest_ids": [gid[x] for x in names], "weight": wt}
        for t, p, names, wt in rules])

    print("verification:")
    summary = call("GET", f"{E}/summary")
    families = as_list(call("GET", f"{E}/families"))
    venue = as_list(call("GET", f"{E}/venue"))
    cons = as_list(call("GET", f"{E}/constraints"))
    check(len(guests) == 400, f"GET /guests returned {len(guests)} (expected 400; "
                              f"fewer may mean pagination)")
    check(len({get(g, 'name') for g in guests}) == 400, "400 unique guest names")
    check(all(get(g, "rsvp_status") == "confirmed" for g in guests), "all guests confirmed")
    check(get(summary, "total_guests") == 400, f"summary total_guests == 400 "
                                               f"(got {get(summary, 'total_guests')})")
    check(get(summary, "confirmed_guests") == 400, "summary confirmed_guests == 400")
    check(len(families) == 40, f"40 families (got {len(families)})")
    check(len(venue) == 42, f"42 tables (got {len(venue)})")
    check(get(summary, "available_seats") == 420, "summary available_seats == 420")
    check(get(summary, "warm_seats") == 100, f"summary warm_seats == 100 "
                                             f"(got {get(summary, 'warm_seats')})")
    check(len(cons) == len(rules), f"{len(rules)} constraints stored (got {len(cons)})")
    print(f"event_id={event_id}")
    if do_generate:
        if CHECK_FAILURES:
            print("Skipping --generate because verification failed.")
        else:
            generate(E, timeout=600)
    return event_id


# ---------------------------------------------------------------- Fixture C
def seed_c(allow_dup):
    E, event_id = create_event("Winter Wedding \u2014 Warm Capacity Example", "2026-12-27", 3,
                               allow_dup)
    fam = get(call("POST", f"{E}/families", {"name": "Demo Family C"}), "family_group_id")
    for n in ("Warm Guest One", "Warm Guest Two", "Warm Guest Three"):
        call("POST", f"{E}/guests", guest_body(n, fam, "confirmed", "required", False, "warm"))
    call("PUT", f"{E}/venue", [table_body("W01", 2, "warm", 0, 100, 100, True),
                               table_body("N01", 4, "normal", 0, 300, 100, True)])
    ver = get(call("GET", E), "version")
    rep = call("POST", f"{E}/validate", {"event_version": ver})
    shape("POST validate", rep)
    print(f"readiness: ready={get(rep, 'ready')} blockers={get(rep, 'blockers')}")
    check(get(rep, "ready") is False, "validate reports not ready")
    check(bool(get(rep, "blockers")), "at least one blocker reported (expect warm shortage)")
    print("No plan is created for this fixture.")
    return event_id


# ---------------------------------------------------------------- main
def main():
    global BASE
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("fixture", choices=["health", "a", "b", "c"])
    p.add_argument("--base", default=DEFAULT_BASE)
    p.add_argument("--test-copy", action="store_true",
                   help="fixture a: append a UTC timestamp so each copy is unique")
    p.add_argument("--generate", action="store_true")
    p.add_argument("--dry-run", action="store_true", help="fixture b: write CSV only")
    p.add_argument("--allow-duplicate", action="store_true",
                   help="skip the existing-event-name check")
    p.add_argument("--csv", default="demo-guests-400.csv")
    args = p.parse_args()
    BASE = args.base.rstrip("/")
    try:
        if args.fixture == "health":
            print(call("GET", "/api/health"))
            return
        if not (args.fixture == "b" and args.dry_run):
            print("health:", call("GET", "/api/health"))
        if args.fixture == "a":
            seed_a(args.test_copy, args.allow_duplicate, args.generate)
        elif args.fixture == "b":
            seed_b(args.generate, args.dry_run, args.csv, args.allow_duplicate)
        else:
            seed_c(args.allow_duplicate)
    except ApiError as e:
        print(f"\nSTOPPED: {e}")
        if CREATED_EVENTS:
            print(f"Events created before the failure (not deleted): {CREATED_EVENTS}")
        sys.exit(1)
    if CHECK_FAILURES:
        print(f"\n{len(CHECK_FAILURES)} check(s) FAILED:")
        for m in CHECK_FAILURES:
            print("  -", m)
        sys.exit(2)


if __name__ == "__main__":
    main()
