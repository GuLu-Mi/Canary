import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useCollectionLock } from "./useCollectionLock";
import { useLiveSession } from "./useLiveSession";
import { usePageExitStop } from "./usePageExitStop";
import { useReportSessions } from "./useReportSessions";
import { useSessionHeartbeat } from "./useSessionHeartbeat";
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

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((promiseResolve, promiseReject) => {
    resolve = promiseResolve;
    reject = promiseReject;
  });
  return { promise, resolve, reject };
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
  }

  close() {
    this.onclose?.();
  }
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.sessionStorage.clear();
  MockWebSocket.instances = [];
});

describe("session data hooks", () => {
  it("fetches all report sessions from the reports endpoint", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const request = input instanceof Request ? input : new Request(input);
      expect(request.url).toBe("http://localhost:3000/api/reports/sessions");
      return jsonResponse([sessionDetailFixture.session]);
    });
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useReportSessions(), { wrapper });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data?.[0].id).toBe("session-1");
  });
});

describe("useSessionHeartbeat", () => {
  it("sends an immediate heartbeat for live running session detail", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const request = input instanceof Request ? input : new Request(input);
      expect(request.url).toBe("http://localhost:3000/api/sessions/session-1/heartbeat");
      return jsonResponse({ id: "session-1", status: "running", live: true });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderHook(() =>
      useSessionHeartbeat(
        { ...sessionDetailFixture, live: true, session: { ...sessionDetailFixture.session, status: "running" } },
        "session",
        null,
        1,
      ),
    );

    await waitFor(() => expect(fetchMock).toHaveBeenCalledOnce());
  });

  it("does not restart heartbeat when equivalent detail objects rerender", async () => {
    const fetchMock = vi.fn(async () => jsonResponse({ id: "session-1", status: "running", live: true }));
    vi.stubGlobal("fetch", fetchMock);

    const detail = {
      ...sessionDetailFixture,
      live: true,
      session: { ...sessionDetailFixture.session, status: "running" },
    };
    const { rerender } = renderHook(
      ({ nextDetail }) => useSessionHeartbeat(nextDetail, "session", null, 1),
      { initialProps: { nextDetail: detail } },
    );

    await waitFor(() => expect(fetchMock).toHaveBeenCalledOnce());

    rerender({
      nextDetail: {
        ...detail,
        summary: { ...detail.summary },
      },
    });
    await new Promise((resolve) => window.setTimeout(resolve, 0));

    expect(fetchMock).toHaveBeenCalledOnce();
  });
});

describe("useLiveSession", () => {
  it("opens the websocket only after the initial detail loads", async () => {
    const initialDetail = {
      ...sessionDetailFixture,
      live: true,
      session: { ...sessionDetailFixture.session, id: "session-1", status: "running" },
    };
    const initialRequest = deferred<Response>();
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const request = input instanceof Request ? input : new Request(input);
      expect(request.url).toBe("http://localhost:3000/api/sessions/session-1");
      return initialRequest.promise;
    });
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal("WebSocket", MockWebSocket);

    const { result } = renderHook(() => useLiveSession("session-1"));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledOnce());
    expect(MockWebSocket.instances).toHaveLength(0);

    initialRequest.resolve(jsonResponse(initialDetail));

    await waitFor(() => expect(result.current.detail?.session.id).toBe("session-1"));
    expect(MockWebSocket.instances).toHaveLength(1);
    expect(MockWebSocket.instances[0].url).toBe("ws://localhost:3000/ws/sessions/session-1");
  });
});

describe("useCollectionLock", () => {
  it("suppresses direct clicks on locked targets", () => {
    const blocked = vi.fn();
    const clicked = vi.fn();

    function LockedButton() {
      useCollectionLock(true, blocked);
      return (
        <button type="button" data-collection-locked="true" onClick={clicked}>
          Locked control
        </button>
      );
    }

    const { getByText } = render(<LockedButton />);

    fireEvent.click(getByText("Locked control"));

    expect(clicked).not.toHaveBeenCalled();
    expect(blocked).not.toHaveBeenCalled();
  });
});

describe("usePageExitStop", () => {
  it("sends one stop beacon per live session on page exit", () => {
    const sendBeacon = vi.fn(() => true);
    Object.defineProperty(window.navigator, "sendBeacon", {
      configurable: true,
      value: sendBeacon,
    });

    renderHook(() =>
      usePageExitStop(
        { ...sessionDetailFixture, live: true, session: { ...sessionDetailFixture.session, status: "running" } },
        "session",
        null,
      ),
    );

    window.dispatchEvent(new Event("pagehide"));
    window.dispatchEvent(new Event("beforeunload"));

    expect(sendBeacon).toHaveBeenCalledOnce();
    expect(sendBeacon).toHaveBeenCalledWith("/api/sessions/session-1/stop", "");
  });
});
