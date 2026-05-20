import { useEffect, useRef } from "react";
import type { SessionDetail } from "../api/types";

type DetailMode = "home" | "session" | "compare";

function liveCollectingSessionId(detail: SessionDetail | null, detailMode: DetailMode, stopping: string | null): string | null {
  if (!detail || detailMode !== "session" || !detail.live) return null;
  if (stopping === detail.session.id) return null;
  return ["queued", "starting", "running"].includes(detail.session.status) ? detail.session.id : null;
}

export function usePageExitStop(detail: SessionDetail | null, detailMode: DetailMode, stopping: string | null) {
  const sentSessionIds = useRef(new Set<string>());

  useEffect(() => {
    const sendStop = () => {
      const sessionId = liveCollectingSessionId(detail, detailMode, stopping);
      if (!sessionId || sentSessionIds.current.has(sessionId)) return;
      sentSessionIds.current.add(sessionId);
      const url = `/api/sessions/${sessionId}/stop`;
      let sent = false;
      if (navigator.sendBeacon) {
        try {
          sent = navigator.sendBeacon(url, "");
        } catch (_error) {
          sent = false;
        }
      }
      if (!sent) {
        fetch(url, {
          method: "POST",
          keepalive: true,
        }).catch(() => {});
      }
    };

    window.addEventListener("pagehide", sendStop);
    window.addEventListener("beforeunload", sendStop);
    return () => {
      window.removeEventListener("pagehide", sendStop);
      window.removeEventListener("beforeunload", sendStop);
    };
  }, [detail, detailMode, stopping]);
}
