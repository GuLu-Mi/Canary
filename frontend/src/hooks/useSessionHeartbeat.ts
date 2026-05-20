import { useEffect } from "react";
import { apiClient } from "../api/client";
import type { SessionDetail } from "../api/types";

type DetailMode = "home" | "session" | "compare";

function shouldHeartbeat(detail: SessionDetail | null, detailMode: DetailMode, stopping: string | null): detail is SessionDetail {
  if (!detail || detailMode !== "session" || !detail.live) return false;
  if (stopping === detail.session.id) return false;
  return ["queued", "starting", "running"].includes(detail.session.status);
}

export function useSessionHeartbeat(
  detail: SessionDetail | null,
  detailMode: DetailMode,
  stopping: string | null,
  intervalSec = 15,
) {
  const sessionId = detail?.session.id ?? null;
  const heartbeatEnabled = shouldHeartbeat(detail, detailMode, stopping);

  useEffect(() => {
    if (!heartbeatEnabled || !sessionId) return undefined;
    const intervalMs = Math.max(5000, Number(intervalSec || 15) * 1000);
    let active = true;

    const sendHeartbeat = () => {
      if (!active) return;
      void apiClient.POST("/api/sessions/{session_id}/heartbeat", {
        params: { path: { session_id: sessionId } },
      });
    };

    sendHeartbeat();
    const timer = window.setInterval(sendHeartbeat, intervalMs);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [heartbeatEnabled, intervalSec, sessionId]);
}
