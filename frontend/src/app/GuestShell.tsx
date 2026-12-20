import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, CalendarCheck, MapPin, Sparkles } from "lucide-react";
import { Link, NavLink, Outlet, useParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { getEvent } from "../api/events";
import { BrandMark } from "../components/BrandMark";
import { ErrorState, LoadingState } from "../components/StatePanel";
import { queryKeys } from "../hooks/queryKeys";
import { formatWeddingDate, getErrorMessage } from "../lib/format";

export function GuestShell() {
  const { eventId = "", guestId = "" } = useParams<{ eventId: string; guestId: string }>();

  const eventQuery = useQuery({
    queryKey: queryKeys.event(eventId),
    queryFn: ({ signal }) => getEvent(eventId, signal),
    enabled: Boolean(eventId),
  });

  const basePath = `/guest/${encodeURIComponent(eventId)}/${encodeURIComponent(guestId)}`;
  const event = eventQuery.data;

  return (
    <div className="guest-shell">
      <div className="guest-frame panel-enter">
        <header className="guest-invitation">
          <div className="guest-invitation__inner">
            <span className="guest-invitation__badge">
              <Sparkles size={12} aria-hidden="true" />
              <span>Demo guest preview</span>
            </span>

            <BrandMark size="sm" tone="light" />

            <div>
              <h1 className="guest-invitation__title">
                {event
                  ? event.name
                  : eventQuery.isPending
                    ? "Loading invitation…"
                    : "Wedding invitation"}
              </h1>
              {event ? (
                <p className="guest-invitation__date">{formatWeddingDate(event.wedding_date)}</p>
              ) : null}
            </div>
          </div>
        </header>

        <nav className="guest-tabs" aria-label="Guest portal views">
          <NavLink
            to={basePath}
            end
            className={({ isActive }) =>
              `guest-tabs__link${isActive ? " guest-tabs__link--active" : ""}`
            }
          >
            <CalendarCheck size={17} aria-hidden="true" />
            <span>RSVP</span>
          </NavLink>
          <NavLink
            to={`${basePath}/table`}
            className={({ isActive }) =>
              `guest-tabs__link${isActive ? " guest-tabs__link--active" : ""}`
            }
          >
            <MapPin size={17} aria-hidden="true" />
            <span>My Table</span>
          </NavLink>
        </nav>

        <main>
          {eventQuery.isPending ? (
            <LoadingState label="Loading invitation details…" cards={1} />
          ) : eventQuery.isError ? (
            <ErrorState
              title={
                eventQuery.error instanceof ApiError && eventQuery.error.isNotFound
                  ? "Invitation event not found"
                  : "Unable to load invitation"
              }
              message={getErrorMessage(eventQuery.error)}
              meta={`Event ID: ${eventId}`}
              onRetry={() => void eventQuery.refetch()}
              action={
                <Link to="/" className="btn btn--primary btn--touch btn--block">
                  <ArrowLeft size={16} aria-hidden="true" />
                  <span>Return to weddings</span>
                </Link>
              }
            />
          ) : event ? (
            <Outlet context={{ event, guestId }} />
          ) : null}
        </main>

        <footer className="guest-footer">
          <div className="ornament-rule" style={{ width: "100%" }} aria-hidden="true">
            <span className="ornament-diamond" />
          </div>
          <span>Synthetic demo preview only • No guest login or private access control</span>
          <Link to="/" className="btn btn--ghost btn--sm">
            <ArrowLeft size={14} aria-hidden="true" />
            <span>Back to weddings</span>
          </Link>
        </footer>
      </div>
    </div>
  );
}
