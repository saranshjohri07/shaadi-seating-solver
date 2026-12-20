import { apiRequest, encodePathSegment } from "./client";
import type {
  OptimizationJobCreate,
  OptimizationJobResponse,
  SeatingPlanDetail,
} from "./types";

export function createOptimizationJob(
  eventId: string,
  payload: OptimizationJobCreate,
): Promise<OptimizationJobResponse> {
  return apiRequest<OptimizationJobResponse>(
    `/api/events/${encodePathSegment(eventId)}/optimization-jobs`,
    {
      method: "POST",
      body: payload,
    },
  );
}

export function getOptimizationJob(
  eventId: string,
  jobId: string,
  signal?: AbortSignal,
): Promise<OptimizationJobResponse> {
  return apiRequest<OptimizationJobResponse>(
    `/api/events/${encodePathSegment(eventId)}/optimization-jobs/${encodePathSegment(jobId)}`,
    { signal },
  );
}

export function getPlanDetail(
  eventId: string,
  planId: string,
  signal?: AbortSignal,
): Promise<SeatingPlanDetail> {
  return apiRequest<SeatingPlanDetail>(
    `/api/events/${encodePathSegment(eventId)}/plans/${encodePathSegment(planId)}`,
    { signal },
  );
}
