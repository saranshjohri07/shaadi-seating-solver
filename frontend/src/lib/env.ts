const DEFAULT_LOCAL_API_ORIGIN = "http://localhost:8000";

function normalizeOrigin(raw: string | undefined): string {
  const trimmed = (raw ?? "").trim();
  const value = trimmed.length > 0 ? trimmed : DEFAULT_LOCAL_API_ORIGIN;
  const withoutTrailingSlash = value.replace(/\/+$/, "");
  // Guard against accidentally including /api in VITE_API_BASE_URL so /api appears once.
  return withoutTrailingSlash.endsWith("/api")
    ? withoutTrailingSlash.slice(0, -4)
    : withoutTrailingSlash;
}

function parseAllowlist(raw: string | undefined): string[] | null {
  if (typeof raw !== "string") return null;
  const ids = raw
    .split(",")
    .map((entry) => entry.trim())
    .filter(Boolean);
  return ids.length > 0 ? Array.from(new Set(ids)) : null;
}

export const API_BASE_URL = normalizeOrigin(import.meta.env.VITE_API_BASE_URL);

export const IS_CUSTOM_API_URL =
  typeof import.meta.env.VITE_API_BASE_URL === "string" &&
  import.meta.env.VITE_API_BASE_URL.trim().length > 0;

/**
 * Optional allowlist of event IDs to display on the wedding selector.
 * Returns null when unset so normal development mode shows all backend events.
 */
export const DEMO_EVENT_ALLOWLIST = parseAllowlist(import.meta.env.VITE_DEMO_EVENT_IDS);
