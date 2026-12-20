import type { VenueTable, VenueTableCreate } from "../api/types";

export type MapTableDatum = Pick<
  VenueTable,
  "name" | "capacity" | "zone" | "wheelchair_spaces" | "position" | "available"
> & {
  /** Stable saved ID or temporary draft key used only for UI selection. */
  key: string;
  table_id?: string | null;
};

export interface NormalizedTablePoint {
  key: string;
  leftPct: number;
  topPct: number;
}

export interface NormalizedLayoutResult {
  points: Map<string, NormalizedTablePoint>;
  usedGridFallback: boolean;
}

/**
 * Normalize saved x/y coordinates into percentage positions inside a padded canvas.
 * Falls back to a clean evenly-spaced grid if coordinates are missing or identical.
 * Coordinates are visual presentation hints only — never physical venue geometry.
 */
export function normalizeTablePositions(tables: MapTableDatum[]): NormalizedLayoutResult {
  const points = new Map<string, NormalizedTablePoint>();
  if (tables.length === 0) {
    return { points, usedGridFallback: false };
  }

  const validCoords = tables.every(
    (table) =>
      Number.isFinite(table.position?.x) && Number.isFinite(table.position?.y),
  );

  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;

  if (validCoords) {
    for (const table of tables) {
      minX = Math.min(minX, table.position.x);
      maxX = Math.max(maxX, table.position.x);
      minY = Math.min(minY, table.position.y);
      maxY = Math.max(maxY, table.position.y);
    }
  }

  const spanX = maxX - minX;
  const spanY = maxY - minY;
  const allIdentical = !validCoords || (tables.length > 1 && spanX === 0 && spanY === 0);

  if (allIdentical || tables.length === 1) {
    if (tables.length === 1) {
      points.set(tables[0].key, { key: tables[0].key, leftPct: 50, topPct: 50 });
      return { points, usedGridFallback: allIdentical };
    }
    const cols = Math.ceil(Math.sqrt(tables.length));
    const rows = Math.ceil(tables.length / cols);
    const padX = 14;
    const padY = 18;
    tables.forEach((table, index) => {
      const col = index % cols;
      const row = Math.floor(index / cols);
      const leftPct = cols === 1 ? 50 : padX + (col / (cols - 1)) * (100 - padX * 2);
      const topPct = rows === 1 ? 50 : padY + (row / (rows - 1)) * (100 - padY * 2);
      points.set(table.key, { key: table.key, leftPct, topPct });
    });
    return { points, usedGridFallback: true };
  }

  const padX = 14;
  const padY = 19;

  for (const table of tables) {
    const leftPct =
      spanX === 0 ? 50 : padX + ((table.position.x - minX) / spanX) * (100 - padX * 2);
    const topPct =
      spanY === 0 ? 50 : padY + ((table.position.y - minY) / spanY) * (100 - padY * 2);
    points.set(table.key, { key: table.key, leftPct, topPct });
  }

  return { points, usedGridFallback: false };
}

export function validateVenueTableDraft(table: VenueTableCreate): string[] {
  const errors: string[] = [];
  if (!table.name.trim()) {
    errors.push("Table name is required.");
  }
  if (!Number.isInteger(table.capacity) || table.capacity <= 0) {
    errors.push("Capacity must be a positive whole number.");
  }
  if (!Number.isInteger(table.wheelchair_spaces) || table.wheelchair_spaces < 0) {
    errors.push("Wheelchair spaces must be 0 or more.");
  } else if (table.wheelchair_spaces > table.capacity) {
    errors.push("Wheelchair spaces cannot exceed table capacity.");
  }
  if (!Number.isFinite(table.position.x) || !Number.isFinite(table.position.y)) {
    errors.push("Position X and Y must be finite numbers.");
  }
  return errors;
}
