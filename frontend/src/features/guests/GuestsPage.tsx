import { useMutation, useQuery } from "@tanstack/react-query";
import {
  Accessibility,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Flame,
  Pencil,
  Plus,
  Search,
  Smartphone,
  Trash2,
  Upload,
  Users,
  UsersRound,
  X,
  XCircle,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { ApiError } from "../../api/client";
import { deleteGuest, listFamilies, listGuests } from "../../api/guests";
import {
  RSVPStatus,
  WarmRequirement,
  Zone,
  type Guest,
  type WeddingEvent,
} from "../../api/types";
import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { EmptyState, ErrorState, LoadingState } from "../../components/StatePanel";
import { queryKeys } from "../../hooks/queryKeys";
import { useEventInvalidation } from "../../hooks/useEventInvalidation";
import { useToast } from "../../hooks/useToast";
import { formatCount, getErrorMessage } from "../../lib/format";
import { CsvImportModal } from "./CsvImportModal";
import { FamilyPanelModal } from "./FamilyPanelModal";
import { GuestFormModal } from "./GuestFormModal";

const PAGE_SIZE = 25;

function getGuestInitial(name: string): string {
  const first = name.trim().charAt(0);
  return first ? first.toUpperCase() : "G";
}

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

function renderZoneBadge(zone: Zone | null) {
  if (!zone) {
    return <span style={{ fontSize: "13px", color: "var(--muted)" }}>No preference</span>;
  }
  switch (zone) {
    case Zone.WARM:
      return <Badge tone="warm">Warm</Badge>;
    case Zone.NORMAL:
      return <Badge tone="normal">Normal</Badge>;
    case Zone.DRAUGHT:
      return <Badge tone="draught">Draught</Badge>;
  }
}

export function GuestsPage() {
  const event = useOutletContext<WeddingEvent>();
  const { pushToast } = useToast();
  const { invalidateAfterGuestMutation } = useEventInvalidation();

  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [rsvpFilter, setRsvpFilter] = useState<string>("");
  const [familyFilter, setFamilyFilter] = useState<string>("");
  const [page, setPage] = useState(1);

  const [guestModalOpen, setGuestModalOpen] = useState(false);
  const [editingGuest, setEditingGuest] = useState<Guest | null>(null);
  const [familiesOpen, setFamiliesOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [deletingGuest, setDeletingGuest] = useState<Guest | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [deleteHint, setDeleteHint] = useState<string | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
      setPage(1);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  const activeFilters = useMemo(
    () => ({
      search: debouncedSearch || undefined,
      rsvp_status: rsvpFilter || undefined,
      family_group_id: familyFilter || undefined,
    }),
    [debouncedSearch, rsvpFilter, familyFilter],
  );

  const hasFilters = Boolean(debouncedSearch || rsvpFilter || familyFilter);

  const familiesQuery = useQuery({
    queryKey: queryKeys.families(event.event_id),
    queryFn: ({ signal }) => listFamilies(event.event_id, signal),
  });

  const allGuestsQuery = useQuery({
    queryKey: queryKeys.guests(event.event_id),
    queryFn: ({ signal }) => listGuests(event.event_id, undefined, signal),
  });

  const filteredGuestsQuery = useQuery({
    queryKey: queryKeys.guests(event.event_id, activeFilters),
    queryFn: ({ signal }) => listGuests(event.event_id, activeFilters, signal),
    enabled: hasFilters,
  });

  const guestsQuery = hasFilters ? filteredGuestsQuery : allGuestsQuery;
  const families = useMemo(() => familiesQuery.data ?? [], [familiesQuery.data]);
  const guests = useMemo(() => guestsQuery.data ?? [], [guestsQuery.data]);
  const allGuests = useMemo(() => allGuestsQuery.data ?? [], [allGuestsQuery.data]);

  const familyNameById = useMemo(() => {
    const map: Record<string, string> = {};
    for (const family of families) {
      map[family.family_group_id] = family.name;
    }
    return map;
  }, [families]);

  const memberCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const guest of allGuests) {
      if (guest.family_group_id) {
        counts[guest.family_group_id] = (counts[guest.family_group_id] ?? 0) + 1;
      }
    }
    return counts;
  }, [allGuests]);

  const totalPages = Math.max(1, Math.ceil(guests.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const paginatedGuests = useMemo(() => {
    const start = (safePage - 1) * PAGE_SIZE;
    return guests.slice(start, start + PAGE_SIZE);
  }, [guests, safePage]);

  const deleteMutation = useMutation({
    mutationFn: (guest: Guest) => deleteGuest(event.event_id, guest.guest_id),
    onSuccess: async (_, guest) => {
      await invalidateAfterGuestMutation(event.event_id);
      pushToast(`Removed "${guest.name}".`, "success");
      setDeletingGuest(null);
      setDeleteError(null);
      setDeleteHint(null);
    },
    onError: async (err) => {
      setDeleteError(getErrorMessage(err));
      if (err instanceof ApiError && err.isConflict) {
        setDeleteHint(
          "This guest is referenced by a seating rule. Remove or update the rule before deleting the guest.",
        );
        await invalidateAfterGuestMutation(event.event_id);
      } else {
        setDeleteHint(null);
      }
    },
  });

  const clearFilters = () => {
    setSearchInput("");
    setDebouncedSearch("");
    setRsvpFilter("");
    setFamilyFilter("");
    setPage(1);
  };

  const openAddGuest = () => {
    setEditingGuest(null);
    setGuestModalOpen(true);
  };

  const openEditGuest = (guest: Guest) => {
    setEditingGuest(guest);
    setGuestModalOpen(true);
  };

  const openDeleteGuest = (guest: Guest) => {
    setDeletingGuest(guest);
    setDeleteError(null);
    setDeleteHint(null);
  };

  const encodedEventId = encodeURIComponent(event.event_id);
  const rangeStart = guests.length === 0 ? 0 : (safePage - 1) * PAGE_SIZE + 1;
  const rangeEnd = Math.min(safePage * PAGE_SIZE, guests.length);

  return (
    <div className="panel-enter" style={{ display: "flex", flexDirection: "column", gap: "20px" }}>
      <header className="page-head">
        <div>
          <h1 className="page-title">Guests &amp; families</h1>
          <p className="page-subtitle">
            Manage RSVPs, warmth and wheelchair requirements, preferred zones, and family groups.
          </p>
        </div>

        <div className="page-head__actions">
          <Button variant="secondary" onClick={() => setFamiliesOpen(true)}>
            <UsersRound size={15} aria-hidden="true" />
            <span>Families ({formatCount(families.length)})</span>
          </Button>
          <Button variant="secondary" onClick={() => setImportOpen(true)}>
            <Upload size={15} aria-hidden="true" />
            <span>Import CSV</span>
          </Button>
          <Button variant="primary" onClick={openAddGuest}>
            <Plus size={15} aria-hidden="true" />
            <span>Add guest</span>
          </Button>
        </div>
      </header>

      <section className="filter-bar" aria-label="Filter guests">
        <div className="search-wrap">
          <Search size={15} className="search-wrap__icon" aria-hidden="true" />
          <label htmlFor="guest-search" className="sr-only">
            Search guests by name
          </label>
          <input
            id="guest-search"
            type="search"
            className="input-control"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Search guests by name…"
          />
        </div>

        <label className="sr-only" htmlFor="filter-rsvp">
          Filter by RSVP status
        </label>
        <select
          id="filter-rsvp"
          className="filter-select"
          value={rsvpFilter}
          onChange={(e) => {
            setRsvpFilter(e.target.value);
            setPage(1);
          }}
        >
          <option value="">All RSVPs</option>
          <option value={RSVPStatus.CONFIRMED}>Confirmed</option>
          <option value={RSVPStatus.PENDING}>Pending</option>
          <option value={RSVPStatus.DECLINED}>Declined</option>
        </select>

        <label className="sr-only" htmlFor="filter-family">
          Filter by family group
        </label>
        <select
          id="filter-family"
          className="filter-select"
          value={familyFilter}
          onChange={(e) => {
            setFamilyFilter(e.target.value);
            setPage(1);
          }}
        >
          <option value="">All families</option>
          {families.map((family) => (
            <option key={family.family_group_id} value={family.family_group_id}>
              {family.name}
            </option>
          ))}
        </select>

        {hasFilters ? (
          <Button variant="ghost" size="sm" onClick={clearFilters}>
            <X size={14} aria-hidden="true" />
            <span>Clear</span>
          </Button>
        ) : null}

        {guestsQuery.isSuccess ? (
          <Badge tone="neutral" className="tabular-nums" >
            {formatCount(guests.length)} {guests.length === 1 ? "guest" : "guests"}
          </Badge>
        ) : null}
      </section>

      {guestsQuery.isPending ? (
        <LoadingState label="Loading guests…" cards={3} />
      ) : guestsQuery.isError && !guestsQuery.data ? (
        <ErrorState
          title="Unable to load guests"
          message={getErrorMessage(guestsQuery.error)}
          onRetry={() => void guestsQuery.refetch()}
          retryLabel="Try again"
        />
      ) : guests.length === 0 ? (
        hasFilters ? (
          <EmptyState
            icon={<Search size={20} />}
            title="No matching guests"
            message="No guests match your current search or filter selection."
            action={
              <Button variant="secondary" onClick={clearFilters}>
                Clear filters
              </Button>
            }
          />
        ) : (
          <EmptyState
            icon={<Users size={20} />}
            title="Your guest list is empty"
            message="Add guests one by one or upload a CSV file to build your seating list."
            action={
              <>
                <Button variant="secondary" onClick={() => setImportOpen(true)}>
                  <Upload size={15} aria-hidden="true" />
                  <span>Import CSV</span>
                </Button>
                <Button variant="primary" onClick={openAddGuest}>
                  <Plus size={15} aria-hidden="true" />
                  <span>Add first guest</span>
                </Button>
              </>
            }
          />
        )
      ) : (
        <div className="table-card">
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Guest</th>
                  <th>Family</th>
                  <th>RSVP</th>
                  <th>Seating needs</th>
                  <th>Preferred zone</th>
                  <th style={{ textAlign: "right" }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {paginatedGuests.map((guest) => {
                  const familyName = guest.family_group_id
                    ? familyNameById[guest.family_group_id] ?? "—"
                    : "—";
                  const needsWarm = guest.requirements.warm_seating === WarmRequirement.REQUIRED;
                  const needsWheelchair = guest.requirements.wheelchair_access;

                  return (
                    <tr key={guest.guest_id}>
                      <td>
                        <div className="guest-name-cell">
                          <span className="guest-avatar" aria-hidden="true">
                            {getGuestInitial(guest.name)}
                          </span>
                          <span className="guest-name-cell__name">{guest.name}</span>
                        </div>
                      </td>
                      <td>
                        <span style={{ color: familyName === "—" ? "var(--muted)" : "var(--text)" }}>
                          {familyName}
                        </span>
                      </td>
                      <td>{renderRsvpBadge(guest.rsvp_status)}</td>
                      <td>
                        {needsWarm || needsWheelchair ? (
                          <div className="needs-pills">
                            {needsWarm ? (
                              <Badge tone="warm" icon={<Flame size={12} />}>
                                Warm required
                              </Badge>
                            ) : null}
                            {needsWheelchair ? (
                              <Badge tone="info" icon={<Accessibility size={12} />}>
                                Wheelchair
                              </Badge>
                            ) : null}
                          </div>
                        ) : (
                          <span style={{ fontSize: "13px", color: "var(--muted)" }}>—</span>
                        )}
                      </td>
                      <td>{renderZoneBadge(guest.preferences.preferred_zone)}</td>
                      <td>
                        <div style={{ display: "flex", justifyContent: "flex-end" }}>
                          <div className="row-actions">
                            <Link
                              to={`/guest/${encodedEventId}/${encodeURIComponent(guest.guest_id)}`}
                              className="icon-btn"
                              title="Experience guest view"
                              aria-label={`Preview guest view for ${guest.name}`}
                            >
                              <Smartphone size={15} aria-hidden="true" />
                            </Link>
                            <button
                              type="button"
                              className="icon-btn"
                              onClick={() => openEditGuest(guest)}
                              title="Edit guest"
                              aria-label={`Edit ${guest.name}`}
                            >
                              <Pencil size={15} aria-hidden="true" />
                            </button>
                            <button
                              type="button"
                              className="icon-btn icon-btn--danger"
                              onClick={() => openDeleteGuest(guest)}
                              title="Delete guest"
                              aria-label={`Delete ${guest.name}`}
                            >
                              <Trash2 size={15} aria-hidden="true" />
                            </button>
                          </div>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {totalPages > 1 ? (
            <div className="pagination-bar">
              <span className="tabular-nums">
                Showing {formatCount(rangeStart)}–{formatCount(rangeEnd)} of{" "}
                {formatCount(guests.length)} guests
              </span>
              <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  disabled={safePage <= 1}
                >
                  <ChevronLeft size={14} aria-hidden="true" />
                  <span>Previous</span>
                </Button>
                <span className="tabular-nums" style={{ fontSize: "13px", color: "var(--text)" }}>
                  Page {safePage} of {totalPages}
                </span>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                  disabled={safePage >= totalPages}
                >
                  <span>Next</span>
                  <ChevronRight size={14} aria-hidden="true" />
                </Button>
              </div>
            </div>
          ) : null}
        </div>
      )}

      <GuestFormModal
        open={guestModalOpen}
        onClose={() => {
          setGuestModalOpen(false);
          setEditingGuest(null);
        }}
        eventId={event.event_id}
        families={families}
        guest={editingGuest}
      />

      <FamilyPanelModal
        open={familiesOpen}
        onClose={() => setFamiliesOpen(false)}
        eventId={event.event_id}
        families={families}
        memberCounts={memberCounts}
      />

      <CsvImportModal
        open={importOpen}
        onClose={() => setImportOpen(false)}
        eventId={event.event_id}
        families={families}
      />

      <ConfirmDialog
        open={Boolean(deletingGuest)}
        onClose={() => {
          if (!deleteMutation.isPending) {
            setDeletingGuest(null);
            setDeleteError(null);
            setDeleteHint(null);
          }
        }}
        onConfirm={() => {
          if (deletingGuest) deleteMutation.mutate(deletingGuest);
        }}
        title="Remove guest?"
        message={
          deletingGuest
            ? `Remove "${deletingGuest.name}" from this wedding? This updates the input version and cannot be undone.`
            : ""
        }
        confirmLabel="Remove guest"
        isLoading={deleteMutation.isPending}
        errorMessage={deleteError}
        errorHint={deleteHint}
      />
    </div>
  );
}
