import {
  Accessibility,
  AlertTriangle,
  ArrowRightLeft,
  Ban,
  CheckCircle2,
  Flame,
  Loader2,
  Lock,
  Unlock,
  Users,
} from "lucide-react";
import { WarmRequirement, Zone, type VenueTable } from "../../api/types";
import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { formatCount } from "../../lib/format";
import type { TableAssignedGuest } from "../../lib/snapshot";

export interface TableInspectorProps {
  table: VenueTable | null;
  assignedGuests: TableAssignedGuest[];
  familyNameById: Record<string, string>;
  highlightedGuestId?: string | null;
  /** Hard-constraint violation messages associated with this table. */
  tableViolations?: string[];
  /** True only for editable current draft plans; finalized and outdated plans are read-only. */
  canEditDraft?: boolean;
  isEditBusy?: boolean;
  busyLockGuestId?: string | null;
  selectedMoveGuestId?: string | null;
  onToggleLock?: (guestId: string, nextLocked: boolean) => void;
  onSelectGuestForMove?: (guestId: string) => void;
}

const ZONE_LABELS: Record<Zone, string> = {
  [Zone.WARM]: "Warm",
  [Zone.NORMAL]: "Normal",
  [Zone.DRAUGHT]: "Draught",
};

function getInitial(name: string): string {
  const ch = name.trim().charAt(0);
  return ch ? ch.toUpperCase() : "G";
}

export function TableInspector({
  table,
  assignedGuests,
  familyNameById,
  highlightedGuestId,
  tableViolations = [],
  canEditDraft = false,
  isEditBusy = false,
  busyLockGuestId = null,
  selectedMoveGuestId = null,
  onToggleLock,
  onSelectGuestForMove,
}: TableInspectorProps) {
  if (!table) {
    return (
      <aside className="inspector-card" aria-label="Selected table details">
        <div className="inspector-card__head">
          <div>
            <h2 className="card-title">Table details</h2>
            <p className="card-subtitle">Select any table on the layout to inspect guests.</p>
          </div>
        </div>
        <div className="inspector-card__body">
          <p style={{ fontSize: "13px", color: "var(--muted)" }}>
            No tables are present in this plan snapshot.
          </p>
        </div>
      </aside>
    );
  }

  const occupiedCount = assignedGuests.length;
  const lockedCount = assignedGuests.filter((item) => item.assignment.locked).length;

  return (
    <aside className="inspector-card" aria-label={`Table ${table.name} details`}>
      <div className="inspector-card__head">
        <div>
          <h2 className="card-title">{table.name}</h2>
          <p className="card-subtitle tabular-nums">
            {formatCount(occupiedCount)} / {formatCount(table.capacity)} seats assigned
            {table.wheelchair_spaces > 0
              ? ` • ${formatCount(table.wheelchair_spaces)} wheelchair ${table.wheelchair_spaces === 1 ? "space" : "spaces"}`
              : ""}
          </p>
        </div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: "6px", justifyContent: "flex-end" }}>
          <Badge tone={table.zone}>{ZONE_LABELS[table.zone]}</Badge>
          <Badge
            tone={table.available ? "success" : "neutral"}
            icon={table.available ? <CheckCircle2 size={12} /> : <Ban size={12} />}
          >
            {table.available ? "Available" : "Unavailable"}
          </Badge>
        </div>
      </div>

      <div className="inspector-card__body">
        {tableViolations.length > 0 ? (
          <div className="inline-alert inline-alert--danger" role="alert">
            <AlertTriangle size={16} aria-hidden="true" className="inline-alert__icon" />
            <div>
              <strong>Hard-constraint violation</strong>
              <ul style={{ margin: "4px 0 0", paddingLeft: "16px" }}>
                {tableViolations.map((reason, idx) => (
                  <li key={`${idx}-${reason}`}>{reason}</li>
                ))}
              </ul>
            </div>
          </div>
        ) : null}

        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: "8px",
          }}
        >
          <span className="fieldset-box__title">Assigned guests</span>
          {lockedCount > 0 ? (
            <Badge tone="primary" icon={<Lock size={11} />} className="tabular-nums">
              {formatCount(lockedCount)} locked
            </Badge>
          ) : null}
        </div>

        {assignedGuests.length === 0 ? (
          <div
            style={{
              padding: "20px 14px",
              borderRadius: "8px",
              border: "1px dashed var(--border)",
              backgroundColor: "var(--surface-subtle)",
              textAlign: "center",
              fontSize: "13px",
              color: "var(--muted)",
            }}
          >
            <Users
              size={18}
              aria-hidden="true"
              style={{ color: "var(--primary)", marginBottom: "6px" }}
            />
            <p>
              {table.available
                ? "No guests assigned to this table."
                : "Unavailable tables are excluded from seating assignments."}
            </p>
          </div>
        ) : (
          <div className="assigned-list" role="list">
            {assignedGuests.map(({ assignment, guest }) => {
              const guestName = guest?.name ?? assignment.guest_id;
              const familyName = guest?.family_group_id
                ? familyNameById[guest.family_group_id] ?? null
                : null;
              const needsWarm =
                guest?.requirements.warm_seating === WarmRequirement.REQUIRED;
              const needsWheelchair = Boolean(guest?.requirements.wheelchair_access);
              const preferredZone = guest?.preferences.preferred_zone ?? null;
              const isHighlighted = highlightedGuestId === assignment.guest_id;
              const isMoveSelected = selectedMoveGuestId === assignment.guest_id;
              const isLockBusy = busyLockGuestId === assignment.guest_id;

              return (
                <div
                  key={assignment.guest_id}
                  role="listitem"
                  className={`assigned-guest${isHighlighted || isMoveSelected ? " assigned-guest--highlighted" : ""}`}
                >
                  <div className="assigned-guest__top">
                    <div className="assigned-guest__identity">
                      <span className="guest-avatar" aria-hidden="true">
                        {getInitial(guestName)}
                      </span>
                      <div style={{ minWidth: 0 }}>
                        <div className="assigned-guest__name">{guestName}</div>
                        {familyName ? (
                          <div className="assigned-guest__family">{familyName} family</div>
                        ) : null}
                      </div>
                    </div>

                    {assignment.locked ? (
                      <Badge tone="primary" icon={<Lock size={11} />}>
                        Locked
                      </Badge>
                    ) : null}
                  </div>

                  {needsWarm || needsWheelchair || preferredZone ? (
                    <div className="assigned-guest__tags">
                      {needsWarm ? (
                        <Badge tone="warm" icon={<Flame size={11} />}>
                          Warm required
                        </Badge>
                      ) : null}
                      {needsWheelchair ? (
                        <Badge tone="info" icon={<Accessibility size={11} />}>
                          Wheelchair
                        </Badge>
                      ) : null}
                      {preferredZone ? (
                        <Badge tone="neutral">Prefers {ZONE_LABELS[preferredZone]}</Badge>
                      ) : null}
                    </div>
                  ) : null}

                  {canEditDraft ? (
                    <div className="assigned-guest__actions">
                      <Button
                        variant={assignment.locked ? "secondary" : "ghost"}
                        size="sm"
                        aria-pressed={assignment.locked}
                        aria-label={
                          assignment.locked
                            ? `Unlock ${guestName}`
                            : `Lock ${guestName} to ${table.name}`
                        }
                        onClick={() =>
                          onToggleLock?.(assignment.guest_id, !assignment.locked)
                        }
                        disabled={isEditBusy}
                      >
                        {isLockBusy ? (
                          <Loader2 size={13} className="icon-spin" aria-hidden="true" />
                        ) : assignment.locked ? (
                          <Unlock size={13} aria-hidden="true" />
                        ) : (
                          <Lock size={13} aria-hidden="true" />
                        )}
                        <span>{assignment.locked ? "Unlock" : "Lock"}</span>
                      </Button>

                      <Button
                        variant={isMoveSelected ? "primary" : "ghost"}
                        size="sm"
                        aria-label={`Move ${guestName} to another table`}
                        onClick={() => onSelectGuestForMove?.(assignment.guest_id)}
                        disabled={isEditBusy}
                      >
                        <ArrowRightLeft size={13} aria-hidden="true" />
                        <span>Move</span>
                      </Button>
                    </div>
                  ) : null}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </aside>
  );
}
