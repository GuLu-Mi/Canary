import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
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
      <ThemeProvider>{children}</ThemeProvider>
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
  adapterMode = "mock",
  tunneldRunning = () => false,
  startError = "",
  devices = [],
  bootstrapError = false,
  detailError = false,
  apps = [],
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
          "sudo /test/Canary/.venv/bin/python -m pymobiledevice3 remote tunneld",
        default_metrics: ["cpu", "memory", "battery"],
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
      return jsonResponse(devices);
    }
    if (url.pathname.includes("/apps")) {
      return jsonResponse(apps);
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

describe("DashboardPage", () => {
  it("refreshes temperature availability while frequent websocket samples keep arriving", async () => {
    vi.useFakeTimers();
    window.history.replaceState(null, "", "/?session=session-1");
    const serverDetail = structuredClone(sessionDetailFixture);
    serverDetail.live = true;
    serverDetail.session.status = "running";
    serverDetail.session.ended_at = null;
    serverDetail.metrics.battery_temp_c = [];
    serverDetail.metric_states = {
      battery_temp_c: {
        state: "waiting",
        stream_name: "battery",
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
      target: { value: "battery_temp_c" },
    });
    expect(screen.getByText("等待数据")).toBeVisible();
    serverDetail.metric_states.battery_temp_c = {
      ...serverDetail.metric_states.battery_temp_c,
      state: "unavailable",
      message: "当前设备未提供实时电池温度，无法采集此指标。",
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
              unit: "%",
            }),
          }),
        );
        await vi.advanceTimersByTimeAsync(500);
      });
    }
    expect(
      screen.getByText("当前设备未提供实时电池温度，无法采集此指标。"),
    ).toBeVisible();
    expect(screen.queryByText("等待数据")).not.toBeInTheDocument();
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
      screen.getByText("高级设置 · 告警阈值").closest("details"),
    ).not.toHaveAttribute("open");
  });

  it("disables capture until a device is available", async () => {
    mockDashboardApi();
    render(<DashboardPage />, { wrapper });
    expect(
      await screen.findByRole("button", { name: "开始采集" }),
    ).toBeDisabled();
    expect(screen.getByText("连接 iPhone 后刷新设备")).toBeInTheDocument();
  });

  it("starts a session with the selected device and renders live detail controls", async () => {
    const fetchMock = mockDashboardApi({
      devices: [
        {
          udid: "mock-device-1",
          name: "Mock iPhone",
          product_type: "iPhone",
          product_version: "17.5",
          connection_type: "USB",
        },
      ],
      apps: [{ bundle_id: "com.example.app", name: "Example App" }],
    });

    render(<DashboardPage />, { wrapper });

    expect((await screen.findAllByText("Mock iPhone")).length).toBeGreaterThan(
      0,
    );
    fireEvent.change(screen.getByPlaceholderText("例如：5.7版本"), {
      target: { value: "E2E Mock Session" },
    });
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
        { udid: "iphone-1", name: "My iPhone", product_version: "17.5" },
      ],
    });
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    render(<DashboardPage />, { wrapper });
    const command =
      "sudo /test/Canary/.venv/bin/python -m pymobiledevice3 remote tunneld";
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
    expect(screen.getByRole("button", { name: "开始采集" })).toBeEnabled();
  });

  it("keeps a failed start in the form so instructions remain readable and retryable", async () => {
    mockDashboardApi({
      devices: [{ udid: "mock-device-1", name: "Mock iPhone" }],
      startError: "请先启用设备开发者模式，再重试采集",
    });
    render(<DashboardPage />, { wrapper });
    await screen.findByRole("button", { name: "Mock iPhone" });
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
    fireEvent.click(screen.getByRole("button", { name: "创建采集任务" }));
    expect(await screen.findByPlaceholderText("例如：5.7版本")).toBeVisible();
    expect(screen.queryByText("性能轨道")).not.toBeInTheDocument();
  });

  it("keeps a stop control if the initial detail request fails after creation", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    mockDashboardApi({
      devices: [{ udid: "mock-device-1", name: "Mock iPhone" }],
      detailError: true,
    });
    render(<DashboardPage />, { wrapper });
    await screen.findByRole("button", { name: "Mock iPhone" });
    fireEvent.click(screen.getByRole("button", { name: "开始采集" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "detail unavailable",
    );
    expect(screen.getByRole("button", { name: "停止采集" })).toBeEnabled();
  });
});
