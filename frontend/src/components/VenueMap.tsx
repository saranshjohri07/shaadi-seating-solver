import {
  Accessibility,
  AlertTriangle,
  Ban,
  Flame,
  Grid2x2,
  Lock,
  Map as MapIcon,
  Search,
} from "lucide-react";
import { useId, useMemo, useState } from "react";
import { Zone } from "../api/types";
import { normalizeTablePositions, type MapTableDatum } from "../lib/venueLayout";

type MapFilter = "all" | "warm" | "wheelchair" | "locked" | "violations";

export interface VenueMapProps {
  tables: MapTableDatum[];
  selectedKey?: string | null;
  onSelectTable?: (key: string) => void;
  /** Optional occupancy counts keyed by table key/table_id. */
  occupiedByKey?: Record<string, number>;
  /** Optional locked assignment counts keyed by table key/table_id. */
  lockedCountByKey?: Record<string, number>;
  /** Optional count of seated wheelchair guests keyed by table key/table_id. */
  wheelchairOccupiedByKey?: Record<string, number>;
  /** Optional set of keys with hard-constraint violations. */
  violationKeys?: Set<string>;
  /** Optional set of keys to highlight as changed during reflow comparison. */
  changedKeys?: Set<string>;
  /** Optional single key to emphasize while dimming others (e.g. guest search or guest table). */
  focusKey?: string | null;
  /** Initial view mode; large venues (>=16 tables) default to grid for clarity at 400 guests. */
  defaultView?: "map" | "grid";
  /** Show search control for large venues. */
  showSearch?: boolean;
  /** Show quick status filters (All, Warm, Wheelchair, Locked, Violations). */
  showFilters?: boolean;
  /** Override canvas aria-label. */
  ariaLabel?: string;
}

const ZONE_LABELS: Record<Zone, string> = {
  [Zone.WARM]: "Warm",
  [Zone.NORMAL]: "Normal",
  [Zone.DRAUGHT]: "Draught",
};

function formatTableAriaLabel(
  table: MapTableDatum,
  occupied: number | undefined,
  lockedCount: number,
  wheelchairOccupied: number,
  hasViolation: boolean,
  isSelected: boolean,
): string {
  const parts = [
    `Table ${table.name}`,
    `${ZONE_LABELS[table.zone]} zone`,
    occupied !== undefined
      ? `${occupied} of ${table.capacity} seats assigned`
      : `capacity ${table.capacity}`,
  ];
  if (table.wheelchair_spaces > 0) {
    parts.push(
      occupied !== undefined
        ? `${wheelchairOccupied} of ${table.wheelchair_spaces} wheelchair spaces used`
        : `${table.wheelchair_spaces} wheelchair ${table.wheelchair_spaces === 1 ? "space" : "spaces"}`,
    );
  }
  if (lockedCount > 0) {
    parts.push(`${lockedCount} locked`);
  }
  if (hasViolation) {
    parts.push("hard-constraint violation");
  }
  if (!table.available) {
    parts.push("unavailable");
  }
  if (isSelected) {
    parts.push("selected");
  }
  return parts.join(", ");
}

const MAX_RENDERED_SEAT_PIPS = 16;

function renderSeatPips(
  capacity: number,
  occupied: number | undefined,
  lockedCount: number,
  wheelchairOccupied: number,
  hasViolation: boolean,
  available: boolean,
) {
  if (!available || capacity <= 0) {
    return null;
  }

  const totalSeats = Math.max(capacity, occupied ?? 0);
  const shownCount = Math.min(totalSeats, MAX_RENDERED_SEAT_PIPS);
  const overflowCount = totalSeats - shownCount;

  const assigned = occupied ?? 0;
  const clampedLocked = Math.min(lockedCount, assigned);
  const clampedWheelchair = Math.min(wheelchairOccupied, Math.max(0, assigned - clampedLocked));

  return (
    <div className="seat-strip" aria-hidden="true">
      {Array.from({ length: shownCount }).map((_, idx) => {
        let pipClass = "seat-pip--empty";
        if (idx >= capacity) {
          pipClass = "seat-pip--violation";
        } else if (idx < clampedLocked) {
          pipClass = "seat-pip--locked";
        } else if (idx < clampedLocked + clampedWheelchair) {
          pipClass = "seat-pip--wheelchair";
        } else if (idx < assigned) {
          pipClass = hasViolation ? "seat-pip--violation-soft" : "seat-pip--occupied";
        }
        return <span key={idx} className={`seat-pip ${pipClass}`} />;
      })}
      {overflowCount > 0 ? (
        <span className="seat-strip__more tabular-nums">+{overflowCount}</span>
      ) : null}
    </div>
  );
}

export function VenueMap({
  tables,
  selectedKey,
  onSelectTable,
  occupiedByKey,
  lockedCountByKey,
  wheelchairOccupiedByKey,
  violationKeys,
  changedKeys,
  focusKey,
  defaultView,
  showSearch = false,
  showFilters = false,
  ariaLabel = "Top-down venue table layout",
}: VenueMapProps) {
  const searchInputId = useId();
  const [viewMode, setViewMode] = useState<"map" | "grid">(
    defaultView ?? (tables.length >= 16 ? "grid" : "map"),
  );
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<MapFilter>("all");

  const hasAnyLocks = useMemo(
    () => Boolean(lockedCountByKey && Object.values(lockedCountByKey).some((count) => count > 0)),
    [lockedCountByKey],
  );
  const hasAnyViolations = Boolean(violationKeys && violationKeys.size > 0);
  const hasAnyWheelchair = useMemo(
    () => tables.some((table) => table.wheelchair_spaces > 0),
    [tables],
  );
  const isDenseVenue = tables.length >= 20;

  const filteredTables = useMemo(() => {
    const q = search.trim().toLowerCase();
    return tables.filter((table) => {
      if (statusFilter === "warm" && table.zone !== Zone.WARM) return false;
      if (statusFilter === "wheelchair" && table.wheelchair_spaces <= 0) return false;
      if (statusFilter === "locked" && (lockedCountByKey?.[table.key] ?? 0) <= 0) return false;
      if (statusFilter === "violations" && !(violationKeys?.has(table.key) ?? false)) return false;

      if (!q) return true;
      return (
        table.name.toLowerCase().includes(q) || ZONE_LABELS[table.zone].toLowerCase().includes(q)
      );
    });
  }, [lockedCountByKey, search, statusFilter, tables, violationKeys]);

  const layout = useMemo(() => normalizeTablePositions(tables), [tables]);
  const visibleKeys = useMemo(
    () => new Set(filteredTables.map((table) => table.key)),
    [filteredTables],
  );
  const hasActiveFilterOrSearch = statusFilter !== "all" || search.trim().length > 0;

  const renderMapNode = (table: MapTableDatum) => {
    const point = layout.points.get(table.key);
    const isSelected = selectedKey === table.key;
    const isChanged = changedKeys?.has(table.key) ?? false;
    const hasViolation = violationKeys?.has(table.key) ?? false;
    const isFocused = focusKey === table.key;
    const isDimmed =
      (focusKey ? focusKey !== table.key : false) ||
      (hasActiveFilterOrSearch ? !visibleKeys.has(table.key) : false);
    const occupied = occupiedByKey?.[table.key];
    const lockedCount = lockedCountByKey?.[table.key] ?? 0;
    const wheelchairOccupied = wheelchairOccupiedByKey?.[table.key] ?? 0;
    const isInteractive = Boolean(onSelectTable);

    const classes = [
      "table-node",
      `table-node--${table.zone}`,
      isDenseVenue ? "table-node--dense" : "",
      !table.available ? "table-node--unavailable" : "",
      hasViolation ? "table-node--violation" : "",
      isSelected ? "table-node--selected" : "",
      isFocused ? "table-node--focused" : "",
      isChanged ? "table-node--changed" : "",
      isDimmed ? "table-node--dimmed" : "",
      "table-node--positioned",
    ]
      .filter(Boolean)
      .join(" ");

    const style = point
      ? {
          left: `${point.leftPct}%`,
          top: `${point.topPct}%`,
        }
      : undefined;

    return (
      <button
        key={table.key}
        type="button"
        className={classes}
        style={style}
        onClick={isInteractive ? () => onSelectTable?.(table.key) : undefined}
        aria-pressed={isInteractive ? isSelected : undefined}
        aria-label={formatTableAriaLabel(
          table,
          occupied,
          lockedCount,
          wheelchairOccupied,
          hasViolation,
          isSelected,
        )}
        disabled={!isInteractive}
      >
        <span className="table-node__ring" aria-hidden="true" />
        {hasViolation ? (
          <span
            className="table-node__violation"
            title="Hard-constraint violation"
            aria-hidden="true"
          >
            <AlertTriangle size={10} />
          </span>
        ) : null}
        {lockedCount > 0 ? (
          <span
            className="table-node__lock"
            title={`${lockedCount} locked ${lockedCount === 1 ? "assignment" : "assignments"}`}
            aria-hidden="true"
          >
            <Lock size={10} />
          </span>
        ) : null}
        <span className="table-node__name">{table.name}</span>
        <span className="table-node__cap tabular-nums">
          {occupied !== undefined ? `${occupied}/${table.capacity}` : `${table.capacity} seats`}
        </span>
        <span className="table-node__meta">
          {!table.available ? (
            <span className="table-node__tag table-node__tag--unavail">
              <Ban size={10} aria-hidden="true" />
              <span>Off</span>
            </span>
          ) : (
            <span className={`table-node__tag table-node__tag--${table.zone}`}>
              {table.zone === Zone.WARM ? <Flame size={9} aria-hidden="true" /> : null}
              <span>{ZONE_LABELS[table.zone]}</span>
            </span>
          )}
          {table.wheelchair_spaces > 0 ? (
            <span
              className="table-node__wc tabular-nums"
              title={`${table.wheelchair_spaces} wheelchair ${table.wheelchair_spaces === 1 ? "space" : "spaces"}`}
            >
              <Accessibility size={10} aria-hidden="true" />
              <span>{table.wheelchair_spaces}</span>
            </span>
          ) : null}
        </span>
      </button>
    );
  };

  const renderGridCard = (table: MapTableDatum) => {
    const isSelected = selectedKey === table.key;
    const isChanged = changedKeys?.has(table.key) ?? false;
    const hasViolation = violationKeys?.has(table.key) ?? false;
    const isFocused = focusKey === table.key;
    const isDimmed = focusKey ? focusKey !== table.key : false;
    const occupied = occupiedByKey?.[table.key];
    const lockedCount = lockedCountByKey?.[table.key] ?? 0;
    const wheelchairOccupied = wheelchairOccupiedByKey?.[table.key] ?? 0;
    const isInteractive = Boolean(onSelectTable);

    const classes = [
      "table-card-tile",
      `table-card-tile--${table.zone}`,
      !table.available ? "table-card-tile--unavailable" : "",
      hasViolation ? "table-card-tile--violation" : "",
      isSelected ? "table-card-tile--selected" : "",
      isFocused ? "table-card-tile--focused" : "",
      isChanged ? "table-card-tile--changed" : "",
      isDimmed ? "table-card-tile--dimmed" : "",
    ]
      .filter(Boolean)
      .join(" ");

    return (
      <button
        key={table.key}
        type="button"
        className={classes}
        onClick={isInteractive ? () => onSelectTable?.(table.key) : undefined}
        aria-pressed={isInteractive ? isSelected : undefined}
        aria-label={formatTableAriaLabel(
          table,
          occupied,
          lockedCount,
          wheelchairOccupied,
          hasViolation,
          isSelected,
        )}
        disabled={!isInteractive}
      >
        <div className="table-card-tile__head">
          <span className="table-card-tile__name">{table.name}</span>
          {!table.available ? (
            <span className="table-card-tile__zone table-card-tile__zone--unavailable">
              <Ban size={10} aria-hidden="true" />
              <span>Off</span>
            </span>
          ) : (
            <span className={`table-card-tile__zone table-card-tile__zone--${table.zone}`}>
              {table.zone === Zone.WARM ? <Flame size={10} aria-hidden="true" /> : null}
              <span>{ZONE_LABELS[table.zone]}</span>
            </span>
          )}
        </div>

        {renderSeatPips(
          table.capacity,
          occupied,
          lockedCount,
          wheelchairOccupied,
          hasViolation,
          table.available,
        )}

        <div className="table-card-tile__foot">
          <span className="table-card-tile__cap tabular-nums">
            {occupied !== undefined
              ? `${occupied}/${table.capacity} seats`
              : `${table.capacity} seats`}
          </span>

          <div className="table-card-tile__badges">
            {hasViolation ? (
              <span
                className="table-card-tile__pill table-card-tile__pill--violation"
                title="Hard-constraint violation"
              >
                <AlertTriangle size={10} aria-hidden="true" />
                <span>Issue</span>
              </span>
            ) : null}
            {lockedCount > 0 ? (
              <span
                className="table-card-tile__pill table-card-tile__pill--locked tabular-nums"
                title={`${lockedCount} locked ${lockedCount === 1 ? "seat" : "seats"}`}
              >
                <Lock size={10} aria-hidden="true" />
                <span>{lockedCount}</span>
              </span>
            ) : null}
            {table.wheelchair_spaces > 0 ? (
              <span
                className="table-card-tile__pill table-card-tile__pill--wc tabular-nums"
                title={`${table.wheelchair_spaces} wheelchair ${table.wheelchair_spaces === 1 ? "space" : "spaces"}`}
              >
                <Accessibility size={10} aria-hidden="true" />
                <span>
                  {occupied !== undefined && wheelchairOccupied > 0
                    ? `${wheelchairOccupied}/${table.wheelchair_spaces}`
                    : table.wheelchair_spaces}
                </span>
              </span>
            ) : null}
          </div>
        </div>
      </button>
    );
  };

  return (
    <div className="venue-map">
      <div className="venue-map__toolbar">
        <div className="venue-map__toolbar-left">
          <div className="venue-view-toggle" role="group" aria-label="Layout view mode">
            <button
              type="button"
              className={`venue-view-toggle__btn${viewMode === "grid" ? " venue-view-toggle__btn--active" : ""}`}
              onClick={() => setViewMode("grid")}
              aria-pressed={viewMode === "grid"}
            >
              <Grid2x2 size={14} aria-hidden="true" />
              <span>Grid view</span>
            </button>
            <button
              type="button"
              className={`venue-view-toggle__btn${viewMode === "map" ? " venue-view-toggle__btn--active" : ""}`}
              onClick={() => setViewMode("map")}
              aria-pressed={viewMode === "map"}
            >
              <MapIcon size={14} aria-hidden="true" />
              <span>Map view</span>
            </button>
          </div>

          {viewMode === "map" ? (
            <span className="venue-map__hint">
              {layout.usedGridFallback
                ? "Even grid preview (saved coordinates match)"
                : "Display layout from saved X/Y coordinates"}
            </span>
          ) : (
            <span className="venue-map__hint tabular-nums">
              Showing {filteredTables.length} of {tables.length}{" "}
              {tables.length === 1 ? "table" : "tables"}
            </span>
          )}
        </div>

        {showSearch || tables.length >= 12 ? (
          <div className="venue-map__search">
            <Search size={14} className="search-wrap__icon" aria-hidden="true" />
            <label htmlFor={searchInputId} className="sr-only">
              Find table
            </label>
            <input
              id={searchInputId}
              type="search"
              className="input-control"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Find table…"
            />
          </div>
        ) : null}
      </div>

      {showFilters || tables.length >= 8 ? (
        <div className="venue-filter-bar" role="group" aria-label="Filter tables by status or zone">
          {(
            [
              { key: "all", label: "All tables", visible: true },
              { key: "warm", label: "Warm zone", visible: true },
              { key: "wheelchair", label: "Wheelchair", visible: hasAnyWheelchair },
              { key: "locked", label: "Locked", visible: hasAnyLocks },
              {
                key: "violations",
                label: `Violations (${violationKeys?.size ?? 0})`,
                visible: hasAnyViolations,
              },
            ] as const
          )
            .filter((item) => item.visible)
            .map((item) => (
              <button
                key={item.key}
                type="button"
                aria-pressed={statusFilter === item.key}
                className={`venue-filter-pill${
                  statusFilter === item.key ? " venue-filter-pill--active" : ""
                }${item.key === "violations" ? " venue-filter-pill--danger" : ""}`}
                onClick={() => setStatusFilter(item.key)}
              >
                {item.label}
              </button>
            ))}
        </div>
      ) : null}

      {/* Always-visible status & zone legend positioned above the floor grid/map */}
      <div className="venue-legend" aria-label="Table and seat status legend">
        <span className="venue-legend__item">
          <span className="venue-legend__swatch venue-legend__swatch--warm" aria-hidden="true" />
          <Flame size={12} aria-hidden="true" style={{ color: "var(--warning)" }} />
          Warm zone
        </span>
        <span className="venue-legend__item">
          <span className="venue-legend__swatch venue-legend__swatch--normal" aria-hidden="true" />
          Normal zone
        </span>
        <span className="venue-legend__item">
          <span className="venue-legend__swatch venue-legend__swatch--draught" aria-hidden="true" />
          Draught zone
        </span>
        <span className="venue-legend__item">
          <span className="venue-legend__swatch venue-legend__swatch--unavailable" aria-hidden="true" />
          Unavailable
        </span>
        <span className="venue-legend__item">
          <span className="venue-legend__swatch venue-legend__swatch--wheelchair" aria-hidden="true" />
          <Accessibility size={12} aria-hidden="true" style={{ color: "var(--info)" }} />
          Wheelchair
        </span>
        <span className="venue-legend__item">
          <span className="venue-legend__swatch venue-legend__swatch--locked" aria-hidden="true" />
          <Lock size={12} aria-hidden="true" style={{ color: "var(--primary)" }} />
          Locked
        </span>
        <span className="venue-legend__item">
          <span className="venue-legend__swatch venue-legend__swatch--violation" aria-hidden="true" />
          <AlertTriangle size={12} aria-hidden="true" style={{ color: "var(--danger)" }} />
          Hard violation
        </span>
        {changedKeys && changedKeys.size > 0 ? (
          <span className="venue-legend__item">
            <span className="venue-legend__swatch venue-legend__swatch--changed" aria-hidden="true" />
            Affected by reflow
          </span>
        ) : null}
      </div>

      {viewMode === "map" ? (
        <div
          className={`venue-canvas${isDenseVenue ? " venue-canvas--dense" : ""}`}
          role="region"
          aria-label={ariaLabel}
        >
          <div className="venue-canvas__inner">
            {tables.map((table) => renderMapNode(table))}
          </div>
        </div>
      ) : (
        <div className="venue-grid-cards" role="region" aria-label={ariaLabel}>
          {filteredTables.length === 0 ? (
            <p className="venue-grid__empty">
              No tables match the current filter{search.trim() ? ` (“${search}”)` : ""}.
            </p>
          ) : (
            filteredTables.map((table) => renderGridCard(table))
          )}
        </div>
      )}
    </div>
  );
}
