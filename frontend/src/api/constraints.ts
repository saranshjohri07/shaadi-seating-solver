import { apiRequest, encodePathSegment } from "./client";
import type {
  Constraint,
  ConstraintReplaceItem,
  ReadinessReport,
  ValidateRequest,
} from "./types";

export function listConstraints(eventId: string, signal?: AbortSignal): Promise<Constraint[]> {
  return apiRequest<Constraint[]>(`/api/events/${encodePathSegment(eventId)}/constraints`, {
    signal,
  });
}

export function replaceConstraints(
  eventId: string,
  constraints: ConstraintReplaceItem[],
): Promise<Constraint[]> {
  // Backend expects a bare JSON array representing the entire rule collection.
  return apiRequest<Constraint[]>(`/api/events/${encodePathSegment(eventId)}/constraints`, {
    method: "PUT",
    body: constraints,
  });
}

export function validateEventReadiness(
  eventId: string,
  payload: ValidateRequest,
): Promise<ReadinessReport> {
  return apiRequest<ReadinessReport>(`/api/events/${encodePathSegment(eventId)}/validate`, {
    method: "POST",
    body: payload,
  });
}
