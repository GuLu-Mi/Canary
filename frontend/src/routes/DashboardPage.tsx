import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { apiClient, assertOk } from "../api/client";
import type { CompareResult, SessionCreateRequest, SessionDetail } from "../api/types";
import { AppShell } from "../components/AppShell";
import { CompareConfigPanel } from "../components/ComparePanel";
import { DetailPanel, type DetailMode } from "../components/DetailPanel";
import { DeviceCards, NodeCards } from "../components/DeviceCards";
import { HeroHeader } from "../components/HeroHeader";
import { HomeTabs, type HomeTab } from "../components/HomeTabs";
import { METRIC_OPTIONS, type MetricOptionValue, type SessionActionMode, SessionForm } from "../components/SessionForm";
import { SessionList } from "../components/SessionList";
import { ToastHost } from "../components/ToastHost";
import { useApps } from "../hooks/useApps";
import { useBootstrap } from "../hooks/useBootstrap";
import { useCollectionLock } from "../hooks/useCollectionLock";
import { useDevices, useStartTunnel } from "../hooks/useDevices";
import { useLiveSession } from "../hooks/useLiveSession";
import { useNodes } from "../hooks/useNodes";
import { usePageExitStop } from "../hooks/usePageExitStop";
import { useSessionHeartbeat } from "../hooks/useSessionHeartbeat";
import { useSessions, useStartSession } from "../hooks/useSessions";
import { readNonNegativeThreshold } from "../lib/validation";

const COLLECTING_STATUSES = new Set(["queued", "starting", "running"]);
const POLLING_STATUSES = new Set(["queued", "starting", "running", "stopping"]);
const TERMINAL_STATUSES = new Set(["finished", "error"]);

function normalizeSessionDetail(data: unknown): SessionDetail {
  const detail = data as SessionDetail;
  return {
    ...detail,
    summary: detail.summary ?? {},
    metrics: detail.metrics ?? {},
    metric_gaps: detail.metric_gaps ?? {},
    metric_states: detail.metric_states ?? {},
    logs: detail.logs ?? [],
    alerts: detail.alerts ?? [],
  };
}

function normalizeCompareResult(data: unknown): CompareResult {
  const result = data as CompareResult;
  return {
    ...result,
    left: result.left ?? null,
    right: result.right ?? null,
    diff: result.diff ?? {},
  };
}

async function fetchSessionDetail(sessionId: string): Promise<SessionDetail> {
  const detail = await assertOk(
    await apiClient.GET("/api/sessions/{session_id}", {
      params: { path: { session_id: sessionId } },
    }),
  );
  return normalizeSessionDetail(detail);
}

function sessionActionMode(detail: SessionDetail | null, detailMode: DetailMode, stopping: string | null): SessionActionMode {
  if (detailMode !== "session" || !detail?.session) return "start";
  if (stopping === detail.session.id || detail.session.status === "stopping") return "stopping";
  if (COLLECTING_STATUSES.has(detail.session.status)) return "stop";
  return "start";
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

export default function DashboardPage() {
  const queryClient = useQueryClient();
  const bootstrapQuery = useBootstrap();
  const state = bootstrapQuery.data;
  const collectionEnabled = state?.collection_enabled ?? false;
  const showNodes = state?.show_nodes ?? false;
  const sessionHeartbeatIntervalSec = state?.session_heartbeat_interval_sec ?? 15;
  const sessionHeartbeatIntervalMs = Math.max(5000, sessionHeartbeatIntervalSec * 1000);

  const sessionsQuery = useSessions(100);
  const devicesQuery = useDevices(collectionEnabled);
  const nodesQuery = useNodes(showNodes);
  const startTunnel = useStartTunnel();
  const startSessionMutation = useStartSession();

  const [selectedDeviceUdid, setSelectedDeviceUdid] = useState("");
  const [selectedBundleId, setSelectedBundleId] = useState("");
  const [bundleSearch, setBundleSearch] = useState("");
  const [sessionName, setSessionName] = useState("");
  const [durationSec, setDurationSec] = useState("");
  const [thresholdCpu, setThresholdCpu] = useState("");
  const [thresholdMemory, setThresholdMemory] = useState("");
  const [thresholdTemp, setThresholdTemp] = useState("");
  const [selectedMetrics, setSelectedMetrics] = useState<MetricOptionValue[]>(() => METRIC_OPTIONS.map((metric) => metric.value));
  const [currentSessionId, setCurrentSessionId] = useState<string | null>(null);
  const [detailMode, setDetailMode] = useState<DetailMode>("home");
  const [homeTab, setHomeTab] = useState<HomeTab>("sessions");
  const [frozen, setFrozen] = useState(false);
  const [stopping, setStopping] = useState<string | null>(null);
  const [compareLeft, setCompareLeft] = useState("");
  const [compareRight, setCompareRight] = useState("");
  const [compareDetail, setCompareDetail] = useState<CompareResult | null>(null);
  const [compareEmptyMessage, setCompareEmptyMessage] = useState<string | undefined>();
  const [postingLocked, setPostingLocked] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const toastTimerRef = useRef<number | null>(null);
  const currentSessionIdRef = useRef<string | null>(null);

  useEffect(() => {
    currentSessionIdRef.current = currentSessionId;
  }, [currentSessionId]);

  const showToast = useCallback((message: string) => {
    setToast(message);
    if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => setToast(null), 2600);
  }, []);

  useEffect(
    () => () => {
      if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    },
    [],
  );

  const handleTerminal = useCallback(
    async (sessionId: string, fallbackDetail: SessionDetail) => {
      setStopping(null);
      setFrozen(false);
      setPostingLocked(false);
      try {
        const finalDetail = await fetchSessionDetail(sessionId);
        if (currentSessionIdRef.current === sessionId) {
          liveSession.setDetail(finalDetail);
          setDetailMode("session");
        }
      } catch (_error) {
        if (currentSessionIdRef.current === sessionId) {
          liveSession.setDetail(fallbackDetail);
        }
      }
      await queryClient.invalidateQueries({ queryKey: ["sessions"] });
    },
    [queryClient],
  );

  const liveSession = useLiveSession(currentSessionId, {
    frozen,
    onTerminal: handleTerminal,
    onError: (error) => {
      console.warn(error);
    },
  });
  const detail = liveSession.detail ? normalizeSessionDetail(liveSession.detail) : null;

  const sessions = sessionsQuery.data ?? [];
  const devices = devicesQuery.data ?? [];
  const appsQuery = useApps(selectedDeviceUdid || null);
  const apps = selectedDeviceUdid ? appsQuery.data ?? [] : [];
  const nodes = nodesQuery.data ?? [];

  useEffect(() => {
    if (!collectionEnabled || devicesQuery.isLoading || devicesQuery.isError) return;
    if (!devices.length) {
      setSelectedDeviceUdid("");
      setSelectedBundleId("");
      return;
    }
    setSelectedDeviceUdid((current) => {
      if (current && devices.some((device) => device.udid === current)) return current;
      setSelectedBundleId("");
      return devices[0].udid;
    });
  }, [collectionEnabled, devices, devicesQuery.isError, devicesQuery.isLoading]);

  useEffect(() => {
    if (!showNodes) return undefined;
    const refreshMs = Math.max(sessionHeartbeatIntervalMs, 15_000);
    const timer = window.setInterval(() => {
      void queryClient.invalidateQueries({ queryKey: ["nodes"] });
    }, refreshMs);
    return () => window.clearInterval(timer);
  }, [queryClient, sessionHeartbeatIntervalMs, showNodes]);

  useEffect(() => {
    if (!currentSessionId || detailMode !== "session" || !detail?.live || !POLLING_STATUSES.has(detail.session.status)) {
      return undefined;
    }
    let active = true;
    let inFlight = false;
    const poll = async () => {
      if (!active || inFlight || currentSessionIdRef.current !== currentSessionId) return;
      inFlight = true;
      try {
        const nextDetail = await fetchSessionDetail(currentSessionId);
        if (!active || currentSessionIdRef.current !== currentSessionId) return;
        liveSession.setDetail(nextDetail);
        if (!nextDetail.live || !POLLING_STATUSES.has(nextDetail.session.status)) {
          await queryClient.invalidateQueries({ queryKey: ["sessions"] });
        }
      } catch (error) {
        console.warn("Detail poll failed:", error);
      } finally {
        inFlight = false;
      }
    };
    const timer = window.setInterval(() => {
      void poll();
    }, 3000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [currentSessionId, detail?.live, detail?.session.status, detailMode, liveSession, queryClient]);

  const actionMode = sessionActionMode(detail, detailMode, stopping);
  const collectionLocked =
    postingLocked ||
    (detailMode === "session" &&
      Boolean(detail?.live && detail.session && COLLECTING_STATUSES.has(detail.session.status) && stopping !== detail.session.id));

  useCollectionLock(collectionLocked, () => showToast("先停止采集再继续操作"));
  useSessionHeartbeat(detail, detailMode, stopping, sessionHeartbeatIntervalSec);
  usePageExitStop(detail, detailMode, stopping);

  const handleDeviceChange = (nextDevice: string) => {
    setSelectedDeviceUdid((currentDevice) => {
      if (currentDevice !== nextDevice) {
        setSelectedBundleId("");
        setBundleSearch("");
      }
      return nextDevice;
    });
  };

  const handleMetricToggle = (value: MetricOptionValue, checked: boolean) => {
    setSelectedMetrics((current) => {
      if (checked) {
        const next = new Set([...current, value]);
        return METRIC_OPTIONS.map((metric) => metric.value).filter((metric) => next.has(metric));
      }
      return current.filter((metric) => metric !== value);
    });
  };

  const selectSession = (sessionId: string) => {
    setHomeTab("sessions");
    setFrozen(false);
    setStopping(null);
    setCompareDetail(null);
    setCompareEmptyMessage(undefined);
    setDetailMode("session");
    setCurrentSessionId(sessionId);
  };

  const resetHome = useCallback(() => {
    liveSession.closeSocket();
    setCurrentSessionId(null);
    setCompareDetail(null);
    setCompareEmptyMessage(undefined);
    setDetailMode("home");
    setHomeTab("sessions");
    setFrozen(false);
    setStopping(null);
    setPostingLocked(false);
  }, [liveSession]);

  const stopCurrentSession = async () => {
    if (!currentSessionId) return;
    const sessionId = currentSessionId;
    setStopping(sessionId);
    setFrozen(true);
    setPostingLocked(false);
    liveSession.closeSocket();
    liveSession.setDetail((current) =>
      current && current.session.id === sessionId
        ? normalizeSessionDetail({ ...current, session: { ...current.session, status: "stopping" } })
        : current,
    );

    for (let attempt = 0; attempt < 3; attempt += 1) {
      try {
        await assertOk(
          await apiClient.POST("/api/sessions/{session_id}/stop", {
            params: { path: { session_id: sessionId } },
          }),
        );
        break;
      } catch (error) {
        console.warn(`Stop request attempt ${attempt + 1} failed:`, error);
        if (attempt < 2) await sleep(500);
      }
    }

    for (let attempt = 0; attempt < 20; attempt += 1) {
      await sleep(500);
      try {
        const nextDetail = await fetchSessionDetail(sessionId);
        liveSession.setDetail((current) =>
          current && current.session.id === sessionId
            ? normalizeSessionDetail({ ...current, session: { ...current.session, status: nextDetail.session.status } })
            : nextDetail,
        );
        if (TERMINAL_STATUSES.has(nextDetail.session.status)) {
          setStopping(null);
          setFrozen(false);
          liveSession.setDetail(nextDetail);
          await queryClient.invalidateQueries({ queryKey: ["sessions"] });
          return;
        }
      } catch (error) {
        console.warn("Poll attempt failed:", error);
      }
    }

    setStopping(null);
    setFrozen(false);
    try {
      liveSession.setDetail(await fetchSessionDetail(sessionId));
    } catch (_error) {
      // Keep the last local detail if the timeout recovery request fails.
    }
    await queryClient.invalidateQueries({ queryKey: ["sessions"] });
  };

  const startSession = async () => {
    setFrozen(false);
    setStopping(null);
    if (!selectedDeviceUdid) {
      showToast("请先选择设备");
      return;
    }

    try {
      const thresholds: Record<string, number> = {};
      const cpuThreshold = readNonNegativeThreshold(thresholdCpu, "CPU 告警阈值", 100);
      const memoryThreshold = readNonNegativeThreshold(thresholdMemory, "内存告警阈值（MB）");
      const tempThreshold = readNonNegativeThreshold(thresholdTemp, "设备电池温度告警阈值（℃）");
      const duration = readNonNegativeThreshold(durationSec, "持续时间（秒）");
      if (cpuThreshold !== null) thresholds.cpu_usage = cpuThreshold;
      if (memoryThreshold !== null) thresholds.phys_footprint_mb = memoryThreshold;
      if (tempThreshold !== null) thresholds.battery_temp_c = tempThreshold;

      const payload: SessionCreateRequest = {
        device_udid: selectedDeviceUdid,
        bundle_id: selectedBundleId || null,
        session_name: sessionName || null,
        metrics: selectedMetrics,
        duration_sec: duration !== null ? Number(duration) : null,
        thresholds,
      };

      setPostingLocked(true);
      const created = await startSessionMutation.mutateAsync(payload);
      await queryClient.invalidateQueries({ queryKey: ["sessions"] });
      setDetailMode("session");
      setHomeTab("sessions");
      setCompareDetail(null);
      setCompareEmptyMessage(undefined);
      setCurrentSessionId(created.id);
    } catch (error) {
      setPostingLocked(false);
      showToast(error instanceof Error ? error.message : "请求失败");
    }
  };

  const handleSessionAction = () => {
    if (actionMode === "stop") {
      void stopCurrentSession();
      return;
    }
    if (actionMode === "stopping") return;
    void startSession();
  };

  const compareSessions = async () => {
    liveSession.closeSocket();
    setCurrentSessionId(null);
    setFrozen(false);
    setStopping(null);
    setPostingLocked(false);
    setDetailMode("compare");
    setHomeTab("compare");
    setCompareDetail(null);
    if (!compareLeft || !compareRight) {
      setCompareDetail({ left: null, right: null, diff: {} });
      setCompareEmptyMessage("请选择两个已结束会话");
      return;
    }
    setCompareEmptyMessage(undefined);
    try {
      const result = await assertOk(
        await apiClient.GET("/api/compare", {
          params: { query: { left: compareLeft, right: compareRight } },
        }),
      );
      setCompareDetail(normalizeCompareResult(result));
    } catch (error) {
      showToast(error instanceof Error ? error.message : "请求失败");
    }
  };

  const startTunnelAndRefresh = async () => {
    try {
      await startTunnel.mutateAsync();
      await bootstrapQuery.refetch();
    } catch (error) {
      showToast(error instanceof Error ? error.message : "请求失败");
    }
  };

  const refreshDevices = async () => {
    try {
      await devicesQuery.refetch();
    } catch (error) {
      showToast(error instanceof Error ? error.message : "请求失败");
    }
  };

  const refreshNodes = async () => {
    try {
      await nodesQuery.refetch();
    } catch (error) {
      showToast(error instanceof Error ? error.message : "请求失败");
    }
  };

  const bootstrapFallback = useMemo(
    () => ({
      app_name: "Canary",
      role: "-",
      node_id: "-",
      node_name: "-",
      adapter_mode: "-",
      tunneld_running: false,
      collection_enabled: false,
      show_nodes: false,
      default_metrics: [],
      session_heartbeat_interval_sec: 15,
    }),
    [],
  );
  const appState = state ?? bootstrapFallback;

  return (
    <AppShell>
      <HeroHeader state={appState} onStartTunnel={startTunnelAndRefresh} />

      <main className="layout">
        <section className="panel">
          {!collectionEnabled ? (
            <div id="control-mode-banner" className="subpanel mode-banner">
              <div className="title">当前运行在中心平台模式</div>
              <div className="meta">这里不直接识别本机 USB 设备，采集节点会把心跳和报告同步到这里集中查看。</div>
            </div>
          ) : null}

          {collectionEnabled ? (
            <div id="collection-section">
              <div className="panel-head">
                <h2>设备与会话</h2>
                <button
                  id="refresh-devices-btn"
                  className={`secondary-btn${collectionLocked ? " interaction-locked" : ""}`}
                  type="button"
                  onClick={refreshDevices}
                  data-collection-locked={collectionLocked ? "true" : undefined}
                  aria-disabled={collectionLocked ? true : undefined}
                >
                  刷新设备
                </button>
              </div>

              <DeviceCards devices={devices} />

              <SessionForm
                devices={devices}
                apps={apps}
                selectedDeviceUdid={selectedDeviceUdid}
                selectedBundleId={selectedBundleId}
                sessionName={sessionName}
                durationSec={durationSec}
                thresholdCpu={thresholdCpu}
                thresholdMemory={thresholdMemory}
                thresholdTemp={thresholdTemp}
                selectedMetrics={selectedMetrics}
                bundleSearch={bundleSearch}
                appsLoading={appsQuery.isLoading}
                appsError={appsQuery.isError}
                locked={collectionLocked}
                actionMode={actionMode}
                onDeviceChange={handleDeviceChange}
                onBundleChange={setSelectedBundleId}
                onBundleSearchChange={setBundleSearch}
                onSessionNameChange={setSessionName}
                onDurationSecChange={setDurationSec}
                onThresholdCpuChange={setThresholdCpu}
                onThresholdMemoryChange={setThresholdMemory}
                onThresholdTempChange={setThresholdTemp}
                onMetricToggle={handleMetricToggle}
                onAction={handleSessionAction}
              />
            </div>
          ) : null}

          {showNodes ? (
            <div id="nodes-section">
              <div className="panel-head compact">
                <h2>采集节点</h2>
                <button id="refresh-nodes-btn" className="secondary-btn" type="button" onClick={refreshNodes}>
                  刷新节点
                </button>
              </div>
              <NodeCards nodes={nodes} />
            </div>
          ) : null}

          <HomeTabs activeTab={homeTab} locked={collectionLocked} onChange={setHomeTab} />

          {homeTab === "sessions" ? (
            <SessionList
              sessions={sessions}
              currentSessionId={currentSessionId}
              defaultNodeName={appState.node_name}
              locked={collectionLocked}
              onSelect={selectSession}
            />
          ) : null}

          {homeTab === "compare" ? (
            <CompareConfigPanel
              sessions={sessions}
              left={compareLeft}
              right={compareRight}
              locked={collectionLocked}
              onLeftChange={setCompareLeft}
              onRightChange={setCompareRight}
              onCompare={compareSessions}
            />
          ) : null}
        </section>

        <DetailPanel
          detail={detail}
          compareDetail={compareDetail}
          compareEmptyMessage={compareEmptyMessage}
          detailMode={detailMode}
          defaultNodeName={appState.node_name}
          collectionLocked={collectionLocked}
          onBackHome={resetHome}
        />
      </main>

      <ToastHost message={toast} />
    </AppShell>
  );
}
