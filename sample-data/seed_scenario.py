#!/usr/bin/env python3
"""
API Seeding Utility for Sample Data Scenarios.

This script seeds a scenario via the actual API, mapping synthetic IDs to 
server-generated IDs. It handles:
1. Event creation
2. Family creation (matching CSV family_group names)
3. Guest CSV import
4. Venue setup (generating new table_ids)
5. Constraints setup (mapping synthetic guest_ids to actual IDs)

Usage:
    python seed_scenario.py <scenario_name> [--base-url BASE_URL] [--output OUTPUT_JSON]

The output JSON contains mappings from synthetic IDs to server-generated IDs.
"""

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

import requests


def create_event(base_url: str, name: str) -> str:
    """Create event and return event_id."""
    resp = requests.post(f"{base_url}/api/events", json={"name": name})
    resp.raise_for_status()
    return resp.json()["event_id"]


def create_families(base_url: str, event_id: str, family_names: list[str]) -> dict[str, str]:
    """Create family groups with exact names from CSV."""
    family_id_map = {}
    for fam_name in family_names:
        resp = requests.post(f"{base_url}/api/events/{event_id}/families", json={"name": fam_name})
        resp.raise_for_status()
        fid = resp.json()["family_group_id"]
        family_id_map[fam_name] = fid
    return family_id_map


def import_guests(base_url: str, event_id: str, csv_path: Path) -> dict:
    """Import guests from CSV."""
    with open(csv_path, "rb") as f:
        files = {"file": (csv_path.name, f, "text/csv")}
        resp = requests.post(f"{base_url}/api/events/{event_id}/guests/import", files=files)
    resp.raise_for_status()
    return resp.json()


def get_guests(base_url: str, event_id: str) -> list[dict]:
    resp = requests.get(f"{base_url}/api/events/{event_id}/guests")
    resp.raise_for_status()
    return resp.json()


def set_venue(base_url: str, event_id: str, venue_path: Path) -> list[dict]:
    """Set venue, letting API generate table_ids."""
    with open(venue_path) as f:
        tables = json.load(f)
    for t in tables:
        t.pop("table_id", None)
    resp = requests.put(f"{base_url}/api/events/{event_id}/venue", json=tables)
    resp.raise_for_status()
    return resp.json()


def get_venue(base_url: str, event_id: str) -> list[dict]:
    resp = requests.get(f"{base_url}/api/events/{event_id}/venue")
    resp.raise_for_status()
    return resp.json()


def set_constraints(base_url: str, event_id: str, constraints: list[dict]) -> list[dict]:
    """Set constraints, removing constraint_ids so API generates them."""
    for c in constraints:
        c.pop("constraint_id", None)
    resp = requests.put(f"{base_url}/api/events/{event_id}/constraints", json=constraints)
    resp.raise_for_status()
    return resp.json()


def get_constraints(base_url: str, event_id: str) -> list[dict]:
    resp = requests.get(f"{base_url}/api/events/{event_id}/constraints")
    resp.raise_for_status()
    return resp.json()


def build_synthetic_to_actual_mapping(
    scenario_dir: Path, 
    event_id: str, 
    base_url: str
) -> dict[str, Any]:
    """Build mapping from synthetic IDs to server-generated IDs."""
    # Get actual guests from API
    actual_guests = get_guests(base_url, event_id)
    
    # Load optimization_input.json to get synthetic IDs and names
    with open(scenario_dir / "optimization_input.json") as f:
        opt_input = json.load(f)
    
    # Build synthetic name -> synthetic guest_id mapping
    syn_name_to_syn_id = {}
    for g in opt_input["guests"]:
        syn_name_to_syn_id[g["name"]] = g["guest_id"]
    
    # Get actual guests from API and map by name
    actual_guests = get_guests(base_url, event_id)
    name_to_actual_id = {g["name"]: g["guest_id"] for g in actual_guests}
    
    # Build synthetic guest_id -> actual guest_id mapping
    guest_id_map = {}
    for name, syn_id in syn_name_to_syn_id.items():
        if name in name_to_actual_id:
            guest_id_map[syn_id] = name_to_actual_id[name]
        else:
            print(f"WARNING: Could not map synthetic guest {syn_id} ({name})")
    
    # Build table mapping by name
    actual_tables = get_venue(base_url, event_id)
    table_id_map = {}
    with open(scenario_dir / "venue.json") as f:
        venue_tables = json.load(f)
    for vt in venue_tables:
        for at in actual_tables:
            if at["name"] == vt["name"]:
                table_id_map[vt["table_id"]] = at["table_id"]
                break
    
    # Family mapping
    family_id_map = {}
    for g in opt_input["guests"]:
        if g.get("family_group_id"):
            fam_name = None
            # Find family name from CSV
            with open(scenario_dir / "guests.csv", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    if row["name"] == g["name"]:
                        fam_name = row["family_group"].strip() or None
                        break
            if fam_name and fam_name in family_id_map:
                family_id_map[g["family_group_id"]] = family_id_map[fam_name]
    
    return {
        "event_id": event_id,
        "guest_id_map": guest_id_map,
        "family_id_map": family_id_map,
        "table_id_map": table_id_map,
    }


def map_constraints(constraints: list[dict], guest_id_map: dict[str, str]) -> list[dict]:
    """Replace synthetic guest_ids in constraints with actual IDs."""
    mapped = []
    for c in constraints:
        new_guest_ids = []
        for syn_gid in c["guest_ids"]:
            if syn_gid in guest_id_map:
                new_guest_ids.append(guest_id_map[syn_gid])
            else:
                print(f"WARNING: Could not map synthetic guest_id: {syn_gid}")
                new_guest_ids.append(syn_gid)
        mapped.append({
            "type": c["type"],
            "guest_ids": new_guest_ids,
            "priority": c["priority"],
            "weight": c.get("weight", 1),
        })
    return mapped


def seed_scenario(scenario_name: str, base_url: str = "http://localhost:8000") -> dict:
    """Seed a scenario and return ID mappings."""
    scenario_dir = Path(__file__).parent / scenario_name
    if not scenario_dir.exists():
        raise ValueError(f"Scenario {scenario_name} not found at {scenario_dir}")
    
    print(f"Seeding scenario: {scenario_name}")
    
    # 1. Create event
    event_id = create_event(base_url, f"Test Wedding - {scenario_name}")
    print(f"  Created event: {event_id}")
    
    # 2. Create families (from CSV family_group names)
    with open(scenario_dir / "guests.csv", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        family_names = sorted({row["family_group"].strip() for row in reader if row["family_group"].strip()})
    
    family_id_map = create_families(base_url, event_id, family_names)
    for k, v in family_id_map.items():
        print(f"  Created family: {k} -> {v}")
    
    # 3. Import guests
    import_result = import_guests(base_url, event_id, scenario_dir / "guests.csv")
    print(f"  Imported {import_result['imported_count']} guests, version={import_result['event_version']}")
    
    # 4. Set venue (strip table_ids)
    venue = set_venue(base_url, event_id, scenario_dir / "venue.json")
    print(f"  Set {len(venue)} venue tables")
    
    # 5. Map constraints and set them
    guest_id_map = {}
    actual_guests = get_guests(base_url, event_id)
    with open(scenario_dir / "optimization_input.json") as f:
        opt_input = json.load(f)
    syn_name_to_syn_id = {g["name"]: g["guest_id"] for g in opt_input["guests"]}
    name_to_actual_id = {g["name"]: g["guest_id"] for g in actual_guests}
    guest_id_map = {syn_id: name_to_actual_id[name] for name, syn_id in syn_name_to_syn_id.items() if name in name_to_actual_id}
    
    with open(scenario_dir / "constraints.json") as f:
        constraints = json.load(f)
    mapped_constraints = map_constraints(constraints, guest_id_map)
    
    set_constraints(base_url, event_id, mapped_constraints)
    print(f"  Set {len(mapped_constraints)} constraints")
    
    # 6. Build and return mappings
    mappings = build_synthetic_to_actual_mapping(scenario_dir, event_id, base_url)
    print(f"  Mapped {len(mappings['guest_id_map'])} guests, {len(mappings['table_id_map'])} tables")
    
    return mappings


def main():
    parser = argparse.ArgumentParser(description="Seed a scenario via API")
    parser.add_argument("scenario", help="Scenario name (directory under sample-data/)")
    parser.add_argument("--base-url", default="http://localhost:8000", help="Backend base URL")
    parser.add_argument("--output", help="Output JSON file for mappings")
    args = parser.parse_args()
    
    try:
        mappings = seed_scenario(args.scenario, args.base_url)
        if args.output:
            with open(args.output, "w") as f:
                json.dump(mappings, f, indent=2)
            print(f"Mappings saved to {args.output}")
        else:
            print(json.dumps(mappings, indent=2))
    except requests.HTTPError as e:
        print(f"HTTP Error: {e.response.status_code} - {e.response.text}")
        sys.exit(1)
    except (ValueError, KeyError, OSError) as e:
        print(f"Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()