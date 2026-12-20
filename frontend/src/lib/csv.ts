export const GUEST_CSV_HEADERS = [
  "name",
  "family_group",
  "rsvp_status",
  "warm_seating",
  "wheelchair_access",
  "preferred_zone",
] as const;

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
