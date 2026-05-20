const reportOrigin = import.meta.env.VITE_CANARY_REPORT_ORIGIN || "";

export function reportUrl(sessionId: string): string {
  return `${reportOrigin}/reports/${encodeURIComponent(sessionId)}`;
}
