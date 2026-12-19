"""CSV export service for finalized seating plans.

Provides safe, privacy-respecting CSV export of seating assignments.
No database mutations; reads only from persisted plan snapshot.
"""

import csv
import io
from datetime import UTC, datetime

from app.schemas.seating import SeatingPlanDetail


def _escape_formula(value: str) -> str:
    """Escape spreadsheet formula injection.

    Prefix dangerous leading characters with a single quote.
    This neutralizes formulas in Excel, Google Sheets, LibreOffice, etc.
    """
    if not value:
        return value
    first_char = value[0]
    if first_char in ("=", "+", "-", "@", "\t", "\n", "\r"):
        return "'" + value
    return value


def _safe_filename(event_id: str, plan_id: str) -> str:
    """Generate a safe attachment filename."""
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"seating_{event_id}_{plan_id}_{timestamp}.csv"


def generate_seating_csv(plan: SeatingPlanDetail) -> tuple[bytes, str]:
    """Generate CSV bytes and filename for a finalized seating plan.

    Args:
        plan: SeatingPlanDetail with assignments and input_snapshot.

    Returns:
        Tuple of (csv_bytes, filename).
    """
    # Build lookup dictionaries from input_snapshot for O(1) name resolution
    snapshot = plan.input_snapshot
    guests = {g["guest_id"]: g.get("name", "") for g in snapshot.get("guests", [])}
    tables = {t["table_id"]: t.get("name", "") for t in snapshot.get("tables", [])}

    # Prepare rows with deterministic ordering: by table_id, then guest_id
    rows = []
    for assignment in plan.assignments:
        guest_id = assignment.guest_id
        table_id = assignment.table_id
        guest_name = guests.get(guest_id, "")
        table_name = tables.get(table_id, "")

        rows.append({
            "table_id": table_id,
            "table_name": _escape_formula(table_name),
            "guest_id": guest_id,
            "guest_name": _escape_formula(guest_name),
        })

    # Sort for deterministic output
    rows.sort(key=lambda r: (r["table_id"], r["guest_id"]))

    # Write CSV to bytes with UTF-8 BOM
    # Use newline='' to prevent csv module from translating line endings
    output = io.StringIO(newline="")
    fieldnames = ["table_id", "table_name", "guest_id", "guest_name"]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)

    csv_str = output.getvalue()
    csv_bytes = "\ufeff".encode("utf-8") + csv_str.encode("utf-8")
    filename = _safe_filename(plan.event_id, plan.plan_id)

    return csv_bytes, filename