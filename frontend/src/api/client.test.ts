import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiClient, assertOk, getApiToken, wsUrl } from "./client";
import { reportUrl } from "../lib/report-url";

describe("api token handling", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    window.history.replaceState(null, "", "/?token=abc123");
  });

  it("reads token from the URL and caches it", () => {
    expect(getApiToken()).toBe("abc123");
    expect(window.sessionStorage.getItem("canary_api_token")).toBe("abc123");
  });

  it("prefers the cached token over the URL token", () => {
    window.sessionStorage.setItem("canary_api_token", "cached-token");
    window.history.replaceState(null, "", "/?token=url-token");

    expect(getApiToken()).toBe("cached-token");
  });

  it("adds the cached token to websocket URLs", () => {
    window.sessionStorage.setItem("canary_api_token", "secret token");
    window.history.replaceState(null, "", "/");

    expect(wsUrl("/ws/sessions/session-1")).toBe("ws://localhost:3000/ws/sessions/session-1?token=secret%20token");
  });

  it("adds the cached token to API requests", async () => {
    window.sessionStorage.setItem("canary_api_token", "cached-token");
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const request = input instanceof Request ? input : new Request(input);
      expect(request.headers.get("Authorization")).toBe("Bearer cached-token");
      return new Response(
        JSON.stringify({
          ok: true,
          role: "standalone",
          node_id: "node-1",
          adapter_mode: "mock",
          tunneld_running: true,
          collection_enabled: true,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });
    vi.stubGlobal("fetch", fetchMock);

    const result = await apiClient.GET("/api/health");

    expect(result.response.status).toBe(200);
    expect(fetchMock).toHaveBeenCalledOnce();
  });
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("assertOk", () => {
  it("returns response data when the response is successful", async () => {
    await expect(
      assertOk({
        data: { ok: true },
        response: new Response("{}", { status: 200 }),
      }),
    ).resolves.toEqual({ ok: true });
  });

  it("uses API detail text when a response fails", async () => {
    await expect(
      assertOk({
        error: { detail: "bad token" },
        response: new Response("{}", { status: 401 }),
      }),
    ).rejects.toThrow("bad token");
  });
});

describe("reportUrl", () => {
  it("builds encoded report detail paths", () => {
    expect(reportUrl("session 1")).toContain("/reports/session%201");
  });
});
