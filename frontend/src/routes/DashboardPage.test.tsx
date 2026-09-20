import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter } from "react-router-dom";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { ThemeProvider } from "../theme";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import DashboardPage from "./DashboardPage";
import { sessionDetailFixture } from "../test/fixtures";

function wrapper({ children }: { children: ReactNode }) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter><ThemeProvider>{children}</ThemeProvider></BrowserRouter>
    </QueryClientProvider>
  );
}

function jsonResponse(data: unknown): Response {
  return new Response(JSON.stringify(data), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

class MockWebSocket {
  static instances: MockWebSocket[] = [];
  onopen: (() => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  url: string;

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
    window.setTimeout(() => this.onopen?.(), 0);
  }

  close() {
    this.onclose?.();
  }
}

function mockDashboardApi({
  adapterMode = "pymobiledevice3",
  tunneldRunning = () => true,
  startError = "",
  devices = [],
  bootstrapError = false,
  detailError = false,
  apps = [{app_id:"com.example.app",name:"Example App"}],
  sessionDetail = sessionDetailFixture,
}: {
  adapterMode?: string;
  tunneldRunning?: () => boolean;
  startError?: string;
  devices?: Array<Record<string, unknown>>;
  bootstrapError?: boolean;
  detailError?: boolean;
  apps?: Array<Record<string, unknown>>;
  sessionDetail?: typeof sessionDetailFixture;
} = {}) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const request = input instanceof Request ? input : new Request(input);
    const url = new URL(request.url);
    if (url.pathname === "/api/bootstrap") {
      if (bootstrapError)
        return new Response(JSON.stringify({ detail: "offline" }), {
          status: 503,
        });
      return jsonResponse({
        app_name: "Canary",
        adapter_mode: adapterMode,
        tunneld_running: tunneldRunning(),
        tunneld_command:
          "sudo /test/Canary/.venv/bin/python -B -m pymobiledevice3 remote tunneld",
        default_metrics: ["cpu", "memory", "fps", "network", "energy"],
        session_heartbeat_interval_sec: 15,
      });
    }
    if (url.pathname === "/api/sessions") {
      if (request.method === "POST") {
        if (startError)
          return new Response(JSON.stringify({ detail: startError }), {
            status: 400,
          });
        return jsonResponse({
          ...sessionDetailFixture.session,
          id: "session-created",
          status: "running",
        });
      }
      return jsonResponse([sessionDetailFixture.session]);
    }
    if (url.pathname === "/api/sessions/session-1")
      return jsonResponse(sessionDetail);
    if (url.pathname === "/api/sessions/session-created") {
      if (detailError)
        return new Response(JSON.stringify({ detail: "detail unavailable" }), {
          status: 503,
        });
      return jsonResponse({
        ...sessionDetail,
        live: true,
        session: {
          ...sessionDetail.session,
          id: "session-created",
          status: "running",
        },
      });
    }
    if (url.pathname === "/api/devices") {
      return jsonResponse({devices:devices.map(device=>({platform:"ios",state:"ready",...device})),providers:[]});
    }
    if (url.pathname.endsWith("/capabilities")) return jsonResponse({device_id:"test-device-1",app_id:"com.example.app",capabilities:["cpu","memory","fps","network","energy"].map(group=>({group,state:"available",definitions:[]})),processes:[]});
    if (url.pathname.endsWith("/metadata")) return jsonResponse({app:apps[0],state:"ready"});
    if (url.pathname.includes("/apps")) {
      return jsonResponse({apps,user_id:null});
    }
    return jsonResponse({});
  });
  vi.stubGlobal("fetch", fetchMock);
  vi.stubGlobal("WebSocket", MockWebSocket);
  return fetchMock;
}

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  MockWebSocket.instances = [];
  window.history.replaceState(null, "", "/");
});

async function selectApp() {
 fireEvent.click(await screen.findByRole("button",{name:"请选择应用"}));
 fireEvent.click(await screen.findByRole("option",{name:/Example App/}));
 await waitFor(()=>expect(screen.getByRole("checkbox",{name:"CPU"})).toBeChecked());
}

describe("foreground application detection", () => {
  function setupDetection(detect: (request: Request) => Promise<Response>, devices = [
    { device_id: "android-1", platform: "android", name: "Android A", os_version: "14" },
  ]) {
    const fetchMock = mockDashboardApi({ devices });
    const original = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async input => {
      const request = input as Request;
      if (new URL(request.url).pathname.endsWith("/foreground-app")) return detect(request);
      return original(input);
    });
    render(<DashboardPage />, { wrapper });
    return fetchMock;
  }

  const detected = (deviceId = "android-1") => jsonResponse({
    device_id: deviceId, status: "detected", checked_at: "2026-09-15T00:00:00Z",
    app: { app_id: "com.detected.app", name: "Detected App", user_id: 0, uid: 10042 },
  });

  it("detects only on click and submits an app missing from the installed-app picker", async () => {
    const fetchMock = setupDetection(async () => detected());
    const button = await screen.findByRole("button", { name: "检测当前应用" });
    await waitFor(() => expect(button).toBeEnabled());
    expect(fetchMock.mock.calls.filter(([r]) => (r as Request).url.endsWith("/foreground-app"))).toHaveLength(0);
    fireEvent.click(button);
    await screen.findByRole("button", { name: "Detected App" });
    fireEvent.click(screen.getByRole("button", { name: "开始采集" }));
    await waitFor(() => expect(fetchMock.mock.calls.some(([r]) => (r as Request).method === "POST")).toBe(true));
    const request = fetchMock.mock.calls.map(([r]) => r as Request).find(r => r.method === "POST" && r.url.endsWith("/api/sessions"))!;
    expect(await request.clone().json()).toMatchObject({ app_id: "com.detected.app", device_id: "android-1", user_id: 0 });
  });

  it("preserves a manual selection when detection fails", async () => {
    setupDetection(async () => jsonResponse({ device_id: "android-1", status: "not_found", reason_code: "home_screen", message: "请打开目标应用", checked_at: "now", app: null }));
    await selectApp();
    fireEvent.click(screen.getByRole("button", { name: "检测当前应用" }));
    await screen.findByText("请打开目标应用");
    expect(screen.getByRole("button", { name: "Example App" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "开始采集" })).toBeEnabled();
  });

  it("blocks starting while detecting and ignores completion after manual selection", async () => {
    let finish!: (response: Response) => void;
    setupDetection(() => new Promise(resolve => { finish = resolve; }));
    await selectApp();
    fireEvent.click(screen.getByRole("button", { name: "检测当前应用" }));
    await screen.findByRole("button", { name: "检测中…" });
    expect(screen.getByRole("button", { name: "开始采集" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Example App" }));
    fireEvent.click(await screen.findByRole("option", { name: /Example App/ }));
    await act(async () => finish(detected()));
    expect(screen.getByRole("button", { name: "Example App" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Detected App" })).not.toBeInTheDocument();
  });

  it("discards a result after switching devices, including switching back", async () => {
    let finish!: (response: Response) => void;
    setupDetection(() => new Promise(resolve => { finish = resolve; }), [
      { device_id: "android-1", platform: "android", name: "Android A", os_version: "14" },
      { device_id: "android-2", platform: "android", name: "Android B", os_version: "14" },
    ]);
    const detect = await screen.findByRole("button", { name: "检测当前应用" });
    await waitFor(() => expect(detect).toBeEnabled());
    fireEvent.click(detect);
    await screen.findByRole("button", { name: "检测中…" });
    fireEvent.click(screen.getByRole("button", { name: /Android A ·/ }));
    fireEvent.click(await screen.findByRole("option", { name: /Android B/ }));
    fireEvent.click(screen.getByRole("button", { name: /Android B ·/ }));
    fireEvent.click(await screen.findByRole("option", { name: /Android A/ }));
    await act(async () => finish(detected()));
    expect(screen.queryByRole("button", { name: "Detected App" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "请选择应用" })).toBeInTheDocument();
  });

  it("keeps manual selection available on older iOS", async () => {
    setupDetection(async () => detected(), [{ device_id: "old", platform: "ios", name: "Old iPhone", os_version: "16.7" }]);
    await selectApp();
    expect(screen.getByRole("button", { name: "检测当前应用" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "开始采集" })).toBeEnabled();
  });
});

describe("DashboardPage", () => {
  it("lets Android users choose metrics immediately and starts without capability probing or preflight", async () => {
    const fetchMock = mockDashboardApi({
      devices: [{ device_id: "android-1", platform: "android", name: "Android A", os_version: "16" }],
    });
    const respond = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (input) => {
      const path = new URL((input as Request).url).pathname;
      if (path.endsWith("/capabilities")) return jsonResponse({
        device_id: "android-1", app_id: "com.example.app",
        capabilities: ["cpu", "memory", "fps", "network"].map(group => ({
          group, state: "unsupported", message: "Capability probe is unavailable", definitions: [],
        })),
      });
      if (path.endsWith("/metadata")) return jsonResponse({ state: "pending", message: "Metadata still loading" });
      return respond(input);
    });
    render(<DashboardPage />, { wrapper });
    await screen.findByRole("button", { name: /Android A.*Android 16/ });
    expect(screen.getAllByRole("checkbox").map(input => input.parentElement?.textContent)).toEqual([
      "CPU", "内存", "屏幕帧率", "网络",
    ]);
    for (const name of ["CPU", "内存", "屏幕帧率", "网络"]) {
      expect(screen.getByRole("checkbox", { name })).toBeEnabled();
      expect(screen.getByRole("checkbox", { name })).toBeChecked();
    }
    fireEvent.click(screen.getByRole("checkbox", { name: "网络" }));
    await selectApp();
    expect(screen.getByRole("checkbox", { name: "网络" })).not.toBeChecked();
    expect(screen.getByRole("button", { name: "开始采集" })).toBeEnabled();
    expect(screen.queryByText(/实验采集|采集进程|帧率来源|渲染图层|显示名称覆盖|Metadata still loading|Capability probe/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Android USB 调试/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByText("告警设置", { exact: true }));
    fireEvent.change(screen.getByLabelText("CPU 告警阈值"), { target: { value: "70" } });
    fireEvent.change(screen.getByLabelText("常驻内存告警阈值（MiB）"), { target: { value: "900" } });
    fireEvent.click(screen.getByRole("button", { name: "开始采集" }));
    await screen.findByRole("button", { name: "停止采集" });
    const requests = fetchMock.mock.calls.map(([input]) => input as Request);
    expect(requests.some(request => /\/capabilities|\/preflight/.test(new URL(request.url).pathname))).toBe(false);
    const created = requests.find(request => request.method === "POST" && new URL(request.url).pathname === "/api/sessions")!;
    const payload = await created.clone().json();
    expect(payload).toMatchObject({
      groups: ["cpu", "memory", "fps"], app_id: "com.example.app",
      thresholds: { android_cpu_usage: 70, android_rss_mib: 900 },
    });
    for (const field of ["process_pid", "layer_id", "source_choices", "experimental_metrics", "app_name_override"]) {
      expect(payload).not.toHaveProperty(field);
    }
  });
  it("offers and submits the five supported metrics in capture order", async () => {
    const fetchMock = mockDashboardApi({
      devices: [
        { device_id: "test-device-1", name: "Test iPhone", os_version: "27.0" },
      ],
    });
    render(<DashboardPage />, { wrapper });
    await screen.findByRole("button", { name: /Test iPhone/ });
    const names = ["CPU", "内存", "屏幕帧率", "网络", "耗电"];
    expect(
      screen
        .getAllByRole("checkbox")
        .map((checkbox) => checkbox.parentElement?.textContent),
    ).toEqual(names);
    expect(screen.queryByText(/电池温度/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByText("告警设置", { exact: true }));
    fireEvent.change(screen.getByLabelText("内存占用告警阈值（MiB）"), { target: { value: "900" } });
    await selectApp();
    fireEvent.click(screen.getByRole("button", { name: "开始采集" }));
    await screen.findByRole("button", { name: "停止采集" });
    const request = fetchMock.mock.calls
      .map(([input]) => input as Request)
      .find((request) => request.method === "POST")!;
    expect(await request.clone().json()).toMatchObject({
      groups: ["cpu", "memory", "fps", "network", "energy"],
      thresholds: { phys_footprint_mb: 900 },
      app_id: "com.example.app",
    });
  });
  it("refreshes stream failure state while frequent websocket samples keep arriving", async () => {
    vi.useFakeTimers();
    window.history.replaceState(null, "", "/?session=session-1");
    const serverDetail = structuredClone(sessionDetailFixture);
    serverDetail.live = true;
    serverDetail.session.status = "running";
    serverDetail.session.ended_at = null;
    serverDetail.metrics.app_network_kbps = [];
    serverDetail.metric_states = {
      app_network_kbps: {
        state: "waiting",
        stream_name: "network",
        first_sample_ts: null,
        last_sample_ts: null,
        last_event_ts: null,
      },
    };
    mockDashboardApi({ sessionDetail: serverDetail });
    render(<DashboardPage />, { wrapper });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(100);
    });
    expect(
      screen.getByRole("heading", { name: "Baseline session" }),
    ).toBeVisible();
    fireEvent.change(screen.getByRole("combobox", { name: "图表视图" }), {
      target: { value: "app_network_kbps" },
    });
    expect(document.querySelector('[data-metric="app_network_kbps"] .track-empty')).toHaveTextContent("正在准备采集");
    serverDetail.metric_states.app_network_kbps = {
      ...serverDetail.metric_states.app_network_kbps,
      state: "failed",
      message: "网络数据读取失败，请检查设备连接",
    };
    const socket = MockWebSocket.instances[0];
    for (let index = 0; index < 8; index++) {
      await act(async () => {
        socket.onmessage?.(
          new MessageEvent("message", {
            data: JSON.stringify({
              type: "metric.sample",
              metric_name: "cpu_usage",
              value: 25,
              ts: "2026-05-19 12:02:00",
              elapsed_sec: 120, window_sec: 1,
              unit: "%",
            }),
          }),
        );
        await vi.advanceTimersByTimeAsync(500);
      });
    }
    expect(document.querySelector('[data-metric="app_network_kbps"] .track-empty')).toHaveTextContent("网络数据读取失败，请检查设备连接");
    expect(document.querySelector('[data-metric="app_network_kbps"] .track-empty')).not.toHaveTextContent("正在准备采集");
  });
  it("keeps searching feedback visible on every fast device refresh", async () => {
    vi.useFakeTimers();
    mockDashboardApi();
    render(<DashboardPage />, { wrapper });
    await act(() => vi.advanceTimersByTimeAsync(100));

    for (let attempt = 0; attempt < 2; attempt++) {
      fireEvent.click(screen.getByRole("button", { name: "刷新设备 ↻" }));
      expect(screen.getByRole("button", { name: "正在查找…" })).toBeDisabled();
      await act(() => vi.advanceTimersByTimeAsync(500));
      expect(screen.getByRole("button", { name: "正在查找…" })).toBeDisabled();
      await act(() => vi.advanceTimersByTimeAsync(150));
      expect(screen.getByRole("button", { name: "刷新设备 ↻" })).toBeEnabled();
    }
  });

  it.each(["/api/devices", "/api/bootstrap"])(
    "keeps searching until the slow %s request completes",
    async (slowPath) => {
      vi.useFakeTimers();
      const fetchMock = mockDashboardApi();
      render(<DashboardPage />, { wrapper });
      await act(() => vi.advanceTimersByTimeAsync(100));
      const respond = fetchMock.getMockImplementation()!;
      let finishRequest!: () => void;
      const pending = new Promise<void>((resolve) => { finishRequest = resolve; });
      fetchMock.mockImplementation(async (input) => {
        const request = input instanceof Request ? input : new Request(input);
        if (new URL(request.url).pathname === slowPath) await pending;
        return respond(input);
      });
      fireEvent.click(screen.getByRole("button", { name: "刷新设备 ↻" }));
      await act(() => vi.advanceTimersByTimeAsync(1000));
      expect(screen.getByRole("button", { name: "正在查找…" })).toBeDisabled();
      await act(async () => {
        finishRequest();
        await vi.advanceTimersByTimeAsync(20);
      });
      expect(screen.getByRole("button", { name: "刷新设备 ↻" })).toBeEnabled();
    },
  );

  it("shows refresh errors and releases the searching state for retry", async () => {
    vi.useFakeTimers();
    const fetchMock = mockDashboardApi();
    render(<DashboardPage />, { wrapper });
    await act(() => vi.advanceTimersByTimeAsync(100));
    const respond = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (input) => {
      const request = input instanceof Request ? input : new Request(input);
      return new URL(request.url).pathname === "/api/devices"
        ? new Response(JSON.stringify({ detail: "设备连接失败" }), { status: 503 })
        : respond(input);
    });
    fireEvent.click(screen.getByRole("button", { name: "刷新设备 ↻" }));
    await act(() => vi.advanceTimersByTimeAsync(500));
    expect(screen.getByRole("button", { name: "正在查找…" })).toBeDisabled();
    expect(screen.getByText("设备连接失败")).toBeVisible();
    await act(() => vi.advanceTimersByTimeAsync(150));
    expect(screen.getByRole("button", { name: "刷新设备 ↻" })).toBeEnabled();
    fetchMock.mockImplementation(respond);
    fireEvent.click(screen.getByRole("button", { name: "刷新设备 ↻" }));
    await act(() => vi.advanceTimersByTimeAsync(650));
    expect(screen.queryByText("设备连接失败")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "刷新设备 ↻" })).toBeEnabled();
  });
  it("shows local capture without a node service", async () => {
    const fetchMock = mockDashboardApi();
    render(<DashboardPage />, { wrapper });
    expect(
      await screen.findByRole("heading", { name: "创建采集任务" }),
    ).toBeVisible();
    expect(
      screen.queryByText("当前运行在中心平台模式"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "采集节点" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Role")).not.toBeInTheDocument();
    const requestedPaths = () =>
      fetchMock.mock.calls.map(([input]) => {
        const request = input instanceof Request ? input : new Request(input);
        return new URL(request.url).pathname;
      });
    await waitFor(() => expect(requestedPaths()).toContain("/api/devices"));
    expect(requestedPaths()).not.toContain("/api/nodes");
  });

  it("shows an initialization error without offering capture when bootstrap fails", async () => {
    const fetchMock = mockDashboardApi({ bootstrapError: true });
    render(<DashboardPage />, { wrapper });
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "无法连接本地服务",
    );
    expect(
      screen.queryByRole("button", { name: "开始采集" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText("当前运行在中心平台模式"),
    ).not.toBeInTheDocument();
    const paths = fetchMock.mock.calls.map(
      ([input]) =>
        new URL(input instanceof Request ? input.url : String(input)).pathname,
    );
    expect(paths).not.toContain("/api/devices");
    expect(paths).not.toContain("/api/nodes");
  });

  it("lets users configure a task while initialization is still pending", async () => {
    const fetchMock = mockDashboardApi();
    const respond = fetchMock.getMockImplementation()!;
    let finishRequest!: () => void;
    const pending = new Promise<void>((resolve) => { finishRequest = resolve; });
    fetchMock.mockImplementation(async (input) => {
      const request = input instanceof Request ? input : new Request(input);
      if (new URL(request.url).pathname === "/api/bootstrap") await pending;
      return respond(input);
    });
    render(<DashboardPage />, { wrapper });
    const name = screen.getByPlaceholderText("例如：5.7版本");
    fireEvent.change(name, { target: { value: "先填写任务" } });
    expect(name).toHaveValue("先填写任务");
    expect(screen.getByRole("button", { name: "开始采集" })).toBeDisabled();
    await act(async () => finishRequest());
    await waitFor(() => expect(screen.getByRole("button", { name: "刷新设备 ↻" })).toBeEnabled());
    expect(name).toHaveValue("先填写任务");
  });

  it("keeps creation separate from reports and places start in the form", async () => {
    mockDashboardApi();
    render(<DashboardPage />, { wrapper });
    await screen.findByText("创建采集任务");
    expect(screen.queryByText("Baseline session")).not.toBeInTheDocument();
    expect(screen.queryByText("性能轨道")).not.toBeInTheDocument();
    expect(
      (await screen.findByRole("button", { name: "开始采集" })).closest("form"),
    ).not.toBeNull();
    expect(
      screen.getByText("告警设置").closest("details"),
    ).not.toHaveAttribute("open");
  });

  it("disables capture until a device is available", async () => {
    mockDashboardApi();
    render(<DashboardPage />, { wrapper });
    expect(
      await screen.findByRole("button", { name: "开始采集" }),
    ).toBeDisabled();
    expect(await screen.findByText("连接设备后刷新")).toBeInTheDocument();
  });

  it("starts a session with the selected device and renders live detail controls", async () => {
    const fetchMock = mockDashboardApi({
      devices: [
        {
          device_id: "test-device-1",
          name: "Test iPhone",
          model: "iPhone",
          os_version: "17.5",
          connection_type: "USB",
        },
      ],
      apps: [{ app_id: "com.example.app", name: "Example App" }],
    });

    render(<DashboardPage />, { wrapper });

    expect((await screen.findAllByText(/Test iPhone/)).length).toBeGreaterThan(
      0,
    );
    fireEvent.change(screen.getByPlaceholderText("例如：5.7版本"), {
      target: { value: "E2E Test Session" },
    });
    await selectApp();
    fireEvent.click(screen.getByRole("button", { name: "开始采集" }));

    await screen.findByRole("button", { name: "停止采集" });
    expect(await screen.findByText("性能轨道")).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "创建采集任务" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByPlaceholderText("例如：5.7版本"),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "停止采集" }).closest(".transport"),
    ).not.toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "停止采集" }));
    expect(
      await screen.findByRole("button", { name: "停止中…" }),
    ).toBeDisabled();
    expect(screen.getByRole("button", { name: "会话对比" })).toBeDisabled();
    const postCall = fetchMock.mock.calls.find((call) => {
      const request =
        call[0] instanceof Request
          ? call[0]
          : new Request(call[0] as RequestInfo);
      return (
        request.method === "POST" &&
        new URL(request.url).pathname === "/api/sessions"
      );
    });
    expect(postCall).toBeTruthy();
  });

  it("keeps a copyable tunnel instruction on the form until a recheck succeeds", async () => {
    let running = false;
    mockDashboardApi({
      adapterMode: "pymobiledevice3",
      tunneldRunning: () => running,
      devices: [
        { device_id: "iphone-1", name: "My iPhone", os_version: "17.5" },
      ],
    });
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    render(<DashboardPage />, { wrapper });
    const command =
      "sudo /test/Canary/.venv/bin/python -B -m pymobiledevice3 remote tunneld";
    expect(await screen.findByText(command)).toBeVisible();
    expect(screen.getByRole("button", { name: "开始采集" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "复制命令" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith(command));
    expect(await screen.findByRole("button", { name: "已复制" })).toBeVisible();
    running = true;
    fireEvent.click(screen.getByRole("button", { name: "重新检查连接" }));
    await waitFor(() =>
      expect(screen.queryByText(command)).not.toBeInTheDocument(),
    );
    await selectApp();
    expect(screen.getByRole("button", { name: "开始采集" })).toBeEnabled();
  });

  it("keeps a failed start in the form so instructions remain readable and retryable", async () => {
    mockDashboardApi({
      devices: [{ device_id: "test-device-1", name: "Test iPhone" }],
      startError: "请先启用设备开发者模式，再重试采集",
    });
    render(<DashboardPage />, { wrapper });
    await screen.findByRole("button", { name: /Test iPhone/ });
    await selectApp();
    fireEvent.click(screen.getByRole("button", { name: "开始采集" }));
    const error = await screen.findByRole("alert");
    expect(error).toHaveTextContent("请先启用设备开发者模式，再重试采集");
    expect(error.closest("form")).not.toBeNull();
    expect(screen.getByRole("button", { name: "开始采集" })).toBeEnabled();
  });

  it("shows the original compare prompt when either side is missing", async () => {
    mockDashboardApi();

    render(<DashboardPage />, { wrapper });
    fireEvent.click(await screen.findByRole("button", { name: "会话对比" }));
    fireEvent.click(screen.getByRole("button", { name: "对比" }));

    expect(await screen.findByText("请选择两个已结束会话")).toBeInTheDocument();
  });
  it("opens an archived session directly and capture navigation returns to the form", async () => {
    window.history.replaceState(null, "", "/?session=session-1");
    mockDashboardApi();
    render(<DashboardPage />, { wrapper });
    expect(
      await screen.findByRole("heading", { name: "Baseline session" }),
    ).toBeVisible();
    expect(
      screen.queryByPlaceholderText("例如：5.7版本"),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "返回会话档案" })).toHaveAttribute(
      "href",
      "/reports",
    );
    const reportSummary = screen.getByRole("region", { name: "报告总结" });
    expect(reportSummary).toHaveTextContent("测试 iPhone");
    expect(reportSummary.compareDocumentPosition(screen.getByRole("heading", { name: "性能轨道" })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByText(/抖音/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "创建采集任务" }));
    expect(await screen.findByPlaceholderText("例如：5.7版本")).toBeVisible();
    expect(screen.queryByText("性能轨道")).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "报告总结" })).not.toBeInTheDocument();
  });

  it("keeps a stop control if the initial detail request fails after creation", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    mockDashboardApi({
      devices: [{ device_id: "test-device-1", name: "Test iPhone" }],
      detailError: true,
    });
    render(<DashboardPage />, { wrapper });
    await screen.findByRole("button", { name: /Test iPhone/ });
    await selectApp();
    fireEvent.click(screen.getByRole("button", { name: "开始采集" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "detail unavailable",
    );
    expect(screen.getByRole("button", { name: "停止采集" })).toBeEnabled();
  });
});

describe('Android device preparation', () => {
 it('never requires iOS tunneld on Android 16 and restores the prompt after switching to iOS', async () => {
  mockDashboardApi({adapterMode:'pymobiledevice3',tunneldRunning:()=>false,devices:[{device_id:'android-1',platform:'android',name:'Galaxy S25 Ultra',os_version:'16'},{device_id:'ios-1',platform:'ios',name:'My iPhone',os_version:'27'}]});
  render(<DashboardPage/>,{wrapper});
  expect(await screen.findByRole('button',{name:/Galaxy S25 Ultra.*Android 16/})).toBeVisible();
  expect(screen.queryByText(/sudo \/test/)).not.toBeInTheDocument();
  await selectApp();
  fireEvent.click(screen.getByRole('button',{name:/Galaxy S25 Ultra.*Android 16/}));
  fireEvent.click(screen.getByRole('option',{name:/My iPhone/}));
  expect(await screen.findByText(/sudo \/test/)).toBeVisible();
  expect(screen.getByRole('button',{name:'请选择应用'})).toBeVisible();
  expect(screen.getByRole('checkbox',{name:'CPU'})).toBeChecked();
  expect(screen.getByRole('checkbox',{name:'耗电'})).toBeChecked();
 });
 it('forces backend discovery on manual refresh', async () => {
  const fetchMock=mockDashboardApi();
  render(<DashboardPage/>,{wrapper});
  const button=await screen.findByRole('button',{name:'刷新设备 ↻'});
  fireEvent.click(button);
  await waitFor(()=>expect(fetchMock.mock.calls.map(([input])=>new URL((input as Request).url)).filter(url=>url.pathname==='/api/devices').every(url=>url.searchParams.get('refresh')==='true')).toBe(true));
 });
});

it('preserves metric choices across app changes and refresh without probing capabilities',async()=>{
 const fetchMock=mockDashboardApi({
   devices:[{device_id:'android-1',platform:'android',name:'Android A',os_version:'16'}],
   apps:[{app_id:'com.example.app',name:'Example App'},{app_id:'com.example.other',name:'另一个应用'}],
 });
 render(<DashboardPage/>,{wrapper});
 await screen.findByRole('button',{name:/Android A.*Android 16/});
 await selectApp();
 fireEvent.click(screen.getByRole('checkbox',{name:'网络'}));
 fireEvent.click(screen.getByRole('button',{name:'Example App'}));
 fireEvent.click(screen.getByRole('option',{name:/另一个应用/}));
 expect(screen.getByRole('checkbox',{name:'网络'})).not.toBeChecked();
 expect(screen.getByRole('button',{name:'开始采集'})).toBeEnabled();
 fireEvent.click(screen.getByRole('button',{name:'刷新设备 ↻'}));
 await waitFor(()=>expect(screen.getByRole('button',{name:'刷新设备 ↻'})).toBeEnabled());
 expect(screen.getByRole('checkbox',{name:'网络'})).not.toBeChecked();
 expect(screen.getByRole('checkbox',{name:'CPU'})).toBeChecked();
 expect(fetchMock.mock.calls.some(([input])=>/\/capabilities|\/preflight/.test(new URL((input as Request).url).pathname))).toBe(false);
});

it('updates app names in the dropdown without disturbing the selection or chosen metrics', async () => {
 vi.useFakeTimers();
 const fetchMock=mockDashboardApi({devices:[{device_id:'android-1',platform:'android',name:'Android A',os_version:'16'}]});
 const respond=fetchMock.getMockImplementation()!;
 let appRequests=0;
 fetchMock.mockImplementation(async input=>{
   if(new URL((input as Request).url).pathname==='/api/devices/android-1/apps') {
     appRequests+=1;
     return jsonResponse({apps:[{app_id:'com.example.app',name:appRequests===1 ? 'com.example.app' : '示例商城'}],names_loading:appRequests===1,user_id:0});
   }
   return respond(input);
 });
 render(<DashboardPage/>,{wrapper});
 for (let step=0;step<4;step++) await act(()=>vi.advanceTimersByTimeAsync(20));
 fireEvent.click(screen.getByRole('button',{name:'请选择应用'}));
 const pendingApp = screen.getByRole('option',{name:/com.example.app/});
 expect(pendingApp).toHaveTextContent('正在读取应用名');
 expect(pendingApp).toBeEnabled();
 fireEvent.click(pendingApp);
 fireEvent.click(screen.getByRole('checkbox',{name:'网络'}));
 await act(()=>vi.advanceTimersByTimeAsync(1500));
 expect(screen.getByRole('button',{name:'示例商城'})).toBeVisible();
 expect(screen.getByRole('checkbox',{name:'网络'})).not.toBeChecked();
 expect(screen.getByRole('button',{name:'开始采集'})).toBeEnabled();
 fireEvent.click(screen.getByRole('button',{name:'示例商城'}));
 expect(screen.getByRole('option',{name:'示例商城 com.example.app'})).toBeVisible();
});

it('does not resume app lookups when a device refresh finishes after capture starts', async () => {
 const fetchMock=mockDashboardApi({devices:[{device_id:'android-1',platform:'android',name:'Android A',os_version:'16'}]});
 render(<DashboardPage/>,{wrapper});
 await screen.findByRole('button',{name:/Android A.*Android 16/});
 await selectApp();
 const respond=fetchMock.getMockImplementation()!;
 let finishDiscovery!: () => void;
 const pendingDiscovery=new Promise<void>(resolve=>{finishDiscovery=resolve;});
 fetchMock.mockImplementation(async input=>{
   if(new URL((input as Request).url).pathname==='/api/devices') await pendingDiscovery;
   return respond(input);
 });
 fireEvent.click(screen.getByRole('button',{name:'刷新设备 ↻'}));
 fireEvent.click(screen.getByRole('button',{name:'开始采集'}));
 await screen.findByRole('button',{name:'停止采集'});
 const appRequests=()=>fetchMock.mock.calls.filter(([input])=>new URL((input as Request).url).pathname.endsWith('/apps')).length;
 const before=appRequests();
 await act(async()=>{
   finishDiscovery();
   await new Promise(resolve=>window.setTimeout(resolve,30));
 });
 expect(appRequests()).toBe(before);
});
