import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { apiClient, assertOk } from "../api/client";
import type {
  AppInfo,
  CompareResult,
  SessionCreateRequest,
  SessionDetail,
} from "../api/types";
import { AppShell } from "../components/AppShell";
import { CompareConfigPanel, CompareDetail } from "../components/ComparePanel";
import { DetailPanel, type DetailMode } from "../components/DetailPanel";
import { HeroHeader } from "../components/HeroHeader";
import {
  METRIC_OPTIONS,
  type MetricOptionValue,
  type SessionActionMode,
  SessionForm,
} from "../components/SessionForm";
import { TunnelSetupNotice } from "../components/TunnelSetupNotice";
import { ToastHost } from "../components/ToastHost";
import { useApps } from "../hooks/useApps";
import { useForegroundApp } from "../hooks/useForegroundApp";
import { memoryThresholdLabel, metricOptionsForPlatform } from "../lib/metrics";
import { useBootstrap } from "../hooks/useBootstrap";
import { useCollectionLock } from "../hooks/useCollectionLock";
import { useDevices, useStartTunnel } from "../hooks/useDevices";
import { useLiveSession } from "../hooks/useLiveSession";
import { usePageExitStop } from "../hooks/usePageExitStop";
import { useSessionHeartbeat } from "../hooks/useSessionHeartbeat";
import { useSessions, useStartSession } from "../hooks/useSessions";
import { readNonNegativeThreshold } from "../lib/validation";

const COLLECTING_STATUSES = new Set(["queued", "starting", "running"]);
const POLLING_STATUSES = new Set(["queued", "starting", "running", "stopping"]);
const TERMINAL_STATUSES = new Set(["finished", "error"]);
const DEVICE_REFRESH_FEEDBACK_MS = 600;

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

function sessionActionMode(
  detail: SessionDetail | null,
  detailMode: DetailMode,
  stopping: string | null,
): SessionActionMode {
  if (detailMode !== "session" || !detail?.session) return "start";
  if (stopping === detail.session.id || detail.session.status === "stopping")
    return "stopping";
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
  const bootstrapReady = bootstrapQuery.isSuccess;
  const sessionHeartbeatIntervalSec =
    state?.session_heartbeat_interval_sec ?? 15;

  const sessionsQuery = useSessions(100);
  const devicesQuery = useDevices(bootstrapReady);
  const startTunnel = useStartTunnel();
  const startSessionMutation = useStartSession();

  const [selectedDeviceUdid, setSelectedDeviceUdid] = useState("");
  const [selectedBundleId, setSelectedBundleId] = useState("");
  const [bundleSearch, setBundleSearch] = useState("");
  const [sessionName, setSessionName] = useState("");
  const [durationSec, setDurationSec] = useState("");
  const [thresholdCpu, setThresholdCpu] = useState("");
  const [thresholdMemory, setThresholdMemory] = useState("");
  const [refreshingDevices, setRefreshingDevices] = useState(false);
  const [selectedMetrics, setSelectedMetrics] = useState<MetricOptionValue[]>(
    () => METRIC_OPTIONS.map((metric) => metric.value),
  );
  const [currentSessionId, setCurrentSessionId] = useState<string | null>(() =>
    new URLSearchParams(window.location.search).get("session"),
  );
  const [detailMode, setDetailMode] = useState<DetailMode>(() => {
    const query = new URLSearchParams(window.location.search);
    return query.has("session")
      ? "session"
      : query.get("view") === "compare"
        ? "compare"
        : "home";
  });
  const [frozen, setFrozen] = useState(false);
  const [stopping, setStopping] = useState<string | null>(null);
  const [compareLeft, setCompareLeft] = useState("");
  const [compareRight, setCompareRight] = useState("");
  const [compareDetail, setCompareDetail] = useState<CompareResult | null>(
    null,
  );
  const [compareEmptyMessage, setCompareEmptyMessage] = useState<
    string | undefined
  >();
  const [postingLocked, setPostingLocked] = useState(false);
  const [creationError, setCreationError] = useState<string | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const compareRequestRef = useRef(0);
  const deviceRefreshRef = useRef(false);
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
      setDetailError(
        error instanceof Error ? error.message : "无法加载会话，请重试",
      );
    },
  });
  const detail =
    liveSession.detail?.session.id === currentSessionId
      ? normalizeSessionDetail(liveSession.detail)
      : null;
  const actionMode = sessionActionMode(detail, detailMode, stopping);
  const collectionLocked =
    postingLocked ||
    Boolean(stopping) ||
    (detailMode === "session" &&
      Boolean(detail?.live && POLLING_STATUSES.has(detail.session.status)));

  useEffect(() => {
    if (detail && TERMINAL_STATUSES.has(detail.session.status))
      setPostingLocked(false);
  }, [detail?.session.status]);

  const sessions = sessionsQuery.data ?? [];
  const devices = devicesQuery.data?.devices ?? [];
  const selectedDevice = devices.find(
    (device) => device.device_id === selectedDeviceUdid,
  );
  const needsTunnel =
    selectedDevice?.platform === "ios" &&
    state?.tunneld_running === false &&
    Number.parseInt(selectedDevice?.os_version ?? "", 10) >= 17;
  const devicesSearching = refreshingDevices || devicesQuery.isFetching;
  const appsQuery = useApps(selectedDeviceUdid || null, detailMode === "home" && !collectionLocked);
  const onAppDetected = useCallback((app: AppInfo) => {
    setSelectedBundleId(app.app_id);
    setBundleSearch("");
    setCreationError(null);
  }, []);
  const foreground = useForegroundApp(selectedDeviceUdid, detailMode === "home" && !collectionLocked, onAppDetected);
  const apps = useMemo(() => {
    const listed = selectedDeviceUdid ? (appsQuery.data?.apps ?? []) : [];
    const detected = foreground.app;
    if (!detected) return listed;
    const match = listed.find(app => app.app_id === detected.app_id && app.user_id === detected.user_id);
    const resolved = match && match.name !== match.app_id ? match : detected;
    return [...listed.filter(app => app.app_id !== detected.app_id), resolved];
  }, [selectedDeviceUdid, appsQuery.data, foreground.app]);
  const userId = apps.find(app => app.app_id === selectedBundleId)?.user_id ?? appsQuery.data?.user_id;
  const detectBlockedReason = !selectedDevice ? "先选择设备"
    : selectedDevice.state !== "ready" ? "请先连接并授权设备"
    : selectedDevice.platform === "ios" && Number.parseInt(selectedDevice.os_version ?? "0", 10) < 17
      ? "当前应用检测需要 iOS 17 或更高版本，可手动选择应用"
    : needsTunnel ? "请先启动 iOS 开发服务隧道" : undefined;
  const initializedPlatform = useRef<string | null>(null);
  useEffect(() => {
    const platform = selectedDevice?.platform;
    if (!platform || initializedPlatform.current === platform) return;
    initializedPlatform.current = platform;
    setSelectedMetrics(metricOptionsForPlatform(platform).map(metric => metric.value));
  }, [selectedDevice?.platform]);
  const preparationReason = selectedDevice && selectedDevice.state !== "ready"
    ? selectedDevice.platform === "android"
      ? "请解锁设备、开启 USB 调试并授权此电脑"
      : "请解锁设备并信任此电脑"
    : !selectedBundleId ? "请选择应用" : undefined;

  useEffect(() => {
    if (!bootstrapReady || !devicesQuery.isSuccess) return;
    if (!devices.length) {
      setSelectedDeviceUdid("");
      setSelectedBundleId("");
      return;
    }
    setSelectedDeviceUdid((current) => {
      if (current && devices.some((device) => device.device_id === current))
        return current;
      setSelectedBundleId("");
      return devices[0].device_id;
    });
  }, [bootstrapReady, devices, devicesQuery.isSuccess]);

  useEffect(() => {
    if (
      !currentSessionId ||
      detailMode !== "session" ||
      !detail?.live ||
      !POLLING_STATUSES.has(detail.session.status)
    ) {
      return undefined;
    }
    let active = true;
    let inFlight = false;
    const poll = async () => {
      if (
        !active ||
        inFlight ||
        currentSessionIdRef.current !== currentSessionId
      )
        return;
      inFlight = true;
      try {
        const nextDetail = await fetchSessionDetail(currentSessionId);
        if (!active || currentSessionIdRef.current !== currentSessionId) return;
        liveSession.setDetail(nextDetail);
        setDetailError(null);
        if (
          !nextDetail.live ||
          !POLLING_STATUSES.has(nextDetail.session.status)
        ) {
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
  }, [
    currentSessionId,
    detail?.live,
    detail?.session.status,
    detailMode,
    liveSession.setDetail,
    queryClient,
  ]);

  useCollectionLock(collectionLocked, () => showToast("先停止采集再继续操作"));
  useSessionHeartbeat(
    detail,
    detailMode,
    stopping,
    sessionHeartbeatIntervalSec,
  );
  usePageExitStop(detail, detailMode, stopping);

  const handleDeviceChange = (nextDevice: string) => {
    if (nextDevice !== selectedDeviceUdid) foreground.cancel();
    setSelectedDeviceUdid((currentDevice) => {
      if (currentDevice !== nextDevice) {
        setSelectedBundleId("");
        setBundleSearch("");
      }
      return nextDevice;
    });
  };

  const handleBundleChange = (appId: string) => {
    foreground.cancel();
    setSelectedBundleId(appId);
  };

  const handleMetricToggle = (value: MetricOptionValue, checked: boolean) => {
    setSelectedMetrics((current) => {
      if (checked) {
        const next = new Set([...current, value]);
        return METRIC_OPTIONS.map((metric) => metric.value).filter((metric) =>
          next.has(metric),
        );
      }
      return current.filter((metric) => metric !== value);
    });
  };

  const resetHome = useCallback(() => {
    if (collectionLocked) return;
    compareRequestRef.current += 1;
    window.history.replaceState(null, "", "/");
    setDetailError(null);
    setCreationError(null);
    liveSession.closeSocket();
    setCurrentSessionId(null);
    setCompareDetail(null);
    setCompareEmptyMessage(undefined);
    setDetailMode("home");
    setFrozen(false);
    setStopping(null);
    setPostingLocked(false);
  }, [liveSession, collectionLocked]);

  const stopCurrentSession = async () => {
    if (!currentSessionId || stopping) return;
    const sessionId = currentSessionId;
    setStopping(sessionId);
    setFrozen(true);
    setPostingLocked(false);
    liveSession.closeSocket();
    liveSession.setDetail((current) =>
      current && current.session.id === sessionId
        ? normalizeSessionDetail({
            ...current,
            session: { ...current.session, status: "stopping" },
          })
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
            ? normalizeSessionDetail({
                ...current,
                session: {
                  ...current.session,
                  status: nextDetail.session.status,
                },
              })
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
    if (collectionLocked || foreground.isPending || !selectedMetrics.length || needsTunnel || preparationReason) return;
    setCreationError(null);
    setDetailError(null);
    setFrozen(false);
    setStopping(null);
    if (!selectedDeviceUdid) {
      setCreationError("请先选择设备");
      return;
    }

    try {
      const thresholds: Record<string, number> = {};
      const cpuThreshold = readNonNegativeThreshold(
        thresholdCpu,
        "CPU 告警阈值",
        100,
      );
      const memoryThreshold = readNonNegativeThreshold(
        thresholdMemory,
        memoryThresholdLabel(selectedDevice?.platform),
      );
      const duration = readNonNegativeThreshold(durationSec, "持续时间（秒）");
      const isAndroid = selectedDevice?.platform === "android";
      if (cpuThreshold !== null) thresholds[isAndroid ? "android_cpu_usage" : "cpu_usage"] = cpuThreshold;
      if (memoryThreshold !== null) thresholds[isAndroid ? "android_rss_mib" : "phys_footprint_mb"] = memoryThreshold;

      const payload: SessionCreateRequest = {
        device_id: selectedDeviceUdid,
        app_id: selectedBundleId,
        user_id: userId,
        session_name: sessionName || null,
        groups: selectedMetrics,
        duration_sec: duration !== null ? Number(duration) : null,
        thresholds,
      };

      setPostingLocked(true);
      await queryClient.cancelQueries({ queryKey: ["apps", selectedDeviceUdid] });
      const created = await startSessionMutation.mutateAsync(payload);
      await queryClient.invalidateQueries({ queryKey: ["sessions"] });
      setDetailMode("session");
      setCompareDetail(null);
      setCompareEmptyMessage(undefined);
      liveSession.setDetail(
        normalizeSessionDetail({
          session: created,
          live: POLLING_STATUSES.has(created.status),
        }),
      );
      setCurrentSessionId(created.id);
    } catch (error) {
      setPostingLocked(false);
      setCreationError(
        error instanceof Error ? error.message : "请求失败，请重试",
      );
      void bootstrapQuery.refetch();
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
    if (collectionLocked) return;
    const requestId = ++compareRequestRef.current;
    liveSession.closeSocket();
    setCurrentSessionId(null);
    setFrozen(false);
    setStopping(null);
    setPostingLocked(false);
    setDetailMode("compare");
    setCompareDetail(null);
    if (!compareLeft || !compareRight) {
      setCompareDetail({ left: null, right: null, diff: {} });
      setCompareEmptyMessage("请选择两个已结束会话");
      return;
    }
    if (compareLeft === compareRight) {
      setCompareEmptyMessage("请选择两个不同的会话");
      return;
    }
    setCompareEmptyMessage("正在读取对比数据…");
    try {
      const result = await assertOk(
        await apiClient.GET("/api/compare", {
          params: { query: { left: compareLeft, right: compareRight } },
        }),
      );
      if (requestId !== compareRequestRef.current) return;
      const [leftDetail, rightDetail] = await Promise.all([fetchSessionDetail(compareLeft), fetchSessionDetail(compareRight)]);
      if (requestId !== compareRequestRef.current) return;
      setCompareDetail({...normalizeCompareResult(result),leftDefinitions:leftDetail.definitions,rightDefinitions:rightDetail.definitions});
      setCompareEmptyMessage(undefined);
    } catch (error) {
      if (requestId !== compareRequestRef.current) return;
      setCompareEmptyMessage("读取对比数据失败，请重试");
      showToast(error instanceof Error ? error.message : "请求失败");
    }
  };

  const startTunnelAndRefresh = async () => {
    try {
      await startTunnel.mutateAsync();
      await bootstrapQuery.refetch();
    } catch (error) {
      if (detailMode === "home")
        setCreationError(
          error instanceof Error ? error.message : "连接检查失败，请重试",
        );
      else showToast(error instanceof Error ? error.message : "请求失败");
    }
  };

  const refreshDevices = async () => {
    if (deviceRefreshRef.current || collectionLocked) return;
    deviceRefreshRef.current = true;
    setRefreshingDevices(true);
    // Keep fast and slow lookups equally visible without delaying either request.
    const feedback = sleep(DEVICE_REFRESH_FEEDBACK_MS);
    try {
      const [deviceResult, bootstrapResult, appResult] = await Promise.all([
        devicesQuery.refetch(),
        bootstrapQuery.refetch(),
        selectedDeviceUdid ? appsQuery.refetch() : Promise.resolve(null),
      ]);
      if (deviceResult.error || bootstrapResult.error || appResult?.error)
        throw deviceResult.error || bootstrapResult.error || appResult?.error;
      setCreationError(null);
    } catch (error) {
      if (detailMode === "home")
        setCreationError(
          error instanceof Error ? error.message : "连接检查失败，请重试",
        );
      else showToast(error instanceof Error ? error.message : "请求失败");
    } finally {
      await feedback;
      deviceRefreshRef.current = false;
      setRefreshingDevices(false);
    }
  };

  const bootstrapFallback = useMemo(
    () => ({
      app_name: "Canary",
      adapter_mode: "-",
      tunneld_running: false,
      default_metrics: [],
      session_heartbeat_interval_sec: 15,
    }),
    [],
  );
  const appState = state ?? bootstrapFallback;

  const openCompare = () => {
    if (collectionLocked) return;
    resetHome();
    setDetailMode("compare");
    window.history.replaceState(null, "", "/?view=compare");
  };

  return (
    <AppShell
      active={
        detailMode === "compare"
          ? "compare"
          : detailMode === "session" && detail && !detail.live
            ? "reports"
            : "capture"
      }
      locked={collectionLocked}
      onCapture={resetHome}
      onCompare={openCompare}
      connection={
        <HeroHeader
          state={appState}
          onStartTunnel={startTunnelAndRefresh}
          busy={startTunnel.isPending}
        />
      }
    >
      <main className="studio-content">
        {detailMode === "home" ? (
          <section id="collection-section" className="setup-page">
            <div className="page-heading">
              <p className="eyebrow">NEW SESSION</p>
              <h1>创建采集任务</h1>
              <p className="muted">
                连接设备，选择应用，记录一次完整的性能表现。
              </p>
            </div>
            {bootstrapReady ? (
              <div className="setup-grid">
                <aside className="setup-intro">
                  <ol>
                    <li>
                      <span>01</span>连接设备
                    </li>
                    <li>
                      <span>02</span>配置采集
                    </li>
                    <li>
                      <span>03</span>开始记录
                    </li>
                  </ol>
                  <p>{selectedDevice?.platform === "android"
                    ? selectedDevice.state === "ready" ? "设备已连接，可以开始采集。" : "请开启 USB 调试，并在设备上授权此电脑。"
                    : "用 USB 连接 iPhone，解锁后信任此电脑。"}</p>
                  <button
                    id="refresh-devices-btn"
                    className="quiet-btn"
                    type="button"
                    disabled={collectionLocked || devicesSearching}
                    aria-busy={devicesSearching}
                    onClick={refreshDevices}
                  >
                    {devicesSearching ? "正在查找…" : "刷新设备 ↻"}
                  </button>
                  {devicesQuery.data?.providers.filter(provider=>provider.state!=="ready").map(provider=><div role="status" key={provider.platform}><p>{provider.platform === "android" ? "Android" : "iOS"}：{provider.message}</p>{provider.command ? <code>{provider.command}</code> : null}</div>)}
                  {devicesQuery.isError ? (
                    <p role="alert">设备读取失败，请刷新重试。</p>
                  ) : null}
                </aside>
                <SessionForm
                  notice={
                    needsTunnel ? (
                      <TunnelSetupNotice
                        command={state?.tunneld_command}
                        checking={
                          bootstrapQuery.isFetching || devicesSearching
                        }
                        onRecheck={() => void refreshDevices()}
                      />
                    ) : selectedDevice?.platform === "android" && selectedDevice.state !== "ready" ? (
                      <p role="status">Android USB 调试：请解锁设备并授权此电脑。</p>
                    ) : null
                  }
                  startBlockedReason={
                    needsTunnel ? "启动隧道后，点击上方重新检查连接" : preparationReason
                  }
                  error={creationError}
                  devices={devices}
                  apps={apps}
                  selectedDeviceUdid={selectedDeviceUdid}
                  selectedBundleId={selectedBundleId}
                  sessionName={sessionName}
                  durationSec={durationSec}
                  thresholdCpu={thresholdCpu}
                  thresholdMemory={thresholdMemory}
                  selectedMetrics={selectedMetrics}
                  bundleSearch={bundleSearch}
                  appsLoading={appsQuery.isLoading}
                  appNamesLoading={appsQuery.data?.names_loading}
                  appsError={appsQuery.isError}
                  detectingApp={foreground.isPending}
                  detectBlockedReason={detectBlockedReason}
                  detectionMessage={foreground.feedback?.status === "detected"
                    ? "已通过检测选中当前应用"
                    : foreground.feedback?.message}
                  detectionFailed={Boolean(foreground.feedback && foreground.feedback.status !== "detected")}
                  onDetectApp={() => { if (!detectBlockedReason) void foreground.detect(); }}
                  locked={collectionLocked}
                  onDeviceChange={handleDeviceChange}
                  onBundleChange={handleBundleChange}
                  onBundleSearchChange={setBundleSearch}
                  onSessionNameChange={setSessionName}
                  onDurationSecChange={setDurationSec}
                  onThresholdCpuChange={setThresholdCpu}
                  onThresholdMemoryChange={setThresholdMemory}
                  onMetricToggle={handleMetricToggle}
                  onAction={handleSessionAction}
                />
              </div>
            ) : (
              <div
                className="empty"
                role={bootstrapQuery.isError ? "alert" : "status"}
              >
                {bootstrapQuery.isError ? (
                  <>
                    <p>无法连接本地服务，请确认 Canary 已启动。</p>
                    <button
                      className="secondary-btn"
                      type="button"
                      onClick={() => void bootstrapQuery.refetch()}
                    >
                      重试
                    </button>
                  </>
                ) : (
                  "正在连接本地服务…"
                )}
              </div>
            )}
          </section>
        ) : null}
        {detailMode === "session" ? (
          <>
            {detailError ? (
              <div role="alert" className="inline-error">
                {detailError}
              </div>
            ) : null}
            <DetailPanel
              detail={detail}
              collectionLocked={collectionLocked}
              onBackHome={resetHome}
              actionMode={actionMode}
              onAction={handleSessionAction}
              deviceName={
                devices.find(
                  (device) => device.device_id === detail?.session.device_id,
                )?.name
              }
            />
          </>
        ) : null}
        {detailMode === "compare" ? (
          <section className="compare-page">
            <div className="page-heading">
              <p className="eyebrow">SIDE BY SIDE</p>
              <h1>会话对比</h1>
              <p className="muted">从两次记录中，找到性能变化。</p>
            </div>
            {sessionsQuery.isError ? (
              <p role="alert">会话列表读取失败，请刷新重试。</p>
            ) : null}
            <CompareConfigPanel
              sessions={sessions}
              left={compareLeft}
              right={compareRight}
              locked={collectionLocked}
              onLeftChange={(value) => {
                compareRequestRef.current += 1;
                setCompareLeft(value);
                setCompareDetail(null);
                setCompareEmptyMessage(undefined);
              }}
              onRightChange={(value) => {
                compareRequestRef.current += 1;
                setCompareRight(value);
                setCompareDetail(null);
                setCompareEmptyMessage(undefined);
              }}
              onCompare={compareSessions}
            />
            <CompareDetail
              result={compareDetail}
              emptyMessage={compareEmptyMessage}
            />
          </section>
        ) : null}
      </main>
      <ToastHost message={toast} />
    </AppShell>
  );
}
