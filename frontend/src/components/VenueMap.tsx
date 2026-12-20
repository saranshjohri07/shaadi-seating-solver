import { Accessibility, Ban, Grid2x2, Lock, Map as MapIcon, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { Zone } from "../api/types";
import { normalizeTablePositions, type MapTableDatum } from "../lib/venueLayout";

export interface VenueMapProps {
  tables: MapTableDatum[];
  selectedKey?: string | null;
  onSelectTable?: (key: string) => void;
  /** Optional occupancy counts keyed by table key/table_id. */
  occupiedByKey?: Record<string, number>;
  /** Optional locked assignment counts keyed by table key/table_id. */
  lockedCountByKey?: Record<string, number>;
  /** Optional set of keys to highlight as changed during reflow comparison. */
  changedKeys?: Set<string>;
  /** Optional single key to emphasize while dimming others (e.g. guest search or guest table). */
  focusKey?: string | null;
  /** Initial view mode; large venues (>=24 tables) default to grid for clarity. */
  defaultView?: "map" | "grid";
  /** Show search control for large venues. */
  showSearch?: boolean;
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
      `${table.wheelchair_spaces} wheelchair ${table.wheelchair_spaces === 1 ? "space" : "spaces"}`,
    );
  }
  if (lockedCount > 0) {
    parts.push(`${lockedCount} locked`);
  }
  if (!table.available) {
    parts.push("unavailable");
  }
  if (isSelected) {
    parts.push("selected");
  }
  return parts.join(", ");
}

export function VenueMap({
  tables,
  selectedKey,
  onSelectTable,
  occupiedByKey,
  lockedCountByKey,
  changedKeys,
  focusKey,
  defaultView,
  showSearch = false,
  ariaLabel = "Top-down venue table layout",
}: VenueMapProps) {
  const [viewMode, setViewMode] = useState<"map" | "grid">(
    defaultView ?? (tables.length >= 24 ? "grid" : "map"),
  );
  const [search, setSearch] = useState("");

  const filteredTables = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return tables;
    return tables.filter(
      (table) =>
        table.name.toLowerCase().includes(q) || ZONE_LABELS[table.zone].toLowerCase().includes(q),
    );
  }, [tables, search]);

  const layout = useMemo(() => normalizeTablePositions(tables), [tables]);
  const visibleKeys = useMemo(
    () => new Set(filteredTables.map((table) => table.key)),
    [filteredTables],
  );
  const hasAnyLocks = useMemo(
    () => Boolean(lockedCountByKey && Object.values(lockedCountByKey).some((count) => count > 0)),
    [lockedCountByKey],
  );

  const renderNode = (table: MapTableDatum, positioned: boolean) => {
    const point = layout.points.get(table.key);
    const isSelected = selectedKey === table.key;
    const isChanged = changedKeys?.has(table.key) ?? false;
    const isFocused = focusKey === table.key;
    const isDimmed =
      (focusKey ? focusKey !== table.key : false) ||
      (search.trim() ? !visibleKeys.has(table.key) : false);
    const occupied = occupiedByKey?.[table.key];
    const lockedCount = lockedCountByKey?.[table.key] ?? 0;
    const isInteractive = Boolean(onSelectTable);

    const classes = [
      "table-node",
      `table-node--${table.zone}`,
      !table.available ? "table-node--unavailable" : "",
      isSelected ? "table-node--selected" : "",
      isFocused ? "table-node--focused" : "",
      isChanged ? "table-node--changed" : "",
      isDimmed ? "table-node--dimmed" : "",
      positioned ? "table-node--positioned" : "table-node--grid",
    ]
      .filter(Boolean)
      .join(" ");

    const style =
      positioned && point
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
        aria-label={formatTableAriaLabel(table, occupied, lockedCount, isSelected)}
        disabled={!isInteractive}
      >
        <span className="table-node__ring" aria-hidden="true" />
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
              {ZONE_LABELS[table.zone]}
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

  return (
    <div className="venue-map">
      <div className="venue-map__toolbar">
        <div className="venue-map__toolbar-left">
          <div className="venue-view-toggle" role="group" aria-label="Layout view mode">
            <button
              type="button"
              className={`venue-view-toggle__btn${viewMode === "map" ? " venue-view-toggle__btn--active" : ""}`}
              onClick={() => setViewMode("map")}
              aria-pressed={viewMode === "map"}
            >
              <MapIcon size={14} aria-hidden="true" />
              <span>Map view</span>
            </button>
            <button
              type="button"
              className={`venue-view-toggle__btn${viewMode === "grid" ? " venue-view-toggle__btn--active" : ""}`}
              onClick={() => setViewMode("grid")}
              aria-pressed={viewMode === "grid"}
            >
              <Grid2x2 size={14} aria-hidden="true" />
              <span>Grid view</span>
            </button>
          </div>

          {layout.usedGridFallback && viewMode === "map" ? (
            <span className="venue-map__hint">Even grid preview (saved coordinates match)</span>
          ) : (
            <span className="venue-map__hint">Display layout from saved X/Y coordinates</span>
          )}
        </div>

        {(showSearch || tables.length >= 16) ? (
          <div className="venue-map__search">
            <Search size={14} className="search-wrap__icon" aria-hidden="true" />
            <label htmlFor="venue-map-search" className="sr-only">
              Find table
            </label>
            <input
              id="venue-map-search"
              type="search"
              className="input-control"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Find table…"
            />
          </div>
        ) : null}
      </div>

      {viewMode === "map" ? (
        <div className="venue-canvas" role="region" aria-label={ariaLabel}>
          <div className="venue-canvas__inner">
            {tables.map((table) => renderNode(table, true))}
          </div>
        </div>
      ) : (
        <div className="venue-grid" role="region" aria-label={ariaLabel}>
          {filteredTables.length === 0 ? (
            <p className="venue-grid__empty">No tables match “{search}”.</p>
          ) : (
            filteredTables.map((table) => renderNode(table, false))
          )}
        </div>
      )}

      <div className="venue-legend" aria-label="Zone legend">
        <span className="venue-legend__item">
          <span className="venue-legend__swatch venue-legend__swatch--warm" aria-hidden="true" />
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
          Unavailable (excluded)
        </span>
        {hasAnyLocks ? (
          <span className="venue-legend__item">
            <Lock size={12} aria-hidden="true" style={{ color: "var(--primary)" }} />
            Contains locked guest
          </span>
        ) : null}
        {changedKeys && changedKeys.size > 0 ? (
          <span className="venue-legend__item">
            <span className="venue-legend__swatch venue-legend__swatch--changed" aria-hidden="true" />
            Affected by reflow
          </span>
        ) : null}
      </div>
    </div>
  );
}
