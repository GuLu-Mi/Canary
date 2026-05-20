import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient, assertOk } from "../api/client";
import type { SessionCreateRequest } from "../api/types";

export function useSessions(limit: number | null = 100) {
  return useQuery({
    queryKey: ["sessions", limit],
    queryFn: async () =>
      assertOk(
        await apiClient.GET("/api/sessions", {
          params: { query: { limit } },
        }),
      ),
  });
}

export function useStartSession() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: SessionCreateRequest) => assertOk(await apiClient.POST("/api/sessions", { body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["sessions"] }),
  });
}

export function useStopSession() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (sessionId: string) =>
      assertOk(
        await apiClient.POST("/api/sessions/{session_id}/stop", {
          params: { path: { session_id: sessionId } },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["sessions"] }),
  });
}

export function useDeleteSession() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (sessionId: string) =>
      assertOk(
        await apiClient.DELETE("/api/sessions/{session_id}", {
          params: { path: { session_id: sessionId } },
        }),
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["sessions"] });
      queryClient.invalidateQueries({ queryKey: ["report-sessions"] });
    },
  });
}

export function useTouchSessionHeartbeat() {
  return useMutation({
    mutationFn: async (sessionId: string) =>
      assertOk(
        await apiClient.POST("/api/sessions/{session_id}/heartbeat", {
          params: { path: { session_id: sessionId } },
        }),
      ),
  });
}

export function useCompareSessions() {
  return useMutation({
    mutationFn: async ({ left, right }: { left: string; right: string }) =>
      assertOk(
        await apiClient.GET("/api/compare", {
          params: { query: { left, right } },
        }),
      ),
  });
}
