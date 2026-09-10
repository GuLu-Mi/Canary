const reportOrigin = import.meta.env.VITE_CANARY_REPORT_ORIGIN || "";

export function reportUrl(
  sessionId: string,
  action?: "download" | "print",
): string {
  return `${reportOrigin}/reports/${encodeURIComponent(sessionId)}${action ? `?${action}=1` : ""}`;
}
