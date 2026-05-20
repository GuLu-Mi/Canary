import { useQuery } from "@tanstack/react-query";
import { apiClient, assertOk } from "../api/client";

export function useNodes(enabled = true) {
  return useQuery({
    queryKey: ["nodes"],
    queryFn: async () => assertOk(await apiClient.GET("/api/nodes")),
    enabled,
  });
}
