import { ApiError } from "../api/client";

/** Format an ISO calendar date (YYYY-MM-DD) safely without timezone shift. */
export function formatWeddingDate(value: string | null | undefined): string {
  if (!value) return "Date not set";
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value.trim());
  if (!match) return value;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const date = new Date(Date.UTC(year, month - 1, day));
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  }).format(date);
}

/** Human-readable status label without inventing states. */
export function formatEventStatus(status: string): string {
  if (!status) return "Unknown";
  return status.charAt(0).toUpperCase() + status.slice(1).replace(/_/g, " ");
}

/** Format an integer count with locale grouping. */
export function formatCount(value: number): string {
  return new Intl.NumberFormat("en-US").format(value);
}

export function isRateLimitError(error: unknown): boolean {
  return error instanceof ApiError && error.status === 429;
}

export function getRetryAfterSeconds(error: unknown): number | null {
  if (!(error instanceof ApiError)) return null;
  const candidate = (error as { retryAfterSeconds?: unknown }).retryAfterSeconds;
  if (typeof candidate === "number" && Number.isFinite(candidate) && candidate > 0) {
    return Math.ceil(candidate);
  }
  return null;
}

export function formatRetryCountdown(seconds: number): string {
  const safe = Math.max(0, Math.ceil(seconds));
  if (safe < 60) return `${safe}s`;
  const mins = Math.floor(safe / 60);
  const rem = safe % 60;
  return rem > 0 ? `${mins}m ${rem}s` : `${mins}m`;
}

/** Extract a safe user-facing message from any thrown error. */
export function getErrorMessage(error: unknown): string {
  if (isRateLimitError(error)) {
    const retryAfter = getRetryAfterSeconds(error);
    const waitText = retryAfter
      ? ` Please wait ${formatRetryCountdown(retryAfter)} before trying again.`
      : " Please wait a moment before trying again.";
    const raw = error instanceof Error ? error.message.trim() : "";
    if (!raw || /^Request failed \(HTTP 429\)\.?$/i.test(raw)) {
      return `Rate limit reached (HTTP 429) — too many requests in a short window.${waitText}`;
    }
    return `${raw} (HTTP 429).${waitText}`;
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return "An unexpected error occurred while communicating with the server.";
}
