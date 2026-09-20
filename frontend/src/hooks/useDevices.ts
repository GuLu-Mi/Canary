import { useMutation, useQuery } from "@tanstack/react-query";
import { apiClient, assertOk } from "../api/client";

export function useDevices(enabled = true) {
  return useQuery({
    queryKey: ["devices"],
    staleTime: 5_000,
    queryFn: async () => assertOk(await apiClient.GET("/api/devices", { params: { query: { refresh: true } } })),
    enabled,
  });
}

export function useStartTunnel() {
  return useMutation({
    mutationFn: async () => assertOk(await apiClient.POST("/api/tunnels/start")),
  });
}
