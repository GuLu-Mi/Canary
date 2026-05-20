import { useQuery } from "@tanstack/react-query";
import { apiClient, assertOk } from "../api/client";

export function useApps(udid?: string | null) {
  return useQuery({
    queryKey: ["apps", udid],
    queryFn: async () =>
      assertOk(
        await apiClient.GET("/api/devices/{udid}/apps", {
          params: { path: { udid: udid ?? "" } },
        }),
      ),
    enabled: Boolean(udid),
  });
}
