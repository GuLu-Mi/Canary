import { useQuery } from "@tanstack/react-query";
import { apiClient, assertOk } from "../api/client";
export function useApps(deviceId?: string | null, active = true) {
  return useQuery({
    queryKey: ["apps", deviceId],
    queryFn: async ({ signal }) => assertOk(await apiClient.GET("/api/devices/{device_id}/apps", {
      signal,
      params: { path: { device_id: deviceId ?? "" } },
    })),
    enabled: Boolean(deviceId) && active,
    refetchInterval: (query) => query.state.data?.names_loading ? 1500 : false,
  });
}
