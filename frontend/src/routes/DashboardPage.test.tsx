import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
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
  return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>;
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
  devices = [],
  apps = [],
  sessionDetail = sessionDetailFixture,
}: {
  devices?: Array<Record<string, unknown>>;
  apps?: Array<Record<string, unknown>>;
  sessionDetail?: typeof sessionDetailFixture;
} = {}) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const request = input instanceof Request ? input : new Request(input);
      const url = new URL(request.url);
      if (url.pathname === "/api/bootstrap") {
        return jsonResponse({
          app_name: "Canary",
          role: "standalone",
          node_id: "local",
          node_name: "Local node",
          adapter_mode: "mock",
          tunneld_running: false,
          collection_enabled: true,
          show_nodes: true,
          default_metrics: ["cpu", "memory", "battery"],
          session_heartbeat_interval_sec: 15,
        });
      }
      if (url.pathname === "/api/sessions") {
        if (request.method === "POST") {
          return jsonResponse({ ...sessionDetailFixture.session, id: "session-created", status: "running" });
        }
        return jsonResponse([sessionDetailFixture.session]);
      }
      if (url.pathname === "/api/sessions/session-created") {
        return jsonResponse({
          ...sessionDetail,
          live: true,
          session: { ...sessionDetail.session, id: "session-created", status: "running" },
        });
      }
      if (url.pathname === "/api/devices" || url.pathname === "/api/nodes") {
        return jsonResponse(url.pathname === "/api/devices" ? devices : []);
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
  vi.restoreAllMocks();
  MockWebSocket.instances = [];
});

describe("DashboardPage", () => {
  it("renders the original core headings and controls", async () => {
    mockDashboardApi();

    render(<DashboardPage />, { wrapper });

    expect(await screen.findByText("设备与会话")).toBeInTheDocument();
    expect(screen.getByText("采集报告")).toBeInTheDocument();
    expect(screen.getByText("会话对比")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "开始采集" })).toBeInTheDocument();
    expect(screen.getByText("点击左侧采集报告后，这里会显示指标曲线")).toBeInTheDocument();
  });

  it("shows validation when starting without a device", async () => {
    mockDashboardApi();

    render(<DashboardPage />, { wrapper });
    fireEvent.click(await screen.findByRole("button", { name: "开始采集" }));

    expect(await screen.findByText("请先选择设备")).toBeInTheDocument();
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

    expect((await screen.findAllByText("Mock iPhone")).length).toBeGreaterThan(0);
    fireEvent.change(screen.getByPlaceholderText("例如：5.7版本"), { target: { value: "E2E Mock Session" } });
    fireEvent.click(screen.getByRole("button", { name: "开始采集" }));

    await screen.findByRole("button", { name: "停止" });
    expect(await screen.findByText("指标曲线")).toBeInTheDocument();
    const postCall = fetchMock.mock.calls.find((call) => {
      const request = call[0] instanceof Request ? call[0] : new Request(call[0] as RequestInfo);
      return request.method === "POST" && new URL(request.url).pathname === "/api/sessions";
    });
    expect(postCall).toBeTruthy();
  });

  it("shows the original compare prompt when either side is missing", async () => {
    mockDashboardApi();

    render(<DashboardPage />, { wrapper });
    fireEvent.click(await screen.findByRole("button", { name: "会话对比" }));
    fireEvent.click(screen.getByRole("button", { name: "对比" }));

    expect(await screen.findByText("请选择两个已结束会话")).toBeInTheDocument();
  });
});
