import * as Papa from "papaparse";
import type {
  FamilyGroup,
  RSVPStatus,
  WarmRequirement,
  Zone,
} from "../api/types";
import {
  RSVPStatus as RSVPStatusValues,
  WarmRequirement as WarmRequirementValues,
  Zone as ZoneValues,
} from "../api/types";

export const GUEST_CSV_HEADERS = [
  "name",
  "family_group",
  "rsvp_status",
  "warm_seating",
  "wheelchair_access",
  "preferred_zone",
] as const;

export const GUEST_IMPORT_BATCH_SIZE = 10;
export const GUEST_IMPORT_BATCH_PACE_MS = 250;
export const GUEST_IMPORT_SINGLE_ROW_PACE_MS = 150;

export function buildGuestCsvTemplate(): string {
  return `${GUEST_CSV_HEADERS.join(",")}\r\n`;
}

export function triggerBlobDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function triggerTextDownload(content: string, filename: string, mimeType = "text/csv;charset=utf-8"): void {
  const blob = new Blob([content], { type: mimeType });
  triggerBlobDownload(blob, filename);
}

export interface ParsedCsvErrorItem {
  label: string;
  message: string;
}

export interface ParsedGuestRowError {
  field: string;
  message: string;
}

export interface ParsedGuestRow {
  /** 1-based data row number, matching the backend contract (header is row 0). */
  rowNumber: number;
  name: string;
  familyGroupName: string;
  familyGroupId: string | null;
  rsvpStatus: RSVPStatus;
  warmSeating: WarmRequirement;
  wheelchairAccess: boolean;
  preferredZone: Zone | null;
  errors: ParsedGuestRowError[];
  raw: Record<string, string>;
  valid: boolean;
}

export interface GuestCsvParseResult {
  rows: ParsedGuestRow[];
  validRows: ParsedGuestRow[];
  invalidRows: ParsedGuestRow[];
  /** Header-level or file-level problems that prevent importing any row. */
  fileErrors: ParsedCsvErrorItem[];
  totalDataRows: number;
}

export function normalizeCsvHeader(raw: string): string {
  return raw.replace(/\uFEFF/g, "").trim().toLowerCase();
}

function escapeCsvCell(value: string): string {
  if (/[",\r\n]/.test(value)) {
    return `"${value.replace(/"/g, '""')}"`;
  }
  return value;
}

/**
 * Serialize valid rows into a backend-compatible CSV for the import endpoint.
 * Always emits the exact six normalized headers in contract order.
 */
export function serializeGuestRowsCsv(rows: ParsedGuestRow[]): string {
  const lines = [GUEST_CSV_HEADERS.join(",")];
  for (const row of rows) {
    lines.push(
      [
        row.name,
        row.familyGroupName,
        row.rsvpStatus,
        row.warmSeating,
        row.wheelchairAccess ? "true" : "false",
        row.preferredZone ?? "",
      ]
        .map(escapeCsvCell)
        .join(","),
    );
  }
  return `${lines.join("\r\n")}\r\n`;
}

function parseBooleanCell(raw: string): boolean | null {
  const normalized = raw.toLowerCase();
  if (normalized === "true" || normalized === "1" || normalized === "yes" || normalized === "y") {
    return true;
  }
  if (normalized === "false" || normalized === "0" || normalized === "no" || normalized === "n") {
    return false;
  }
  return null;
}

function indexFamiliesByName(families: FamilyGroup[]): Map<string, FamilyGroup[]> {
  const byName = new Map<string, FamilyGroup[]>();
  for (const family of families) {
    const existing = byName.get(family.name);
    if (existing) {
      existing.push(family);
    } else {
      byName.set(family.name, [family]);
    }
  }
  return byName;
}

/**
 * Parse and validate a guest CSV entirely in the browser with Papa Parse.
 * Headers are BOM-safe, trimmed, and lowercased. Data rows are validated with
 * the same defaults and enum/boolean rules as the backend import contract.
 */
export function parseGuestCsvText(text: string, families: FamilyGroup[]): GuestCsvParseResult {
  const parseResult = Papa.parse<string[]>(text.replace(/^\uFEFF/, ""), {
    skipEmptyLines: "greedy",
    dynamicTyping: false,
  });

  const fileErrors: ParsedCsvErrorItem[] = [];
  for (const error of parseResult.errors) {
    const row = typeof error.row === "number" ? error.row : 0;
    fileErrors.push({
      label: row === 0 ? "CSV" : `Row ${row}`,
      message: error.message,
    });
  }

  const nonEmptyRows = parseResult.data.filter(
    (row) => Array.isArray(row) && row.some((cell) => String(cell ?? "").trim() !== ""),
  );

  if (nonEmptyRows.length === 0) {
    fileErrors.push({ label: "CSV", message: "The CSV file is empty." });
    return { rows: [], validRows: [], invalidRows: [], fileErrors, totalDataRows: 0 };
  }

  const rawHeaderRow = nonEmptyRows[0];
  const headerRow = rawHeaderRow.map((cell) => normalizeCsvHeader(String(cell ?? "")));
  const expectedHeaders = new Set<string>(GUEST_CSV_HEADERS);
  const seenHeaders = new Set<string>();

  for (const header of headerRow) {
    if (header === "") {
      fileErrors.push({ label: "Header", message: "Blank column name in header row" });
      continue;
    }
    if (seenHeaders.has(header)) {
      fileErrors.push({ label: `Header (${header})`, message: `Duplicate column: ${header}` });
      continue;
    }
    seenHeaders.add(header);
    if (!expectedHeaders.has(header)) {
      fileErrors.push({ label: `Header (${header})`, message: `Unexpected column: ${header}` });
    }
  }
  for (const expected of GUEST_CSV_HEADERS) {
    if (!seenHeaders.has(expected)) {
      fileErrors.push({
        label: `Header (${expected})`,
        message: `Missing required column: ${expected}`,
      });
    }
  }

  if (fileErrors.length > 0) {
    return { rows: [], validRows: [], invalidRows: [], fileErrors, totalDataRows: 0 };
  }

  const dataRows = nonEmptyRows.slice(1);
  if (dataRows.length === 0) {
    fileErrors.push({
      label: "CSV",
      message: "The CSV contains a header row but no guest rows to import.",
    });
    return { rows: [], validRows: [], invalidRows: [], fileErrors, totalDataRows: 0 };
  }

  const headerIndex = new Map<string, number>();
  headerRow.forEach((header, index) => headerIndex.set(header, index));

  const familiesByName = indexFamiliesByName(families);
  const seenRowKeys = new Map<string, number>();
  const rows: ParsedGuestRow[] = [];

  for (let index = 0; index < dataRows.length; index += 1) {
    const rowNumber = index + 1;
    const rawRow = dataRows[index];
    const errors: ParsedGuestRowError[] = [];

    const raw: Record<string, string> = {};
    for (const header of GUEST_CSV_HEADERS) {
      const columnIndex = headerIndex.get(header) ?? -1;
      raw[header] =
        columnIndex >= 0 && columnIndex < rawRow.length ? String(rawRow[columnIndex] ?? "") : "";
    }

    if (rawRow.length !== GUEST_CSV_HEADERS.length) {
      errors.push({
        field: "row",
        message: `Incorrect number of CSV fields (expected ${GUEST_CSV_HEADERS.length}, got ${rawRow.length})`,
      });
    }

    const value = (header: (typeof GUEST_CSV_HEADERS)[number]): string => raw[header].trim();

    const name = value("name");
    if (!name) {
      errors.push({ field: "name", message: "Name is required" });
    }

    const familyGroupName = value("family_group");
    let familyGroupId: string | null = null;
    if (familyGroupName) {
      const matches = familiesByName.get(familyGroupName) ?? [];
      if (matches.length === 1) {
        familyGroupId = matches[0].family_group_id;
      } else if (matches.length > 1) {
        errors.push({
          field: "family_group",
          message: `Family group '${familyGroupName}' is ambiguous in this event`,
        });
      } else {
        errors.push({
          field: "family_group",
          message: `Family group '${familyGroupName}' not found in this event`,
        });
      }
    }

    const rawRsvpStatus = value("rsvp_status");
    let rsvpStatus: RSVPStatus = RSVPStatusValues.PENDING;
    if (rawRsvpStatus) {
      const normalized = rawRsvpStatus.toLowerCase();
      if (
        normalized === RSVPStatusValues.CONFIRMED ||
        normalized === RSVPStatusValues.PENDING ||
        normalized === RSVPStatusValues.DECLINED
      ) {
        rsvpStatus = normalized;
      } else {
        errors.push({
          field: "rsvp_status",
          message: `Invalid rsvp_status: '${rawRsvpStatus}'. Must be confirmed, pending, or declined`,
        });
      }
    }

    const rawWarmSeating = value("warm_seating");
    let warmSeating: WarmRequirement = WarmRequirementValues.NONE;
    if (rawWarmSeating) {
      const normalized = rawWarmSeating.toLowerCase();
      if (
        normalized === WarmRequirementValues.NONE ||
        normalized === WarmRequirementValues.REQUIRED
      ) {
        warmSeating = normalized;
      } else {
        errors.push({
          field: "warm_seating",
          message: `Invalid warm_seating: '${rawWarmSeating}'. Must be 'none' or 'required'`,
        });
      }
    }

    const rawWheelchairAccess = value("wheelchair_access");
    let wheelchairAccess = false;
    if (rawWheelchairAccess) {
      const parsed = parseBooleanCell(rawWheelchairAccess);
      if (parsed === null) {
        errors.push({
          field: "wheelchair_access",
          message: `Invalid wheelchair_access: '${rawWheelchairAccess}'. Must be true/false, 1/0, yes/no, or y/n`,
        });
      } else {
        wheelchairAccess = parsed;
      }
    }

    const rawPreferredZone = value("preferred_zone");
    let preferredZone: Zone | null = null;
    if (rawPreferredZone) {
      const normalized = rawPreferredZone.toLowerCase();
      if (
        normalized === ZoneValues.WARM ||
        normalized === ZoneValues.NORMAL ||
        normalized === ZoneValues.DRAUGHT
      ) {
        preferredZone = normalized;
      } else {
        errors.push({
          field: "preferred_zone",
          message: `Invalid preferred_zone: '${rawPreferredZone}'. Must be warm, normal, draught, or blank`,
        });
      }
    }

    if (errors.length === 0) {
      const rowKey = [
        name,
        familyGroupId ?? familyGroupName,
        rsvpStatus,
        warmSeating,
        wheelchairAccess ? "true" : "false",
        preferredZone ?? "",
      ].join("\u0001");
      const duplicateOf = seenRowKeys.get(rowKey);
      if (duplicateOf !== undefined) {
        errors.push({
          field: "duplicate",
          message: `Exact duplicate of row ${duplicateOf}`,
        });
      } else {
        seenRowKeys.set(rowKey, rowNumber);
      }
    }

    rows.push({
      rowNumber,
      name,
      familyGroupName,
      familyGroupId,
      rsvpStatus,
      warmSeating,
      wheelchairAccess,
      preferredZone,
      errors,
      raw,
      valid: errors.length === 0,
    });
  }

  const validRows = rows.filter((row) => row.valid);
  const invalidRows = rows.filter((row) => !row.valid);
  return { rows, validRows, invalidRows, fileErrors, totalDataRows: rows.length };
}

export async function parseGuestCsvFile(
  file: File,
  families: FamilyGroup[],
): Promise<GuestCsvParseResult> {
  const text = await file.text();
  return parseGuestCsvText(text, families);
}

/**
 * Parse backend CSV validation detail strings (e.g.
 * "CSV validation failed: row 2: rsvp_status: ...; row 3: duplicate: ...")
 * into structured display items without hiding any server detail.
 */
export function parseCsvErrorDetail(message: string): {
  summary: string;
  items: ParsedCsvErrorItem[];
} {
  const prefix = "CSV validation failed:";
  const idx = message.indexOf(prefix);
  if (idx === -1) {
    return { summary: message, items: [] };
  }

  const body = message.slice(idx + prefix.length).trim();
  if (!body) {
    return { summary: "CSV validation failed.", items: [] };
  }

  const rawParts = body
    .split(";")
    .map((part) => part.trim())
    .filter(Boolean);

  const items: ParsedCsvErrorItem[] = rawParts.map((part) => {
    const match = /^row\s+(\d+):\s*([^:]+):\s*(.+)$/i.exec(part);
    if (match) {
      const rowNum = Number(match[1]);
      const field = match[2].trim();
      const rowMsg = match[3].trim();
      const label = rowNum === 0 ? `Header (${field})` : `Row ${rowNum} • ${field}`;
      return { label, message: rowMsg };
    }
    return { label: "Validation", message: part };
  });

  return {
    summary: `Import rejected — ${items.length} ${items.length === 1 ? "issue" : "issues"} found. No guests were added.`,
    items,
  };
}
