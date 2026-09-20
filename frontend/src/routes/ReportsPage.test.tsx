import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ThemeProvider } from "../theme";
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
  return (
    <QueryClientProvider client={queryClient}>
      <MemoryRouter><ThemeProvider>{children}</ThemeProvider></MemoryRouter>
    </QueryClientProvider>
  );
}

function jsonResponse(data: unknown): Response {
  return new Response(JSON.stringify(data), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

function mockReportsApi(failDelete = false) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const request = input instanceof Request ? input : new Request(input);
    const url = new URL(request.url);
    if (url.pathname === "/api/reports/sessions") {
      return jsonResponse([sessionDetailFixture.session]);
    }
    if (
      url.pathname === "/api/sessions/session-1" &&
      request.method === "DELETE"
    ) {
      if (failDelete)
        return new Response(JSON.stringify({ detail: "删除失败，请重试" }), {
          status: 503,
        });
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

    expect(await screen.findByText("会话档案")).toBeInTheDocument();
    expect(await screen.findByText(/共 1 条/)).toBeInTheDocument();
    expect(screen.getByText("抖音")).toBeInTheDocument();
    expect(screen.getByText(/测试 iPhone/)).toBeInTheDocument();
    expect(
      screen.queryByText(sessionDetailFixture.session.app_id!),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText(sessionDetailFixture.session.device_id),
    ).not.toBeInTheDocument();
    expect(screen.getByText("查看详情")).toHaveAttribute(
      "href",
      "/?session=session-1",
    );
    expect(
      screen.queryByRole("link", { name: "独立报告" }),
    ).not.toBeInTheDocument();
    expect(screen.getByText("删除")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      expect.objectContaining({
        url: "http://localhost:3000/api/reports/sessions",
      }),
    );
  });

  it("opens delete confirmation", async () => {
    mockReportsApi();

    render(<ReportsPage />, { wrapper });
    fireEvent.click(await screen.findByRole("button", { name: "删除" }));

    expect(await screen.findByText("确认删除报告？")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "确定" })).toBeInTheDocument();
  });
  it("keeps a failed delete visible and retryable in the dialog", async () => {
    mockReportsApi(true);
    render(<ReportsPage />, { wrapper });
    fireEvent.click(await screen.findByRole("button", { name: "删除" }));
    fireEvent.click(screen.getByRole("button", { name: "确定" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "删除失败，请重试",
    );
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "确定" })).toBeEnabled();
  });
});
