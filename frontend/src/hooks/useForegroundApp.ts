import { useCallback, useEffect, useRef, useState } from "react";
import { apiClient, assertOk } from "../api/client";
import type { AppInfo, ForegroundAppResponse } from "../api/types";

export function useForegroundApp(deviceId: string, active: boolean, onDetected: (app: AppInfo) => void) {
  const [selection, setSelection] = useState<{ deviceId: string; app: AppInfo } | null>(null);
  const [feedback, setFeedback] = useState<ForegroundAppResponse | null>(null);
  const [isPending, setPending] = useState(false);
  const generation = useRef(0);
  const pending = useRef(false);
  const controller = useRef<AbortController | null>(null);
  const context = useRef({ deviceId, active, onDetected });
  context.current = { deviceId, active, onDetected };

  const cancel = useCallback(() => {
    generation.current += 1;
    controller.current?.abort();
    controller.current = null;
    pending.current = false;
    setPending(false);
    setFeedback(null);
  }, []);

  useEffect(() => {
    cancel();
    return () => {
      generation.current += 1;
      controller.current?.abort();
      pending.current = false;
    };
  }, [deviceId, active, cancel]);

  useEffect(() => { setSelection(null); }, [deviceId]);

  const detect = useCallback(async () => {
    if (!deviceId || !active || pending.current) return;
    cancel();
    const requestId = generation.current;
    const abort = new AbortController();
    controller.current = abort;
    pending.current = true;
    setPending(true);
    const valid = () => generation.current === requestId && context.current.deviceId === deviceId && context.current.active;
    const timer = window.setTimeout(() => abort.abort(), 12_000);

    try {
      const result = await assertOk(await apiClient.GET("/api/devices/{device_id}/foreground-app", {
        params: { path: { device_id: deviceId } }, signal: abort.signal, cache: "no-store",
      }));
      if (!valid() || result.device_id !== deviceId) return;
      setFeedback(result);
      if (result.status === "detected" && result.app) {
        const app = result.app;
        setSelection({ deviceId, app });
        context.current.onDetected(app);
        // App selection is already usable. Resolve only this label in the background.
        if (app.name === app.app_id || app.name_source === "package_fallback") {
          void (async () => {
            try {
              const metadata = await assertOk(await apiClient.GET("/api/devices/{device_id}/apps/{app_id}/metadata", {
                params: { path: { device_id: deviceId, app_id: app.app_id }, query: { user_id: app.user_id ?? undefined } },
                signal: abort.signal,
              }));
              if (valid() && metadata.app.app_id === app.app_id && metadata.app.user_id === app.user_id) {
                setSelection({ deviceId, app: metadata.app });
              }
            } catch { /* The package identifier remains a valid display fallback. */ }
          })();
        }
      }
    } catch (error) {
      if (valid()) setFeedback({
        device_id: deviceId, status: "error", checked_at: new Date().toISOString(),
        message: abort.signal.aborted ? "检测超时，请检查设备连接后重试" : error instanceof Error ? error.message : "检测失败，请重试",
      });
    } finally {
      window.clearTimeout(timer);
      if (valid()) {
        pending.current = false;
        setPending(false);
      }
    }
  }, [deviceId, active, cancel]);

  return {
    app: selection?.deviceId === deviceId ? selection.app : null,
    feedback: feedback?.device_id === deviceId ? feedback : null,
    isPending, detect, cancel,
  };
}
