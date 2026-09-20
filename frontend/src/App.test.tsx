import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { BrowserRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { ThemeProvider } from "./theme";
import App from "./App";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

it("switches between capture and the archive without reinitializing the connection", async () => {
  const requests: string[] = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    const path = new URL(request.url).pathname;
    requests.push(path);
    const data = path === "/api/bootstrap"
      ? { app_name: "Canary", adapter_mode: "pymobiledevice3", tunneld_running: true }
      : path === "/api/devices" ? { devices: [], providers: [] } : [];
    return new Response(JSON.stringify(data), { headers: { "Content-Type": "application/json" } });
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><BrowserRouter><ThemeProvider><App /></ThemeProvider></BrowserRouter></QueryClientProvider>);
  await waitFor(() => expect(screen.getByRole("button", { name: "刷新设备 ↻" })).toBeEnabled());
  fireEvent.click(screen.getByRole("link", { name: "会话档案" }));
  expect(await screen.findByRole("heading", { name: "会话档案" })).toBeVisible();
  fireEvent.click(screen.getByRole("link", { name: "创建采集任务" }));
  expect(await screen.findByRole("heading", { name: "创建采集任务" })).toBeVisible();
  await waitFor(() => expect(screen.getByRole("button", { name: "刷新设备 ↻" })).toBeEnabled());
  expect(requests.filter(path => path === "/api/bootstrap")).toHaveLength(1);
  expect(requests.filter(path => path === "/api/devices")).toHaveLength(1);
  cleanup();
  client.clear();
});
