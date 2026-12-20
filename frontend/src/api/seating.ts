import { apiDownloadBlob, apiRequest, encodePathSegment, type BlobDownloadResult } from "./client";
import type {
  FinalizeRequest,
  LockChangeRequest,
  MovePreview,
  MoveRequest,
  OptimizationJobCreate,
  OptimizationJobResponse,
  PlanDiff,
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

export function getLatestFinalizedPlan(
  eventId: string,
  signal?: AbortSignal,
): Promise<SeatingPlanDetail> {
  return apiRequest<SeatingPlanDetail>(
    `/api/events/${encodePathSegment(eventId)}/plans/latest-finalized`,
    { signal },
  );
}

export function previewMove(
  eventId: string,
  planId: string,
  payload: MoveRequest,
): Promise<MovePreview> {
  return apiRequest<MovePreview>(
    `/api/events/${encodePathSegment(eventId)}/plans/${encodePathSegment(planId)}/preview-move`,
    {
      method: "POST",
      body: payload,
    },
  );
}

export function applyMove(
  eventId: string,
  planId: string,
  payload: MoveRequest,
): Promise<SeatingPlanDetail> {
  return apiRequest<SeatingPlanDetail>(
    `/api/events/${encodePathSegment(eventId)}/plans/${encodePathSegment(planId)}/moves`,
    {
      method: "POST",
      body: payload,
    },
  );
}

export function changeAssignmentLock(
  eventId: string,
  planId: string,
  guestId: string,
  payload: LockChangeRequest,
): Promise<SeatingPlanDetail> {
  return apiRequest<SeatingPlanDetail>(
    `/api/events/${encodePathSegment(eventId)}/plans/${encodePathSegment(planId)}/assignments/${encodePathSegment(guestId)}/lock`,
    {
      method: "PATCH",
      body: payload,
    },
  );
}

export function finalizePlan(
  eventId: string,
  planId: string,
  payload: FinalizeRequest,
): Promise<SeatingPlanDetail> {
  return apiRequest<SeatingPlanDetail>(
    `/api/events/${encodePathSegment(eventId)}/plans/${encodePathSegment(planId)}/finalize`,
    {
      method: "POST",
      body: payload,
    },
  );
}

export function getPlanDiff(
  eventId: string,
  planId: string,
  previousPlanId: string,
  signal?: AbortSignal,
): Promise<PlanDiff> {
  return apiRequest<PlanDiff>(
    `/api/events/${encodePathSegment(eventId)}/plans/${encodePathSegment(planId)}/diff`,
    {
      query: { previous_plan_id: previousPlanId },
      signal,
    },
  );
}

export function exportPlanCsv(
  eventId: string,
  planId: string,
  signal?: AbortSignal,
): Promise<BlobDownloadResult> {
  return apiDownloadBlob(
    `/api/events/${encodePathSegment(eventId)}/plans/${encodePathSegment(planId)}/export`,
    `seating_${eventId}_${planId}.csv`,
    signal,
  );
}
