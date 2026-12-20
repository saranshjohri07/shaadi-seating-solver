import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  Compass,
  LayoutDashboard,
  LayoutGrid,
  Menu,
  Scale,
  Users,
  WifiOff,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useNavigate, useParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { getEvent, listEvents } from "../api/events";
import { getHealth } from "../api/health";
import { Badge } from "../components/Badge";
import { BrandMark } from "../components/BrandMark";
import { Button } from "../components/Button";
import { RoleSwitcher } from "../components/RoleSwitcher";
import { ErrorState, LoadingState } from "../components/StatePanel";
import { queryKeys } from "../hooks/queryKeys";
import { getErrorMessage, isRateLimitError } from "../lib/format";

const NAV_ITEMS = [
  { key: "overview", label: "Overview", icon: LayoutDashboard },
  { key: "guests", label: "Guests", icon: Users },
  { key: "venue", label: "Venue", icon: Compass },
  { key: "rules", label: "Seating Rules", icon: Scale },
  { key: "seating", label: "Seating", icon: LayoutGrid },
] as const;

export function OrganizerShell() {
  const { eventId = "" } = useParams<{ eventId: string }>();
  const navigate = useNavigate();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const menuButtonRef = useRef<HTMLButtonElement | null>(null);
  const closeButtonRef = useRef<HTMLButtonElement | null>(null);

  const healthQuery = useQuery({
    queryKey: queryKeys.health,
    queryFn: ({ signal }) => getHealth(signal),
    retry: false,
  });

  const eventsQuery = useQuery({
    queryKey: queryKeys.events,
    queryFn: ({ signal }) => listEvents(signal),
  });

  const eventQuery = useQuery({
    queryKey: queryKeys.event(eventId),
    queryFn: ({ signal }) => getEvent(eventId, signal),
    enabled: Boolean(eventId),
  });

  useEffect(() => {
    if (!sidebarOpen) return;
    closeButtonRef.current?.focus({ preventScroll: true });
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setSidebarOpen(false);
        menuButtonRef.current?.focus({ preventScroll: true });
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [sidebarOpen]);

  const closeSidebar = () => {
    setSidebarOpen(false);
    menuButtonRef.current?.focus({ preventScroll: true });
  };

  const encodedEventId = encodeURIComponent(eventId);
  const currentEvent = eventQuery.data;
  const allEvents = eventsQuery.data ?? [];

  const handleEventSwitch = (nextEventId: string) => {
    if (!nextEventId || nextEventId === eventId) return;
    setSidebarOpen(false);
    navigate(`/organizer/${encodeURIComponent(nextEventId)}/overview`);
  };

  return (
    <div className="org-shell">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>

      {sidebarOpen ? (
        <button
          type="button"
          className="org-sidebar__overlay"
          aria-label="Close navigation menu"
          onClick={closeSidebar}
        />
      ) : null}

      <aside
        id="organizer-sidebar"
        className={`org-sidebar${sidebarOpen ? " org-sidebar--open" : ""}`}
        aria-label="Organizer navigation"
      >
        <div className="org-sidebar__brand">
          <Link to="/" onClick={() => setSidebarOpen(false)} aria-label="The Perfect Seat home">
            <BrandMark size="sm" />
          </Link>
          <Button
            ref={closeButtonRef}
            variant="ghost"
            size="sm"
            className="org-sidebar__close"
            onClick={closeSidebar}
            aria-label="Close sidebar"
          >
            <X size={18} aria-hidden="true" />
          </Button>
        </div>

        <nav className="org-nav" aria-label="Wedding sections">
          <span className="org-nav__label">Planning</span>
          {NAV_ITEMS.map(({ key, label, icon: Icon }) => (
            <NavLink
              key={key}
              to={`/organizer/${encodedEventId}/${key}`}
              onClick={() => setSidebarOpen(false)}
              className={({ isActive }) =>
                `org-nav__link${isActive ? " org-nav__link--active" : ""}`
              }
            >
              <Icon size={18} aria-hidden="true" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="org-sidebar__footer">
          {allEvents.length > 1 ? (
            <label className="org-sidebar__event-select">
              <span className="org-nav__label" style={{ padding: 0 }}>
                Switch wedding
              </span>
              <select
                className="select-control"
                style={{ width: "100%", maxWidth: "100%" }}
                value={eventId}
                onChange={(e) => handleEventSwitch(e.target.value)}
              >
                {!allEvents.some((item) => item.event_id === eventId) ? (
                  <option value={eventId}>Current wedding</option>
                ) : null}
                {allEvents.map((item) => (
                  <option key={item.event_id} value={item.event_id}>
                    {item.name}
                  </option>
                ))}
              </select>
            </label>
          ) : null}

          <Link
            to="/organizer"
            onClick={() => setSidebarOpen(false)}
            className="btn btn--secondary btn--sm btn--block"
          >
            <ArrowLeft size={14} aria-hidden="true" />
            <span>All weddings</span>
          </Link>
        </div>
      </aside>

      <div className="org-main-wrap">
        <header className="org-header">
          <div className="org-header__left">
            <Button
              ref={menuButtonRef}
              variant="ghost"
              size="sm"
              className="org-header__menu"
              onClick={() => setSidebarOpen(true)}
              aria-label="Open navigation menu"
              aria-controls="organizer-sidebar"
              aria-expanded={sidebarOpen}
            >
              <Menu size={20} aria-hidden="true" />
            </Button>

            <div className="org-header__event">
              <span className="org-header__eyebrow">Wedding Workspace</span>
              <span className="org-header__title">
                {currentEvent
                  ? currentEvent.name
                  : eventQuery.isPending
                    ? "Loading wedding…"
                    : "Wedding workspace"}
              </span>
            </div>
          </div>

          <div className="org-header__right">
            {allEvents.length > 1 ? (
              <label className="org-select-wrap">
                <span className="sr-only">Switch wedding</span>
                <select
                  className="select-control"
                  value={eventId}
                  onChange={(e) => handleEventSwitch(e.target.value)}
                >
                  {!allEvents.some((item) => item.event_id === eventId) ? (
                    <option value={eventId}>Current wedding</option>
                  ) : null}
                  {allEvents.map((item) => (
                    <option key={item.event_id} value={item.event_id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}

            {currentEvent ? (
              <Badge tone="gold" className="tabular-nums">
                Version {currentEvent.version}
              </Badge>
            ) : null}

            {healthQuery.isError ? (
              isRateLimitError(healthQuery.error) ? (
                <Badge tone="warning" className="badge-hide-xs">
                  Rate limited
                </Badge>
              ) : (
                <Badge tone="danger" className="badge-hide-xs" icon={<WifiOff size={13} />}>
                  Offline
                </Badge>
              )
            ) : null}

            <RoleSwitcher activeRole="organizer" eventId={eventId} />
          </div>
        </header>

        <main id="main-content" tabIndex={-1} className="org-content">
          {eventQuery.isPending ? (
            <LoadingState label="Loading wedding details…" cards={2} />
          ) : eventQuery.isError ? (
            <ErrorState
              title={
                eventQuery.error instanceof ApiError && eventQuery.error.isNotFound
                  ? "Wedding not found"
                  : "Unable to load wedding"
              }
              message={getErrorMessage(eventQuery.error)}
              error={eventQuery.error}
              onRetry={() => void eventQuery.refetch()}
              retryLabel="Try again"
              action={
                <Link to="/" className="btn btn--primary">
                  <ArrowLeft size={15} aria-hidden="true" />
                  <span>Back to weddings</span>
                </Link>
              }
            />
          ) : currentEvent ? (
            <Outlet context={currentEvent} />
          ) : null}
        </main>
      </div>
    </div>
  );
}
