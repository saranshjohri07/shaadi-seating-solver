import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Calendar,
  CheckCircle2,
  Clock,
  Search,
  Smartphone,
  Sparkles,
  Users,
  XCircle,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { listEvents } from "../api/events";
import { listFamilies, listGuests } from "../api/guests";
import { RSVPStatus } from "../api/types";
import { Badge } from "../components/Badge";
import { BrandMark } from "../components/BrandMark";
import { RoleSwitcher } from "../components/RoleSwitcher";
import { EmptyState, ErrorState, LoadingState } from "../components/StatePanel";
import { queryKeys } from "../hooks/queryKeys";
import { DEMO_EVENT_ALLOWLIST } from "../lib/env";
import { formatCount, formatWeddingDate, getErrorMessage } from "../lib/format";

function renderRsvpBadge(status: RSVPStatus) {
  switch (status) {
    case RSVPStatus.CONFIRMED:
      return (
        <Badge tone="success" icon={<CheckCircle2 size={12} />}>
          Confirmed
        </Badge>
      );
    case RSVPStatus.DECLINED:
      return (
        <Badge tone="danger" icon={<XCircle size={12} />}>
          Declined
        </Badge>
      );
    default:
      return (
        <Badge tone="warning" icon={<Clock size={12} />}>
          Pending
        </Badge>
      );
  }
}

export function GuestPortalEntryPage() {
  const { eventId: routeEventId = "" } = useParams<{ eventId?: string }>();
  const navigate = useNavigate();
  const [guestSearch, setGuestSearch] = useState("");

  const eventsQuery = useQuery({
    queryKey: queryKeys.events,
    queryFn: ({ signal }) => listEvents(signal),
  });

  const visibleEvents = useMemo(() => {
    const all = eventsQuery.data ?? [];
    if (!DEMO_EVENT_ALLOWLIST) return all;
    const allowed = new Set(DEMO_EVENT_ALLOWLIST);
    return all.filter((item) => allowed.has(item.event_id));
  }, [eventsQuery.data]);

  const activeEventId = useMemo(() => {
    if (routeEventId) return routeEventId;
    return visibleEvents[0]?.event_id ?? "";
  }, [routeEventId, visibleEvents]);

  const activeEvent = useMemo(
    () => visibleEvents.find((item) => item.event_id === activeEventId) ?? null,
    [activeEventId, visibleEvents],
  );

  const guestsQuery = useQuery({
    queryKey: queryKeys.guests(activeEventId),
    queryFn: ({ signal }) => listGuests(activeEventId, undefined, signal),
    enabled: Boolean(activeEventId),
  });

  const familiesQuery = useQuery({
    queryKey: queryKeys.families(activeEventId),
    queryFn: ({ signal }) => listFamilies(activeEventId, signal),
    enabled: Boolean(activeEventId),
  });

  const familyNameById = useMemo(() => {
    const map: Record<string, string> = {};
    for (const family of familiesQuery.data ?? []) {
      map[family.family_group_id] = family.name;
    }
    return map;
  }, [familiesQuery.data]);

  const filteredGuests = useMemo(() => {
    const guests = guestsQuery.data ?? [];
    const q = guestSearch.trim().toLowerCase();
    if (!q) return guests;
    return guests.filter((guest) => {
      const familyName = guest.family_group_id
        ? familyNameById[guest.family_group_id] ?? ""
        : "";
      return (
        guest.name.toLowerCase().includes(q) ||
        familyName.toLowerCase().includes(q)
      );
    });
  }, [familyNameById, guestSearch, guestsQuery.data]);

  const handleEventChange = (nextEventId: string) => {
    setGuestSearch("");
    if (nextEventId) {
      navigate(`/guest/${encodeURIComponent(nextEventId)}`);
    } else {
      navigate("/guest");
    }
  };

  return (
    <div className="guest-portal-page">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
      <header className="guest-topbar">
        <div className="guest-topbar__inner">
          <div className="guest-topbar__left">
            <Link to="/guest" aria-label="Guest preview home">
              <BrandMark size="sm" showTagline={false} />
            </Link>
            <Badge tone="gold" icon={<Smartphone size={12} />}>
              Guest Preview
            </Badge>
          </div>

          <div className="guest-topbar__right">
            <RoleSwitcher activeRole="guest" eventId={activeEventId || undefined} />
          </div>
        </div>
      </header>

      <div className="guest-shell">
        <div className="guest-frame panel-enter">
          <header className="guest-invitation">
            <div className="guest-invitation__inner">
              <span className="guest-invitation__badge">
                <Sparkles size={12} aria-hidden="true" />
                <span>Guest invitation experience</span>
              </span>
              <BrandMark size="sm" tone="light" />
              <h1 className="guest-invitation__title">
                {activeEvent ? activeEvent.name : "Guest Portal"}
              </h1>
              <p className="guest-invitation__date">
                {activeEvent
                  ? formatWeddingDate(activeEvent.wedding_date)
                  : "Select a wedding and guest to preview mobile RSVP & My Table"}
              </p>
            </div>
          </header>

          <main id="main-content" tabIndex={-1} className="guest-card" aria-label="Choose a guest to preview">
            {eventsQuery.isPending ? (
              <LoadingState label="Loading celebrations…" cards={1} />
            ) : eventsQuery.isError ? (
              <ErrorState
                title="Unable to load weddings"
                message={getErrorMessage(eventsQuery.error)}
                error={eventsQuery.error}
                onRetry={() => void eventsQuery.refetch()}
                retryLabel="Try again"
              />
            ) : visibleEvents.length === 0 ? (
              <EmptyState
                icon={<Calendar size={20} />}
                title="No weddings available"
                message="Create a wedding in the Organizer workspace first to preview a guest invitation."
                action={
                  <Link to="/organizer" className="btn btn--primary btn--touch">
                    <span>Open Organizer</span>
                    <ArrowRight size={15} aria-hidden="true" />
                  </Link>
                }
              />
            ) : (
              <>
                <div className="field">
                  <label htmlFor="guest-preview-event" className="field__label">
                    Wedding celebration
                  </label>
                  <select
                    id="guest-preview-event"
                    className="input-control guest-touch-select"
                    value={activeEventId}
                    onChange={(e) => handleEventChange(e.target.value)}
                  >
                    {routeEventId && !activeEvent ? (
                      <option value={routeEventId}>Selected wedding</option>
                    ) : null}
                    {visibleEvents.map((item) => (
                      <option key={item.event_id} value={item.event_id}>
                        {item.name}
                      </option>
                    ))}
                  </select>
                </div>

                {guestsQuery.isPending ? (
                  <LoadingState label="Loading guest list…" cards={1} />
                ) : guestsQuery.isError ? (
                  <ErrorState
                    title="Unable to load guests"
                    message={getErrorMessage(guestsQuery.error)}
                    error={guestsQuery.error}
                    onRetry={() => void guestsQuery.refetch()}
                    retryLabel="Try again"
                  />
                ) : (guestsQuery.data?.length ?? 0) === 0 ? (
                  <EmptyState
                    icon={<Users size={20} />}
                    title="No guests in this wedding yet"
                    message="Add guests in the Organizer workspace to preview their invitation and table assignment."
                    action={
                      <Link
                        to={`/organizer/${encodeURIComponent(activeEventId)}/guests`}
                        className="btn btn--primary btn--touch"
                      >
                        <span>Add guests in Organizer</span>
                        <ArrowRight size={15} aria-hidden="true" />
                      </Link>
                    }
                  />
                ) : (
                  <>
                    <div className="field">
                      <label htmlFor="guest-preview-search" className="field__label">
                        Preview as guest ({formatCount(guestsQuery.data?.length ?? 0)})
                      </label>
                      <div className="search-wrap" style={{ minWidth: 0 }}>
                        <Search size={15} className="search-wrap__icon" aria-hidden="true" />
                        <input
                          id="guest-preview-search"
                          type="search"
                          className="input-control guest-touch-select"
                          value={guestSearch}
                          onChange={(e) => setGuestSearch(e.target.value)}
                          placeholder="Search guest or family name…"
                        />
                      </div>
                    </div>

                    {filteredGuests.length === 0 ? (
                      <p style={{ fontSize: "13px", color: "var(--muted)", textAlign: "center", padding: "12px 0" }}>
                        No guests match “{guestSearch}”.
                      </p>
                    ) : (
                      <div className="guest-picker-list" role="list" aria-label="Guests available for preview">
                        {filteredGuests.slice(0, 60).map((guest) => {
                          const familyName = guest.family_group_id
                            ? familyNameById[guest.family_group_id] ?? null
                            : null;
                          return (
                            <Link
                              key={guest.guest_id}
                              role="listitem"
                              to={`/guest/${encodeURIComponent(activeEventId)}/${encodeURIComponent(guest.guest_id)}`}
                              className="guest-picker-row"
                            >
                              <span className="guest-picker-row__info">
                                <span className="guest-picker-row__name">{guest.name}</span>
                                {familyName ? (
                                  <span className="guest-picker-row__family">{familyName} family</span>
                                ) : null}
                              </span>
                              <span className="guest-picker-row__right">
                                {renderRsvpBadge(guest.rsvp_status)}
                                <ArrowRight size={14} aria-hidden="true" style={{ color: "var(--muted)" }} />
                              </span>
                            </Link>
                          );
                        })}
                        {filteredGuests.length > 60 ? (
                          <p style={{ padding: "8px 12px", fontSize: "12px", color: "var(--muted)", textAlign: "center" }}>
                            Showing first 60 matches — type to narrow search.
                          </p>
                        ) : null}
                      </div>
                    )}
                  </>
                )}
              </>
            )}
          </main>

          <footer className="guest-footer">
            <div className="ornament-rule" style={{ width: "100%" }} aria-hidden="true">
              <span className="ornament-diamond" />
            </div>
            <span>Demo guest preview on synthetic data • Not authenticated access</span>
          </footer>
        </div>
      </div>
    </div>
  );
}
