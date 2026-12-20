import { ApiError } from "../../api/client";
import { importGuestsCsv } from "../../api/guests";
import type { GuestImportResult } from "../../api/types";
import {
  GUEST_IMPORT_BATCH_PACE_MS,
  GUEST_IMPORT_BATCH_SIZE,
  GUEST_IMPORT_SINGLE_ROW_PACE_MS,
  serializeGuestRowsCsv,
  type ParsedGuestRow,
} from "../../lib/csv";
import { getErrorMessage } from "../../lib/format";

export const MAX_RATE_LIMIT_RETRIES = 4;
export const RATE_LIMIT_BASE_DELAY_MS = 500;
export const RATE_LIMIT_MAX_DELAY_MS = 10_000;

export interface GuestImportProgress {
  completedBatches: number;
  totalBatches: number;
  importedCount: number;
  failedCount: number;
  rateLimitRetries: number;
}

export interface GuestImportFailure {
  rowNumbers: number[];
  message: string;
}

export interface GuestImportRunResult {
  importedCount: number;
  skippedCount: number;
  failedCount: number;
  totalCount: number;
  eventVersion: number | null;
  failures: GuestImportFailure[];
  batchesTotal: number;
  rateLimitRetries: number;
}

function wait(ms: number): Promise<void> {
  return new Promise((resolve) => {
    window.setTimeout(resolve, ms);
  });
}

export function computeRateLimitDelayMs(
  attempt: number,
  retryAfterSeconds: number | null,
): number {
  if (retryAfterSeconds !== null) {
    return Math.min(RATE_LIMIT_MAX_DELAY_MS, Math.max(0, retryAfterSeconds * 1000));
  }
  const exponential = RATE_LIMIT_BASE_DELAY_MS * 2 ** attempt;
  const jitter = Math.floor(Math.random() * 150);
  return Math.min(RATE_LIMIT_MAX_DELAY_MS, exponential + jitter);
}

async function importRowsBatchWithRetry(options: {
  eventId: string;
  rows: ParsedGuestRow[];
  batchLabel: string;
  sleep: (ms: number) => Promise<void>;
  onRateLimitRetry: (attempt: number, waitMs: number) => void;
}): Promise<GuestImportResult> {
  const { eventId, rows, batchLabel, sleep, onRateLimitRetry } = options;
  const csv = serializeGuestRowsCsv(rows);

  for (let attempt = 0; ; attempt += 1) {
    const file = new File([csv], `${batchLabel}.csv`, {
      type: "text/csv;charset=utf-8",
    });
    try {
      return await importGuestsCsv(eventId, file);
    } catch (error) {
      if (
        error instanceof ApiError &&
        error.status === 429 &&
        attempt < MAX_RATE_LIMIT_RETRIES
      ) {
        const waitMs = computeRateLimitDelayMs(attempt, error.retryAfterSeconds);
        onRateLimitRetry(attempt + 1, waitMs);
        await sleep(waitMs);
        continue;
      }
      throw error;
    }
  }
}

export interface RunGuestCsvImportOptions {
  eventId: string;
  validRows: ParsedGuestRow[];
  totalCount: number;
  onProgress?: (progress: GuestImportProgress) => void;
  onRateLimitRetry?: (attempt: number, waitMs: number) => void;
  sleep?: (ms: number) => Promise<void>;
}

/**
 * Import validated rows through the existing multipart import endpoint in
 * small paced batches. Retries HTTP 429 responses with exponential backoff
 * (honoring Retry-After when present). A server-side 422 on a batch falls back
 * to single-row requests so valid rows can still import.
 */
export async function runGuestCsvImport(
  options: RunGuestCsvImportOptions,
): Promise<GuestImportRunResult> {
  const { eventId, validRows, totalCount, onProgress, onRateLimitRetry } = options;
  const sleep = options.sleep ?? wait;
  const skippedCount = Math.max(0, totalCount - validRows.length);

  const batches: ParsedGuestRow[][] = [];
  for (let index = 0; index < validRows.length; index += GUEST_IMPORT_BATCH_SIZE) {
    batches.push(validRows.slice(index, index + GUEST_IMPORT_BATCH_SIZE));
  }

  let importedCount = 0;
  let failedCount = 0;
  let eventVersion: number | null = null;
  let rateLimitRetries = 0;
  const failures: GuestImportFailure[] = [];

  const reportProgress = (completedBatches: number) => {
    onProgress?.({
      completedBatches,
      totalBatches: batches.length,
      importedCount,
      failedCount,
      rateLimitRetries,
    });
  };

  const handleRateLimitRetry = (attempt: number, waitMs: number) => {
    rateLimitRetries += 1;
    onRateLimitRetry?.(attempt, waitMs);
  };

  reportProgress(0);

  for (let batchIndex = 0; batchIndex < batches.length; batchIndex += 1) {
    const batch = batches[batchIndex];
    if (batchIndex > 0) {
      await sleep(GUEST_IMPORT_BATCH_PACE_MS);
    }

    try {
      const result = await importRowsBatchWithRetry({
        eventId,
        rows: batch,
        batchLabel: `guests-import-batch-${batchIndex + 1}`,
        sleep,
        onRateLimitRetry: handleRateLimitRetry,
      });
      eventVersion = result.event_version;
      importedCount += result.imported_count;
      if (result.imported_count < batch.length) {
        const missing = batch.slice(Math.max(0, result.imported_count));
        failedCount += missing.length;
        failures.push({
          rowNumbers: missing.map((row) => row.rowNumber),
          message: result.errors[0]?.message ?? "Some rows in this batch were not imported.",
        });
      }
    } catch (error) {
      if (
        error instanceof ApiError &&
        error.isValidationError &&
        error.message.startsWith("CSV validation failed:")
      ) {
        for (const row of batch) {
          await sleep(GUEST_IMPORT_SINGLE_ROW_PACE_MS);
          try {
            const result = await importRowsBatchWithRetry({
              eventId,
              rows: [row],
              batchLabel: `guests-import-row-${row.rowNumber}`,
              sleep,
              onRateLimitRetry: handleRateLimitRetry,
            });
            eventVersion = result.event_version;
            importedCount += result.imported_count;
            if (result.imported_count < 1) {
              failedCount += 1;
              failures.push({
                rowNumbers: [row.rowNumber],
                message: result.errors[0]?.message ?? "Row was not imported.",
              });
            }
          } catch (rowError) {
            failedCount += 1;
            failures.push({
              rowNumbers: [row.rowNumber],
              message: getErrorMessage(rowError),
            });
          }
        }
      } else {
        failedCount += batch.length;
        failures.push({
          rowNumbers: batch.map((row) => row.rowNumber),
          message: getErrorMessage(error),
        });
      }
    }

    reportProgress(batchIndex + 1);
  }

  return {
    importedCount,
    skippedCount,
    failedCount,
    totalCount,
    eventVersion,
    failures,
    batchesTotal: batches.length,
    rateLimitRetries,
  };
}
