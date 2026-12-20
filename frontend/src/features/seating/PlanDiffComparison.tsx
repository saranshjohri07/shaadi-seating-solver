import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  GitCompareArrows,
  X,
} from "lucide-react";
import { useMemo, useState } from "react";
import { getPlanDetail, getPlanDiff } from "../../api/seating";
import type {
  PlanDiffGuest,
  SeatingPlanDetail,
  SeatingPlanSummary,
} from "../../api/types";
import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { Card, CardBody, CardHeader } from "../../components/Card";
import { EmptyState, ErrorState, LoadingState } from "../../components/StatePanel";
import { VenueMap } from "../../components/VenueMap";
import { queryKeys } from "../../hooks/queryKeys";
import { formatCount, getErrorMessage } from "../../lib/format";
import { buildSnapshotMetrics } from "../../lib/snapshot";

type DiffFilter = "changes" | "moved" | "new" | "dropped" | "retained" | "all";

interface AnnotatedDiffRow {
  kind: "moved" | "new" | "dropped" | "retained";
  guest: PlanDiffGuest;
}

export interface PlanDiffComparisonProps {
  eventId: string;
  currentPlan: SeatingPlanDetail;
  plans: SeatingPlanSummary[];
  previousPlanId: string;
  onChangePreviousPlanId: (planId: string) => void;
  onClose: () => void;
}

export function PlanDiffComparison({
  eventId,
  currentPlan,
  plans,
  previousPlanId,
  onChangePreviousPlanId,
  onClose,
}: PlanDiffComparisonProps) {
  const [filter, setFilter] = useState<DiffFilter>("changes");
  const [selectedBeforeTableId, setSelectedBeforeTableId] = useState<string | null>(null);
  const [selectedAfterTableId, setSelectedAfterTableId] = useState<string | null>(null);

  const isSamePlan = previousPlanId === currentPlan.plan_id;

  const previousPlanQuery = useQuery({
    queryKey: queryKeys.plan(eventId, previousPlanId),
    queryFn: ({ signal }) => getPlanDetail(eventId, previousPlanId, signal),
    enabled: Boolean(previousPlanId) && !isSamePlan,
  });

  const diffQuery = useQuery({
    queryKey: queryKeys.diff(eventId, currentPlan.plan_id, previousPlanId),
    queryFn: ({ signal }) =>
      getPlanDiff(eventId, currentPlan.plan_id, previousPlanId, signal),
    enabled: Boolean(previousPlanId) && !isSamePlan,
  });

  const previousPlan = previousPlanQuery.data ?? null;
  const diff = diffQuery.data ?? null;

  const prevMetrics = useMemo(
    () => (previousPlan ? buildSnapshotMetrics(previousPlan) : null),
    [previousPlan],
  );
  const currMetrics = useMemo(
    () => buildSnapshotMetrics(currentPlan),
    [currentPlan],
  );

  const affectedPrevTableIds = useMemo(() => {
    const set = new Set<string>();
    if (!diff) return set;
    for (const item of diff.moved) {
      if (item.old_table_id) set.add(item.old_table_id);
    }
    for (const item of diff.dropped) {
      if (item.old_table_id) set.add(item.old_table_id);
    }
    return set;
  }, [diff]);

  const affectedCurrTableIds = useMemo(() => {
    const set = new Set<string>();
    if (!diff) return set;
    for (const item of diff.moved) {
      if (item.new_table_id) set.add(item.new_table_id);
    }
    for (const item of diff.new) {
      if (item.new_table_id) set.add(item.new_table_id);
    }
    return set;
  }, [diff]);

  const visibleRows = useMemo<AnnotatedDiffRow[]>(() => {
    if (!diff) return [];
    const moved: AnnotatedDiffRow[] = diff.moved.map((guest) => ({ kind: "moved", guest }));
    const added: AnnotatedDiffRow[] = diff.new.map((guest) => ({ kind: "new", guest }));
    const dropped: AnnotatedDiffRow[] = diff.dropped.map((guest) => ({ kind: "dropped", guest }));
    const retained: AnnotatedDiffRow[] = diff.retained.map((guest) => ({
      kind: "retained",
      guest,
    }));

    switch (filter) {
      case "moved":
        return moved;
      case "new":
        return added;
      case "dropped":
        return dropped;
      case "retained":
        return retained;
      case "all":
        return [...moved, ...added, ...dropped, ...retained];
      case "changes":
      default:
        return [...moved, ...added, ...dropped];
    }
  }, [diff, filter]);

  const candidatePreviousPlans = plans.filter((p) => p.plan_id !== currentPlan.plan_id);

  return (
    <section className="diff-shell panel-enter" aria-label="Before and after plan comparison">
      <div className="diff-shell__header">
        <div style={{ display: "flex", alignItems: "flex-start", gap: "12px" }}>
          <span className="phase-card__icon" aria-hidden="true">
            <GitCompareArrows size={19} />
          </span>
          <div>
            <h2 className="card-title">Before &amp; after comparison</h2>
            <p className="card-subtitle">
              Comparing against the selected earlier plan using each plan&apos;s own immutable
              snapshot.
            </p>
          </div>
        </div>

        <div className="diff-shell__controls">
          <label className="diff-select-label">
            <span>Compare against:</span>
            <select
              className="filter-select"
              value={previousPlanId}
              onChange={(e) => {
                onChangePreviousPlanId(e.target.value);
                setSelectedBeforeTableId(null);
                setSelectedAfterTableId(null);
              }}
            >
              {candidatePreviousPlans.map((item) => (
                <option key={item.plan_id} value={item.plan_id}>
                  v{item.input_version} • {item.status === "finalized" ? "Finalized" : "Draft"}
                  {item.outdated ? " (Outdated)" : ""} • {item.solver_status}
                </option>
              ))}
            </select>
          </label>
          <Button variant="ghost" size="sm" onClick={onClose} aria-label="Close comparison">
            <X size={15} aria-hidden="true" />
            <span>Close</span>
          </Button>
        </div>
      </div>

      {isSamePlan || candidatePreviousPlans.length === 0 ? (
        <EmptyState
          icon={<GitCompareArrows size={20} />}
          title="Select a different reference plan"
          message="Choose an earlier plan from the dropdown above to compare guest movements and affected tables."
        />
      ) : previousPlanQuery.isPending || diffQuery.isPending ? (
        <LoadingState label="Loading plan comparison…" cards={2} />
      ) : previousPlanQuery.isError || diffQuery.isError ? (
        <ErrorState
          title="Unable to load plan comparison"
          message={getErrorMessage(previousPlanQuery.error ?? diffQuery.error)}
          onRetry={() => {
            void previousPlanQuery.refetch();
            void diffQuery.refetch();
          }}
          retryLabel="Try again"
        />
      ) : previousPlan && prevMetrics && diff ? (
        <>
          {/* Summary KPI Strip */}
          <div className="diff-stats" aria-label="Comparison metrics">
            <div className="diff-stat">
              <span className="diff-stat__label">Retained</span>
              <span className="diff-stat__value tabular-nums" style={{ color: "var(--success)" }}>
                {formatCount(diff.retained.length)}
              </span>
              <span className="diff-stat__hint">Same table</span>
            </div>

            <div className="diff-stat">
              <span className="diff-stat__label">Moved</span>
              <span className="diff-stat__value tabular-nums" style={{ color: "var(--warning)" }}>
                {formatCount(diff.moved.length)}
              </span>
              <span className="diff-stat__hint">Continuing relocated</span>
            </div>

            <div className="diff-stat">
              <span className="diff-stat__label">New</span>
              <span className="diff-stat__value tabular-nums" style={{ color: "var(--primary)" }}>
                {formatCount(diff.new.length)}
              </span>
              <span className="diff-stat__hint">Newly seated</span>
            </div>

            <div className="diff-stat">
              <span className="diff-stat__label">Dropped</span>
              <span className="diff-stat__value tabular-nums" style={{ color: "var(--danger)" }}>
                {formatCount(diff.dropped.length)}
              </span>
              <span className="diff-stat__hint">No longer seated</span>
            </div>

            <div className="diff-stat">
              <span className="diff-stat__label">Stability</span>
              <span className="diff-stat__value tabular-nums">
                {diff.stability !== null ? `${diff.stability.toFixed(1)}%` : "N/A"}
              </span>
              <span className="diff-stat__hint">Retained / continuing</span>
            </div>

            <div className="diff-stat">
              <span className="diff-stat__label">Score delta</span>
              <span className="diff-stat__value tabular-nums">
                {diff.score_delta !== null
                  ? `${diff.score_delta >= 0 ? "+" : ""}${diff.score_delta.toFixed(1)}`
                  : "N/A"}
              </span>
              <span className="diff-stat__hint">Preference difference</span>
            </div>
          </div>

          {/* Side-by-side Snapshot Maps */}
          <div className="diff-maps">
            <Card>
              <CardHeader
                title={`Before — Input v${previousPlan.input_version}`}
                subtitle={`${formatCount(prevMetrics.assignedDistinctCount)} assigned across ${formatCount(prevMetrics.tables.length)} tables`}
                action={
                  <div style={{ display: "flex", gap: "4px", flexWrap: "wrap" }}>
                    <Badge tone={previousPlan.status === "finalized" ? "success" : "neutral"}>
                      {previousPlan.status === "finalized" ? "Finalized" : "Draft"}
                    </Badge>
                    {previousPlan.outdated ? <Badge tone="warning">Outdated</Badge> : null}
                  </div>
                }
              />
              <CardBody>
                <VenueMap
                  key={`before-${previousPlan.plan_id}`}
                  tables={prevMetrics.mapTables}
                  selectedKey={selectedBeforeTableId}
                  onSelectTable={(key) => setSelectedBeforeTableId(key)}
                  occupiedByKey={prevMetrics.occupiedByTableId}
                  lockedCountByKey={prevMetrics.lockedCountByTableId}
                  changedKeys={affectedPrevTableIds}
                  ariaLabel="Before plan venue map"
                />
              </CardBody>
            </Card>

            <Card>
              <CardHeader
                title={`After — Input v${currentPlan.input_version}`}
                subtitle={`${formatCount(currMetrics.assignedDistinctCount)} assigned across ${formatCount(currMetrics.tables.length)} tables`}
                action={
                  <div style={{ display: "flex", gap: "4px", flexWrap: "wrap" }}>
                    <Badge tone={currentPlan.status === "finalized" ? "success" : "neutral"}>
                      {currentPlan.status === "finalized" ? "Finalized" : "Draft"}
                    </Badge>
                    {currentPlan.outdated ? (
                      <Badge tone="warning">Outdated</Badge>
                    ) : (
                      <Badge tone="success">Current</Badge>
                    )}
                  </div>
                }
              />
              <CardBody>
                <VenueMap
                  key={`after-${currentPlan.plan_id}`}
                  tables={currMetrics.mapTables}
                  selectedKey={selectedAfterTableId}
                  onSelectTable={(key) => setSelectedAfterTableId(key)}
                  occupiedByKey={currMetrics.occupiedByTableId}
                  lockedCountByKey={currMetrics.lockedCountByTableId}
                  changedKeys={affectedCurrTableIds}
                  ariaLabel="After plan venue map"
                />
              </CardBody>
            </Card>
          </div>

          {/* Guest Movement Details */}
          <Card>
            <CardHeader
              title="Guest seating changes"
              subtitle="Click any row to highlight the corresponding table on the Before and After maps."
              action={
                <div className="diff-filter-pills" role="tablist" aria-label="Filter guest changes">
                  {(
                    [
                      { key: "changes", label: `Changes (${diff.moved.length + diff.new.length + diff.dropped.length})` },
                      { key: "moved", label: `Moved (${diff.moved.length})` },
                      { key: "new", label: `New (${diff.new.length})` },
                      { key: "dropped", label: `Dropped (${diff.dropped.length})` },
                      { key: "retained", label: `Retained (${diff.retained.length})` },
                      { key: "all", label: "All" },
                    ] as const
                  ).map((tab) => (
                    <button
                      key={tab.key}
                      type="button"
                      role="tab"
                      aria-selected={filter === tab.key}
                      className={`diff-filter-pill${filter === tab.key ? " diff-filter-pill--active" : ""}`}
                      onClick={() => setFilter(tab.key)}
                    >
                      {tab.label}
                    </button>
                  ))}
                </div>
              }
            />
            {visibleRows.length === 0 ? (
              <CardBody>
                <p style={{ fontSize: "14px", color: "var(--muted)" }}>
                  {filter === "changes"
                    ? "No guests moved, joined, or dropped between these two plans."
                    : "No guests in this category."}
                </p>
              </CardBody>
            ) : (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Change</th>
                      <th>Guest</th>
                      <th>Previous table</th>
                      <th aria-hidden="true" style={{ width: "36px" }} />
                      <th>New table</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visibleRows.map(({ kind, guest }) => {
                      const oldLabel = guest.old_table_id
                        ? prevMetrics.tableById[guest.old_table_id]?.name ?? guest.old_table_id
                        : "—";
                      const newLabel = guest.new_table_id
                        ? currMetrics.tableById[guest.new_table_id]?.name ?? guest.new_table_id
                        : "—";

                      return (
                        <tr
                          key={`${kind}-${guest.guest_id}`}
                          onClick={() => {
                            setSelectedBeforeTableId(guest.old_table_id);
                            setSelectedAfterTableId(guest.new_table_id);
                          }}
                          style={{ cursor: "pointer" }}
                        >
                          <td>
                            {kind === "moved" ? (
                              <Badge tone="warning">Moved</Badge>
                            ) : kind === "new" ? (
                              <Badge tone="primary">New</Badge>
                            ) : kind === "dropped" ? (
                              <Badge tone="danger">Dropped</Badge>
                            ) : (
                              <Badge tone="success">Retained</Badge>
                            )}
                          </td>
                          <td style={{ fontWeight: 500, color: "var(--text)" }}>{guest.name}</td>
                          <td>
                            {guest.old_table_id ? (
                              <Badge tone="neutral">{oldLabel}</Badge>
                            ) : (
                              <span style={{ color: "var(--muted)" }}>—</span>
                            )}
                          </td>
                          <td style={{ color: "var(--muted)", textAlign: "center" }}>
                            <ArrowRight size={14} aria-hidden="true" />
                          </td>
                          <td>
                            {guest.new_table_id ? (
                              <Badge tone={kind === "moved" || kind === "new" ? "primary" : "neutral"}>
                                {newLabel}
                              </Badge>
                            ) : (
                              <span style={{ color: "var(--muted)" }}>—</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      ) : null}
    </section>
  );
}
