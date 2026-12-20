import {
  RSVPStatus,
  SolverStatus,
  type Constraint,
  type Guest,
  type SeatingAssignment,
  type SeatingPlanDetail,
  type VenueTable,
} from "../api/types";
import type { MapTableDatum } from "./venueLayout";

export interface TableAssignedGuest {
  assignment: SeatingAssignment;
  guest: Guest | null;
}

export interface SnapshotMetrics {
  tables: VenueTable[];
  mapTables: MapTableDatum[];
  tableById: Record<string, VenueTable>;
  guests: Guest[];
  guestById: Record<string, Guest>;
  confirmedGuestsInSnapshot: number;
  assignedDistinctCount: number;
  availableCapacity: number;
  utilizationPct: number | null;
  lockedCount: number;
  assignmentsByTableId: Record<string, TableAssignedGuest[]>;
  occupiedByTableId: Record<string, number>;
  lockedCountByTableId: Record<string, number>;
  wheelchairOccupiedByTableId: Record<string, number>;
  tableIdByGuestId: Record<string, string>;
  violationTableIds: Set<string>;
  violationReasonsByTableId: Record<string, string[]>;
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function deriveTableViolations(
  plan: SeatingPlanDetail,
  tables: VenueTable[],
  tableIdByGuestId: Record<string, string>,
): {
  violationTableIds: Set<string>;
  violationReasonsByTableId: Record<string, string[]>;
} {
  const violationTableIds = new Set<string>();
  const violationReasonsByTableId: Record<string, string[]> = {};

  const violations = plan.validation_report?.violations ?? [];
  if (plan.validation_report?.valid || violations.length === 0) {
    return { violationTableIds, violationReasonsByTableId };
  }

  const constraintsById: Record<string, Constraint> = {};
  const snapshotConstraints = Array.isArray(plan.input_snapshot?.constraints)
    ? plan.input_snapshot.constraints
    : [];
  for (const constraint of snapshotConstraints) {
    constraintsById[constraint.constraint_id] = constraint;
  }

  const sortedTablesByNameLen = [...tables].sort(
    (a, b) => b.name.trim().length - a.name.trim().length,
  );

  const addViolationForTable = (tableId: string, reason: string) => {
    violationTableIds.add(tableId);
    if (!violationReasonsByTableId[tableId]) {
      violationReasonsByTableId[tableId] = [];
    }
    if (!violationReasonsByTableId[tableId].includes(reason)) {
      violationReasonsByTableId[tableId].push(reason);
    }
  };

  for (const reason of violations) {
    // 1. Match guest IDs referenced in parentheticals "(guest_id)" or raw IDs
    for (const [guestId, tableId] of Object.entries(tableIdByGuestId)) {
      if (guestId && reason.includes(guestId)) {
        addViolationForTable(tableId, reason);
      }
    }

    // 2. Match rule IDs ("Rule <constraint_id>") back to placed guests' tables
    const ruleMatch = /\bRule\s+([^\s:]+)/.exec(reason);
    if (ruleMatch?.[1]) {
      const constraint = constraintsById[ruleMatch[1]];
      if (constraint) {
        for (const gid of constraint.guest_ids) {
          const tableId = tableIdByGuestId[gid];
          if (tableId) {
            addViolationForTable(tableId, reason);
          }
        }
      }
    }

    // 3. Match table IDs and table names directly mentioned in the violation text
    for (const table of sortedTablesByNameLen) {
      if (table.table_id && reason.includes(table.table_id)) {
        addViolationForTable(table.table_id, reason);
        continue;
      }
      const trimmedName = table.name.trim();
      if (trimmedName) {
        const nameRegex = new RegExp(`(^|[^A-Za-z0-9])${escapeRegExp(trimmedName)}([^A-Za-z0-9]|$)`, "i");
        if (nameRegex.test(reason)) {
          addViolationForTable(table.table_id, reason);
        }
      }
    }
  }

  return { violationTableIds, violationReasonsByTableId };
}

/**
 * Derive all plan-view tables, guests, occupancy, and utilization strictly
 * from the immutable plan.input_snapshot and plan.assignments.
 * Never joins historical plan data to mutable current event tables/guests.
 */
export function buildSnapshotMetrics(plan: SeatingPlanDetail): SnapshotMetrics {
  const snapshotTables = Array.isArray(plan.input_snapshot?.tables)
    ? plan.input_snapshot.tables
    : [];
  const snapshotGuests = Array.isArray(plan.input_snapshot?.guests)
    ? plan.input_snapshot.guests
    : [];

  const tableById: Record<string, VenueTable> = {};
  let availableCapacity = 0;
  for (const table of snapshotTables) {
    tableById[table.table_id] = table;
    if (table.available) {
      availableCapacity += table.capacity;
    }
  }

  const guestById: Record<string, Guest> = {};
  let confirmedGuestsInSnapshot = 0;
  for (const guest of snapshotGuests) {
    guestById[guest.guest_id] = guest;
    if (guest.rsvp_status === RSVPStatus.CONFIRMED) {
      confirmedGuestsInSnapshot += 1;
    }
  }

  const assignmentsByTableId: Record<string, TableAssignedGuest[]> = {};
  const occupiedByTableId: Record<string, number> = {};
  const lockedCountByTableId: Record<string, number> = {};
  const wheelchairOccupiedByTableId: Record<string, number> = {};
  const tableIdByGuestId: Record<string, string> = {};
  const distinctAssigned = new Set<string>();
  let lockedCount = 0;

  for (const assignment of plan.assignments) {
    distinctAssigned.add(assignment.guest_id);
    tableIdByGuestId[assignment.guest_id] = assignment.table_id;

    const guest = guestById[assignment.guest_id] ?? null;

    if (!assignmentsByTableId[assignment.table_id]) {
      assignmentsByTableId[assignment.table_id] = [];
    }
    assignmentsByTableId[assignment.table_id].push({
      assignment,
      guest,
    });

    occupiedByTableId[assignment.table_id] = (occupiedByTableId[assignment.table_id] ?? 0) + 1;
    if (guest?.requirements.wheelchair_access) {
      wheelchairOccupiedByTableId[assignment.table_id] =
        (wheelchairOccupiedByTableId[assignment.table_id] ?? 0) + 1;
    }
    if (assignment.locked) {
      lockedCount += 1;
      lockedCountByTableId[assignment.table_id] =
        (lockedCountByTableId[assignment.table_id] ?? 0) + 1;
    }
  }

  // Sort assigned guests alphabetically inside each table inspector for readability.
  for (const entries of Object.values(assignmentsByTableId)) {
    entries.sort((a, b) => {
      const nameA = a.guest?.name ?? a.assignment.guest_id;
      const nameB = b.guest?.name ?? b.assignment.guest_id;
      return nameA.localeCompare(nameB);
    });
  }

  const mapTables: MapTableDatum[] = snapshotTables.map((table) => ({
    key: table.table_id,
    table_id: table.table_id,
    name: table.name,
    capacity: table.capacity,
    zone: table.zone,
    wheelchair_spaces: table.wheelchair_spaces,
    position: table.position ?? { x: 0, y: 0 },
    available: table.available,
  }));

  const assignedDistinctCount = distinctAssigned.size;
  const utilizationPct =
    availableCapacity > 0
      ? Math.round((assignedDistinctCount / availableCapacity) * 100)
      : null;

  const { violationTableIds, violationReasonsByTableId } = deriveTableViolations(
    plan,
    snapshotTables,
    tableIdByGuestId,
  );

  return {
    tables: snapshotTables,
    mapTables,
    tableById,
    guests: snapshotGuests,
    guestById,
    confirmedGuestsInSnapshot,
    assignedDistinctCount,
    availableCapacity,
    utilizationPct,
    lockedCount,
    assignmentsByTableId,
    occupiedByTableId,
    lockedCountByTableId,
    wheelchairOccupiedByTableId,
    tableIdByGuestId,
    violationTableIds,
    violationReasonsByTableId,
  };
}

export function describeSolverStatus(status: SolverStatus | null | undefined): string {
  switch (status) {
    case SolverStatus.OPTIMAL:
      return "Proven optimal for the configured preferences and rules.";
    case SolverStatus.FEASIBLE:
      return "Valid solution found within solver budget (not proven globally optimal).";
    case SolverStatus.INFEASIBLE:
      return "No arrangement satisfies all mandatory requirements and rules.";
    case SolverStatus.UNKNOWN:
      return "Solver stopped without proving whether a valid solution exists (distinct from infeasible).";
    case SolverStatus.MODEL_INVALID:
      return "Solver reported an invalid optimization model.";
    default:
      return "No solver status reported.";
  }
}

export function getSolverBadgeTone(
  status: SolverStatus | null | undefined,
): "success" | "warning" | "danger" | "neutral" | "info" {
  switch (status) {
    case SolverStatus.OPTIMAL:
    case SolverStatus.FEASIBLE:
      return "success";
    case SolverStatus.UNKNOWN:
      return "warning";
    case SolverStatus.INFEASIBLE:
    case SolverStatus.MODEL_INVALID:
      return "danger";
    default:
      return "neutral";
  }
}
