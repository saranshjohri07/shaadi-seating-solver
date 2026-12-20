import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../api/client";
import { getEvent } from "../api/events";
import { createOptimizationJob, getOptimizationJob } from "../api/seating";
import {
  JobStatus,
  OptimizationMode,
  type OptimizationJobResponse,
} from "../api/types";
import { getErrorMessage } from "../lib/format";
import {
  clearStoredJobId,
  loadStoredJob,
  saveStoredJobId,
} from "../lib/jobStorage";
import { queryKeys } from "./queryKeys";
import { useEventInvalidation } from "./useEventInvalidation";

const MAX_POLL_ATTEMPTS = 60;
const MAX_TRANSIENT_POLL_ERRORS = 3;

function getPollDelayMs(attempt: number): number {
  if (attempt <= 4) return 1000;
  if (attempt <= 12) return 2000;
  return 3000;
}

function isTerminalStatus(status: JobStatus): boolean {
  return (
    status === JobStatus.COMPLETED ||
    status === JobStatus.FAILED ||
    status === JobStatus.STALE
  );
}

export interface PublishedJobContext {
  planId: string;
  job: OptimizationJobResponse;
  previousPlanId: string | null;
}

export interface UseOptimizationJobOptions {
  eventId: string;
  onPlanPublished?: (context: PublishedJobContext) => void;
}

export function useOptimizationJob({
  eventId,
  onPlanPublished,
}: UseOptimizationJobOptions) {
  const queryClient = useQueryClient();
  const { invalidateAfterPlanChange } = useEventInvalidation();

  const [resumedJob] = useState(() => (eventId ? loadStoredJob(eventId) : null));
  const [activeJob, setActiveJob] = useState<OptimizationJobResponse | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isPolling, setIsPolling] = useState(() => Boolean(resumedJob?.jobId));
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [pollWarning, setPollWarning] = useState<string | null>(null);

  const previousPlanIdRef = useRef<string | null>(resumedJob?.previousPlanId ?? null);
  const onPlanPublishedRef = useRef(onPlanPublished);
  useEffect(() => {
    onPlanPublishedRef.current = onPlanPublished;
  }, [onPlanPublished]);

  const pollSessionRef = useRef(0);
  const timerRef = useRef<number | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const cancelActivePoll = useCallback(() => {
    pollSessionRef.current += 1;
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
  }, []);

  const handleTerminalJob = useCallback(
    async (targetEventId: string, job: OptimizationJobResponse) => {
      const prevPlanId =
        job.mode === OptimizationMode.REFLOW ? previousPlanIdRef.current : null;
      clearStoredJobId(targetEventId);
      setIsPolling(false);
      setPollWarning(null);
      await invalidateAfterPlanChange(targetEventId, job.plan_id);
      if (job.status === JobStatus.COMPLETED && job.plan_id) {
        onPlanPublishedRef.current?.({
          planId: job.plan_id,
          job,
          previousPlanId: prevPlanId,
        });
      }
    },
    [invalidateAfterPlanChange],
  );

  const runPollLoop = useCallback(
    (targetEventId: string, jobId: string) => {
      cancelActivePoll();
      const sessionId = pollSessionRef.current;
      const controller = new AbortController();
      abortRef.current = controller;

      let attempt = 0;
      let consecutiveErrors = 0;

      const step = async () => {
        if (pollSessionRef.current !== sessionId || controller.signal.aborted) {
          return;
        }
        attempt += 1;

        try {
          const job = await getOptimizationJob(
            targetEventId,
            jobId,
            controller.signal,
          );
          if (pollSessionRef.current !== sessionId || controller.signal.aborted) {
            return;
          }

          consecutiveErrors = 0;
          setPollWarning(null);
          setActiveJob(job);

          if (isTerminalStatus(job.status)) {
            await handleTerminalJob(targetEventId, job);
            return;
          }

          if (attempt >= MAX_POLL_ATTEMPTS) {
            setIsPolling(false);
            setPollWarning(
              "The optimization job is still running on the server. Click Check status to refresh.",
            );
            return;
          }

          timerRef.current = window.setTimeout(() => {
            void step();
          }, getPollDelayMs(attempt));
        } catch (error) {
          if (error instanceof DOMException && error.name === "AbortError") {
            return;
          }
          if (pollSessionRef.current !== sessionId || controller.signal.aborted) {
            return;
          }

          if (error instanceof ApiError && error.isNotFound) {
            clearStoredJobId(targetEventId);
            setIsPolling(false);
            setPollWarning("The tracked optimization job could not be found.");
            return;
          }

          consecutiveErrors += 1;
          if (consecutiveErrors >= MAX_TRANSIENT_POLL_ERRORS) {
            setIsPolling(false);
            setPollWarning(
              `Unable to check job status (${getErrorMessage(error)}). Click Check status to resume.`,
            );
            return;
          }

          timerRef.current = window.setTimeout(() => {
            void step();
          }, getPollDelayMs(attempt));
        }
      };

      void step();
    },
    [cancelActivePoll, handleTerminalJob],
  );

  // Resume a pending job stored in sessionStorage on mount; abort cleanly on unmount/event change.
  useEffect(() => {
    if (eventId && resumedJob?.jobId) {
      runPollLoop(eventId, resumedJob.jobId);
    }
    return () => {
      cancelActivePoll();
    };
  }, [cancelActivePoll, eventId, resumedJob, runPollLoop]);

  const submitJob = useCallback(
    async (mode: OptimizationMode, previousPlanId?: string | null) => {
      if (!eventId || isSubmitting || isPolling) return;
      if (mode === OptimizationMode.REFLOW && !previousPlanId) {
        setSubmitError("Select a reference plan before running adaptive reflow.");
        return;
      }

      setIsSubmitting(true);
      setSubmitError(null);
      setPollWarning(null);
      previousPlanIdRef.current =
        mode === OptimizationMode.REFLOW ? (previousPlanId ?? null) : null;

      try {
        // Always fetch fresh event version immediately before submitting.
        const freshEvent = await getEvent(eventId);
        const job = await createOptimizationJob(eventId, {
          mode,
          event_version: freshEvent.version,
          ...(mode === OptimizationMode.REFLOW && previousPlanId
            ? { previous_plan_id: previousPlanId }
            : {}),
        });

        setActiveJob(job);
        if (isTerminalStatus(job.status)) {
          await handleTerminalJob(eventId, job);
        } else {
          saveStoredJobId(eventId, job.job_id, {
            mode,
            previousPlanId: previousPlanIdRef.current,
          });
          setIsPolling(true);
          runPollLoop(eventId, job.job_id);
        }
      } catch (error) {
        if (error instanceof ApiError && error.isConflict) {
          setSubmitError(error.message);
          await Promise.all([
            queryClient.invalidateQueries({ queryKey: queryKeys.events }),
            invalidateAfterPlanChange(eventId),
          ]);
        } else {
          setSubmitError(getErrorMessage(error));
        }
      } finally {
        setIsSubmitting(false);
      }
    },
    [
      eventId,
      handleTerminalJob,
      invalidateAfterPlanChange,
      isPolling,
      isSubmitting,
      queryClient,
      runPollLoop,
    ],
  );

  const startGenerate = useCallback(
    () => submitJob(OptimizationMode.GENERATE),
    [submitJob],
  );

  const startReflow = useCallback(
    (previousPlanId: string) => submitJob(OptimizationMode.REFLOW, previousPlanId),
    [submitJob],
  );

  const resumeCheck = useCallback(() => {
    const jobId = activeJob?.job_id ?? loadStoredJob(eventId)?.jobId;
    if (!eventId || !jobId || isPolling) return;
    setIsPolling(true);
    setPollWarning(null);
    runPollLoop(eventId, jobId);
  }, [activeJob?.job_id, eventId, isPolling, runPollLoop]);

  const dismissJobBanner = useCallback(() => {
    if (isPolling) return;
    clearStoredJobId(eventId);
    setActiveJob(null);
    setPollWarning(null);
  }, [eventId, isPolling]);

  const clearSubmitError = useCallback(() => {
    setSubmitError(null);
  }, []);

  return {
    activeJob,
    isSubmitting,
    isPolling,
    isBusy: isSubmitting || isPolling,
    submitError,
    pollWarning,
    startGenerate,
    startReflow,
    resumeCheck,
    dismissJobBanner,
    clearSubmitError,
  };
}
