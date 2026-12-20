import { apiRequest, encodePathSegment } from "./client";
import type {
  EventCreate,
  EventSummary,
  EventUpdate,
  SeatingPlanSummary,
  WeddingEvent,
} from "./types";

export function listEvents(signal?: AbortSignal): Promise<WeddingEvent[]> {
  return apiRequest<WeddingEvent[]>("/api/events", { signal });
}

export function getEvent(eventId: string, signal?: AbortSignal): Promise<WeddingEvent> {
  return apiRequest<WeddingEvent>(`/api/events/${encodePathSegment(eventId)}`, { signal });
}

export function createEvent(payload: EventCreate): Promise<WeddingEvent> {
  return apiRequest<WeddingEvent>("/api/events", {
    method: "POST",
    body: payload,
  });
}

export function updateEvent(eventId: string, payload: EventUpdate): Promise<WeddingEvent> {
  return apiRequest<WeddingEvent>(`/api/events/${encodePathSegment(eventId)}`, {
    method: "PATCH",
    body: payload,
  });
}

export function getEventSummary(eventId: string, signal?: AbortSignal): Promise<EventSummary> {
  return apiRequest<EventSummary>(`/api/events/${encodePathSegment(eventId)}/summary`, { signal });
}

export function listEventPlans(
  eventId: string,
  signal?: AbortSignal,
): Promise<SeatingPlanSummary[]> {
  return apiRequest<SeatingPlanSummary[]>(`/api/events/${encodePathSegment(eventId)}/plans`, {
    signal,
  });
}
