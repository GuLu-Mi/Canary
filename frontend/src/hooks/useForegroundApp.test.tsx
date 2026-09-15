import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useForegroundApp } from "./useForegroundApp";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });

const app = { app_id: "com.example.app", name: "com.example.app", name_source: "package_fallback", user_id: 0, uid: 10001 };
const detected = () => new Response(JSON.stringify({ device_id: "android-1", status: "detected", app, checked_at: "now" }));

it("selects immediately, then updates only the matching application name", async () => {
  let finishName!: (response: Response) => void;
  vi.stubGlobal("fetch", async (request: Request) => request.url.endsWith("/foreground-app")
    ? detected() : new Promise<Response>(resolve => { finishName = resolve; }));
  let selected = "";
  const { result } = renderHook(() => useForegroundApp("android-1", true, app => { selected = app.app_id; }));
  await act(async () => result.current.detect());
  expect(selected).toBe("com.example.app");
  expect(result.current.isPending).toBe(false);
  expect(result.current.app?.name).toBe("com.example.app");
  await act(async () => finishName(new Response(JSON.stringify({ app: { ...app, name: "示例应用", name_source: "apk" }, state: "ready" }))));
  await waitFor(() => expect(result.current.app?.name).toBe("示例应用"));
});

it("keeps the detected option across leaving and returning to the form", async () => {
  vi.stubGlobal("fetch", async () => new Response(JSON.stringify({ device_id: "android-1", status: "detected", app: { ...app, name: "应用", name_source: "apk" }, checked_at: "now" })));
  const { result, rerender } = renderHook(({ active }) => useForegroundApp("android-1", active, () => {}), { initialProps: { active: true } });
  await act(async () => result.current.detect());
  rerender({ active: false });
  rerender({ active: true });
  expect(result.current.app?.app_id).toBe("com.example.app");
  expect(result.current.feedback).toBeNull();
});

it("does not apply late metadata after the user cancels detection", async () => {
  let finishName!: (response: Response) => void;
  vi.stubGlobal("fetch", async (request: Request) => request.url.endsWith("/foreground-app")
    ? detected() : new Promise<Response>(resolve => { finishName = resolve; }));
  const { result } = renderHook(() => useForegroundApp("android-1", true, () => {}));
  await act(async () => result.current.detect());
  act(() => result.current.cancel());
  await act(async () => finishName(new Response(JSON.stringify({ app: { ...app, name: "过期名称" }, state: "ready" }))));
  expect(result.current.app?.name).toBe("com.example.app");
  expect(result.current.feedback).toBeNull();
});
