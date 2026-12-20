import { useQuery } from "@tanstack/react-query";
import {
  Accessibility,
  AlertTriangle,
  ArrowRight,
  Calendar,
  CheckCircle2,
  Compass,
  Flame,
  LayoutGrid,
  Pencil,
  Users,
} from "lucide-react";
import { useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { getEventSummary, listEventPlans } from "../../api/events";
import type { SeatingPlanSummary, WeddingEvent } from "../../api/types";
import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { Card, CardBody, CardHeader } from "../../components/Card";
import { ErrorState, LoadingState } from "../../components/StatePanel";
import { queryKeys } from "../../hooks/queryKeys";
import {
  formatCount,
  formatEventStatus,
  formatWeddingDate,
  getErrorMessage,
} from "../../lib/format";
import { WeddingFormModal } from "../events/WeddingFormModal";

function pct(part: number, total: number): number {
  if (total <= 0) return 0;
  return Math.round((part / total) * 100);
}

function selectPrimaryPlan(plans: SeatingPlanSummary[]): SeatingPlanSummary | null {
  if (plans.length === 0) return null;
  const currentFinalized = plans.find((plan) => plan.status === "finalized" && !plan.outdated);
  if (currentFinalized) return currentFinalized;
  const currentDraft = plans.find((plan) => !plan.outdated);
  if (currentDraft) return currentDraft;
  return plans[plans.length - 1] ?? null;
}

export function OverviewPage() {
  const event = useOutletContext<WeddingEvent>();
  const [editOpen, setEditOpen] = useState(false);

  const summaryQuery = useQuery({
    queryKey: queryKeys.summary(event.event_id),
    queryFn: ({ signal }) => getEventSummary(event.event_id, signal),
  });

  const plansQuery = useQuery({
    queryKey: queryKeys.plans(event.event_id),
    queryFn: ({ signal }) => listEventPlans(event.event_id, signal),
  });

  const encodedEventId = encodeURIComponent(event.event_id);
  const summary = summaryQuery.data;
  const plans = plansQuery.data ?? [];
  const primaryPlan = selectPrimaryPlan(plans);

  const seatShortage =
    summary && summary.table_count > 0 && summary.confirmed_guests > summary.available_seats
      ? summary.confirmed_guests - summary.available_seats
      : 0;

  const confirmedPct = summary ? pct(summary.confirmed_guests, summary.total_guests) : 0;
  const pendingPct = summary ? pct(summary.pending_guests, summary.total_guests) : 0;
  const declinedPct = summary ? pct(summary.declined_guests, summary.total_guests) : 0;

  const occupancyPct =
    summary && summary.available_seats > 0
      ? Math.min(100, Math.round((summary.confirmed_guests / summary.available_seats) * 100))
      : 0;
  const warmSharePct =
    summary && summary.available_seats > 0
      ? Math.min(100, Math.round((summary.warm_seats / summary.available_seats) * 100))
      : 0;
  const wheelchairSharePct =
    summary && summary.available_seats > 0
      ? Math.min(100, Math.round((summary.wheelchair_spaces / summary.available_seats) * 100))
      : 0;

  const primaryCta = !summary
    ? { label: "Manage guests", to: `/organizer/${encodedEventId}/guests` }
    : summary.total_guests === 0
      ? { label: "Add guests", to: `/organizer/${encodedEventId}/guests` }
      : summary.table_count === 0
        ? { label: "Set up venue", to: `/organizer/${encodedEventId}/venue` }
        : { label: "Open seating", to: `/organizer/${encodedEventId}/seating` };

  return (
    <div className="panel-enter" style={{ display: "flex", flexDirection: "column", gap: "24px" }}>
      <header className="page-head">
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap", marginBottom: "6px" }}>
            <Badge tone={event.status === "finalized" ? "success" : "gold"}>
              {formatEventStatus(event.status)}
            </Badge>
            <span style={{ display: "inline-flex", alignItems: "center", gap: "5px", fontSize: "13px", color: "var(--muted)" }}>
              <Calendar size={14} aria-hidden="true" />
              <span>{formatWeddingDate(event.wedding_date)}</span>
            </span>
          </div>
          <h1 className="page-title">{event.name}</h1>
          <p className="page-subtitle">
            Live attendance, venue capacity, and seating readiness for your celebration.
          </p>
        </div>

        <div className="page-head__actions">
          <Button variant="secondary" onClick={() => setEditOpen(true)}>
            <Pencil size={15} aria-hidden="true" />
            <span>Edit details</span>
          </Button>
          <Link to={primaryCta.to} className="btn btn--primary">
            <span>{primaryCta.label}</span>
            <ArrowRight size={15} aria-hidden="true" />
          </Link>
        </div>
      </header>

      {summaryQuery.isPending ? (
        <LoadingState label="Loading wedding summary…" cards={4} />
      ) : summaryQuery.isError && !summaryQuery.data ? (
        <ErrorState
          title="Unable to load wedding summary"
          message={getErrorMessage(summaryQuery.error)}
          error={summaryQuery.error}
          onRetry={() => void summaryQuery.refetch()}
          retryLabel="Try again"
        />
      ) : summary ? (
        <>
          <section aria-label="Wedding summary metrics" className="kpi-grid">
            <article className="kpi-card">
              <div className="kpi-card__top">
                <span className="kpi-card__label">Total guests</span>
                <span className="kpi-card__icon" aria-hidden="true">
                  <Users size={16} />
                </span>
              </div>
              <div className="kpi-card__value tabular-nums">
                {formatCount(summary.total_guests)}
              </div>
              <div className="kpi-card__meta tabular-nums">
                {event.expected_guests > 0
                  ? `Target: ${formatCount(event.expected_guests)} expected`
                  : "No expected guest target set"}
              </div>
            </article>

            <article className="kpi-card">
              <div className="kpi-card__top">
                <span className="kpi-card__label">Confirmed</span>
                <span className="kpi-card__icon kpi-card__icon--success" aria-hidden="true">
                  <CheckCircle2 size={16} />
                </span>
              </div>
              <div className="kpi-card__value tabular-nums">
                {formatCount(summary.confirmed_guests)}
              </div>
              <div className="kpi-card__meta tabular-nums">
                {summary.total_guests > 0
                  ? `${confirmedPct}% of guest list confirmed`
                  : "Waiting for guest responses"}
              </div>
            </article>

            <article className="kpi-card">
              <div className="kpi-card__top">
                <span className="kpi-card__label">Available seats</span>
                <span className="kpi-card__icon kpi-card__icon--info" aria-hidden="true">
                  <Compass size={16} />
                </span>
              </div>
              <div className="kpi-card__value tabular-nums">
                {formatCount(summary.available_seats)}
              </div>
              <div className="kpi-card__meta tabular-nums">
                Across {formatCount(summary.table_count)}{" "}
                {summary.table_count === 1 ? "table" : "tables"}
              </div>
            </article>

            <article className="kpi-card">
              <div className="kpi-card__top">
                <span className="kpi-card__label">Warm-zone seats</span>
                <span className="kpi-card__icon kpi-card__icon--warning" aria-hidden="true">
                  <Flame size={16} />
                </span>
              </div>
              <div className="kpi-card__value tabular-nums">
                {formatCount(summary.warm_seats)}
              </div>
              <div className="kpi-card__meta tabular-nums">
                Across available warm tables
              </div>
            </article>

            <article className="kpi-card">
              <div className="kpi-card__top">
                <span className="kpi-card__label">Wheelchair spaces</span>
                <span className="kpi-card__icon kpi-card__icon--info" aria-hidden="true">
                  <Accessibility size={16} />
                </span>
              </div>
              <div className="kpi-card__value tabular-nums">
                {formatCount(summary.wheelchair_spaces)}
              </div>
              <div className="kpi-card__meta tabular-nums">
                Counted within table capacity
              </div>
            </article>
          </section>

          <section className="overview-grid">
            <Card>
              <CardHeader
                title="RSVP breakdown"
                subtitle="Only confirmed guests are included in seating plans."
                action={
                  <Link to={`/organizer/${encodedEventId}/guests`} className="btn btn--ghost btn--sm">
                    <span>Manage guests</span>
                  </Link>
                }
              />
              <CardBody>
                {summary.total_guests === 0 ? (
                  <div style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
                    <p style={{ fontSize: "14px", color: "var(--muted)" }}>
                      No guests have been added yet. Add guests individually or import a CSV to
                      track confirmations.
                    </p>
                    <div>
                      <Link
                        to={`/organizer/${encodedEventId}/guests`}
                        className="btn btn--secondary btn--sm"
                      >
                        <Users size={14} aria-hidden="true" />
                        <span>Go to guests</span>
                      </Link>
                    </div>
                  </div>
                ) : (
                  <>
                    <div
                      className="viz-bar viz-bar--lg"
                      role="img"
                      aria-label={`Confirmed ${summary.confirmed_guests}, pending ${summary.pending_guests}, declined ${summary.declined_guests}`}
                    >
                      {summary.confirmed_guests > 0 ? (
                        <div
                          className="viz-bar__seg viz-bar__seg--confirmed"
                          style={{ width: `${(summary.confirmed_guests / summary.total_guests) * 100}%` }}
                        />
                      ) : null}
                      {summary.pending_guests > 0 ? (
                        <div
                          className="viz-bar__seg viz-bar__seg--pending"
                          style={{ width: `${(summary.pending_guests / summary.total_guests) * 100}%` }}
                        />
                      ) : null}
                      {summary.declined_guests > 0 ? (
                        <div
                          className="viz-bar__seg viz-bar__seg--declined"
                          style={{ width: `${(summary.declined_guests / summary.total_guests) * 100}%` }}
                        />
                      ) : null}
                    </div>

                    <div className="viz-legend">
                      <div className="viz-legend__item">
                        <span className="viz-legend__head">
                          <span className="viz-dot viz-dot--confirmed" aria-hidden="true" />
                          Confirmed
                        </span>
                        <span className="viz-legend__value tabular-nums">
                          {formatCount(summary.confirmed_guests)}
                        </span>
                        <span className="viz-legend__pct tabular-nums">{confirmedPct}%</span>
                      </div>

                      <div className="viz-legend__item">
                        <span className="viz-legend__head">
                          <span className="viz-dot viz-dot--pending" aria-hidden="true" />
                          Pending
                        </span>
                        <span className="viz-legend__value tabular-nums">
                          {formatCount(summary.pending_guests)}
                        </span>
                        <span className="viz-legend__pct tabular-nums">{pendingPct}%</span>
                      </div>

                      <div className="viz-legend__item">
                        <span className="viz-legend__head">
                          <span className="viz-dot viz-dot--declined" aria-hidden="true" />
                          Declined
                        </span>
                        <span className="viz-legend__value tabular-nums">
                          {formatCount(summary.declined_guests)}
                        </span>
                        <span className="viz-legend__pct tabular-nums">{declinedPct}%</span>
                      </div>
                    </div>
                  </>
                )}
              </CardBody>
            </Card>

            <Card>
              <CardHeader
                title="Venue capacity"
                subtitle="Wheelchair spaces are counted within total table capacity."
                action={
                  <Link to={`/organizer/${encodedEventId}/venue`} className="btn btn--ghost btn--sm">
                    <span>Open venue</span>
                  </Link>
                }
              />
              <CardBody>
                {summary.table_count === 0 ? (
                  <div style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
                    <p style={{ fontSize: "14px", color: "var(--muted)" }}>
                      No venue tables configured yet. Set up tables, thermal zones, and wheelchair
                      spaces in Venue.
                    </p>
                    <div>
                      <Link
                        to={`/organizer/${encodedEventId}/venue`}
                        className="btn btn--secondary btn--sm"
                      >
                        <Compass size={14} aria-hidden="true" />
                        <span>Open venue</span>
                      </Link>
                    </div>
                  </div>
                ) : (
                  <div className="capacity-list">
                    <div className="capacity-row">
                      <div className="capacity-row__head">
                        <span className="capacity-row__label">Confirmed guests vs. available seats</span>
                        <span className="capacity-row__value tabular-nums">
                          {formatCount(summary.confirmed_guests)} / {formatCount(summary.available_seats)}
                        </span>
                      </div>
                      <div className="viz-bar">
                        <div
                          className={`viz-bar__seg ${seatShortage > 0 ? "viz-bar__seg--danger" : "viz-bar__seg--primary"}`}
                          style={{ width: `${occupancyPct}%` }}
                        />
                      </div>
                    </div>

                    <div className="capacity-row">
                      <div className="capacity-row__head">
                        <span className="capacity-row__label">Warm-zone seats</span>
                        <span className="capacity-row__value tabular-nums">
                          {formatCount(summary.warm_seats)} of {formatCount(summary.available_seats)}
                        </span>
                      </div>
                      <div className="viz-bar">
                        <div
                          className="viz-bar__seg viz-bar__seg--warm"
                          style={{ width: `${warmSharePct}%` }}
                        />
                      </div>
                    </div>

                    <div className="capacity-row">
                      <div className="capacity-row__head">
                        <span className="capacity-row__label">Wheelchair spaces</span>
                        <span className="capacity-row__value tabular-nums">
                          {formatCount(summary.wheelchair_spaces)} of {formatCount(summary.available_seats)}
                        </span>
                      </div>
                      <div className="viz-bar">
                        <div
                          className="viz-bar__seg viz-bar__seg--info"
                          style={{ width: `${wheelchairSharePct}%` }}
                        />
                      </div>
                    </div>

                    {seatShortage > 0 ? (
                      <div className="inline-alert inline-alert--danger" role="status">
                        <AlertTriangle size={16} aria-hidden="true" className="inline-alert__icon" />
                        <span>
                          Short by <strong>{formatCount(seatShortage)}</strong>{" "}
                          {seatShortage === 1 ? "seat" : "seats"} for currently confirmed guests.
                        </span>
                      </div>
                    ) : (
                      <div className="inline-alert inline-alert--success" role="status">
                        <CheckCircle2 size={16} aria-hidden="true" className="inline-alert__icon" />
                        <span>
                          {formatCount(summary.available_seats - summary.confirmed_guests)} spare{" "}
                          {summary.available_seats - summary.confirmed_guests === 1 ? "seat" : "seats"}{" "}
                          available across active tables.
                        </span>
                      </div>
                    )}
                  </div>
                )}
              </CardBody>
            </Card>
          </section>

          <Card>
            <CardHeader
              title="Seating plan status"
              subtitle={
                plansQuery.isPending
                  ? "Checking saved seating plans…"
                  : primaryPlan
                    ? `Latest plan reflects input version ${primaryPlan.input_version}.`
                    : "No seating plan has been generated for this wedding yet."
              }
              action={
                primaryPlan ? (
                  <div style={{ display: "flex", gap: "6px", flexWrap: "wrap" }}>
                    <Badge tone={primaryPlan.status === "finalized" ? "success" : "neutral"}>
                      {primaryPlan.status === "finalized" ? "Finalized" : "Draft"}
                    </Badge>
                    {primaryPlan.outdated ? (
                      <Badge tone="warning" icon={<AlertTriangle size={12} />}>
                        Outdated
                      </Badge>
                    ) : (
                      <Badge tone="success" icon={<CheckCircle2 size={12} />}>
                        Current
                      </Badge>
                    )}
                  </div>
                ) : (
                  <Badge tone="neutral">No plan yet</Badge>
                )
              }
            />
            <CardBody>
              {plansQuery.isPending ? (
                <LoadingState label="Checking saved seating plans…" cards={1} />
              ) : plansQuery.isError && !plansQuery.data ? (
                <ErrorState
                  title="Unable to check seating plan history"
                  message={getErrorMessage(plansQuery.error)}
                  error={plansQuery.error}
                  onRetry={() => void plansQuery.refetch()}
                  retryLabel="Try again"
                />
              ) : primaryPlan ? (
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "16px", flexWrap: "wrap" }}>
                  <div style={{ display: "flex", flexDirection: "column", gap: "4px" }}>
                    <p style={{ fontSize: "14px", color: "var(--text)" }}>
                      {primaryPlan.outdated
                        ? "Guest or venue inputs changed since this plan was created. Review and generate an updated seating plan in the Seating workspace."
                        : primaryPlan.status === "finalized"
                          ? "This finalized plan matches the latest wedding inputs."
                          : "A current draft seating plan is ready for review."}
                    </p>
                    <p style={{ fontSize: "13px", color: "var(--muted)" }} className="tabular-nums">
                      Solver result: <strong>{primaryPlan.solver_status}</strong>
                      {" • "}
                      Preference score:{" "}
                      <strong>
                        {primaryPlan.preference_score === null
                          ? "No applicable preferences"
                          : `${primaryPlan.preference_score.toFixed(1)}`}
                      </strong>
                    </p>
                  </div>
                  <Link
                    to={`/organizer/${encodedEventId}/seating`}
                    className="btn btn--secondary btn--sm"
                  >
                    <LayoutGrid size={14} aria-hidden="true" />
                    <span>Open seating</span>
                  </Link>
                </div>
              ) : (
                <div className="plan-checklist">
                  <Link
                    to={`/organizer/${encodedEventId}/guests`}
                    className={`plan-step${summary.total_guests > 0 ? " plan-step--done" : ""}`}
                  >
                    <span className="plan-step__index">Step 1</span>
                    <span className="plan-step__title">Guests &amp; families</span>
                    <span className="plan-step__meta tabular-nums">
                      {formatCount(summary.total_guests)} added
                    </span>
                  </Link>

                  <Link
                    to={`/organizer/${encodedEventId}/venue`}
                    className={`plan-step${summary.table_count > 0 ? " plan-step--done" : ""}`}
                  >
                    <span className="plan-step__index">Step 2</span>
                    <span className="plan-step__title">Venue tables</span>
                    <span className="plan-step__meta tabular-nums">
                      {formatCount(summary.table_count)} configured
                    </span>
                  </Link>

                  <Link to={`/organizer/${encodedEventId}/rules`} className="plan-step">
                    <span className="plan-step__index">Step 3</span>
                    <span className="plan-step__title">Seating rules</span>
                    <span className="plan-step__meta">Together &amp; separate</span>
                  </Link>

                  <Link to={`/organizer/${encodedEventId}/seating`} className="plan-step">
                    <span className="plan-step__index">Step 4</span>
                    <span className="plan-step__title">Generate plan</span>
                    <span className="plan-step__meta">Review &amp; finalize</span>
                  </Link>
                </div>
              )}
            </CardBody>
          </Card>
        </>
      ) : null}

      <WeddingFormModal
        open={editOpen}
        event={event}
        onClose={() => setEditOpen(false)}
      />
    </div>
  );
}
