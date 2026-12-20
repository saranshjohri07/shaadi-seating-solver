import { API_BASE_URL } from "../lib/env";
import type { ErrorDetailPayload, ValidationErrorIssue } from "./types";

export class ApiError extends Error {
  readonly status: number;
  readonly detail: ErrorDetailPayload;
  readonly isNetworkError: boolean;
  readonly url: string;
  readonly retryAfterSeconds: number | null;

  constructor(options: {
    status: number;
    message: string;
    detail?: ErrorDetailPayload;
    isNetworkError?: boolean;
    url: string;
    retryAfterSeconds?: number | null;
  }) {
    super(options.message);
    this.name = "ApiError";
    this.status = options.status;
    this.detail = options.detail;
    this.isNetworkError = options.isNetworkError ?? false;
    this.url = options.url;
    this.retryAfterSeconds = options.retryAfterSeconds ?? null;
  }

  get isConflict(): boolean {
    return this.status === 409;
  }

  get isNotFound(): boolean {
    return this.status === 404;
  }

  get isValidationError(): boolean {
    return this.status === 422;
  }

  get isServerError(): boolean {
    return this.status >= 500;
  }
}

export function encodePathSegment(id: string): string {
  return encodeURIComponent(id);
}

export function buildApiUrl(path: string, query?: Record<string, string | null | undefined>): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const url = new URL(`${API_BASE_URL}${normalizedPath}`);
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== null && value !== "") {
        url.searchParams.set(key, value);
      }
    }
  }
  return url.toString();
}

function formatErrorIssues(issues: ValidationErrorIssue[]): string {
  const parts = issues
    .map((issue) => {
      const loc = Array.isArray(issue.loc) && issue.loc.length > 0 ? issue.loc.join(".") : "";
      const msg = issue.msg ?? "Invalid value";
      return loc ? `${loc}: ${msg}` : msg;
    })
    .filter(Boolean);
  return parts.length > 0 ? parts.join(" • ") : "Request validation failed.";
}

function extractErrorMessage(
  status: number,
  body: unknown,
  fallbackText: string,
): { message: string; detail: ErrorDetailPayload } {
  if (body && typeof body === "object" && "detail" in body) {
    const rawDetail = (body as { detail?: ErrorDetailPayload }).detail;
    if (typeof rawDetail === "string" && rawDetail.trim().length > 0) {
      return { message: rawDetail, detail: rawDetail };
    }
    if (Array.isArray(rawDetail)) {
      return {
        message: formatErrorIssues(rawDetail as ValidationErrorIssue[]),
        detail: rawDetail,
      };
    }
    return {
      message: `Request failed (HTTP ${status}).`,
      detail: rawDetail,
    };
  }

  if (fallbackText.trim().length > 0) {
    return { message: fallbackText.trim(), detail: fallbackText.trim() };
  }

  return { message: `Request failed (HTTP ${status}).`, detail: undefined };
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  query?: Record<string, string | null | undefined>;
  signal?: AbortSignal;
  headers?: HeadersInit;
}

function parseRetryAfterSeconds(header: string | null): number | null {
  if (!header) return null;
  const trimmed = header.trim();
  const seconds = Number(trimmed);
  if (Number.isFinite(seconds) && seconds >= 0) return seconds;
  const dateMs = Date.parse(trimmed);
  if (!Number.isNaN(dateMs)) {
    return Math.max(0, (dateMs - Date.now()) / 1000);
  }
  return null;
}

async function parseErrorResponse(response: Response, url: string): Promise<ApiError> {
  const contentType = response.headers.get("content-type") ?? "";
  let body: unknown = undefined;
  let text = "";

  try {
    if (contentType.includes("application/json")) {
      body = await response.json();
    } else {
      text = await response.text();
    }
  } catch {
    // Keep empty fallback message if response body cannot be parsed.
  }

  const extracted = extractErrorMessage(response.status, body, text);
  return new ApiError({
    status: response.status,
    message: extracted.message,
    detail: extracted.detail,
    url,
    retryAfterSeconds: parseRetryAfterSeconds(response.headers.get("retry-after")),
  });
}

function wrapNetworkError(error: unknown, url: string): ApiError {
  if (error instanceof ApiError) return error;
  if (error instanceof DOMException && error.name === "AbortError") {
    throw error;
  }
  const detail = error instanceof Error ? error.message : String(error);
  return new ApiError({
    status: 0,
    message: `Unable to reach the API at ${API_BASE_URL}. Confirm the backend is running and allows requests from this origin.`,
    detail,
    isNetworkError: true,
    url,
  });
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, query, signal, headers: extraHeaders } = options;
  const url = buildApiUrl(path, query);
  const headers = new Headers(extraHeaders);
  headers.set("Accept", "application/json");

  let requestBody: BodyInit | undefined = undefined;
  if (body instanceof FormData) {
    // Let the browser set the multipart boundary automatically.
    requestBody = body;
  } else if (body !== undefined) {
    headers.set("Content-Type", "application/json");
    requestBody = JSON.stringify(body);
  }

  let response: Response;
  try {
    response = await fetch(url, {
      method,
      headers,
      body: requestBody,
      signal,
    });
  } catch (error) {
    throw wrapNetworkError(error, url);
  }

  if (!response.ok) {
    throw await parseErrorResponse(response, url);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const contentType = response.headers.get("content-type") ?? "";
  if (!contentType.includes("application/json")) {
    const text = await response.text();
    throw new ApiError({
      status: response.status,
      message: "Expected a JSON response from the server.",
      detail: text,
      url,
    });
  }

  return (await response.json()) as T;
}

export interface BlobDownloadResult {
  blob: Blob;
  filename: string;
}

function parseFilenameFromDisposition(disposition: string | null, fallback: string): string {
  if (!disposition) return fallback;
  const utf8Match = /filename\*=UTF-8''([^;]+)/i.exec(disposition);
  if (utf8Match?.[1]) {
    try {
      return decodeURIComponent(utf8Match[1].trim());
    } catch {
      return utf8Match[1].trim();
    }
  }
  const simpleMatch = /filename="?([^";]+)"?/i.exec(disposition);
  return simpleMatch?.[1]?.trim() || fallback;
}

export async function apiDownloadBlob(
  path: string,
  fallbackFilename: string,
  signal?: AbortSignal,
): Promise<BlobDownloadResult> {
  const url = buildApiUrl(path);
  let response: Response;
  try {
    response = await fetch(url, {
      method: "GET",
      headers: { Accept: "text/csv, */*" },
      signal,
    });
  } catch (error) {
    throw wrapNetworkError(error, url);
  }

  if (!response.ok) {
    throw await parseErrorResponse(response, url);
  }

  const blob = await response.blob();
  const filename = parseFilenameFromDisposition(
    response.headers.get("content-disposition"),
    fallbackFilename,
  );
  return { blob, filename };
}
