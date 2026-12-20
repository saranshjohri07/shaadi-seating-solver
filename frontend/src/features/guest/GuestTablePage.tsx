import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Accessibility,
  CalendarCheck,
  CheckCircle2,
  Clock,
  Flame,
  MapPin,
  RefreshCw,
} from "lucide-react";
import { Link, useOutletContext } from "react-router-dom";
import { ApiError } from "../../api/client";
import { getLatestFinalizedPlan } from "../../api/seating";
import { RSVPStatus, WarmRequirement, Zone } from "../../api/types";
import type { GuestOutletContext } from "../../app/GuestShell";
import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { ErrorState, LoadingState } from "../../components/StatePanel";
import { VenueMap } from "../../components/VenueMap";
import { queryKeys } from "../../hooks/queryKeys";
import { getErrorMessage } from "../../lib/format";
import type { MapTableDatum } from "../../lib/venueLayout";

const ZONE_LABELS: Record<Zone, string> = {
  [Zone.WARM]: "Warm zone",
  [Zone.NORMAL]: "Normal zone",
  [Zone.DRAUGHT]: "Draught zone",
};

export function GuestTablePage() {
  const { event, guest } = useOutletContext<GuestOutletContext>();
  const queryClient = useQueryClient();

  const isConfirmed = guest.rsvp_status === RSVPStatus.CONFIRMED;
  const rsvpHref = `/guest/${encodeURIComponent(event.event_id)}/${encodeURIComponent(guest.guest_id)}`;

  const latestFinalizedQuery = useQuery({
    queryKey: queryKeys.latestFinalized(event.event_id),
    queryFn: ({ signal }) => getLatestFinalizedPlan(event.event_id, signal),
    enabled: isConfirmed,
    retry: false,
    refetchOnMount: "always",
    refetchOnWindowFocus: true,
  });

  const handleRefresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.event(event.event_id) }),
      queryClient.invalidateQueries({
        queryKey: queryKeys.guest(event.event_id, guest.guest_id),
      }),
    ]);
    if (isConfirmed) {
      await latestFinalizedQuery.refetch();
    }
  };

  if (!isConfirmed) {
    return (
      <section className="guest-card panel-enter" aria-labelledby="guest-table-heading">
        <div className="guest-card__head">
          <h2 id="guest-table-heading" className="guest-card__title">
            Your table
          </h2>
          <Badge tone={guest.rsvp_status === RSVPStatus.DECLINED ? "danger" : "warning"}>
            {guest.rsvp_status === RSVPStatus.DECLINED ? "Declined" : "Pending"}
          </Badge>
        </div>

        <p style={{ fontSize: "14px", color: "var(--muted)" }}>
          {guest.rsvp_status === RSVPStatus.DECLINED
            ? "Your RSVP is currently marked as unable to attend, so no table is reserved."
            : "Only confirmed guests are placed at a table. Confirm your RSVP so the organizer can include you in the seating plan."}
        </p>

        <Link to={rsvpHref} className="btn btn--primary btn--touch btn--block">
          <CalendarCheck size={16} aria-hidden="true" />
          <span>Update RSVP</span>
        </Link>
      </section>
    );
  }

  if (latestFinalizedQuery.isPending) {
    return <LoadingState label="Checking finalized seating plan…" cards={1} />;
  }

  if (latestFinalizedQuery.isError) {
    const err = latestFinalizedQuery.error;
    if (err instanceof ApiError && err.isNotFound) {
      return (
        <section className="guest-card panel-enter" aria-labelledby="guest-table-heading">
          <div className="guest-card__head">
            <div style={{ display: "inline-flex", alignItems: "center", gap: "10px" }}>
              <span className="phase-card__icon" style={{ width: "36px", height: "36px" }} aria-hidden="true">
                <Clock size={18} />
              </span>
              <h2 id="guest-table-heading" className="guest-card__title">
                Seating is being prepared
              </h2>
            </div>
            <Badge tone="gold">Not yet finalized</Badge>
          </div>

          <p style={{ fontSize: "14px", color: "var(--muted)" }}>
            Your RSVP is confirmed, {guest.name}. The organizer has not finalized the seating plan
            yet — check back soon.
          </p>

          <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
            <Button
              variant="primary"
              size="touch"
              fullWidth
              onClick={() => void handleRefresh()}
              disabled={latestFinalizedQuery.isFetching}
            >
              <RefreshCw
                size={16}
                className={latestFinalizedQuery.isFetching ? "icon-spin" : ""}
                aria-hidden="true"
              />
              <span>Refresh status</span>
            </Button>
            <Link to={rsvpHref} className="btn btn--secondary btn--touch btn--block">
              <CalendarCheck size={16} aria-hidden="true" />
              <span>Update RSVP</span>
            </Link>
          </div>
        </section>
      );
    }

    return (
      <ErrorState
        title="Unable to check your table"
        message={getErrorMessage(err)}
        error={err}
        onRetry={() => void handleRefresh()}
        retryLabel="Try again"
      />
    );
  }

  const finalizedPlan = latestFinalizedQuery.data;
  const isStaleOrInvalid =
    !finalizedPlan ||
    finalizedPlan.outdated ||
    finalizedPlan.input_version !== event.version ||
    !finalizedPlan.validation_report.valid;

  if (isStaleOrInvalid) {
    return (
      <section className="guest-card panel-enter" aria-labelledby="guest-table-heading">
        <div className="guest-card__head">
          <div style={{ display: "inline-flex", alignItems: "center", gap: "10px" }}>
            <span className="phase-card__icon" style={{ width: "36px", height: "36px" }} aria-hidden="true">
              <Clock size={18} />
            </span>
            <h2 id="guest-table-heading" className="guest-card__title">
              Seating is being updated
            </h2>
          </div>
          <Badge tone="warning">Updating</Badge>
        </div>

        <p style={{ fontSize: "14px", color: "var(--muted)" }}>
          Wedding attendance or venue details were recently updated, so the organizer is preparing a
          revised seating plan. Your confirmed table will appear here once finalized.
        </p>

        <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
          <Button
            variant="primary"
            size="touch"
            fullWidth
            onClick={() => void handleRefresh()}
            disabled={latestFinalizedQuery.isFetching}
          >
            <RefreshCw
              size={16}
              className={latestFinalizedQuery.isFetching ? "icon-spin" : ""}
              aria-hidden="true"
            />
            <span>Refresh status</span>
          </Button>
          <Link to={rsvpHref} className="btn btn--secondary btn--touch btn--block">
            <CalendarCheck size={16} aria-hidden="true" />
            <span>Update RSVP</span>
          </Link>
        </div>
      </section>
    );
  }

  const assignment = finalizedPlan.assignments.find(
    (item) => item.guest_id === guest.guest_id,
  );

  if (!assignment) {
    return (
      <section className="guest-card panel-enter" aria-labelledby="guest-table-heading">
        <div className="guest-card__head">
          <h2 id="guest-table-heading" className="guest-card__title">
            Assignment pending
          </h2>
          <Badge tone="warning">Unassigned</Badge>
        </div>

        <p style={{ fontSize: "14px", color: "var(--muted)" }}>
          Your RSVP is confirmed, but no table assignment was found in the current finalized plan.
          Please check with the organizer or refresh again shortly.
        </p>

        <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
          <Button
            variant="primary"
            size="touch"
            fullWidth
            onClick={() => void handleRefresh()}
            disabled={latestFinalizedQuery.isFetching}
          >
            <RefreshCw
              size={16}
              className={latestFinalizedQuery.isFetching ? "icon-spin" : ""}
              aria-hidden="true"
            />
            <span>Refresh status</span>
          </Button>
          <Link to={rsvpHref} className="btn btn--secondary btn--touch btn--block">
            <CalendarCheck size={16} aria-hidden="true" />
            <span>Update RSVP</span>
          </Link>
        </div>
      </section>
    );
  }

  const snapshotTables = Array.isArray(finalizedPlan.input_snapshot?.tables)
    ? finalizedPlan.input_snapshot.tables
    : [];
  const assignedTable =
    snapshotTables.find((table) => table.table_id === assignment.table_id) ?? null;

  // Simplified read-only map showing table locations and highlighting only this guest's table.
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

  return (
    <section className="guest-card panel-enter" aria-labelledby="guest-table-heading">
      <div className="guest-card__head">
        <div>
          <span className="page-eyebrow" style={{ marginBottom: "2px", display: "block" }}>
            Confirmed seating
          </span>
          <h2 id="guest-table-heading" className="guest-table-hero">
            {assignedTable ? `Table ${assignedTable.name}` : assignment.table_id}
          </h2>
        </div>
        <Badge tone="success" icon={<CheckCircle2 size={12} />}>
          Confirmed
        </Badge>
      </div>

      {assignedTable ? (
        <div style={{ display: "flex", flexWrap: "wrap", gap: "6px" }}>
          <Badge tone={assignedTable.zone} icon={<MapPin size={12} />}>
            {ZONE_LABELS[assignedTable.zone]}
          </Badge>
          {guest.requirements.warm_seating === WarmRequirement.REQUIRED ? (
            <Badge tone="warm" icon={<Flame size={12} />}>
              Warm seating
            </Badge>
          ) : null}
          {guest.requirements.wheelchair_access ? (
            <Badge tone="info" icon={<Accessibility size={12} />}>
              Wheelchair space
            </Badge>
          ) : null}
        </div>
      ) : null}

      {mapTables.length > 0 ? (
        <div className="guest-map-wrap">
          <p className="guest-map-wrap__label">Your table location</p>
          <VenueMap
            key={finalizedPlan.plan_id}
            tables={mapTables}
            selectedKey={assignment.table_id}
            focusKey={assignment.table_id}
            ariaLabel="Your assigned wedding table location"
          />
        </div>
      ) : null}

      <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
        <Link to={rsvpHref} className="btn btn--secondary btn--touch btn--block">
          <CalendarCheck size={16} aria-hidden="true" />
          <span>Update RSVP or seating needs</span>
        </Link>
        <Button
          variant="ghost"
          size="touch"
          fullWidth
          onClick={() => void handleRefresh()}
          disabled={latestFinalizedQuery.isFetching}
        >
          <RefreshCw
            size={15}
            className={latestFinalizedQuery.isFetching ? "icon-spin" : ""}
            aria-hidden="true"
          />
          <span>Refresh</span>
        </Button>
      </div>
    </section>
  );
}
