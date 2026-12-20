import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Calendar,
  Pencil,
  Plus,
  RefreshCw,
  WifiOff,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { listEvents } from "../api/events";
import { getHealth } from "../api/health";
import type { WeddingEvent } from "../api/types";
import { Badge } from "../components/Badge";
import { BrandMark } from "../components/BrandMark";
import { Button } from "../components/Button";
import { RoleSwitcher } from "../components/RoleSwitcher";
import { EmptyState, ErrorState, LoadingState } from "../components/StatePanel";
import { WeddingFormModal } from "../features/events/WeddingFormModal";
import { queryKeys } from "../hooks/queryKeys";
import { DEMO_EVENT_ALLOWLIST } from "../lib/env";
import {
  formatCount,
  formatEventStatus,
  formatWeddingDate,
  getErrorMessage,
  isRateLimitError,
} from "../lib/format";

function getWeddingMonogram(name: string): string {
  const parts = name
    .replace(/[—–-].*$/, "")
    .replace(/&/g, " ")
    .split(/\s+/)
    .map((word) => word.trim())
    .filter((word) => word.length > 0 && /[A-Za-z0-9]/.test(word));
  if (parts.length === 0) return "W";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
}

export function EventSelectorPage() {
  const navigate = useNavigate();
  const [createOpen, setCreateOpen] = useState(false);
  const [editingEvent, setEditingEvent] = useState<WeddingEvent | null>(null);

  const healthQuery = useQuery({
    queryKey: queryKeys.health,
    queryFn: ({ signal }) => getHealth(signal),
    retry: false,
  });

  const eventsQuery = useQuery({
    queryKey: queryKeys.events,
    queryFn: ({ signal }) => listEvents(signal),
  });

  const allEvents = useMemo(() => eventsQuery.data ?? [], [eventsQuery.data]);
  const visibleEvents = useMemo(() => {
    if (!DEMO_EVENT_ALLOWLIST) return allEvents;
    const allowedSet = new Set(DEMO_EVENT_ALLOWLIST);
    return allEvents.filter((event) => allowedSet.has(event.event_id));
  }, [allEvents]);

  const isAllowlistFiltered = Boolean(DEMO_EVENT_ALLOWLIST);
  const isRateLimited = isRateLimitError(eventsQuery.error) || isRateLimitError(healthQuery.error);
  const isUnreachable = healthQuery.isError && eventsQuery.isError && !isRateLimited;

  const handleRetryAll = () => {
    void healthQuery.refetch();
    void eventsQuery.refetch();
  };

  return (
    <div className="landing-page">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
      <header className="landing-header">
        <div className="landing-header__inner">
          <Link to="/" aria-label="The Perfect Seat home">
            <BrandMark />
          </Link>

          <div className="landing-header__actions">
            <RoleSwitcher activeRole="organizer" />
            <Button variant="primary" size="sm" onClick={() => setCreateOpen(true)}>
              <Plus size={15} aria-hidden="true" />
              <span>Create wedding</span>
            </Button>
          </div>
        </div>
      </header>

      <section className="landing-hero">
        <div className="landing-hero__inner panel-enter">
          <div className="landing-hero__copy">
            <div className="landing-eyebrow">
              <span className="landing-eyebrow__line" aria-hidden="true" />
              <span>Organizer Workspace</span>
            </div>
            <h1 className="landing-title">Every guest, seated with care.</h1>
            <p className="landing-subtitle">
              Bring together family warmth, wheelchair comfort, and seating traditions in one calm
              workspace — and adapt gracefully whenever RSVPs change.
            </p>
          </div>

          <div className="landing-hero__actions">
            <Button variant="primary" size="touch" onClick={() => setCreateOpen(true)}>
              <Plus size={17} aria-hidden="true" />
              <span>Create wedding</span>
            </Button>
          </div>
        </div>
      </section>

      <main id="main-content" tabIndex={-1} className="landing-main panel-enter">
        {isUnreachable ? (
          <div className="connection-banner" role="alert">
            <span className="connection-banner__content">
              <WifiOff size={16} aria-hidden="true" />
              <span>
                Unable to reach the planning service right now. Please check that the server is
                running and try again.
              </span>
            </span>
            <Button variant="secondary" size="sm" onClick={handleRetryAll}>
              <RefreshCw size={14} aria-hidden="true" />
              <span>Try again</span>
            </Button>
          </div>
        ) : null}

        <section aria-labelledby="weddings-heading" style={{ display: "flex", flexDirection: "column", gap: "20px" }}>
          <div className="section-bar">
            <div>
              <h2 id="weddings-heading" className="section-heading">
                Your weddings
              </h2>
              <p className="section-sub">
                {isAllowlistFiltered
                  ? "Showing curated demo celebrations."
                  : "Select a celebration to manage guests, venue tables, and seating plans."}
              </p>
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
              {eventsQuery.isSuccess ? (
                <Badge tone="neutral" className="tabular-nums">
                  {formatCount(visibleEvents.length)}{" "}
                  {visibleEvents.length === 1 ? "wedding" : "weddings"}
                </Badge>
              ) : null}
              <Button
                variant="ghost"
                size="sm"
                onClick={handleRetryAll}
                disabled={eventsQuery.isFetching}
                aria-label="Refresh wedding list"
              >
                <RefreshCw
                  size={14}
                  className={eventsQuery.isFetching ? "icon-spin" : ""}
                  aria-hidden="true"
                />
                <span>Refresh</span>
              </Button>
            </div>
          </div>

          {eventsQuery.isPending ? (
            <LoadingState label="Loading your weddings…" cards={3} />
          ) : eventsQuery.isError ? (
            <ErrorState
              title="We couldn't load your weddings"
              message={getErrorMessage(eventsQuery.error)}
              error={eventsQuery.error}
              onRetry={handleRetryAll}
              retryLabel="Try again"
            />
          ) : visibleEvents.length === 0 ? (
            <EmptyState
              icon={<Calendar size={20} />}
              title={isAllowlistFiltered ? "No curated weddings found" : "Begin your first wedding"}
              message={
                isAllowlistFiltered
                  ? "None of the configured demo celebrations are available yet. Create a new wedding or check your environment configuration."
                  : "Create a wedding celebration to start organizing guests, families, tables, and seating plans."
              }
              action={
                <Button variant="primary" onClick={() => setCreateOpen(true)}>
                  <Plus size={15} aria-hidden="true" />
                  <span>Create your first wedding</span>
                </Button>
              }
            />
          ) : (
            <div className="wedding-grid">
              {visibleEvents.map((event) => (
                <article key={event.event_id} className="wedding-card">
                  <div className="wedding-card__body">
                    <div className="wedding-card__head">
                      <span className="wedding-card__monogram" aria-hidden="true">
                        {getWeddingMonogram(event.name)}
                      </span>
                      <div className="wedding-card__title-wrap">
                        <h3 className="wedding-card__title">{event.name}</h3>
                        <p className="wedding-card__date">
                          <Calendar size={14} aria-hidden="true" />
                          <span>{formatWeddingDate(event.wedding_date)}</span>
                        </p>
                      </div>
                      <button
                        type="button"
                        className="icon-btn"
                        aria-label={`Edit ${event.name}`}
                        title="Edit wedding details"
                        onClick={() => setEditingEvent(event)}
                      >
                        <Pencil size={15} aria-hidden="true" />
                      </button>
                    </div>

                    <div className="wedding-card__stats">
                      <div className="wedding-card__stat">
                        <span className="wedding-card__stat-label">Expected guests</span>
                        <span className="wedding-card__stat-value tabular-nums">
                          {formatCount(event.expected_guests)}
                        </span>
                      </div>
                      <div className="wedding-card__divider" aria-hidden="true" />
                      <div className="wedding-card__stat">
                        <span className="wedding-card__stat-label">Revision</span>
                        <span className="wedding-card__stat-value tabular-nums">
                          v{event.version}
                        </span>
                      </div>
                    </div>
                  </div>

                  <div className="wedding-card__footer">
                    <Badge tone={event.status === "finalized" ? "success" : "gold"}>
                      {formatEventStatus(event.status)}
                    </Badge>
                    <Link
                      to={`/organizer/${encodeURIComponent(event.event_id)}/overview`}
                      className="btn btn--primary btn--sm"
                    >
                      <span>Open wedding</span>
                      <ArrowRight size={14} aria-hidden="true" />
                    </Link>
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>
      </main>

      <footer className="landing-footer">
        <div className="landing-footer__inner">
          <span>
            <strong style={{ color: "var(--primary)", fontFamily: "var(--font-display)" }}>
              The Perfect Seat
            </strong>{" "}
            — Every guest. The right seat.
          </span>
          <span>Preview workspace • Sample guest data only</span>
        </div>
      </footer>

      <WeddingFormModal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onSuccess={(saved) => {
          navigate(`/organizer/${encodeURIComponent(saved.event_id)}/overview`);
        }}
      />

      <WeddingFormModal
        open={Boolean(editingEvent)}
        event={editingEvent}
        onClose={() => setEditingEvent(null)}
      />
    </div>
  );
}
