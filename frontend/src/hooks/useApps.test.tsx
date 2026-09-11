import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { useApps } from "./useApps";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("keeps the app list usable while names load, then stops polling once labels arrive", async () => {
  vi.useFakeTimers();
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  let requests = 0;
  vi.stubGlobal("fetch", vi.fn(async (input: Request) => {
    expect(new URL(input.url).pathname).toBe("/api/devices/android-1/apps");
    requests += 1;
    return new Response(JSON.stringify({
      apps: [{ app_id: "com.example.shop", name: requests === 1 ? "com.example.shop" : "示例商城" }],
      names_loading: requests === 1,
      user_id: 0,
    }), { headers: { "Content-Type": "application/json" } });
  }));
  const { result } = renderHook(() => useApps("android-1"), { wrapper });
  await act(() => vi.advanceTimersByTimeAsync(20));
  expect(result.current.isLoading).toBe(false);
  expect(result.current.data?.apps[0].app_id).toBe("com.example.shop");
  await act(() => vi.advanceTimersByTimeAsync(1500));
  expect(result.current.data?.apps[0].name).toBe("示例商城");
  expect(requests).toBe(2);
  await act(() => vi.advanceTimersByTimeAsync(4000));
  expect(requests).toBe(2);
});

it("stops app-name requests when the creation form becomes inactive", async () => {
  vi.useFakeTimers();
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  const fetchMock = vi.fn(async () => new Response(JSON.stringify({
    apps: [{ app_id: "com.example.shop", name: "com.example.shop" }], names_loading: true,
  }), { headers: { "Content-Type": "application/json" } }));
  vi.stubGlobal("fetch", fetchMock);
  const { rerender } = renderHook(({ active }) => useApps("android-1", active), {
    wrapper, initialProps: { active: true },
  });
  await act(() => vi.advanceTimersByTimeAsync(20));
  expect(fetchMock).toHaveBeenCalledTimes(1);
  rerender({ active: false });
  await act(() => vi.advanceTimersByTimeAsync(5000));
  expect(fetchMock).toHaveBeenCalledTimes(1);
});
