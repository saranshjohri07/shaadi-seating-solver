import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  CheckCircle2,
  GitCompareArrows,
  Search,
  ShieldCheck,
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
  const [diffSearch, setDiffSearch] = useState("");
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

    let base: AnnotatedDiffRow[];
    switch (filter) {
      case "moved":
        base = moved;
        break;
      case "new":
        base = added;
        break;
      case "dropped":
        base = dropped;
        break;
      case "retained":
        base = retained;
        break;
      case "all":
        base = [...moved, ...added, ...dropped, ...retained];
        break;
      case "changes":
      default:
        base = [...moved, ...added, ...dropped];
        break;
    }

    const q = diffSearch.trim().toLowerCase();
    if (!q) return base;

    return base.filter(({ guest }) => {
      const oldName =
        (guest.old_table_id && prevMetrics?.tableById[guest.old_table_id]?.name) || "";
      const newName =
        (guest.new_table_id && currMetrics.tableById[guest.new_table_id]?.name) || "";
      return (
        guest.name.toLowerCase().includes(q) ||
        oldName.toLowerCase().includes(q) ||
        newName.toLowerCase().includes(q)
      );
    });
  }, [currMetrics.tableById, diff, diffSearch, filter, prevMetrics]);

  const candidatePreviousPlans = plans.filter((p) => p.plan_id !== currentPlan.plan_id);
  const continuingCount = diff ? diff.retained.length + diff.moved.length : 0;
  const stabilityPct =
    diff?.stability !== null && diff?.stability !== undefined
      ? Math.max(0, Math.min(100, diff.stability))
      : null;

  const focusTablesForGuest = (guest: PlanDiffGuest) => {
    setSelectedBeforeTableId(guest.old_table_id);
    setSelectedAfterTableId(guest.new_table_id);
  };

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
              Comparing plan v{currentPlan.input_version} against an earlier snapshot. Moved guests
              are highlighted first.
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
          error={previousPlanQuery.error ?? diffQuery.error}
          onRetry={() => {
            void previousPlanQuery.refetch();
            void diffQuery.refetch();
          }}
          retryLabel="Try again"
        />
      ) : previousPlan && prevMetrics && diff ? (
        <>
          {/* Plain-Language Stability Summary */}
          <div className="diff-stability-hero" aria-label="Plan stability summary">
            <div className="diff-stability-hero__top">
              <div className="diff-stability-hero__headline">
                <span className="diff-stability-hero__icon" aria-hidden="true">
                  {diff.moved.length === 0 ? (
                    <CheckCircle2 size={20} />
                  ) : (
                    <ShieldCheck size={20} />
                  )}
                </span>
                <div>
                  <div className="diff-stability-hero__title">
                    {stabilityPct !== null ? (
                      <>
                        <span className="tabular-nums">{stabilityPct.toFixed(1)}%</span> stable
                        {" — "}
                        {diff.moved.length === 0
                          ? "no continuing guests changed tables"
                          : `${formatCount(diff.retained.length)} of ${formatCount(continuingCount)} continuing guests stayed at their table`}
                      </>
                    ) : (
                      "No continuing guests between these two snapshots"
                    )}
                  </div>
                  <p className="diff-stability-hero__sub">
                    {diff.moved.length === 0
                      ? "All continuing guests remain in their exact previous seats."
                      : `${formatCount(diff.moved.length)} continuing ${diff.moved.length === 1 ? "guest" : "guests"} relocated`}
                    {diff.new.length > 0
                      ? ` • ${formatCount(diff.new.length)} newly seated`
                      : ""}
                    {diff.dropped.length > 0
                      ? ` • ${formatCount(diff.dropped.length)} removed`
                      : ""}
                    {diff.score_delta !== null
                      ? ` • Preference score ${diff.score_delta >= 0 ? "+" : ""}${diff.score_delta.toFixed(1)}`
                      : ""}
                  </p>
                </div>
              </div>

              <div className="diff-stability-hero__kpis">
                <Badge tone="warning" className="tabular-nums">
                  {formatCount(diff.moved.length)} moved
                </Badge>
                <Badge tone="success" className="tabular-nums">
                  {formatCount(diff.retained.length)} stayed
                </Badge>
                <Badge tone="primary" className="tabular-nums">
                  {formatCount(diff.new.length)} new
                </Badge>
                <Badge tone="danger" className="tabular-nums">
                  {formatCount(diff.dropped.length)} dropped
                </Badge>
              </div>
            </div>

            {stabilityPct !== null ? (
              <div
                className="diff-stability-bar"
                role="img"
                aria-label={`${stabilityPct.toFixed(1)}% of continuing guests retained at the same table`}
              >
                <div
                  className="diff-stability-bar__retained"
                  style={{ width: `${stabilityPct}%` }}
                />
                {diff.moved.length > 0 ? (
                  <div
                    className="diff-stability-bar__moved"
                    style={{ width: `${Math.max(0, 100 - stabilityPct)}%` }}
                  />
                ) : null}
              </div>
            ) : null}
          </div>

          {/* Guest Movement Details (placed above maps for immediate scanning) */}
          <Card>
            <CardHeader
              title="Guest seating changes"
              subtitle="Moved guests are highlighted in amber. Select any guest to spotlight their Before and After tables below."
              action={
                <div className="diff-filter-pills" role="tablist" aria-label="Filter guest changes">
                  {(
                    [
                      {
                        key: "changes",
                        label: `Changes (${diff.moved.length + diff.new.length + diff.dropped.length})`,
                      },
                      { key: "moved", label: `Moved (${diff.moved.length})` },
                      { key: "new", label: `New (${diff.new.length})` },
                      { key: "dropped", label: `Dropped (${diff.dropped.length})` },
                      { key: "retained", label: `Stayed (${diff.retained.length})` },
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
            <CardBody>
              <div style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
                <div className="search-wrap" style={{ maxWidth: "360px", minWidth: 0 }}>
                  <Search size={14} className="search-wrap__icon" aria-hidden="true" />
                  <label htmlFor="diff-guest-search" className="sr-only">
                    Filter guest changes by guest or table name
                  </label>
                  <input
                    id="diff-guest-search"
                    type="search"
                    className="input-control"
                    value={diffSearch}
                    onChange={(e) => setDiffSearch(e.target.value)}
                    placeholder="Filter by guest or table name…"
                  />
                </div>
                {visibleRows.length === 0 ? (
                  <p style={{ fontSize: "14px", color: "var(--muted)" }}>
                    {diffSearch.trim()
                      ? `No guest changes match “${diffSearch}”.`
                      : filter === "changes"
                        ? "No guests moved, joined, or dropped between these two plans."
                        : "No guests in this category."}
                  </p>
                ) : null}
              </div>
            </CardBody>

            {visibleRows.length > 0 ? (
              <div className="table-scroll" style={{ maxHeight: "360px", overflowY: "auto" }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Status</th>
                      <th>Guest</th>
                      <th>Before</th>
                      <th aria-hidden="true" style={{ width: "36px" }} />
                      <th>After</th>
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
                          className={`diff-row diff-row--${kind}`}
                        >
                          <td>
                            {kind === "moved" ? (
                              <Badge tone="warning">Moved</Badge>
                            ) : kind === "new" ? (
                              <Badge tone="primary">New</Badge>
                            ) : kind === "dropped" ? (
                              <Badge tone="danger">Dropped</Badge>
                            ) : (
                              <Badge tone="success">Stayed</Badge>
                            )}
                          </td>
                          <td>
                            <button
                              type="button"
                              className="diff-guest-btn"
                              onClick={() => focusTablesForGuest(guest)}
                            >
                              {guest.name}
                            </button>
                          </td>
                          <td>
                            {guest.old_table_id ? (
                              <Badge tone="neutral">{oldLabel}</Badge>
                            ) : (
                              <span style={{ color: "var(--muted)" }}>Not seated</span>
                            )}
                          </td>
                          <td style={{ color: "var(--muted)", textAlign: "center" }}>
                            <ArrowRight size={14} aria-hidden="true" />
                          </td>
                          <td>
                            {guest.new_table_id ? (
                              <Badge
                                tone={
                                  kind === "moved"
                                    ? "warning"
                                    : kind === "new"
                                      ? "primary"
                                      : "neutral"
                                }
                              >
                                {newLabel}
                              </Badge>
                            ) : (
                              <span style={{ color: "var(--muted)" }}>Not seated</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : null}
          </Card>

          {/* Side-by-side Snapshot Maps */}
          <div className="diff-maps">
            <Card>
              <CardHeader
                title={`Before — Input v${previousPlan.input_version}`}
                subtitle={`${formatCount(prevMetrics.assignedDistinctCount)} assigned • ${formatCount(affectedPrevTableIds.size)} affected ${affectedPrevTableIds.size === 1 ? "table" : "tables"}`}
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
                  wheelchairOccupiedByKey={prevMetrics.wheelchairOccupiedByTableId}
                  violationKeys={prevMetrics.violationTableIds}
                  changedKeys={affectedPrevTableIds}
                  ariaLabel="Before plan venue map"
                />
              </CardBody>
            </Card>

            <Card>
              <CardHeader
                title={`After — Input v${currentPlan.input_version}`}
                subtitle={`${formatCount(currMetrics.assignedDistinctCount)} assigned • ${formatCount(affectedCurrTableIds.size)} affected ${affectedCurrTableIds.size === 1 ? "table" : "tables"}`}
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
                  wheelchairOccupiedByKey={currMetrics.wheelchairOccupiedByTableId}
                  violationKeys={currMetrics.violationTableIds}
                  changedKeys={affectedCurrTableIds}
                  ariaLabel="After plan venue map"
                />
              </CardBody>
            </Card>
          </div>
        </>
      ) : null}
    </section>
  );
}
