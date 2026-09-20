import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { useBootstrap } from "./useBootstrap";
import { useDevices } from "./useDevices";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function setup() {
  const requests: URL[] = [];
  vi.stubGlobal("fetch", vi.fn(async (request: Request) => {
    const url = new URL(request.url);
    requests.push(url);
    return new Response(JSON.stringify(url.pathname === "/api/devices"
      ? { devices: [], providers: [] }
      : { app_name: "Canary", adapter_mode: "pymobiledevice3", tunneld_running: true }), {
      headers: { "Content-Type": "application/json" },
    });
  }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  const mount = () => renderHook(() => {
    const bootstrap = useBootstrap();
    const devices = useDevices(bootstrap.isSuccess);
    return { bootstrap, devices };
  }, { wrapper });
  const calls = (path: string) => requests.filter(url => url.pathname === path);
  return { mount, calls, client };
}

it("reuses recent connection and device results when returning to capture", async () => {
  const { mount, calls, client } = setup();
  const first = mount();
  await waitFor(() => expect(first.result.current.devices.isSuccess).toBe(true));
  first.unmount();
  const second = mount();
  expect(second.result.current.devices.isSuccess).toBe(true);
  await act(async () => {});
  expect(calls("/api/bootstrap")).toHaveLength(1);
  expect(calls("/api/devices")).toHaveLength(1);
  second.unmount();
  client.clear();
});

it("manual refresh still rescans devices while cached results are fresh", async () => {
  const { mount, calls, client } = setup();
  const view = mount();
  await waitFor(() => expect(view.result.current.devices.isSuccess).toBe(true));
  await act(async () => {
    await Promise.all([view.result.current.bootstrap.refetch(), view.result.current.devices.refetch()]);
  });
  expect(calls("/api/bootstrap")).toHaveLength(2);
  expect(calls("/api/devices")).toHaveLength(2);
  expect(calls("/api/devices")[1].searchParams.get("refresh")).toBe("true");
  view.unmount();
  client.clear();
});

it("refreshes expired results in the background when returning to capture", async () => {
  const { mount, calls, client } = setup();
  const now = Date.now();
  vi.spyOn(Date, "now").mockReturnValue(now);
  const first = mount();
  await waitFor(() => expect(first.result.current.devices.isSuccess).toBe(true));
  first.unmount();
  vi.mocked(Date.now).mockReturnValue(now + 6000);
  const second = mount();
  expect(second.result.current.devices.isSuccess).toBe(true);
  await waitFor(() => {
    expect(calls("/api/bootstrap")).toHaveLength(2);
    expect(calls("/api/devices")).toHaveLength(2);
  });
  second.unmount();
  client.clear();
});
