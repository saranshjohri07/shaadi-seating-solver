import { useMutation } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowRight,
  ArrowRightLeft,
  CheckCircle2,
  Loader2,
  ShieldAlert,
} from "lucide-react";
import { useMemo, useState } from "react";
import { ApiError } from "../../api/client";
import { getEvent } from "../../api/events";
import { applyMove, previewMove } from "../../api/seating";
import {
  Zone,
  type MovePreview,
  type SeatingPlanDetail,
} from "../../api/types";
import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { formatCount, getErrorMessage } from "../../lib/format";
import type { SnapshotMetrics } from "../../lib/snapshot";

const ZONE_LABELS: Record<Zone, string> = {
  [Zone.WARM]: "Warm",
  [Zone.NORMAL]: "Normal",
  [Zone.DRAUGHT]: "Draught",
};

export interface ManualMovePanelProps {
  eventId: string;
  plan: SeatingPlanDetail;
  snapshotMetrics: SnapshotMetrics;
  selectedGuestId: string | null;
  onChangeGuestId: (guestId: string | null) => void;
  disabled?: boolean;
  onDraftCreated: (
    newPlan: SeatingPlanDetail,
    toastMessage: string,
    focusTableId?: string,
    focusGuestId?: string,
  ) => Promise<void>;
  onConflictError: (message: string) => Promise<void>;
}

export function ManualMovePanel({
  eventId,
  plan,
  snapshotMetrics,
  selectedGuestId,
  onChangeGuestId,
  disabled = false,
  onDraftCreated,
  onConflictError,
}: ManualMovePanelProps) {
  const [destinationTableId, setDestinationTableId] = useState<string>("");
  const [preview, setPreview] = useState<MovePreview | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const assignedEntries = useMemo(() => {
    return plan.assignments
      .map((assignment) => {
        const guest = snapshotMetrics.guestById[assignment.guest_id] ?? null;
        const table = snapshotMetrics.tableById[assignment.table_id] ?? null;
        return {
          assignment,
          guest,
          table,
          name: guest?.name ?? assignment.guest_id,
        };
      })
      .sort((a, b) => a.name.localeCompare(b.name));
  }, [plan.assignments, snapshotMetrics]);

  const effectiveGuestId = useMemo(() => {
    if (
      selectedGuestId &&
      assignedEntries.some((item) => item.assignment.guest_id === selectedGuestId)
    ) {
      return selectedGuestId;
    }
    return assignedEntries[0]?.assignment.guest_id ?? "";
  }, [assignedEntries, selectedGuestId]);

  const currentEntry = useMemo(
    () =>
      assignedEntries.find((item) => item.assignment.guest_id === effectiveGuestId) ??
      null,
    [assignedEntries, effectiveGuestId],
  );

  const effectiveDestTableId = useMemo(() => {
    if (
      destinationTableId &&
      snapshotMetrics.tableById[destinationTableId] &&
      destinationTableId !== currentEntry?.assignment.table_id
    ) {
      return destinationTableId;
    }
    const candidate = snapshotMetrics.tables.find(
      (t) => t.available && t.table_id !== currentEntry?.assignment.table_id,
    );
    return candidate?.table_id ?? "";
  }, [currentEntry?.assignment.table_id, destinationTableId, snapshotMetrics]);

  const previewMutation = useMutation({
    mutationFn: async () => {
      if (!effectiveGuestId || !effectiveDestTableId) {
        throw new Error("Select a guest and destination table to preview.");
      }
      const freshEvent = await getEvent(eventId);
      return previewMove(eventId, plan.plan_id, {
        guest_id: effectiveGuestId,
        table_id: effectiveDestTableId,
        event_version: freshEvent.version,
      });
    },
    onSuccess: (result) => {
      setErrorMessage(null);
      setPreview(result);
    },
    onError: async (err) => {
      setPreview(null);
      if (err instanceof ApiError && err.isConflict) {
        setErrorMessage(err.message);
        await onConflictError(err.message);
      } else {
        setErrorMessage(getErrorMessage(err));
      }
    },
  });

  const applyMutation = useMutation({
    mutationFn: async () => {
      if (!effectiveGuestId || !effectiveDestTableId) {
        throw new Error("Select a guest and destination table to move.");
      }
      const freshEvent = await getEvent(eventId);
      return applyMove(eventId, plan.plan_id, {
        guest_id: effectiveGuestId,
        table_id: effectiveDestTableId,
        event_version: freshEvent.version,
      });
    },
    onSuccess: async (newPlan) => {
      setErrorMessage(null);
      setPreview(null);
      const destTable = snapshotMetrics.tableById[effectiveDestTableId];
      const guestName = currentEntry?.name ?? "Guest";
      const tableLabel = destTable ? destTable.name : effectiveDestTableId;
      await onDraftCreated(
        newPlan,
        `Moved ${guestName} to ${tableLabel} (new draft created).`,
        effectiveDestTableId,
        effectiveGuestId,
      );
    },
    onError: async (err) => {
      setPreview(null);
      if (err instanceof ApiError && err.isConflict) {
        setErrorMessage(err.message);
        await onConflictError(err.message);
      } else {
        setErrorMessage(getErrorMessage(err));
      }
    },
  });

  const isBusy = disabled || previewMutation.isPending || applyMutation.isPending;

  if (assignedEntries.length === 0 || snapshotMetrics.tables.length < 2) {
    return null;
  }

  const destinationTable = effectiveDestTableId
    ? snapshotMetrics.tableById[effectiveDestTableId] ?? null
    : null;

  return (
    <section className="move-panel" aria-label="Manual draft seating adjustment">
      <div className="move-panel__head">
        <div className="move-panel__title-wrap">
          <span className="phase-card__icon" style={{ width: "36px", height: "36px" }} aria-hidden="true">
            <ArrowRightLeft size={17} />
          </span>
          <div>
            <h2 className="card-title" style={{ fontSize: "17px" }}>
              Manual draft adjustment
            </h2>
            <p className="card-subtitle">
              Preview a guest move against mandatory rules and preferences. Applying creates a new
              draft and preserves prior plans.
            </p>
          </div>
        </div>
        <Badge tone="gold">Editable draft</Badge>
      </div>

      <div className="move-panel__controls">
        <div className="field" style={{ flex: "1 1 220px", minWidth: 0 }}>
          <label htmlFor="manual-move-guest" className="field__label">
            Assigned guest
          </label>
          <select
            id="manual-move-guest"
            className="input-control"
            value={effectiveGuestId}
            onChange={(e) => {
              onChangeGuestId(e.target.value);
              setPreview(null);
              setErrorMessage(null);
            }}
            disabled={isBusy}
          >
            {assignedEntries.map((entry) => (
              <option key={entry.assignment.guest_id} value={entry.assignment.guest_id}>
                {entry.name} ({entry.table?.name ?? entry.assignment.table_id}
                {entry.assignment.locked ? " • Locked" : ""})
              </option>
            ))}
          </select>
        </div>

        <span className="move-panel__arrow" aria-hidden="true">
          <ArrowRight size={16} />
        </span>

        <div className="field" style={{ flex: "1 1 220px", minWidth: 0 }}>
          <label htmlFor="manual-move-table" className="field__label">
            Destination table
          </label>
          <select
            id="manual-move-table"
            className="input-control"
            value={effectiveDestTableId}
            onChange={(e) => {
              setDestinationTableId(e.target.value);
              setPreview(null);
              setErrorMessage(null);
            }}
            disabled={isBusy}
          >
            {snapshotMetrics.tables.map((table) => {
              const occupied = snapshotMetrics.occupiedByTableId[table.table_id] ?? 0;
              const isCurrent = table.table_id === currentEntry?.assignment.table_id;
              return (
                <option
                  key={table.table_id}
                  value={table.table_id}
                  disabled={isCurrent}
                >
                  {table.name} — {ZONE_LABELS[table.zone]} ({formatCount(occupied)}/
                  {formatCount(table.capacity)}
                  {table.wheelchair_spaces > 0 ? `, ${table.wheelchair_spaces} WC` : ""}
                  {!table.available ? ", Unavailable" : ""}
                  {isCurrent ? ", Current" : ""})
                </option>
              );
            })}
          </select>
        </div>

        <div className="move-panel__actions">
          <Button
            variant="secondary"
            onClick={() => previewMutation.mutate()}
            disabled={
              isBusy ||
              !effectiveGuestId ||
              !effectiveDestTableId ||
              effectiveDestTableId === currentEntry?.assignment.table_id
            }
          >
            {previewMutation.isPending ? (
              <Loader2 size={15} className="icon-spin" aria-hidden="true" />
            ) : (
              <ArrowRightLeft size={15} aria-hidden="true" />
            )}
            <span>{previewMutation.isPending ? "Previewing…" : "Preview move"}</span>
          </Button>
        </div>
      </div>

      {errorMessage ? (
        <div className="inline-alert inline-alert--danger" role="alert">
          <AlertTriangle size={16} aria-hidden="true" className="inline-alert__icon" />
          <span>{errorMessage}</span>
        </div>
      ) : null}

      {preview ? (
        <div
          className={`move-preview ${preview.valid ? "move-preview--valid" : "move-preview--invalid"}`}
          role="status"
        >
          <div className="move-preview__body">
            <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
              {preview.valid ? (
                <CheckCircle2 size={17} aria-hidden="true" style={{ color: "var(--success)" }} />
              ) : (
                <ShieldAlert size={17} aria-hidden="true" style={{ color: "var(--danger)" }} />
              )}
              <strong>
                {preview.valid
                  ? `Valid move: ${currentEntry?.name ?? "Guest"} → ${destinationTable?.name ?? effectiveDestTableId}`
                  : `Move blocked: ${currentEntry?.name ?? "Guest"} → ${destinationTable?.name ?? effectiveDestTableId}`}
              </strong>
              {preview.valid ? (
                <Badge tone="neutral" className="tabular-nums">
                  {preview.score_delta !== null
                    ? `Score delta: ${preview.score_delta >= 0 ? "+" : ""}${preview.score_delta.toFixed(1)}`
                    : "No preference score delta"}
                </Badge>
              ) : null}
            </div>

            {preview.violations.length > 0 ? (
              <ul className="move-preview__violations">
                {preview.violations.map((violation, idx) => (
                  <li key={`${idx}-${violation}`}>{violation}</li>
                ))}
              </ul>
            ) : null}
          </div>

          {preview.valid ? (
            <Button
              variant="primary"
              size="sm"
              onClick={() => applyMutation.mutate()}
              disabled={isBusy}
            >
              {applyMutation.isPending ? (
                <Loader2 size={14} className="icon-spin" aria-hidden="true" />
              ) : (
                <CheckCircle2 size={14} aria-hidden="true" />
              )}
              <span>{applyMutation.isPending ? "Applying…" : "Apply move"}</span>
            </Button>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
