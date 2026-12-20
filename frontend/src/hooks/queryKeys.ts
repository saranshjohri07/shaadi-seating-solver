/** Scoped TanStack Query keys shared across all frontend phases. */
export const queryKeys = {
  health: ["health"] as const,
  events: ["events"] as const,
  event: (eventId: string) => ["events", eventId] as const,
  summary: (eventId: string) => ["events", eventId, "summary"] as const,
  families: (eventId: string) => ["events", eventId, "families"] as const,
  guests: (
    eventId: string,
    filters?: { search?: string; rsvp_status?: string; family_group_id?: string },
  ) => ["events", eventId, "guests", filters ?? {}] as const,
  guest: (eventId: string, guestId: string) => ["events", eventId, "guests", guestId] as const,
  venue: (eventId: string) => ["events", eventId, "venue"] as const,
  constraints: (eventId: string) => ["events", eventId, "constraints"] as const,
  readiness: (eventId: string, version: number) => ["events", eventId, "readiness", version] as const,
  job: (eventId: string, jobId: string) => ["events", eventId, "jobs", jobId] as const,
  plans: (eventId: string) => ["events", eventId, "plans"] as const,
  plan: (eventId: string, planId: string) => ["events", eventId, "plans", planId] as const,
  latestFinalized: (eventId: string) => ["events", eventId, "plans", "latest-finalized"] as const,
  diff: (eventId: string, planId: string, previousPlanId: string) =>
    ["events", eventId, "plans", planId, "diff", previousPlanId] as const,
};
