import { apiRequest, encodePathSegment } from "./client";
import type { VenueTable, VenueTableReplace } from "./types";

export function listVenueTables(eventId: string, signal?: AbortSignal): Promise<VenueTable[]> {
  return apiRequest<VenueTable[]>(`/api/events/${encodePathSegment(eventId)}/venue`, {
    signal,
  });
}

export function replaceVenueTables(
  eventId: string,
  tables: VenueTableReplace[],
): Promise<VenueTable[]> {
  // Backend expects a bare JSON array representing the entire venue collection.
  return apiRequest<VenueTable[]>(`/api/events/${encodePathSegment(eventId)}/venue`, {
    method: "PUT",
    body: tables,
  });
}
