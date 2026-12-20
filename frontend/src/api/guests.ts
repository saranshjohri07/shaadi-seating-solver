import { apiRequest, encodePathSegment } from "./client";
import type {
  FamilyGroup,
  FamilyGroupCreate,
  Guest,
  GuestCreate,
  GuestImportResult,
  GuestUpdate,
} from "./types";

export interface GuestFilterParams {
  search?: string;
  rsvp_status?: string;
  family_group_id?: string;
}

export function listFamilies(eventId: string, signal?: AbortSignal): Promise<FamilyGroup[]> {
  return apiRequest<FamilyGroup[]>(`/api/events/${encodePathSegment(eventId)}/families`, {
    signal,
  });
}

export function createFamily(eventId: string, payload: FamilyGroupCreate): Promise<FamilyGroup> {
  return apiRequest<FamilyGroup>(`/api/events/${encodePathSegment(eventId)}/families`, {
    method: "POST",
    body: payload,
  });
}

export function listGuests(
  eventId: string,
  filters?: GuestFilterParams,
  signal?: AbortSignal,
): Promise<Guest[]> {
  return apiRequest<Guest[]>(`/api/events/${encodePathSegment(eventId)}/guests`, {
    query: filters
      ? {
          search: filters.search,
          rsvp_status: filters.rsvp_status,
          family_group_id: filters.family_group_id,
        }
      : undefined,
    signal,
  });
}

export function getGuest(
  eventId: string,
  guestId: string,
  signal?: AbortSignal,
): Promise<Guest> {
  return apiRequest<Guest>(
    `/api/events/${encodePathSegment(eventId)}/guests/${encodePathSegment(guestId)}`,
    { signal },
  );
}

export function createGuest(eventId: string, payload: GuestCreate): Promise<Guest> {
  return apiRequest<Guest>(`/api/events/${encodePathSegment(eventId)}/guests`, {
    method: "POST",
    body: payload,
  });
}

export function updateGuest(
  eventId: string,
  guestId: string,
  payload: GuestUpdate,
): Promise<Guest> {
  return apiRequest<Guest>(
    `/api/events/${encodePathSegment(eventId)}/guests/${encodePathSegment(guestId)}`,
    {
      method: "PATCH",
      body: payload,
    },
  );
}

export function deleteGuest(eventId: string, guestId: string): Promise<void> {
  return apiRequest<void>(
    `/api/events/${encodePathSegment(eventId)}/guests/${encodePathSegment(guestId)}`,
    { method: "DELETE" },
  );
}

export function importGuestsCsv(eventId: string, file: File): Promise<GuestImportResult> {
  const formData = new FormData();
  formData.append("file", file);
  return apiRequest<GuestImportResult>(
    `/api/events/${encodePathSegment(eventId)}/guests/import`,
    {
      method: "POST",
      body: formData,
    },
  );
}
