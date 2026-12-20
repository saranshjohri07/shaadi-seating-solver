import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { queryKeys } from "./queryKeys";

/**
 * Shared invalidation helper for version-bearing mutations so event metadata,
 * summary counts, filtered guest lists, and plan freshness stay consistent.
 */
export function useEventInvalidation() {
  const queryClient = useQueryClient();

  const invalidateAfterEventMetadataChange = useCallback(
    async (eventId: string) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.events }),
        queryClient.invalidateQueries({ queryKey: queryKeys.event(eventId) }),
      ]);
    },
    [queryClient],
  );

  const invalidateAfterGuestMutation = useCallback(
    async (eventId: string) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.events }),
        queryClient.invalidateQueries({ queryKey: queryKeys.event(eventId) }),
        queryClient.invalidateQueries({ queryKey: queryKeys.summary(eventId) }),
        queryClient.invalidateQueries({ queryKey: ["events", eventId, "guests"] }),
        queryClient.invalidateQueries({ queryKey: queryKeys.plans(eventId) }),
        queryClient.invalidateQueries({ queryKey: queryKeys.latestFinalized(eventId) }),
      ]);
    },
    [queryClient],
  );

  const invalidateFamilies = useCallback(
    async (eventId: string) => {
      await queryClient.invalidateQueries({ queryKey: queryKeys.families(eventId) });
    },
    [queryClient],
  );

  return {
    invalidateAfterEventMetadataChange,
    invalidateAfterGuestMutation,
    invalidateFamilies,
  };
}
