import { useQuery } from "@tanstack/react-query";
import { apiClient, assertOk } from "../api/client";

export function useBootstrap() {
  return useQuery({
    queryKey: ["bootstrap"],
    staleTime: 5_000,
    queryFn: async () => assertOk(await apiClient.GET("/api/bootstrap")),
  });
}
