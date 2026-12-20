const STORAGE_PREFIX = "tps:pending-job:";

export interface StoredPendingJob {
  jobId: string;
  mode?: "generate" | "reflow";
  previousPlanId?: string | null;
}

export function loadStoredJobId(eventId: string): string | null {
  return loadStoredJob(eventId)?.jobId ?? null;
}

export function loadStoredJob(eventId: string): StoredPendingJob | null {
  try {
    const raw = window.sessionStorage.getItem(`${STORAGE_PREFIX}${eventId}`);
    if (!raw || raw.trim().length === 0) return null;
    if (raw.startsWith("{")) {
      const parsed = JSON.parse(raw) as Partial<StoredPendingJob>;
      if (typeof parsed.jobId === "string" && parsed.jobId.trim().length > 0) {
        return {
          jobId: parsed.jobId.trim(),
          mode: parsed.mode,
          previousPlanId: parsed.previousPlanId ?? null,
        };
      }
      return null;
    }
    return { jobId: raw.trim() };
  } catch {
    return null;
  }
}

export function saveStoredJobId(
  eventId: string,
  jobId: string,
  meta?: { mode?: "generate" | "reflow"; previousPlanId?: string | null },
): void {
  try {
    const payload: StoredPendingJob = {
      jobId,
      mode: meta?.mode,
      previousPlanId: meta?.previousPlanId ?? null,
    };
    window.sessionStorage.setItem(`${STORAGE_PREFIX}${eventId}`, JSON.stringify(payload));
  } catch {
    // Ignore storage quota or privacy-mode errors.
  }
}

export function clearStoredJobId(eventId: string): void {
  try {
    window.sessionStorage.removeItem(`${STORAGE_PREFIX}${eventId}`);
  } catch {
    // Ignore storage errors.
  }
}
