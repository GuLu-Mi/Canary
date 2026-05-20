import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import ReportsPage from "./ReportsPage";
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

function mockReportsApi() {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const request = input instanceof Request ? input : new Request(input);
    const url = new URL(request.url);
    if (url.pathname === "/api/reports/sessions") {
      return jsonResponse([sessionDetailFixture.session]);
    }
    if (url.pathname === "/api/sessions/session-1" && request.method === "DELETE") {
      return jsonResponse({ id: "session-1", deleted: true });
    }
    return jsonResponse({});
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("ReportsPage", () => {
  it("renders report cards and count", async () => {
    const fetchMock = mockReportsApi();

    render(<ReportsPage />, { wrapper });

    expect(await screen.findByText("全部采集报告")).toBeInTheDocument();
    expect(await screen.findByText(/共 1 条/)).toBeInTheDocument();
    expect(screen.getByText("查看详情")).toBeInTheDocument();
    expect(screen.getByText("删除")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(expect.objectContaining({ url: "http://localhost:3000/api/reports/sessions" }));
  });

  it("opens delete confirmation", async () => {
    mockReportsApi();

    render(<ReportsPage />, { wrapper });
    fireEvent.click(await screen.findByRole("button", { name: "删除" }));

    expect(await screen.findByText("确认删除报告？")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "确定" })).toBeInTheDocument();
  });
});
