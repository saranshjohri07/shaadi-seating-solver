import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Accessibility,
  AlertTriangle,
  Ban,
  CheckCircle2,
  Compass,
  Flame,
  Loader2,
  Plus,
  RotateCcw,
  Save,
  Trash2,
  Users,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { listVenueTables, replaceVenueTables } from "../../api/venue";
import {
  Zone,
  type VenueTable,
  type VenueTableReplace,
  type WeddingEvent,
} from "../../api/types";
import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { Card, CardBody, CardHeader } from "../../components/Card";
import { EmptyState, ErrorState, InlineErrorAlert, LoadingState } from "../../components/StatePanel";
import { VenueMap } from "../../components/VenueMap";
import { queryKeys } from "../../hooks/queryKeys";
import { useEventInvalidation } from "../../hooks/useEventInvalidation";
import { useToast } from "../../hooks/useToast";
import { formatCount, getErrorMessage } from "../../lib/format";
import { validateVenueTableDraft, type MapTableDatum } from "../../lib/venueLayout";

interface StagedTable {
  key: string;
  table_id: string | null;
  name: string;
  capacity: number;
  zone: Zone;
  wheelchair_spaces: number;
  position: { x: number; y: number };
  available: boolean;
}

function toStagedTables(tables: VenueTable[]): StagedTable[] {
  return tables.map((table) => ({
    key: table.table_id,
    table_id: table.table_id,
    name: table.name,
    capacity: table.capacity,
    zone: table.zone,
    wheelchair_spaces: table.wheelchair_spaces,
    position: {
      x: table.position?.x ?? 0,
      y: table.position?.y ?? 0,
    },
    available: table.available,
  }));
}

function serializeForDiff(tables: StagedTable[]): string {
  return JSON.stringify(
    tables.map((t) => ({
      id: t.table_id,
      name: t.name.trim(),
      capacity: t.capacity,
      zone: t.zone,
      wc: t.wheelchair_spaces,
      x: t.position.x,
      y: t.position.y,
      available: t.available,
    })),
  );
}

function suggestNextTableName(existing: StagedTable[]): string {
  const taken = new Set(existing.map((t) => t.name.trim().toLowerCase()));
  let idx = existing.length + 1;
  while (idx < 999) {
    const candidate = `T${String(idx).padStart(2, "0")}`;
    if (!taken.has(candidate.toLowerCase())) return candidate;
    idx += 1;
  }
  return `Table ${existing.length + 1}`;
}

function suggestNextPosition(existing: StagedTable[]): { x: number; y: number } {
  if (existing.length === 0) return { x: 100, y: 100 };
  const last = existing[existing.length - 1];
  const col = existing.length % 3;
  const row = Math.floor(existing.length / 3);
  if (col === 0) {
    return { x: 100, y: Math.max(100, (last.position.y || 100) + 180) };
  }
  return { x: 100 + col * 200, y: 100 + row * 180 };
}

function zoneLabel(zone: Zone): string {
  switch (zone) {
    case Zone.WARM:
      return "Warm";
    case Zone.NORMAL:
      return "Normal";
    case Zone.DRAUGHT:
      return "Draught";
  }
}

export function VenuePage() {
  const event = useOutletContext<WeddingEvent>();
  const queryClient = useQueryClient();
  const { pushToast } = useToast();
  const { invalidateAfterVenueMutation } = useEventInvalidation();
  const newKeyCounter = useRef(1);

  const venueQuery = useQuery({
    queryKey: queryKeys.venue(event.event_id),
    queryFn: ({ signal }) => listVenueTables(event.event_id, signal),
  });

  const [draft, setDraft] = useState<StagedTable[] | null>(null);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);

  const serverTables = useMemo(() => venueQuery.data ?? [], [venueQuery.data]);
  const baseline = useMemo(() => toStagedTables(serverTables), [serverTables]);
  const tables = draft ?? baseline;

  const isDirty = useMemo(
    () => draft !== null && serializeForDiff(draft) !== serializeForDiff(baseline),
    [draft, baseline],
  );

  // Warn user before leaving page with unsaved venue edits.
  useEffect(() => {
    if (!isDirty) return;
    const handleBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => window.removeEventListener("beforeunload", handleBeforeUnload);
  }, [isDirty]);

  const effectiveSelectedKey = useMemo(() => {
    if (selectedKey && tables.some((t) => t.key === selectedKey)) return selectedKey;
    return tables[0]?.key ?? null;
  }, [selectedKey, tables]);

  const selectedTable = useMemo(
    () => tables.find((t) => t.key === effectiveSelectedKey) ?? null,
    [tables, effectiveSelectedKey],
  );

  const validationByKey = useMemo(() => {
    const map: Record<string, string[]> = {};
    for (const table of tables) {
      const errors = validateVenueTableDraft(table);
      if (errors.length > 0) {
        map[table.key] = errors;
      }
    }
    return map;
  }, [tables]);

  const hasValidationErrors = Object.keys(validationByKey).length > 0;

  const stats = useMemo(() => {
    let availableTables = 0;
    let availableSeats = 0;
    let warmSeats = 0;
    let wheelchairSpaces = 0;
    let unavailableTables = 0;

    for (const table of tables) {
      if (!table.available) {
        unavailableTables += 1;
        continue;
      }
      availableTables += 1;
      const cap = Number.isFinite(table.capacity) && table.capacity > 0 ? table.capacity : 0;
      const wc =
        Number.isFinite(table.wheelchair_spaces) && table.wheelchair_spaces >= 0
          ? table.wheelchair_spaces
          : 0;
      availableSeats += cap;
      if (table.zone === Zone.WARM) warmSeats += cap;
      wheelchairSpaces += wc;
    }

    return {
      totalTables: tables.length,
      availableTables,
      unavailableTables,
      availableSeats,
      warmSeats,
      wheelchairSpaces,
    };
  }, [tables]);

  const mapTables: MapTableDatum[] = useMemo(
    () =>
      tables.map((t) => ({
        key: t.key,
        table_id: t.table_id,
        name: t.name.trim() || "Untitled",
        capacity: Number.isFinite(t.capacity) && t.capacity > 0 ? t.capacity : 0,
        zone: t.zone,
        wheelchair_spaces:
          Number.isFinite(t.wheelchair_spaces) && t.wheelchair_spaces >= 0
            ? t.wheelchair_spaces
            : 0,
        position: t.position,
        available: t.available,
      })),
    [tables],
  );

  const saveMutation = useMutation({
    mutationFn: async (rows: StagedTable[]) => {
      const payload: VenueTableReplace[] = rows.map((row) => {
        const base: VenueTableReplace = {
          name: row.name.trim(),
          capacity: row.capacity,
          zone: row.zone,
          wheelchair_spaces: row.wheelchair_spaces,
          position: {
            x: row.position.x,
            y: row.position.y,
          },
          available: row.available,
        };
        // Preserve server IDs on existing tables; omit table_id completely for new tables.
        if (row.table_id) {
          base.table_id = row.table_id;
        }
        return base;
      });
      return replaceVenueTables(event.event_id, payload);
    },
    onSuccess: async (saved) => {
      setSaveError(null);
      setDraft(null);
      if (selectedKey && saved.some((t) => t.table_id === selectedKey)) {
        setSelectedKey(selectedKey);
      } else {
        setSelectedKey(saved[0]?.table_id ?? null);
      }
      queryClient.setQueryData(queryKeys.venue(event.event_id), saved);
      void invalidateAfterVenueMutation(event.event_id).catch(() => {});
      pushToast(`Venue saved (${formatCount(saved.length)} ${saved.length === 1 ? "table" : "tables"}).`, "success");
    },
    onError: (err) => {
      setSaveError(getErrorMessage(err));
    },
  });

  const updateSelected = (updater: (table: StagedTable) => StagedTable) => {
    if (!effectiveSelectedKey) return;
    setSaveError(null);
    setDraft((prev) => {
      const source = prev ?? baseline;
      return source.map((item) => (item.key === effectiveSelectedKey ? updater(item) : item));
    });
  };

  const handleAddTable = () => {
    setSaveError(null);
    const source = draft ?? baseline;
    const tempKey = `new-${newKeyCounter.current++}`;
    const newTable: StagedTable = {
      key: tempKey,
      table_id: null,
      name: suggestNextTableName(source),
      capacity: 4,
      zone: Zone.NORMAL,
      wheelchair_spaces: 0,
      position: suggestNextPosition(source),
      available: true,
    };
    setDraft([...source, newTable]);
    setSelectedKey(tempKey);
  };

  const handleRemoveTable = (key: string) => {
    setSaveError(null);
    const source = draft ?? baseline;
    const next = source.filter((item) => item.key !== key);
    setDraft(next);
    if (effectiveSelectedKey === key) {
      setSelectedKey(next[0]?.key ?? null);
    }
  };

  const handleDiscard = () => {
    setDraft(null);
    setSaveError(null);
    setSelectedKey(baseline[0]?.key ?? null);
  };

  const handleSave = () => {
    setSaveError(null);
    if (hasValidationErrors) {
      const firstInvalidKey = Object.keys(validationByKey)[0];
      if (firstInvalidKey) setSelectedKey(firstInvalidKey);
      setSaveError("Please fix the highlighted table validation errors before saving.");
      return;
    }
    saveMutation.mutate(tables);
  };

  const selectedErrors = selectedTable ? validationByKey[selectedTable.key] ?? [] : [];

  return (
    <div className="panel-enter" style={{ display: "flex", flexDirection: "column", gap: "20px" }}>
      <header className="page-head">
        <div>
          <h1 className="page-title">Venue tables</h1>
          <p className="page-subtitle">
            Arrange tables, thermal zones, wheelchair spaces, and availability. Changes save as a
            single venue update.
          </p>
        </div>

        <div className="page-head__actions">
          <Button variant="secondary" onClick={handleAddTable} disabled={saveMutation.isPending || venueQuery.isPending}>
            <Plus size={15} aria-hidden="true" />
            <span>Add table</span>
          </Button>
          {isDirty ? (
            <Button variant="ghost" onClick={handleDiscard} disabled={saveMutation.isPending}>
              <RotateCcw size={15} aria-hidden="true" />
              <span>Discard</span>
            </Button>
          ) : null}
          <Button
            variant="primary"
            onClick={handleSave}
            disabled={!isDirty || saveMutation.isPending || venueQuery.isPending}
          >
            {saveMutation.isPending ? (
              <Loader2 size={15} className="icon-spin" aria-hidden="true" />
            ) : (
              <Save size={15} aria-hidden="true" />
            )}
            <span>{saveMutation.isPending ? "Saving…" : "Save venue"}</span>
          </Button>
        </div>
      </header>

      {isDirty ? (
        <div className="unsaved-bar" role="status">
          <span className="unsaved-bar__info">
            <AlertTriangle size={15} aria-hidden="true" />
            <span>
              You have unsaved venue changes. Capacity totals reflect your draft until you click{" "}
              <strong>Save venue</strong>.
            </span>
          </span>
          <div className="unsaved-bar__actions">
            <Button variant="ghost" size="sm" onClick={handleDiscard} disabled={saveMutation.isPending}>
              Discard
            </Button>
            <Button variant="primary" size="sm" onClick={handleSave} disabled={saveMutation.isPending}>
              Save now
            </Button>
          </div>
        </div>
      ) : null}

      {saveError ? (
        <InlineErrorAlert message={saveError} error={saveMutation.error} />
      ) : null}

      {venueQuery.isPending ? (
        <LoadingState label="Loading venue tables…" cards={3} />
      ) : venueQuery.isError && !venueQuery.data ? (
        <ErrorState
          title="Unable to load venue tables"
          message={getErrorMessage(venueQuery.error)}
          error={venueQuery.error}
          onRetry={() => void venueQuery.refetch()}
          retryLabel="Try again"
        />
      ) : (
        <>
          <section aria-label="Aggregate venue capacity" className="kpi-grid">
            <article className="kpi-card">
              <div className="kpi-card__top">
                <span className="kpi-card__label">Available seats</span>
                <span className="kpi-card__icon" aria-hidden="true">
                  <Users size={16} />
                </span>
              </div>
              <div className="kpi-card__value tabular-nums">
                {formatCount(stats.availableSeats)}
              </div>
              <div className="kpi-card__meta">Excludes unavailable tables</div>
            </article>

            <article className="kpi-card">
              <div className="kpi-card__top">
                <span className="kpi-card__label">Tables active</span>
                <span className="kpi-card__icon kpi-card__icon--success" aria-hidden="true">
                  <Compass size={16} />
                </span>
              </div>
              <div className="kpi-card__value tabular-nums">
                {formatCount(stats.availableTables)} / {formatCount(stats.totalTables)}
              </div>
              <div className="kpi-card__meta tabular-nums">
                {stats.unavailableTables > 0
                  ? `${formatCount(stats.unavailableTables)} unavailable`
                  : "All tables available"}
              </div>
            </article>

            <article className="kpi-card">
              <div className="kpi-card__top">
                <span className="kpi-card__label">Warm-zone seats</span>
                <span className="kpi-card__icon kpi-card__icon--warning" aria-hidden="true">
                  <Flame size={16} />
                </span>
              </div>
              <div className="kpi-card__value tabular-nums">{formatCount(stats.warmSeats)}</div>
              <div className="kpi-card__meta">Across available warm tables</div>
            </article>

            <article className="kpi-card">
              <div className="kpi-card__top">
                <span className="kpi-card__label">Wheelchair spaces</span>
                <span className="kpi-card__icon kpi-card__icon--info" aria-hidden="true">
                  <Accessibility size={16} />
                </span>
              </div>
              <div className="kpi-card__value tabular-nums">
                {formatCount(stats.wheelchairSpaces)}
              </div>
              <div className="kpi-card__meta">Counted within table capacity</div>
            </article>
          </section>

          {tables.length === 0 ? (
            <EmptyState
              icon={<Compass size={22} />}
              title="No venue tables yet"
              message="Add tables with capacities, thermal zones, and wheelchair spaces to build your seating layout."
              action={
                <Button variant="primary" onClick={handleAddTable}>
                  <Plus size={15} aria-hidden="true" />
                  <span>Add first table</span>
                </Button>
              }
            />
          ) : (
            <>
              <div className="venue-layout">
                <Card>
                  <CardHeader
                    title="Top-down layout"
                    subtitle="Select any table to edit its capacity, zone, wheelchair spaces, availability, or saved position."
                  />
                  <CardBody>
                    <VenueMap
                      tables={mapTables}
                      selectedKey={effectiveSelectedKey}
                      onSelectTable={(key) => setSelectedKey(key)}
                      ariaLabel="Editable top-down venue table layout"
                    />
                  </CardBody>
                </Card>

                <aside className="inspector-card" aria-label="Selected table details">
                  {selectedTable ? (
                    <>
                      <div className="inspector-card__head">
                        <div>
                          <h2 className="card-title">{selectedTable.name.trim() || "Untitled table"}</h2>
                          <p className="card-subtitle">
                            {selectedTable.table_id ? "Saved table" : "New unsaved table"}
                          </p>
                        </div>
                        <Badge
                          tone={selectedTable.available ? "success" : "neutral"}
                          icon={
                            selectedTable.available ? (
                              <CheckCircle2 size={12} />
                            ) : (
                              <Ban size={12} />
                            )
                          }
                        >
                          {selectedTable.available ? "Available" : "Unavailable"}
                        </Badge>
                      </div>

                      <div className="inspector-card__body">
                        <div className="field">
                          <label htmlFor="table-name" className="field__label">
                            Table name
                            <span className="field__required" aria-hidden="true">
                              *
                            </span>
                          </label>
                          <input
                            id="table-name"
                            type="text"
                            className="input-control"
                            value={selectedTable.name}
                            onChange={(e) =>
                              updateSelected((t) => ({ ...t, name: e.target.value }))
                            }
                            placeholder="e.g. T01"
                            disabled={saveMutation.isPending}
                          />
                        </div>

                        <div className="form-grid-2">
                          <div className="field">
                            <label htmlFor="table-capacity" className="field__label">
                              Capacity
                            </label>
                            <input
                              id="table-capacity"
                              type="number"
                              min={1}
                              step={1}
                              inputMode="numeric"
                              className="input-control tabular-nums"
                              value={Number.isNaN(selectedTable.capacity) ? "" : selectedTable.capacity}
                              onChange={(e) =>
                                updateSelected((t) => ({
                                  ...t,
                                  capacity: e.target.value === "" ? NaN : Number(e.target.value),
                                }))
                              }
                              disabled={saveMutation.isPending}
                            />
                          </div>

                          <div className="field">
                            <label htmlFor="table-wheelchair" className="field__label">
                              Wheelchair spaces
                            </label>
                            <input
                              id="table-wheelchair"
                              type="number"
                              min={0}
                              step={1}
                              inputMode="numeric"
                              className="input-control tabular-nums"
                              value={
                                Number.isNaN(selectedTable.wheelchair_spaces)
                                  ? ""
                                  : selectedTable.wheelchair_spaces
                              }
                              onChange={(e) =>
                                updateSelected((t) => ({
                                  ...t,
                                  wheelchair_spaces:
                                    e.target.value === "" ? NaN : Number(e.target.value),
                                }))
                              }
                              disabled={saveMutation.isPending}
                            />
                          </div>
                        </div>

                        <div className="field">
                          <span className="field__label">Thermal zone</span>
                          <div className="zone-pills" role="radiogroup" aria-label="Thermal zone">
                            {(
                              [
                                { value: Zone.WARM, label: "Warm" },
                                { value: Zone.NORMAL, label: "Normal" },
                                { value: Zone.DRAUGHT, label: "Draught" },
                              ] as const
                            ).map(({ value, label }) => {
                              const active = selectedTable.zone === value;
                              return (
                                <button
                                  key={value}
                                  type="button"
                                  role="radio"
                                  aria-checked={active}
                                  className={`zone-pill${active ? ` zone-pill--${value}` : ""}`}
                                  onClick={() => updateSelected((t) => ({ ...t, zone: value }))}
                                  disabled={saveMutation.isPending}
                                >
                                  {label}
                                </button>
                              );
                            })}
                          </div>
                        </div>

                        <label className="checkbox-row">
                          <input
                            type="checkbox"
                            checked={selectedTable.available}
                            onChange={(e) =>
                              updateSelected((t) => ({ ...t, available: e.target.checked }))
                            }
                            disabled={saveMutation.isPending}
                          />
                          <span className="checkbox-row__text">
                            <span className="checkbox-row__title">Available for seating</span>
                            <span className="checkbox-row__desc">
                              Unavailable tables stay visible but are excluded from seating capacity.
                            </span>
                          </span>
                        </label>

                        <div className="fieldset-box">
                          <span className="fieldset-box__title">Saved display position</span>
                          <div className="form-grid-2">
                            <div className="field">
                              <label htmlFor="table-pos-x" className="field__label">
                                Position X
                              </label>
                              <input
                                id="table-pos-x"
                                type="number"
                                step="any"
                                className="input-control tabular-nums"
                                value={
                                  Number.isNaN(selectedTable.position.x)
                                    ? ""
                                    : selectedTable.position.x
                                }
                                onChange={(e) =>
                                  updateSelected((t) => ({
                                    ...t,
                                    position: {
                                      ...t.position,
                                      x: e.target.value === "" ? NaN : Number(e.target.value),
                                    },
                                  }))
                                }
                                disabled={saveMutation.isPending}
                              />
                            </div>
                            <div className="field">
                              <label htmlFor="table-pos-y" className="field__label">
                                Position Y
                              </label>
                              <input
                                id="table-pos-y"
                                type="number"
                                step="any"
                                className="input-control tabular-nums"
                                value={
                                  Number.isNaN(selectedTable.position.y)
                                    ? ""
                                    : selectedTable.position.y
                                }
                                onChange={(e) =>
                                  updateSelected((t) => ({
                                    ...t,
                                    position: {
                                      ...t.position,
                                      y: e.target.value === "" ? NaN : Number(e.target.value),
                                    },
                                  }))
                                }
                                disabled={saveMutation.isPending}
                              />
                            </div>
                          </div>
                          <span className="field__hint">
                            Used only to arrange the visual map — does not alter solver distances.
                          </span>
                        </div>

                        {selectedErrors.length > 0 ? (
                          <div className="inline-alert inline-alert--danger" role="alert">
                            <AlertTriangle
                              size={15}
                              aria-hidden="true"
                              className="inline-alert__icon"
                            />
                            <ul style={{ margin: 0, paddingLeft: "16px" }}>
                              {selectedErrors.map((err) => (
                                <li key={err}>{err}</li>
                              ))}
                            </ul>
                          </div>
                        ) : null}
                      </div>

                      <div className="inspector-card__foot">
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => handleRemoveTable(selectedTable.key)}
                          disabled={saveMutation.isPending}
                          style={{ color: "var(--danger)" }}
                        >
                          <Trash2 size={14} aria-hidden="true" />
                          <span>Remove table</span>
                        </Button>
                        <Button
                          variant="primary"
                          size="sm"
                          onClick={handleSave}
                          disabled={!isDirty || saveMutation.isPending}
                        >
                          Save venue
                        </Button>
                      </div>
                    </>
                  ) : null}
                </aside>
              </div>

              <div className="table-card">
                <div className="table-scroll">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Table</th>
                        <th>Zone</th>
                        <th>Capacity</th>
                        <th>Wheelchair spaces</th>
                        <th>Saved position</th>
                        <th>Availability</th>
                      </tr>
                    </thead>
                    <tbody>
                      {tables.map((table) => {
                        const isSelected = table.key === effectiveSelectedKey;
                        const rowErrors = validationByKey[table.key];
                        return (
                          <tr
                            key={table.key}
                            style={{
                              backgroundColor: isSelected ? "var(--primary-soft)" : undefined,
                            }}
                          >
                            <td>
                              <button
                                type="button"
                                className="table-row-trigger"
                                onClick={() => setSelectedKey(table.key)}
                                aria-pressed={isSelected}
                              >
                                {table.name.trim() || "Untitled"}
                              </button>
                              {!table.table_id ? (
                                <span style={{ marginLeft: "8px" }}>
                                  <Badge tone="gold">New</Badge>
                                </span>
                              ) : null}
                              {rowErrors ? (
                                <span style={{ marginLeft: "8px" }}>
                                  <Badge tone="danger">Needs fix</Badge>
                                </span>
                              ) : null}
                            </td>
                            <td>
                              <Badge tone={table.zone}>{zoneLabel(table.zone)}</Badge>
                            </td>
                            <td className="tabular-nums">
                              {Number.isFinite(table.capacity) ? table.capacity : "—"}
                            </td>
                            <td className="tabular-nums">
                              {Number.isFinite(table.wheelchair_spaces)
                                ? table.wheelchair_spaces
                                : "—"}
                            </td>
                            <td className="tabular-nums" style={{ color: "var(--muted)", fontSize: "13px" }}>
                              {Number.isFinite(table.position.x) && Number.isFinite(table.position.y)
                                ? `(${table.position.x}, ${table.position.y})`
                                : "Invalid"}
                            </td>
                            <td>
                              <Badge
                                tone={table.available ? "success" : "neutral"}
                                icon={
                                  table.available ? (
                                    <CheckCircle2 size={12} />
                                  ) : (
                                    <Ban size={12} />
                                  )
                                }
                              >
                                {table.available ? "Available" : "Unavailable"}
                              </Badge>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
