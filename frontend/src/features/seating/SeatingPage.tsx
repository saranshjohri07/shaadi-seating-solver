import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  GitCompareArrows,
  LayoutGrid,
  Loader2,
  Lock,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  X,
  XCircle,
} from "lucide-react";
import { useCallback, useMemo, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { ApiError } from "../../api/client";
import { validateEventReadiness } from "../../api/constraints";
import { getEvent, listEventPlans } from "../../api/events";
import { listFamilies } from "../../api/guests";
import {
  changeAssignmentLock,
  exportPlanCsv,
  finalizePlan,
  getPlanDetail,
} from "../../api/seating";
import {
  OptimizationMode,
  RSVPStatus,
  type SeatingPlanDetail,
  type SeatingPlanSummary,
  type WeddingEvent,
} from "../../api/types";
import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { Card, CardBody, CardHeader } from "../../components/Card";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { EmptyState, ErrorState, LoadingState } from "../../components/StatePanel";
import { VenueMap } from "../../components/VenueMap";
import { queryKeys } from "../../hooks/queryKeys";
import { useEventInvalidation } from "../../hooks/useEventInvalidation";
import { useOptimizationJob, type PublishedJobContext } from "../../hooks/useOptimizationJob";
import { useToast } from "../../hooks/useToast";
import { triggerBlobDownload } from "../../lib/csv";
import { formatCount, getErrorMessage } from "../../lib/format";
import {
  buildSnapshotMetrics,
  describeSolverStatus,
  getSolverBadgeTone,
} from "../../lib/snapshot";
import { JobStatusBanner } from "./JobStatusBanner";
import { ManualMovePanel } from "./ManualMovePanel";
import { PlanDiffComparison } from "./PlanDiffComparison";
import { PlanHistoryBar } from "./PlanHistoryBar";
import { TableInspector } from "./TableInspector";

function sortPlansForDisplay(plans: SeatingPlanSummary[]): SeatingPlanSummary[] {
  return [...plans].sort((a, b) => {
    if (a.outdated !== b.outdated) return a.outdated ? 1 : -1;
    if (a.input_version !== b.input_version) return b.input_version - a.input_version;
    if (a.status !== b.status) return a.status === "finalized" ? -1 : 1;
    return b.plan_id.localeCompare(a.plan_id);
  });
}

function formatFinalizedTime(iso: string | null): string | null {
  if (!iso) return null;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

export function SeatingPage() {
  const event = useOutletContext<WeddingEvent>();
  return <SeatingWorkspace key={event.event_id} event={event} />;
}

function SeatingWorkspace({ event }: { event: WeddingEvent }) {
  const queryClient = useQueryClient();
  const { pushToast } = useToast();
  const { invalidateAfterPlanChange } = useEventInvalidation();

  const [selectedPlanId, setSelectedPlanId] = useState<string | null>(null);
  const [selectedTableId, setSelectedTableId] = useState<string | null>(null);
  const [guestSearch, setGuestSearch] = useState("");
  const [guestSearchFocused, setGuestSearchFocused] = useState(false);
  const [highlightedGuestId, setHighlightedGuestId] = useState<string | null>(null);

  const [reflowSourceId, setReflowSourceId] = useState<string | null>(null);
  const [compareOpen, setCompareOpen] = useState(false);
  const [comparePreviousPlanId, setComparePreviousPlanId] = useState<string | null>(null);

  const [finalizeOpen, setFinalizeOpen] = useState(false);
  const [finalizeError, setFinalizeError] = useState<string | null>(null);
  const [planActionError, setPlanActionError] = useState<string | null>(null);
  const [moveGuestId, setMoveGuestId] = useState<string | null>(null);

  const handlePlanPublished = useCallback((ctx: PublishedJobContext) => {
    setSelectedPlanId(ctx.planId);
    setSelectedTableId(null);
    setHighlightedGuestId(null);
    setMoveGuestId(null);
    setGuestSearch("");
    setPlanActionError(null);
    if (ctx.job.mode === OptimizationMode.REFLOW && ctx.previousPlanId) {
      setComparePreviousPlanId(ctx.previousPlanId);
      setCompareOpen(true);
    } else {
      setCompareOpen(false);
    }
  }, []);

  const {
    activeJob,
    isSubmitting,
    isBusy,
    submitError,
    pollWarning,
    startGenerate,
    startReflow,
    resumeCheck,
    dismissJobBanner,
    clearSubmitError,
  } = useOptimizationJob({
    eventId: event.event_id,
    onPlanPublished: handlePlanPublished,
  });

  const readinessQuery = useQuery({
    queryKey: ["events", event.event_id, "readiness", event.version] as const,
    queryFn: () =>
      validateEventReadiness(event.event_id, { event_version: event.version }),
    retry: false,
  });

  const plansQuery = useQuery({
    queryKey: queryKeys.plans(event.event_id),
    queryFn: ({ signal }) => listEventPlans(event.event_id, signal),
  });

  const familiesQuery = useQuery({
    queryKey: queryKeys.families(event.event_id),
    queryFn: ({ signal }) => listFamilies(event.event_id, signal),
  });

  const sortedPlans = useMemo(
    () => sortPlansForDisplay(plansQuery.data ?? []),
    [plansQuery.data],
  );

  const effectivePlanId = useMemo(() => {
    if (selectedPlanId && sortedPlans.some((p) => p.plan_id === selectedPlanId)) {
      return selectedPlanId;
    }
    return sortedPlans[0]?.plan_id ?? null;
  }, [selectedPlanId, sortedPlans]);

  const effectiveReflowSourceId = useMemo(() => {
    if (reflowSourceId && sortedPlans.some((p) => p.plan_id === reflowSourceId)) {
      return reflowSourceId;
    }
    const latestFinalized = sortedPlans.find((p) => p.status === "finalized");
    if (latestFinalized) return latestFinalized.plan_id;
    return effectivePlanId ?? sortedPlans[0]?.plan_id ?? null;
  }, [effectivePlanId, reflowSourceId, sortedPlans]);

  const effectiveComparePreviousId = useMemo(() => {
    if (
      comparePreviousPlanId &&
      comparePreviousPlanId !== effectivePlanId &&
      sortedPlans.some((p) => p.plan_id === comparePreviousPlanId)
    ) {
      return comparePreviousPlanId;
    }
    const otherFinalized = sortedPlans.find(
      (p) => p.plan_id !== effectivePlanId && p.status === "finalized",
    );
    if (otherFinalized) return otherFinalized.plan_id;
    return sortedPlans.find((p) => p.plan_id !== effectivePlanId)?.plan_id ?? null;
  }, [comparePreviousPlanId, effectivePlanId, sortedPlans]);

  const planDetailQuery = useQuery({
    queryKey: queryKeys.plan(event.event_id, effectivePlanId ?? ""),
    queryFn: ({ signal }) => getPlanDetail(event.event_id, effectivePlanId!, signal),
    enabled: Boolean(effectivePlanId),
  });

  const plan = planDetailQuery.data ?? null;

  const snapshotMetrics = useMemo(
    () => (plan ? buildSnapshotMetrics(plan) : null),
    [plan],
  );

  const familyNameById = useMemo(() => {
    const map: Record<string, string> = {};
    for (const family of familiesQuery.data ?? []) {
      map[family.family_group_id] = family.name;
    }
    return map;
  }, [familiesQuery.data]);

  const effectiveSelectedTableId = useMemo(() => {
    if (!snapshotMetrics) return null;
    if (selectedTableId && snapshotMetrics.tableById[selectedTableId]) {
      return selectedTableId;
    }
    return snapshotMetrics.tables[0]?.table_id ?? null;
  }, [selectedTableId, snapshotMetrics]);

  const selectedTable =
    snapshotMetrics && effectiveSelectedTableId
      ? snapshotMetrics.tableById[effectiveSelectedTableId] ?? null
      : null;

  const highlightedGuest =
    snapshotMetrics && highlightedGuestId
      ? snapshotMetrics.guestById[highlightedGuestId] ?? null
      : null;

  const highlightedTableId =
    snapshotMetrics && highlightedGuestId
      ? snapshotMetrics.tableIdByGuestId[highlightedGuestId] ?? null
      : null;

  const guestMatches = useMemo(() => {
    if (!snapshotMetrics) return [];
    const q = guestSearch.trim().toLowerCase();
    if (!q) return [];
    return snapshotMetrics.guests
      .filter((guest) => {
        const familyName = guest.family_group_id
          ? familyNameById[guest.family_group_id] ?? ""
          : "";
        return (
          guest.name.toLowerCase().includes(q) ||
          familyName.toLowerCase().includes(q)
        );
      })
      .slice(0, 12);
  }, [familyNameById, guestSearch, snapshotMetrics]);

  const finalizeMutation = useMutation({
    mutationFn: async (planId: string) => {
      const freshEvent = await getEvent(event.event_id);
      return finalizePlan(event.event_id, planId, {
        event_version: freshEvent.version,
      });
    },
    onSuccess: async (updated) => {
      setFinalizeError(null);
      setPlanActionError(null);
      setFinalizeOpen(false);
      await invalidateAfterPlanChange(event.event_id, updated.plan_id);
      pushToast("Seating plan finalized. Confirmed guests can now view their table.", "success");
    },
    onError: async (err) => {
      setFinalizeError(getErrorMessage(err));
      if (err instanceof ApiError && err.isConflict) {
        await Promise.all([
          queryClient.invalidateQueries({ queryKey: queryKeys.events }),
          invalidateAfterPlanChange(event.event_id, effectivePlanId),
        ]);
      }
    },
  });

  const exportMutation = useMutation({
    mutationFn: (planId: string) => exportPlanCsv(event.event_id, planId),
    onSuccess: (result) => {
      setPlanActionError(null);
      triggerBlobDownload(result.blob, result.filename);
      pushToast(`Exported ${result.filename}.`, "success");
    },
    onError: async (err) => {
      setPlanActionError(getErrorMessage(err));
      if (err instanceof ApiError && err.isConflict) {
        await Promise.all([
          queryClient.invalidateQueries({ queryKey: queryKeys.events }),
          invalidateAfterPlanChange(event.event_id, effectivePlanId),
        ]);
      }
    },
  });

  const handleConflictRefresh = useCallback(
    async (message: string) => {
      setPlanActionError(message);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.events }),
        invalidateAfterPlanChange(event.event_id, effectivePlanId),
      ]);
    },
    [effectivePlanId, event.event_id, invalidateAfterPlanChange, queryClient],
  );

  const handleDraftCreated = useCallback(
    async (
      newPlan: SeatingPlanDetail,
      toastMessage: string,
      focusTableId?: string,
      focusGuestId?: string,
    ) => {
      queryClient.setQueryData(queryKeys.plan(event.event_id, newPlan.plan_id), newPlan);
      setSelectedPlanId(newPlan.plan_id);
      if (focusTableId) setSelectedTableId(focusTableId);
      if (focusGuestId) setHighlightedGuestId(focusGuestId);
      setMoveGuestId(null);
      setPlanActionError(null);
      await invalidateAfterPlanChange(event.event_id, newPlan.plan_id);
      pushToast(toastMessage, "success");
    },
    [event.event_id, invalidateAfterPlanChange, pushToast, queryClient],
  );

  const lockMutation = useMutation({
    mutationFn: async (vars: { planId: string; guestId: string; locked: boolean }) => {
      const freshEvent = await getEvent(event.event_id);
      return changeAssignmentLock(event.event_id, vars.planId, vars.guestId, {
        locked: vars.locked,
        event_version: freshEvent.version,
      });
    },
    onSuccess: async (newPlan, vars) => {
      const guestName = snapshotMetrics?.guestById[vars.guestId]?.name ?? "Guest";
      const verb = vars.locked ? "Locked" : "Unlocked";
      await handleDraftCreated(
        newPlan,
        `${verb} ${guestName} (new draft created).`,
        undefined,
        vars.guestId,
      );
    },
    onError: async (err) => {
      const message = getErrorMessage(err);
      setPlanActionError(message);
      if (err instanceof ApiError && err.isConflict) {
        await handleConflictRefresh(message);
      }
    },
  });

  const handleSelectPlan = (planId: string) => {
    setSelectedPlanId(planId);
    setSelectedTableId(null);
    setHighlightedGuestId(null);
    setMoveGuestId(null);
    setGuestSearch("");
    setPlanActionError(null);
  };

  const handlePickSearchedGuest = (guestId: string) => {
    if (!snapshotMetrics) return;
    setHighlightedGuestId(guestId);
    setGuestSearchFocused(false);
    const assignedTableId = snapshotMetrics.tableIdByGuestId[guestId];
    if (assignedTableId) {
      setSelectedTableId(assignedTableId);
    }
  };

  const handleRefreshReadiness = async () => {
    await queryClient.invalidateQueries({ queryKey: queryKeys.event(event.event_id) });
    await readinessQuery.refetch();
  };

  const readiness = readinessQuery.data ?? null;
  const readinessClass = readiness
    ? readiness.ready
      ? "seating-readiness-bar--ready"
      : "seating-readiness-bar--blocked"
    : "";

  const isPlanCurrent = Boolean(
    plan && !plan.outdated && plan.input_version === event.version,
  );
  const isPlanFinalized = plan?.status === "finalized";
  const isPlanDraft = plan?.status === "draft";
  const isCurrentDraft = Boolean(isPlanCurrent && isPlanDraft);
  const isPlanValid = Boolean(plan?.validation_report.valid);
  const canFinalize = Boolean(isPlanCurrent && isPlanDraft && isPlanValid);
  const canExport = Boolean(isPlanCurrent && isPlanFinalized && isPlanValid);
  const canCompare = sortedPlans.length >= 2 && Boolean(effectiveComparePreviousId);
  const finalizedTimestamp = formatFinalizedTime(plan?.finalized_at ?? null);
  const hasAnyOutdatedPlan = sortedPlans.some((p) => p.outdated);
  const noCurrentPlan = sortedPlans.length > 0 && !sortedPlans.some((p) => !p.outdated);

  return (
    <div className="panel-enter" style={{ display: "flex", flexDirection: "column", gap: "20px" }}>
      <header className="page-head">
        <div>
          <h1 className="page-title">Seating workspace</h1>
          <p className="page-subtitle">
            Generate plans, adapt to late RSVPs with minimal movement, compare diffs, finalize, and
            export.
          </p>
        </div>

        <div className="page-head__actions">
          <Button
            variant="secondary"
            onClick={() => void handleRefreshReadiness()}
            disabled={readinessQuery.isFetching || isBusy}
          >
            <RefreshCw
              size={15}
              className={readinessQuery.isFetching ? "icon-spin" : ""}
              aria-hidden="true"
            />
            <span>Check readiness</span>
          </Button>
          <Button
            variant="primary"
            onClick={() => void startGenerate()}
            disabled={isBusy}
          >
            {isBusy ? (
              <Loader2 size={15} className="icon-spin" aria-hidden="true" />
            ) : (
              <Sparkles size={15} aria-hidden="true" />
            )}
            <span>
              {isSubmitting
                ? "Submitting…"
                : isBusy
                  ? "Solving…"
                  : "Generate seating plan"}
            </span>
          </Button>
        </div>
      </header>

      {/* Readiness Summary Bar */}
      <section
        className={`seating-readiness-bar ${readinessClass}`}
        aria-label="Wedding readiness status"
      >
        <div className="seating-readiness-bar__info">
          <span className="seating-readiness-bar__icon" aria-hidden="true">
            {readinessQuery.isPending ? (
              <Loader2 size={18} className="icon-spin" />
            ) : readiness?.ready ? (
              <CheckCircle2 size={18} />
            ) : readiness ? (
              <AlertTriangle size={18} />
            ) : (
              <ShieldCheck size={18} />
            )}
          </span>
          <div style={{ minWidth: 0, flex: 1 }}>
            {readinessQuery.isPending ? (
              <>
                <p className="seating-readiness-bar__title">
                  Checking readiness for input version {event.version}…
                </p>
                <p className="seating-readiness-bar__sub">
                  Verifying capacity, warm seating, wheelchair spaces, and mandatory rules.
                </p>
              </>
            ) : readinessQuery.isError ? (
              <>
                <p className="seating-readiness-bar__title" style={{ color: "var(--danger)" }}>
                  Readiness check could not complete
                </p>
                <p className="seating-readiness-bar__sub">
                  {getErrorMessage(readinessQuery.error)}
                  {readinessQuery.error instanceof ApiError && readinessQuery.error.isConflict
                    ? " Click Check readiness to reload the latest version."
                    : ""}
                </p>
              </>
            ) : readiness ? (
              <>
                <p className="seating-readiness-bar__title">
                  {readiness.ready
                    ? `Ready for seating generation (input v${readiness.event_version})`
                    : `${formatCount(readiness.blockers.length)} readiness ${readiness.blockers.length === 1 ? "blocker" : "blockers"} found (input v${readiness.event_version})`}
                </p>
                <p className="seating-readiness-bar__sub">
                  Necessary conditions only — passing readiness does not guarantee a feasible
                  solver outcome.
                </p>
                {readiness.blockers.length > 0 ? (
                  <ul className="readiness-list" style={{ marginTop: "10px" }}>
                    {readiness.blockers.map((blocker, idx) => (
                      <li
                        key={`${idx}-${blocker}`}
                        className="readiness-list__item readiness-list__item--blocker"
                      >
                        <AlertTriangle
                          size={14}
                          aria-hidden="true"
                          style={{ flexShrink: 0, marginTop: "2px" }}
                        />
                        <span>{blocker}</span>
                      </li>
                    ))}
                  </ul>
                ) : null}
                {readiness.warnings.length > 0 ? (
                  <ul className="readiness-list" style={{ marginTop: "8px" }}>
                    {readiness.warnings.map((warning, idx) => (
                      <li
                        key={`${idx}-${warning}`}
                        className="readiness-list__item readiness-list__item--warning"
                      >
                        <AlertTriangle
                          size={14}
                          aria-hidden="true"
                          style={{ flexShrink: 0, marginTop: "2px" }}
                        />
                        <span>{warning}</span>
                      </li>
                    ))}
                  </ul>
                ) : null}
              </>
            ) : null}
          </div>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" }}>
          <Badge tone="neutral" className="tabular-nums">
            Input v{event.version}
          </Badge>
          {readiness ? (
            <Badge tone={readiness.ready ? "success" : "danger"}>
              {readiness.ready ? "Ready" : "Blocked"}
            </Badge>
          ) : null}
        </div>
      </section>

      {/* Prominent Plan Outdated Banner / Adaptive Reflow Panel */}
      {sortedPlans.length > 0 && effectiveReflowSourceId ? (
        noCurrentPlan || plan?.outdated ? (
          <section
            className="outdated-banner panel-enter"
            role="status"
            aria-label="Plan outdated — adaptive reflow available"
          >
            <div className="outdated-banner__body">
              <span className="outdated-banner__icon" aria-hidden="true">
                <AlertTriangle size={20} />
              </span>
              <div className="outdated-banner__copy">
                <div className="outdated-banner__title-row">
                  <h2 className="outdated-banner__title">Plan outdated — inputs changed</h2>
                  <Badge tone="warning" className="tabular-nums">
                    Wedding v{event.version}
                    {plan ? ` vs. plan v${plan.input_version}` : ""}
                  </Badge>
                </div>
                <p className="outdated-banner__desc">
                  Guests, RSVPs, venue tables, or rules changed since the plan was created. Run
                  one-click adaptive reflow to update seating for{" "}
                  <strong className="tabular-nums">v{event.version}</strong> while preserving
                  locks and minimizing guest movement.
                </p>
              </div>
            </div>

            <div className="outdated-banner__actions">
              <label className="diff-select-label">
                <span>Reflow from:</span>
                <select
                  className="filter-select"
                  value={effectiveReflowSourceId}
                  onChange={(e) => setReflowSourceId(e.target.value)}
                  disabled={isBusy}
                >
                  {sortedPlans.map((item) => (
                    <option key={item.plan_id} value={item.plan_id}>
                      v{item.input_version} • {item.status === "finalized" ? "Finalized" : "Draft"}
                      {item.outdated ? " (Outdated)" : ""} • {item.solver_status}
                    </option>
                  ))}
                </select>
              </label>

              <Button
                variant="primary"
                onClick={() => void startReflow(effectiveReflowSourceId)}
                disabled={isBusy || !effectiveReflowSourceId}
              >
                {isBusy ? (
                  <Loader2 size={15} className="icon-spin" aria-hidden="true" />
                ) : (
                  <GitCompareArrows size={15} aria-hidden="true" />
                )}
                <span>Reflow plan now</span>
              </Button>
            </div>
          </section>
        ) : (
          <section
            className={`reflow-panel${hasAnyOutdatedPlan ? " reflow-panel--attention" : ""}`}
            aria-label="Adaptive reflow"
          >
            <div className="reflow-panel__copy">
              <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
                <h2 className="card-title" style={{ fontSize: "17px" }}>
                  Adaptive reflow
                </h2>
              </div>
              <p className="reflow-panel__desc">
                Adapt seating for current wedding inputs (
                <strong className="tabular-nums">v{event.version}</strong>) from a chosen reference
                plan, minimizing movement for continuing guests and preserving locks.
              </p>
            </div>

            <div className="reflow-panel__controls">
              <label className="diff-select-label">
                <span>Reference plan:</span>
                <select
                  className="filter-select"
                  value={effectiveReflowSourceId}
                  onChange={(e) => setReflowSourceId(e.target.value)}
                  disabled={isBusy}
                >
                  {sortedPlans.map((item) => (
                    <option key={item.plan_id} value={item.plan_id}>
                      v{item.input_version} • {item.status === "finalized" ? "Finalized" : "Draft"}
                      {item.outdated ? " (Outdated)" : ""} • {item.solver_status}
                    </option>
                  ))}
                </select>
              </label>

              <Button
                variant="secondary"
                onClick={() => void startReflow(effectiveReflowSourceId)}
                disabled={isBusy || !effectiveReflowSourceId}
              >
                {isBusy ? (
                  <Loader2 size={15} className="icon-spin" aria-hidden="true" />
                ) : (
                  <GitCompareArrows size={15} aria-hidden="true" />
                )}
                <span>Run adaptive reflow</span>
              </Button>
            </div>
          </section>
        )
      ) : null}

      {/* Submit Error */}
      {submitError ? (
        <div className="inline-alert inline-alert--danger" role="alert" style={{ justifyContent: "space-between" }}>
          <div style={{ display: "flex", alignItems: "flex-start", gap: "10px" }}>
            <AlertTriangle size={16} aria-hidden="true" className="inline-alert__icon" />
            <span>{submitError}</span>
          </div>
          <button
            type="button"
            className="icon-btn"
            onClick={clearSubmitError}
            aria-label="Dismiss error"
          >
            <X size={15} aria-hidden="true" />
          </button>
        </div>
      ) : null}

      {/* Poll Warning */}
      {pollWarning ? (
        <div className="unsaved-bar" role="alert">
          <span className="unsaved-bar__info">
            <AlertTriangle size={15} aria-hidden="true" />
            <span>{pollWarning}</span>
          </span>
          <Button variant="secondary" size="sm" onClick={resumeCheck}>
            <RefreshCw size={14} aria-hidden="true" />
            <span>Check status</span>
          </Button>
        </div>
      ) : null}

      {/* Active or Recent Optimization Job Status */}
      {activeJob ? (
        <JobStatusBanner job={activeJob} onDismiss={dismissJobBanner} />
      ) : null}

      {/* Plan History + Detail */}
      {plansQuery.isPending ? (
        <LoadingState label="Loading saved seating plans…" cards={3} />
      ) : plansQuery.isError ? (
        <ErrorState
          title="Unable to load seating plans"
          message={getErrorMessage(plansQuery.error)}
          onRetry={() => void plansQuery.refetch()}
          retryLabel="Try again"
        />
      ) : sortedPlans.length === 0 ? (
        <EmptyState
          icon={<LayoutGrid size={22} />}
          title="No seating plans generated yet"
          message="Review readiness above and click Generate seating plan to compute table assignments for confirmed guests."
          action={
            <Button variant="primary" onClick={() => void startGenerate()} disabled={isBusy}>
              <Sparkles size={15} aria-hidden="true" />
              <span>Generate seating plan</span>
            </Button>
          }
        />
      ) : (
        <>
          <PlanHistoryBar
            plans={sortedPlans}
            selectedPlanId={effectivePlanId}
            onSelectPlan={handleSelectPlan}
          />

          {planDetailQuery.isPending ? (
            <LoadingState label="Loading seating plan snapshot…" cards={3} />
          ) : planDetailQuery.isError ? (
            <ErrorState
              title="Unable to load seating plan details"
              message={getErrorMessage(planDetailQuery.error)}
              onRetry={() => void planDetailQuery.refetch()}
              retryLabel="Try again"
            />
          ) : plan && snapshotMetrics ? (
            <div style={{ display: "flex", flexDirection: "column", gap: "18px" }}>
              {plan.outdated ? (
                <div className="snapshot-banner" role="status">
                  <span style={{ display: "inline-flex", alignItems: "center", gap: "8px" }}>
                    <AlertTriangle size={16} aria-hidden="true" />
                    <span>
                      <strong>Outdated snapshot (read-only):</strong> Generated for input{" "}
                      <strong className="tabular-nums">v{plan.input_version}</strong> (current
                      wedding is <strong className="tabular-nums">v{event.version}</strong>).
                      Finalization and CSV export are disabled until refreshed.
                    </span>
                  </span>
                  <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
                    <Badge tone="warning">Historical snapshot</Badge>
                    <Button
                      variant="primary"
                      size="sm"
                      onClick={() => void startReflow(plan.plan_id)}
                      disabled={isBusy}
                    >
                      {isBusy ? (
                        <Loader2 size={14} className="icon-spin" aria-hidden="true" />
                      ) : (
                        <GitCompareArrows size={14} aria-hidden="true" />
                      )}
                      <span>Reflow this plan</span>
                    </Button>
                  </div>
                </div>
              ) : isPlanFinalized ? (
                <div className="finalized-banner" role="status">
                  <span style={{ display: "inline-flex", alignItems: "center", gap: "8px" }}>
                    <Lock size={15} aria-hidden="true" />
                    <span>
                      <strong>Finalized plan (read-only):</strong>
                      {finalizedTimestamp ? ` Finalized ${finalizedTimestamp}.` : ""} Confirmed
                      guests can now view their table assignment in Guest Preview.
                    </span>
                  </span>
                  <Badge tone="success">Published to guests</Badge>
                </div>
              ) : null}

              {/* Plan Lifecycle Action Bar (Finalize, Export CSV, Compare) */}
              <div className="plan-action-bar">
                <div className="plan-action-bar__meta">
                  <Badge tone={isPlanFinalized ? "success" : "neutral"}>
                    {isPlanFinalized ? "Finalized" : "Draft"}
                  </Badge>
                  <Badge tone={isPlanCurrent ? "success" : "warning"}>
                    {isPlanCurrent ? "Current" : "Outdated"}
                  </Badge>
                  <span style={{ fontSize: "13px", color: "var(--muted)" }} className="tabular-nums">
                    Snapshot v{plan.input_version}
                  </span>
                </div>

                <div className="plan-action-bar__buttons">
                  {canCompare ? (
                    <Button
                      variant={compareOpen ? "primary" : "secondary"}
                      size="sm"
                      onClick={() => setCompareOpen((prev) => !prev)}
                    >
                      <GitCompareArrows size={14} aria-hidden="true" />
                      <span>{compareOpen ? "Hide comparison" : "Compare plans"}</span>
                    </Button>
                  ) : null}

                  {canFinalize ? (
                    <Button
                      variant="primary"
                      size="sm"
                      onClick={() => {
                        setFinalizeError(null);
                        setFinalizeOpen(true);
                      }}
                      disabled={finalizeMutation.isPending}
                    >
                      <CheckCircle2 size={14} aria-hidden="true" />
                      <span>Finalize plan</span>
                    </Button>
                  ) : null}

                  {canExport ? (
                    <Button
                      variant="primary"
                      size="sm"
                      onClick={() => exportMutation.mutate(plan.plan_id)}
                      disabled={exportMutation.isPending}
                    >
                      {exportMutation.isPending ? (
                        <Loader2 size={14} className="icon-spin" aria-hidden="true" />
                      ) : (
                        <Download size={14} aria-hidden="true" />
                      )}
                      <span>{exportMutation.isPending ? "Exporting…" : "Export CSV"}</span>
                    </Button>
                  ) : null}
                </div>
              </div>

              {planActionError ? (
                <div className="inline-alert inline-alert--danger" role="alert" style={{ justifyContent: "space-between" }}>
                  <div style={{ display: "flex", alignItems: "flex-start", gap: "10px" }}>
                    <AlertTriangle size={16} aria-hidden="true" className="inline-alert__icon" />
                    <span>{planActionError}</span>
                  </div>
                  <button
                    type="button"
                    className="icon-btn"
                    onClick={() => setPlanActionError(null)}
                    aria-label="Dismiss error"
                  >
                    <X size={15} aria-hidden="true" />
                  </button>
                </div>
              ) : null}

              {/* Before/After Comparison View */}
              {compareOpen && effectiveComparePreviousId ? (
                <PlanDiffComparison
                  eventId={event.event_id}
                  currentPlan={plan}
                  plans={sortedPlans}
                  previousPlanId={effectiveComparePreviousId}
                  onChangePreviousPlanId={(id) => setComparePreviousPlanId(id)}
                  onClose={() => setCompareOpen(false)}
                />
              ) : null}

              {/* Explainability & Validation Summary */}
              <section aria-label="Plan validation and solver summary" className="explain-grid">
                <article className="explain-card">
                  <span className="explain-card__label">Independent validation</span>
                  <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
                    <Badge
                      tone={plan.validation_report.valid ? "success" : "danger"}
                      icon={
                        plan.validation_report.valid ? (
                          <CheckCircle2 size={13} />
                        ) : (
                          <XCircle size={13} />
                        )
                      }
                    >
                      {plan.validation_report.valid ? "Valid plan" : "Invalid plan"}
                    </Badge>
                  </div>
                  <span className="explain-card__hint tabular-nums">
                    {plan.validation_report.violations.length === 0
                      ? "All mandatory rules and capacities verified"
                      : `${formatCount(plan.validation_report.violations.length)} rule ${plan.validation_report.violations.length === 1 ? "violation" : "violations"} reported`}
                  </span>
                </article>

                <article className="explain-card">
                  <span className="explain-card__label">Solver outcome</span>
                  <div>
                    <Badge tone={getSolverBadgeTone(plan.solver_status)}>
                      {plan.solver_status}
                    </Badge>
                  </div>
                  <span className="explain-card__hint">
                    {describeSolverStatus(plan.solver_status)}
                  </span>
                </article>

                <article className="explain-card">
                  <span className="explain-card__label">Preference score</span>
                  <div
                    className={`explain-card__value tabular-nums${plan.preference_score === null ? " explain-card__value--sm" : ""}`}
                  >
                    {plan.preference_score !== null
                      ? plan.preference_score.toFixed(1)
                      : "No applicable preferences"}
                  </div>
                  <span className="explain-card__hint">
                    {plan.preference_score !== null
                      ? "Weighted preference satisfaction (0–100)"
                      : "No scored preferences in this snapshot"}
                  </span>
                </article>

                <article className="explain-card">
                  <span className="explain-card__label">Confirmed assigned</span>
                  <div className="explain-card__value tabular-nums">
                    {formatCount(snapshotMetrics.assignedDistinctCount)} /{" "}
                    {formatCount(snapshotMetrics.confirmedGuestsInSnapshot)}
                  </div>
                  <span className="explain-card__hint tabular-nums">
                    {snapshotMetrics.lockedCount > 0
                      ? `${formatCount(snapshotMetrics.lockedCount)} locked ${snapshotMetrics.lockedCount === 1 ? "assignment" : "assignments"}`
                      : "Snapshot confirmed guests"}
                  </span>
                </article>

                <article className="explain-card">
                  <span className="explain-card__label">Seat utilization</span>
                  <div className="explain-card__value tabular-nums">
                    {snapshotMetrics.utilizationPct !== null
                      ? `${snapshotMetrics.utilizationPct}%`
                      : "N/A"}
                  </div>
                  <span className="explain-card__hint tabular-nums">
                    {formatCount(snapshotMetrics.assignedDistinctCount)} of{" "}
                    {formatCount(snapshotMetrics.availableCapacity)} available seats
                  </span>
                </article>
              </section>

              {plan.validation_report.violations.length > 0 ? (
                <div className="inline-alert inline-alert--danger" role="alert">
                  <AlertTriangle size={16} aria-hidden="true" className="inline-alert__icon" />
                  <div>
                    <strong>Independent validation reported violations</strong>
                    <ul style={{ margin: "6px 0 0", paddingLeft: "18px" }}>
                      {plan.validation_report.violations.map((violation, idx) => (
                        <li key={`${idx}-${violation}`}>{violation}</li>
                      ))}
                    </ul>
                  </div>
                </div>
              ) : null}

              {/* Guest Locator Search */}
              <div className="guest-locator">
                <div className="guest-locator__input-wrap">
                  <Search size={15} className="search-wrap__icon" aria-hidden="true" />
                  <label htmlFor="seating-guest-locator" className="sr-only">
                    Find guest in this seating plan
                  </label>
                  <input
                    id="seating-guest-locator"
                    type="search"
                    className="input-control"
                    value={guestSearch}
                    onFocus={() => setGuestSearchFocused(true)}
                    onBlur={() => {
                      window.setTimeout(() => setGuestSearchFocused(false), 160);
                    }}
                    onChange={(e) => {
                      setGuestSearch(e.target.value);
                      setGuestSearchFocused(true);
                    }}
                    placeholder="Find a guest in this plan to highlight their table…"
                  />

                  {guestSearchFocused && guestSearch.trim().length > 0 ? (
                    <div
                      className="guest-locator__results"
                      role="listbox"
                      aria-label="Matching guests in plan snapshot"
                    >
                      {guestMatches.length === 0 ? (
                        <div style={{ padding: "12px", fontSize: "13px", color: "var(--muted)" }}>
                          No guests in this snapshot match “{guestSearch}”.
                        </div>
                      ) : (
                        guestMatches.map((guest) => {
                          const assignedTableId =
                            snapshotMetrics.tableIdByGuestId[guest.guest_id];
                          const assignedTable = assignedTableId
                            ? snapshotMetrics.tableById[assignedTableId]
                            : null;
                          const familyName = guest.family_group_id
                            ? familyNameById[guest.family_group_id] ?? null
                            : null;

                          return (
                            <button
                              key={guest.guest_id}
                              type="button"
                              role="option"
                              aria-selected={highlightedGuestId === guest.guest_id}
                              className="guest-locator__option"
                              onMouseDown={(e) => {
                                e.preventDefault();
                                handlePickSearchedGuest(guest.guest_id);
                              }}
                              onClick={() => handlePickSearchedGuest(guest.guest_id)}
                            >
                              <span>
                                <strong>{guest.name}</strong>
                                {familyName ? (
                                  <span style={{ color: "var(--muted)" }}> • {familyName}</span>
                                ) : null}
                              </span>
                              <span>
                                {assignedTable ? (
                                  <Badge tone="primary">{assignedTable.name}</Badge>
                                ) : (
                                  <Badge tone="neutral">
                                    {guest.rsvp_status === RSVPStatus.CONFIRMED
                                      ? "Unassigned"
                                      : guest.rsvp_status}
                                  </Badge>
                                )}
                              </span>
                            </button>
                          );
                        })
                      )}
                    </div>
                  ) : null}
                </div>

                {highlightedGuest ? (
                  <div style={{ display: "inline-flex", alignItems: "center", gap: "6px", flexWrap: "wrap" }}>
                    <Badge tone="primary">
                      {highlightedGuest.name}
                      {highlightedTableId && snapshotMetrics.tableById[highlightedTableId]
                        ? ` → ${snapshotMetrics.tableById[highlightedTableId].name}`
                        : ` (${highlightedGuest.rsvp_status}, not assigned)`}
                    </Badge>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => {
                        setHighlightedGuestId(null);
                        setGuestSearch("");
                      }}
                    >
                      <X size={14} aria-hidden="true" />
                      <span>Clear</span>
                    </Button>
                  </div>
                ) : null}
              </div>

              {/* Current Draft Manual Move Controls (strictly omitted for finalized/outdated plans) */}
              {isCurrentDraft ? (
                <ManualMovePanel
                  key={`move-${plan.plan_id}`}
                  eventId={event.event_id}
                  plan={plan}
                  snapshotMetrics={snapshotMetrics}
                  selectedGuestId={moveGuestId}
                  onChangeGuestId={setMoveGuestId}
                  disabled={lockMutation.isPending || isBusy}
                  onDraftCreated={handleDraftCreated}
                  onConflictError={handleConflictRefresh}
                />
              ) : null}

              {/* Interactive Snapshot VenueMap + Selected Table Inspector */}
              <div className="venue-layout">
                <Card>
                  <CardHeader
                    title="Seating map"
                    subtitle={`Snapshot v${plan.input_version} • ${isPlanFinalized ? "Finalized plan" : "Draft plan"}`}
                    action={
                      <div style={{ display: "flex", gap: "6px", flexWrap: "wrap" }}>
                        <Badge tone={isPlanFinalized ? "success" : "neutral"}>
                          {isPlanFinalized ? "Finalized" : "Draft"}
                        </Badge>
                        {plan.outdated ? (
                          <Badge tone="warning">Outdated</Badge>
                        ) : (
                          <Badge tone="success">Current</Badge>
                        )}
                      </div>
                    }
                  />
                  <CardBody>
                    <VenueMap
                      key={plan.plan_id}
                      tables={snapshotMetrics.mapTables}
                      selectedKey={effectiveSelectedTableId}
                      onSelectTable={(key) => setSelectedTableId(key)}
                      occupiedByKey={snapshotMetrics.occupiedByTableId}
                      lockedCountByKey={snapshotMetrics.lockedCountByTableId}
                      wheelchairOccupiedByKey={snapshotMetrics.wheelchairOccupiedByTableId}
                      violationKeys={snapshotMetrics.violationTableIds}
                      focusKey={highlightedTableId}
                      showSearch={true}
                      showFilters={true}
                      ariaLabel="Seating plan table map"
                    />
                  </CardBody>
                </Card>

                <TableInspector
                  table={selectedTable}
                  assignedGuests={
                    selectedTable
                      ? snapshotMetrics.assignmentsByTableId[selectedTable.table_id] ?? []
                      : []
                  }
                  familyNameById={familyNameById}
                  highlightedGuestId={highlightedGuestId}
                  tableViolations={
                    selectedTable
                      ? snapshotMetrics.violationReasonsByTableId[selectedTable.table_id] ?? []
                      : []
                  }
                  canEditDraft={isCurrentDraft}
                  isEditBusy={lockMutation.isPending || isBusy}
                  busyLockGuestId={
                    lockMutation.isPending ? (lockMutation.variables?.guestId ?? null) : null
                  }
                  selectedMoveGuestId={isCurrentDraft ? moveGuestId : null}
                  onToggleLock={(guestId, locked) => {
                    if (!isCurrentDraft || !plan) return;
                    setPlanActionError(null);
                    lockMutation.mutate({ planId: plan.plan_id, guestId, locked });
                  }}
                  onSelectGuestForMove={(guestId) => {
                    setMoveGuestId(guestId);
                    const selectEl = document.getElementById("manual-move-guest");
                    if (selectEl) {
                      selectEl.scrollIntoView({ behavior: "smooth", block: "center" });
                      selectEl.focus({ preventScroll: true });
                    }
                  }}
                />
              </div>
            </div>
          ) : null}
        </>
      )}

      <ConfirmDialog
        open={finalizeOpen}
        onClose={() => {
          if (!finalizeMutation.isPending) {
            setFinalizeOpen(false);
            setFinalizeError(null);
          }
        }}
        onConfirm={() => {
          if (plan) finalizeMutation.mutate(plan.plan_id);
        }}
        title="Finalize seating plan?"
        message={
          plan
            ? `Publish this seating plan (input v${plan.input_version})? Finalized plans become read-only, enable CSV export, and are shown to confirmed guests in Guest Preview. Earlier finalized plans remain preserved in history.`
            : ""
        }
        confirmLabel="Finalize plan"
        tone="primary"
        isLoading={finalizeMutation.isPending}
        errorMessage={finalizeError}
      />
    </div>
  );
}
