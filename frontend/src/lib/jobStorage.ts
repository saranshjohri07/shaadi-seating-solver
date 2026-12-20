const STORAGE_PREFIX = "tps:pending-job:";

export function loadStoredJobId(eventId: string): string | null {
  try {
    const value = window.sessionStorage.getItem(`${STORAGE_PREFIX}${eventId}`);
    return value && value.trim().length > 0 ? value.trim() : null;
  } catch {
    return null;
  }
}

export function saveStoredJobId(eventId: string, jobId: string): void {
  try {
    window.sessionStorage.setItem(`${STORAGE_PREFIX}${eventId}`, jobId);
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
