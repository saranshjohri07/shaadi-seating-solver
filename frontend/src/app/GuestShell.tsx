import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, CalendarCheck, MapPin, Smartphone, Sparkles, Users } from "lucide-react";
import { Link, NavLink, Outlet, useParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { getEvent } from "../api/events";
import { getGuest } from "../api/guests";
import type { Guest, WeddingEvent } from "../api/types";
import { Badge } from "../components/Badge";
import { BrandMark } from "../components/BrandMark";
import { RoleSwitcher } from "../components/RoleSwitcher";
import { ErrorState, LoadingState } from "../components/StatePanel";
import { queryKeys } from "../hooks/queryKeys";
import { formatWeddingDate, getErrorMessage } from "../lib/format";

export interface GuestOutletContext {
  event: WeddingEvent;
  guest: Guest;
  guestId: string;
}

export function GuestShell() {
  const { eventId = "", guestId = "" } = useParams<{ eventId: string; guestId: string }>();

  const eventQuery = useQuery({
    queryKey: queryKeys.event(eventId),
    queryFn: ({ signal }) => getEvent(eventId, signal),
    enabled: Boolean(eventId),
    refetchOnWindowFocus: true,
  });

  const guestQuery = useQuery({
    queryKey: queryKeys.guest(eventId, guestId),
    queryFn: ({ signal }) => getGuest(eventId, guestId, signal),
    enabled: Boolean(eventId && guestId),
    refetchOnWindowFocus: true,
  });

  const encodedEventId = encodeURIComponent(eventId);
  const basePath = `/guest/${encodedEventId}/${encodeURIComponent(guestId)}`;
  const event = eventQuery.data;
  const guest = guestQuery.data;
  const isLoading = eventQuery.isPending || guestQuery.isPending;
  const loadError = eventQuery.error ?? guestQuery.error;

  return (
    <div className="guest-portal-page">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
      <header className="guest-topbar">
        <div className="guest-topbar__inner">
          <div className="guest-topbar__left">
            <Link to={`/guest/${encodedEventId}`} aria-label="Guest preview home">
              <BrandMark size="sm" showTagline={false} />
            </Link>
            <Badge tone="gold" icon={<Smartphone size={12} />} className="badge-hide-xs">
              Guest Preview
            </Badge>
            <Link to={`/guest/${encodedEventId}`} className="btn btn--ghost btn--sm">
              <Users size={14} aria-hidden="true" />
              <span>Switch guest</span>
            </Link>
          </div>

          <div className="guest-topbar__right">
            <RoleSwitcher activeRole="guest" eventId={eventId} />
          </div>
        </div>
      </header>

      <div className="guest-shell">
        <div className="guest-frame panel-enter">
          <header className="guest-invitation">
            <div className="guest-invitation__inner">
              <span className="guest-invitation__badge">
                <Sparkles size={12} aria-hidden="true" />
                <span>Personal invitation preview</span>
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
                {guest ? (
                  <p className="guest-invitation__guest">
                    Prepared for <strong>{guest.name}</strong>
                  </p>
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

          <main id="main-content" tabIndex={-1}>
            {isLoading ? (
              <LoadingState label="Loading invitation details…" cards={1} />
            ) : loadError ? (
              <ErrorState
                title={
                  loadError instanceof ApiError && loadError.isNotFound
                    ? "Guest invitation not found"
                    : "Unable to load invitation"
                }
                message={getErrorMessage(loadError)}
                error={loadError}
                onRetry={() => {
                  void eventQuery.refetch();
                  void guestQuery.refetch();
                }}
                retryLabel="Try again"
                action={
                  <Link to={`/guest/${encodedEventId}`} className="btn btn--primary btn--touch btn--block">
                    <ArrowLeft size={16} aria-hidden="true" />
                    <span>Choose another guest</span>
                  </Link>
                }
              />
            ) : event && guest ? (
              <Outlet context={{ event, guest, guestId } satisfies GuestOutletContext} />
            ) : null}
          </main>

          <footer className="guest-footer">
            <div className="ornament-rule" style={{ width: "100%" }} aria-hidden="true">
              <span className="ornament-diamond" />
            </div>
            <span>Demo guest preview on synthetic data • Not authenticated access</span>
            <Link to={`/guest/${encodedEventId}`} className="btn btn--ghost btn--sm">
              <Users size={14} aria-hidden="true" />
              <span>Preview another guest</span>
            </Link>
          </footer>
        </div>
      </div>
    </div>
  );
}
