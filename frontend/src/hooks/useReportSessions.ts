import { useQuery } from "@tanstack/react-query";
import { apiClient, assertOk } from "../api/client";

export function useReportSessions() {
  return useQuery({
    queryKey: ["report-sessions"],
    queryFn: async () => assertOk(await apiClient.GET("/api/reports/sessions")),
  });
}
