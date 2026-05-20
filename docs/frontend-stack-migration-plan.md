# Frontend Stack Migration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the current Jinja plus static JavaScript/CSS web console with a React + TypeScript + Vite frontend while preserving the existing UI, routes, API behavior, WebSocket logic, reports, and one-command runtime.

**Architecture:** Keep FastAPI as the only runtime server for users. Add a separate `frontend/` Vite app for development, build it into `src/canary/web`, and let FastAPI serve the compiled SPA from the Python package. Keep Python-generated self-contained session reports at `/reports/{session_id}`.

**Tech Stack:** FastAPI, Python 3.11, React, TypeScript, Vite, React Router, TanStack Query, openapi-typescript, Vitest, Playwright, existing CSS class names, existing SVG chart rendering logic ported to React.

---

## Scope

This migration changes the frontend technology stack only. It must not change data collection, adapters, database schema, metric names, report generation, session lifecycle, authentication semantics, or the visible product behavior.

The user-facing runtime remains:

```bash
canary --profile standalone
```

The development runtime becomes:

```bash
PYTHONPATH=src CANARY_MOCK=1 CANARY_PORT=8000 python3 -m canary.app --profile standalone
npm --prefix frontend run dev
```

The production build path becomes:

```bash
npm --prefix frontend run build
PYTHONPATH=src CANARY_MOCK=1 python3 -m canary.app --profile standalone
```

## Current Behavior To Preserve

- `/` shows the same dashboard layout, text, controls, tabs, cards, detail panel, chart area, alert list, log console, and compare UI that currently live in `src/canary/templates/index.html`.
- `/reports` shows the same all-reports list, count, empty state, card click behavior, delete modal, keyboard behavior, and delete API call that currently live in `src/canary/templates/reports_list.html`.
- `/reports` must continue listing every stored session, not only the dashboard's recent 100-session slice.
- `/reports/{session_id}` keeps returning a self-contained HTML report rendered by Python from `src/canary/templates/report.html`.
- `/api/*` endpoints keep their current payload shapes unless a response model only documents an already-existing shape.
- `/ws/sessions/{session_id}` keeps the same message handling semantics:
  - `snapshot` replaces detail unless the page is frozen.
  - `session.event` always updates session state.
  - `pid-changed` updates `session.pid`.
  - `pid-lost` clears `session.pid`.
  - terminal `finished` and `error` states close the socket, clear stopping state, unlock controls, fetch final detail, and refresh sessions.
  - while frozen, `metric.sample`, `log.event`, and `alert.event` are ignored.
- API token handling remains compatible:
  - token can come from `sessionStorage.canary_api_token`;
  - token can come from `?token=...` and then be cached;
  - HTTP API calls send `Authorization: Bearer <token>`;
  - WebSocket URLs append `?token=<token>`;
  - `/`, `/reports`, `/reports/{session_id}`, static assets, `/api/health`, and bootstrap config remain loadable as HTML/app shell routes.
- Collection lock behavior remains the same:
  - lock controls during queued/starting/running sessions;
  - show `先停止采集再继续操作` on blocked pointer or keyboard interaction;
  - allow the stop button to remain available.
- Report generation and distributed report upload keep using `ReportRenderer` and `SharedSessionUploadRequest`.

## Target File Layout

```text
/Users/mty/canary/
  frontend/
    index.html
    package.json
    tsconfig.json
    tsconfig.node.json
    vite.config.ts
    vitest.config.ts
    playwright.config.ts
    .env.development
    src/
      main.tsx
      App.tsx
      routes/
        DashboardPage.tsx
        ReportsPage.tsx
      api/
        client.ts
        openapi.json
        schema.ts
      components/
        AppShell.tsx
        HeroHeader.tsx
        DeviceCards.tsx
        SearchSelect.tsx
        DevicePicker.tsx
        BundlePicker.tsx
        SessionForm.tsx
        HomeTabs.tsx
        SessionList.tsx
        DetailPanel.tsx
        SummaryGrid.tsx
        MetricChartGrid.tsx
        MetricChart.tsx
        AlertsPanel.tsx
        LogsPanel.tsx
        ComparePanel.tsx
        ReportsList.tsx
        DeleteReportDialog.tsx
        ToastHost.tsx
      hooks/
        useBootstrap.ts
        useDevices.ts
        useNodes.ts
        useSessions.ts
        useReportSessions.ts
        useApps.ts
        useLiveSession.ts
        useSessionHeartbeat.ts
        usePageExitStop.ts
        useCollectionLock.ts
      lib/
        chart.ts
        compare.ts
        format.ts
        metrics.ts
        report-url.ts
        session-detail.ts
        status.ts
        validation.ts
      styles/
        app.css
      test/
        fixtures.ts
        setup.ts
  scripts/
    export_openapi.py
  src/canary/
    app.py
    schemas.py
    templates/
      report.html
    web/
      index.html
      assets/
  tests/
    test_api.py
    test_api_auth.py
    test_frontend_static.py
```

## Backend Design

FastAPI should stop rendering `index.html` and `reports_list.html` with Jinja. Those two pages move to React routes. FastAPI should keep Jinja only for `report.html`, because offline report HTML is intentionally self-contained and is also used by the distributed report upload flow.

Add a bootstrap endpoint that returns the same data currently injected as `window.__APP_STATE__`. This avoids template coupling while keeping the same runtime values.

```python
@app.get("/api/bootstrap", response_model=DashboardState)
async def bootstrap(request: Request) -> DashboardState:
    rt_instance = rt(request)
    tunneld_running = await rt_instance.sessions.tunneld_running() if app_settings.collection_enabled else False
    return DashboardState(
        app_name=app_settings.app_name,
        role=app_settings.role,
        node_id=app_settings.node_id,
        node_name=app_settings.node_name,
        adapter_mode=rt_instance.adapter.mode,
        tunneld_running=tunneld_running,
        collection_enabled=app_settings.collection_enabled,
        show_nodes=app_settings.show_nodes,
        default_metrics=list(app_settings.default_metrics),
        session_heartbeat_interval_sec=app_settings.session_heartbeat_interval_sec,
    )
```

Add a reports-list data endpoint so the React `/reports` route can keep the old server-rendered behavior of listing all sessions.

```python
@app.get("/api/reports/sessions", response_model=list[SessionSummary])
async def list_report_sessions(request: Request):
    runtime = rt(request)
    return runtime.sessions.list_sessions(limit=None)
```

Serve the compiled SPA from `src/canary/web`. Keep `/reports/{session_id}` before the SPA fallback so report HTML still wins for report detail URLs.

```python
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

web_dir = Path(__file__).resolve().parent / "web"
web_assets_dir = web_dir / "assets"
web_index = web_dir / "index.html"

if web_assets_dir.exists():
    app.mount("/assets", StaticFiles(directory=str(web_assets_dir)), name="assets")

def spa_index_response() -> HTMLResponse | FileResponse:
    if web_index.exists():
        return FileResponse(str(web_index))
    return HTMLResponse(
        "<!doctype html><title>Canary</title><h1>Frontend assets are missing</h1>"
        "<p>Run npm --prefix frontend run build before starting the packaged app.</p>",
        status_code=503,
    )

@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def index_page():
    return spa_index_response()

@app.get("/reports", response_class=HTMLResponse, include_in_schema=False)
async def reports_page():
    return spa_index_response()

@app.get("/{full_path:path}", response_class=HTMLResponse, include_in_schema=False)
async def spa_fallback(full_path: str):
    if full_path.startswith(("api/", "ws/", "assets/", "static/")):
        raise HTTPException(status_code=404, detail="not found")
    return spa_index_response()
```

Update auth skips to include compiled assets and bootstrap:

```python
_API_TOKEN_SKIP_PREFIXES = ("/assets", "/static", "/docs", "/openapi.json")
_API_TOKEN_SKIP_PATHS = {"/", "/api/health", "/api/bootstrap"}

if path in _API_TOKEN_SKIP_PATHS or path.startswith(("/reports",)):
    return await call_next(request)
```

Add package data so the wheel includes the SPA and `report.html`:

```toml
[tool.setuptools.package-data]
canary = [
  "templates/*.html",
  "web/index.html",
  "web/assets/*",
]
```

## Frontend Design

Use React components with the current CSS class names. The first pass should port `src/canary/static/style.css` into `frontend/src/styles/app.css` with minimal edits. This keeps visual parity and reduces migration risk.

Use React Router routes:

```tsx
<Routes>
  <Route path="/" element={<DashboardPage />} />
  <Route path="/reports" element={<ReportsPage />} />
</Routes>
```

Use TanStack Query for server state:

- `useBootstrap` fetches `/api/bootstrap`.
- `useDevices` fetches `/api/devices`.
- `useApps(udid)` fetches `/api/devices/{udid}/apps`.
- `useSessions(limit)` fetches `/api/sessions`.
- `useReportSessions` fetches `/api/reports/sessions` for the all-reports page.
- `useNodes(enabled)` fetches `/api/nodes`.
- Mutations cover start session, stop session, heartbeat, delete session, start tunneld, and compare.

Use local React state for UI state that is not server state:

```ts
type DetailMode = "home" | "session" | "compare";

interface DashboardUiState {
  currentSessionId: string | null;
  detail: SessionDetail | null;
  compareDetail: CompareResult | null;
  detailMode: DetailMode;
  frozen: boolean;
  stopping: string | null;
  homeTab: "sessions" | "compare";
  collectionLocked: boolean;
}
```

Use a reducer for live session events so the old mutation-heavy logic becomes testable:

```ts
export function reduceSessionEvent(
  detail: SessionDetail,
  event: SessionSocketEvent,
  options: { maxMetricPoints: number },
): SessionDetail {
  if (event.type === "metric.sample") {
    const nextMetrics = { ...detail.metrics };
    const series = [...(nextMetrics[event.metric_name] ?? []), {
      ts: event.ts,
      value: event.value,
      unit: event.unit,
      payload: event.payload,
    }];
    nextMetrics[event.metric_name] =
      event.metric_name === "app_energy_impact"
        ? series
        : series.slice(-options.maxMetricPoints);
    return { ...detail, metrics: nextMetrics };
  }

  if (event.type === "log.event") {
    return {
      ...detail,
      logs: [...detail.logs, event].slice(-500),
    };
  }

  if (event.type === "alert.event") {
    return {
      ...detail,
      alerts: [...detail.alerts, event],
    };
  }

  return detail;
}
```

Keep chart rendering deterministic by porting the existing SVG chart math from `src/canary/static/modules/chart.js` into `frontend/src/lib/chart.ts`. The React component should render the same SVG structure instead of switching chart libraries during this migration.

## Implementation Tasks

### Task 0: Capture Baseline UI And Behavior

**Files:**
- Create: `docs/frontend-migration-baseline/README.md`
- Create: `docs/frontend-migration-baseline/dashboard-desktop.png`
- Create: `docs/frontend-migration-baseline/dashboard-mobile.png`
- Create: `docs/frontend-migration-baseline/reports-desktop.png`
- Create: `docs/frontend-migration-baseline/report-detail-desktop.png`

- [ ] Start the current Jinja/static implementation in mock mode before frontend migration edits:

```bash
PYTHONPATH=src CANARY_MOCK=1 CANARY_PORT=8000 python3 -m canary.app --profile standalone
```

- [ ] Create one mock session through the current UI, wait until it has visible chart/log/report data, then capture baseline screenshots for:
  - `/` at 1440 x 1100;
  - `/` at 390 x 844;
  - `/reports` at 1440 x 1100;
  - `/reports/{created_session_id}` at 1440 x 1100.

- [ ] Write `docs/frontend-migration-baseline/README.md`:

```md
# Frontend Migration Baseline

Captured before replacing the Jinja/static frontend. These screenshots are the visual parity reference for the React/Vite migration. The migrated UI should keep the same layout, copy, colors, spacing, controls, chart SVG structure, empty states, report list behavior, and report detail behavior unless the implementation plan explicitly says otherwise.
```

- [ ] During final E2E verification, compare migrated screenshots against these baseline images before deleting legacy files.

Expected result: implementation reviewers have a concrete reference for "UI effect must remain consistent".

### Task 1: Add Frontend Project Skeleton

**Files:**
- Create: `frontend/package.json`
- Create: `frontend/index.html`
- Create: `frontend/tsconfig.json`
- Create: `frontend/tsconfig.node.json`
- Create: `frontend/vite.config.ts`
- Create: `frontend/vitest.config.ts`
- Create: `frontend/playwright.config.ts`
- Create: `frontend/.env.development`
- Create: `frontend/src/main.tsx`
- Create: `frontend/src/App.tsx`
- Create: `frontend/src/styles/app.css`
- Modify: `.gitignore`

- [ ] Create `frontend/package.json` with pinned project scripts:

```json
{
  "name": "canary-frontend",
  "version": "0.1.0",
  "private": true,
  "type": "module",
  "scripts": {
    "dev": "vite --host 127.0.0.1 --port 5173",
    "build": "tsc -b && vite build",
    "preview": "vite preview --host 127.0.0.1 --port 4173",
    "test": "vitest run",
    "test:watch": "vitest",
    "test:e2e": "playwright test",
    "generate:api": "PYTHONPATH=../src python3 ../scripts/export_openapi.py > src/api/openapi.json && openapi-typescript src/api/openapi.json -o src/api/schema.ts"
  },
  "dependencies": {
    "@tanstack/react-query": "^5.0.0",
    "openapi-fetch": "^0.14.0",
    "react": "^19.0.0",
    "react-dom": "^19.0.0",
    "react-router-dom": "^7.0.0"
  },
  "devDependencies": {
    "@playwright/test": "^1.45.0",
    "@testing-library/jest-dom": "^6.4.0",
    "@testing-library/react": "^16.0.0",
    "@types/node": "^22.0.0",
    "@types/react": "^19.0.0",
    "@types/react-dom": "^19.0.0",
    "@vitejs/plugin-react": "^4.3.0",
    "jsdom": "^24.1.0",
    "openapi-typescript": "^7.0.0",
    "typescript": "^5.5.0",
    "vite": "^5.4.0",
    "vitest": "^2.0.0"
  }
}
```

- [ ] Create `frontend/index.html`:

```html
<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Canary</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
```

- [ ] Configure Vite to build directly into the Python package:

```ts
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "../src/canary/web",
    emptyOutDir: true,
    sourcemap: true,
  },
  server: {
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
      "/ws": {
        target: "ws://127.0.0.1:8000",
        ws: true,
      },
    },
  },
});
```

- [ ] Add `frontend/.env.development`:

```dotenv
VITE_CANARY_REPORT_ORIGIN=http://127.0.0.1:8000
```

- [ ] Add `node_modules` and frontend test artifacts to `.gitignore`:

```gitignore
# Frontend
frontend/node_modules/
frontend/.vite/
frontend/test-results/
frontend/playwright-report/
```

- [ ] Copy the current CSS from `src/canary/static/style.css` into `frontend/src/styles/app.css` without changing class names.

- [ ] Add a minimal React entry:

```tsx
import React from "react";
import ReactDOM from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import "./styles/app.css";

const queryClient = new QueryClient();

ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </React.StrictMode>,
);
```

- [ ] Add `App.tsx` routes:

```tsx
import { Route, Routes } from "react-router-dom";
import DashboardPage from "./routes/DashboardPage";
import ReportsPage from "./routes/ReportsPage";

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<DashboardPage />} />
      <Route path="/reports" element={<ReportsPage />} />
    </Routes>
  );
}
```

- [ ] Run: `npm --prefix frontend install`

- [ ] Run: `npm --prefix frontend run build`

Expected result: Vite writes `src/canary/web/index.html` and hashed assets under `src/canary/web/assets/`.

### Task 2: Add OpenAPI Export And Type Generation

**Files:**
- Create: `scripts/export_openapi.py`
- Create: `frontend/src/api/openapi.json`
- Create: `frontend/src/api/schema.ts`
- Modify: `src/canary/schemas.py`
- Modify: `src/canary/app.py`

- [ ] Add response schemas in `src/canary/schemas.py`:

```python
class HealthResponse(BaseModel):
    ok: bool
    role: str
    node_id: str
    adapter_mode: str
    tunneld_running: bool
    collection_enabled: bool


class TunnelStartResponse(BaseModel):
    started: bool


class DeleteSessionResponse(BaseModel):
    id: str
    deleted: bool


class SessionIdResponse(BaseModel):
    id: str


class SessionHeartbeatResponse(BaseModel):
    id: str
    status: str
    live: bool


class CollectorOkResponse(BaseModel):
    ok: bool


class CollectorReportResponse(BaseModel):
    ok: bool
    session_id: str


class SessionDetailResponse(BaseModel):
    session: SessionSummary
    live: bool
    summary: dict[str, Any] = Field(default_factory=dict)
    metrics: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    logs: list[dict[str, Any]] = Field(default_factory=list)
    alerts: list[dict[str, Any]] = Field(default_factory=list)


class CompareSessionResponse(BaseModel):
    left: SessionSummary | None = None
    right: SessionSummary | None = None
    diff: dict[str, dict[str, float | None]] = Field(default_factory=dict)
```

- [ ] Add `response_model=` annotations to current routes without changing returned values:

```python
@app.get("/api/health", response_model=HealthResponse)
@app.get("/api/bootstrap", response_model=DashboardState)
@app.get("/api/nodes", response_model=list[CollectorNodeHeartbeat])
@app.get("/api/devices", response_model=list[DeviceInfo])
@app.get("/api/devices/{udid}/apps", response_model=list[AppInfo])
@app.post("/api/tunnels/start", response_model=TunnelStartResponse)
@app.get("/api/sessions", response_model=list[SessionSummary])
@app.get("/api/reports/sessions", response_model=list[SessionSummary])
@app.post("/api/sessions", response_model=SessionSummary)
@app.get("/api/sessions/{session_id}", response_model=SessionDetailResponse)
@app.post("/api/sessions/{session_id}/stop", response_model=SessionSummary | SessionIdResponse)
@app.post("/api/sessions/{session_id}/heartbeat", response_model=SessionHeartbeatResponse)
@app.delete("/api/sessions/{session_id}", response_model=DeleteSessionResponse)
@app.get("/api/compare", response_model=CompareSessionResponse)
@app.post("/api/collector/heartbeat", response_model=CollectorOkResponse)
@app.post("/api/collector/reports", response_model=CollectorReportResponse)
```

- [ ] Create `scripts/export_openapi.py`:

```python
from __future__ import annotations

import json
import os
from pathlib import Path

from canary.app import create_app
from canary.settings import Settings


def main() -> None:
    os.environ.setdefault("CANARY_MOCK", "1")
    repo_root = Path(__file__).resolve().parents[1]
    app = create_app(Settings.from_env(repo_root))
    print(json.dumps(app.openapi(), ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
```

- [ ] Run: `npm --prefix frontend run generate:api`

Expected result: `frontend/src/api/schema.ts` contains generated `paths` and `components` types for the FastAPI API.

- [ ] Run: `PYTHONPATH=src pytest tests/test_api.py tests/test_api_auth.py -v`

Expected result: existing API tests pass because response shapes did not change.

### Task 3: Replace Jinja App Shell With Packaged SPA

**Files:**
- Modify: `src/canary/app.py`
- Modify: `pyproject.toml`
- Create: `tests/test_frontend_static.py`

- [ ] Write `tests/test_frontend_static.py`:

```python
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from canary.app import create_app
from canary.settings import Settings
from helpers import env_vars


class FrontendStaticTests(unittest.TestCase):
    def test_index_serves_spa_shell(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with env_vars(CANARY_MOCK="1"):
                app = create_app(Settings.from_env(Path(temp_dir)))
            with TestClient(app) as client:
                response = client.get("/")
                self.assertEqual(response.status_code, 200)
                self.assertIn('<div id="root"', response.text)

    def test_reports_list_serves_spa_shell(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with env_vars(CANARY_MOCK="1"):
                app = create_app(Settings.from_env(Path(temp_dir)))
            with TestClient(app) as client:
                response = client.get("/reports")
                self.assertEqual(response.status_code, 200)
                self.assertIn('<div id="root"', response.text)

    def test_bootstrap_returns_old_template_state(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with env_vars(CANARY_MOCK="1"):
                app = create_app(Settings.from_env(Path(temp_dir)))
            with TestClient(app) as client:
                response = client.get("/api/bootstrap")
                self.assertEqual(response.status_code, 200)
                data = response.json()
                self.assertIn("app_name", data)
                self.assertIn("adapter_mode", data)
                self.assertIn("collection_enabled", data)
                self.assertIn("session_heartbeat_interval_sec", data)
```

- [ ] Modify `src/canary/app.py`:
  - remove `Jinja2Templates` use for `index.html` and `reports_list.html`;
  - keep `ReportRenderer` usage through `runtime.reports`;
  - add `/api/bootstrap`;
  - serve `/` and `/reports` from `src/canary/web/index.html`;
  - keep `/reports/{session_id}` for self-contained report HTML;
  - add SPA fallback after all API and report routes.

- [ ] Modify `pyproject.toml`:

```toml
[tool.setuptools.package-data]
canary = [
  "templates/*.html",
  "web/index.html",
  "web/assets/*",
]
```

- [ ] Run: `npm --prefix frontend run build`

- [ ] Run: `PYTHONPATH=src pytest tests/test_frontend_static.py tests/test_api.py::ApiTests::test_mock_session_flow -v`

Expected result: `/` and `/reports` return the Vite shell, `/reports/{session_id}` still returns Python-generated report HTML, and the mock session flow still passes.

### Task 4: Add Typed API Client

**Files:**
- Create: `frontend/src/api/client.ts`
- Create: `frontend/src/api/types.ts`
- Create: `frontend/src/lib/report-url.ts`
- Test: `frontend/src/api/client.test.ts`

- [ ] Create token helpers and typed fetch client:

```ts
import createClient from "openapi-fetch";
import type { Middleware } from "openapi-fetch";
import type { paths } from "./schema";

const TOKEN_STORAGE_KEY = "canary_api_token";

export function getApiToken(): string {
  const cached = window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
  if (cached) return cached;

  const fromUrl = new URLSearchParams(window.location.search).get("token") ?? "";
  if (fromUrl) {
    window.sessionStorage.setItem(TOKEN_STORAGE_KEY, fromUrl);
  }
  return fromUrl;
}

export const apiClient = createClient<paths>({ baseUrl: "" });

const authMiddleware: Middleware = {
  onRequest({ request }) {
    const token = getApiToken();
    if (token) {
      request.headers.set("Authorization", `Bearer ${token}`);
    }
    return request;
  },
};

apiClient.use(authMiddleware);

export async function assertOk<T>(result: {
  data?: T;
  error?: unknown;
  response: Response;
}): Promise<T> {
  if (result.error || !result.response.ok || result.data === undefined) {
    const message =
      typeof result.error === "object" && result.error && "detail" in result.error
        ? String((result.error as { detail: unknown }).detail)
        : `请求失败 (${result.response.status})`;
    throw new Error(message);
  }
  return result.data;
}

export function wsUrl(path: string): string {
  const token = getApiToken();
  const base = `${window.location.protocol === "https:" ? "wss" : "ws"}://${window.location.host}${path}`;
  return token ? `${base}?token=${encodeURIComponent(token)}` : base;
}
```

- [ ] Add aliases in `frontend/src/api/types.ts`:

```ts
import type { components } from "./schema";

export type AppInfo = components["schemas"]["AppInfo"];
export type DashboardState = components["schemas"]["DashboardState"];
export type DeviceInfo = components["schemas"]["DeviceInfo"];
export type SessionSummary = components["schemas"]["SessionSummary"];
export type SessionCreateRequest = components["schemas"]["SessionCreateRequest"];
export type SessionDetail = components["schemas"]["SessionDetailResponse"];
export type CompareResult = components["schemas"]["CompareSessionResponse"];
export type CollectorNodeHeartbeat = components["schemas"]["CollectorNodeHeartbeat"];
```

- [ ] Add report URL helper:

```ts
const reportOrigin = import.meta.env.VITE_CANARY_REPORT_ORIGIN || "";

export function reportUrl(sessionId: string): string {
  return `${reportOrigin}/reports/${encodeURIComponent(sessionId)}`;
}
```

- [ ] Add Vitest tests for token caching and report URLs:

```ts
import { describe, expect, it, beforeEach } from "vitest";
import { getApiToken } from "./client";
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
});

describe("reportUrl", () => {
  it("builds report detail paths", () => {
    expect(reportUrl("session 1")).toContain("/reports/session%201");
  });
});
```

- [ ] Run: `npm --prefix frontend run test -- client.test.ts`

Expected result: token behavior matches the old `src/canary/static/modules/api.js` behavior.

### Task 5: Port Shared Formatting, Status, Metrics, And Chart Logic

**Files:**
- Create: `frontend/src/lib/status.ts`
- Create: `frontend/src/lib/format.ts`
- Create: `frontend/src/lib/metrics.ts`
- Create: `frontend/src/lib/chart.ts`
- Create: `frontend/src/lib/chart.test.ts`
- Create: `frontend/src/test/fixtures.ts`

- [ ] Port status labels exactly:

```ts
export const STATUS_LABELS: Record<string, string> = {
  queued: "排队中",
  starting: "启动中",
  running: "采集中",
  stopping: "停止中",
  finished: "已完成",
  error: "失败",
};

export function statusLabel(status?: string | null): string {
  return status ? STATUS_LABELS[status] ?? status : "-";
}
```

- [ ] Port metric definitions exactly:

```ts
export const CHART_DEFINITIONS: Record<string, {
  title: string;
  unit: string;
  padTrailingZeroGap?: boolean;
  hideExtrema?: boolean;
  latestValueLabel?: string;
}> = {
  cpu_usage: { title: "CPU 使用率", unit: "%" },
  phys_footprint_mb: { title: "物理内存", unit: "MB" },
  resident_size_mb: { title: "常驻内存", unit: "MB" },
  app_network_kbps: { title: "网络", unit: "KB/s", padTrailingZeroGap: true },
  app_fps: { title: "屏幕帧率", unit: "FPS" },
  app_energy_impact: { title: "应用累计耗电", unit: "分", hideExtrema: true, latestValueLabel: "当前累计" },
  battery_temp_c: { title: "电池温度", unit: "℃" },
};

export function isHiddenMetric(metricName: string): boolean {
  return (
    metricName === "battery_current_ma" ||
    metricName === "battery_level" ||
    metricName === "battery_voltage_mv" ||
    metricName === "virtual_size_mb" ||
    metricName.startsWith("energy")
  );
}
```

- [ ] Port `parseTimestamp`, `formatSummary`, `formatAxisNumber`, `formatMetricValue`, `formatDuration`, and `niceStep` from `src/canary/static/modules/utils.js` into `format.ts`.

- [ ] Port chart data generation from `src/canary/static/modules/chart.js` into pure functions:

```ts
export interface ChartSpec {
  metricName: string;
  title: string;
  unit: string;
  points: MetricPoint[];
}

export interface RenderChartData {
  title: string;
  unit: string;
  emptyText: string;
  width: number;
  height: number;
  padding: { top: number; right: number; bottom: number; left: number };
  horizontalGrid: Array<{ y: number; label: string }>;
  verticalGrid: Array<{ x: number; label: string }>;
  polyline: string;
  lastPoint: { x: number; y: number } | null;
  summaryText: string;
  hasData: boolean;
}
```

- [ ] Add chart tests that lock current behavior:

```ts
import { describe, expect, it } from "vitest";
import { buildChartSpecs, buildRenderChartData } from "./chart";
import { sessionDetailFixture } from "../test/fixtures";

describe("chart logic", () => {
  it("orders metrics by selected session metrics", () => {
    const specs = buildChartSpecs(sessionDetailFixture);
    expect(specs.map((item) => item.metricName)).toEqual([
      "cpu_usage",
      "phys_footprint_mb",
      "resident_size_mb",
      "app_network_kbps",
      "app_fps",
      "app_energy_impact",
      "battery_temp_c",
    ]);
  });

  it("hides low-level battery and virtual memory metrics", () => {
    const specs = buildChartSpecs({
      ...sessionDetailFixture,
      metrics: {
        ...sessionDetailFixture.metrics,
        battery_level: [{ ts: "2026-05-19 12:00:00", value: 80, unit: "%", payload: {} }],
        virtual_size_mb: [{ ts: "2026-05-19 12:00:00", value: 1024, unit: "MB", payload: {} }],
      },
    });
    expect(specs.some((item) => item.metricName === "battery_level")).toBe(false);
    expect(specs.some((item) => item.metricName === "virtual_size_mb")).toBe(false);
  });

  it("pads network chart to zero at the end", () => {
    const spec = buildChartSpecs(sessionDetailFixture).find((item) => item.metricName === "app_network_kbps");
    const chart = buildRenderChartData(sessionDetailFixture, spec!);
    expect(chart.hasData).toBe(true);
    expect(chart.summaryText).toContain("Min");
    expect(chart.summaryText).toContain("Max");
  });
});
```

- [ ] Run: `npm --prefix frontend run test -- chart.test.ts`

Expected result: chart behavior is locked before React components render it.

### Task 6: Port Data Hooks And Session Event Reducer

**Files:**
- Create: `frontend/src/hooks/useBootstrap.ts`
- Create: `frontend/src/hooks/useDevices.ts`
- Create: `frontend/src/hooks/useApps.ts`
- Create: `frontend/src/hooks/useNodes.ts`
- Create: `frontend/src/hooks/useSessions.ts`
- Create: `frontend/src/hooks/useReportSessions.ts`
- Create: `frontend/src/hooks/useLiveSession.ts`
- Create: `frontend/src/hooks/useSessionHeartbeat.ts`
- Create: `frontend/src/hooks/usePageExitStop.ts`
- Create: `frontend/src/lib/session-detail.ts`
- Create: `frontend/src/lib/session-detail.test.ts`

- [ ] Add query hooks using generated path types:

```ts
import { useQuery } from "@tanstack/react-query";
import { apiClient, assertOk } from "../api/client";

export function useBootstrap() {
  return useQuery({
    queryKey: ["bootstrap"],
    queryFn: async () => assertOk(await apiClient.GET("/api/bootstrap")),
  });
}

export function useSessions(limit = 100) {
  return useQuery({
    queryKey: ["sessions", limit],
    queryFn: async () => assertOk(await apiClient.GET("/api/sessions", {
      params: { query: { limit } },
    })),
  });
}

export function useReportSessions() {
  return useQuery({
    queryKey: ["report-sessions"],
    queryFn: async () => assertOk(await apiClient.GET("/api/reports/sessions")),
  });
}
```

- [ ] Add mutation hooks for start, stop, delete, heartbeat, start tunnel, and compare:

```ts
export function useStartSession() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: SessionCreateRequest) =>
      assertOk(await apiClient.POST("/api/sessions", { body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["sessions"] }),
  });
}
```

- [ ] Add `SessionSocketEvent` union in `session-detail.ts`:

```ts
export type SessionSocketEvent =
  | { type: "snapshot"; detail: SessionDetail }
  | { type: "session.event"; status: string; payload?: { pid?: number } }
  | { type: "metric.sample"; metric_name: string; ts: string; value: number | null; unit?: string | null; payload?: Record<string, unknown> }
  | { type: "log.event"; ts: string; source: string; level: string; message: string; payload?: Record<string, unknown> }
  | { type: "alert.event"; ts: string; level: string; metric_name: string; message: string; payload?: Record<string, unknown> };
```

- [ ] Add reducer tests for the old event semantics:

```ts
import { describe, expect, it } from "vitest";
import { applySessionEvent } from "./session-detail";
import { sessionDetailFixture } from "../test/fixtures";

describe("session event reducer", () => {
  it("updates pid for pid-changed without replacing metrics", () => {
    const detail = applySessionEvent(sessionDetailFixture, {
      type: "session.event",
      status: "pid-changed",
      payload: { pid: 1234 },
    });
    expect(detail.session.pid).toBe(1234);
    expect(detail.metrics.cpu_usage.length).toBe(sessionDetailFixture.metrics.cpu_usage.length);
  });

  it("clears pid for pid-lost", () => {
    const detail = applySessionEvent(sessionDetailFixture, {
      type: "session.event",
      status: "pid-lost",
    });
    expect(detail.session.pid).toBeNull();
  });

  it("keeps only latest 5000 non-energy points", () => {
    let detail = sessionDetailFixture;
    for (let index = 0; index < 5002; index += 1) {
      detail = applySessionEvent(detail, {
        type: "metric.sample",
        metric_name: "cpu_usage",
        ts: `2026-05-19 12:00:${String(index % 60).padStart(2, "0")}`,
        value: index,
        unit: "%",
        payload: {},
      });
    }
    expect(detail.metrics.cpu_usage.length).toBe(5000);
  });
});
```

- [ ] Implement `useLiveSession(sessionId, options)`:
  - fetch initial detail from `/api/sessions/{session_id}`;
  - open `wsUrl("/ws/sessions/" + sessionId)`;
  - handle `snapshot`, `session.event`, `metric.sample`, `log.event`, `alert.event`;
  - close old socket when `sessionId` changes;
  - close socket on unmount;
  - expose `detail`, `setDetail`, `socketState`, and `closeSocket`.

- [ ] Implement `useSessionHeartbeat(detail, detailMode, stopping)`:
  - when detail is live and status is queued/starting/running, POST `/api/sessions/{id}/heartbeat`;
  - run every `session_heartbeat_interval_sec` with a minimum of 5000 ms;
  - stop when detail is not live, status is terminal, or stopping matches session id.

- [ ] Implement `usePageExitStop(detail, detailMode, stopping)`:
  - on `pagehide` and `beforeunload`, send `navigator.sendBeacon("/api/sessions/{id}/stop", "")`;
  - fall back to `fetch(..., { method: "POST", keepalive: true })`;
  - only send once per session id.

- [ ] Run: `npm --prefix frontend run test -- session-detail.test.ts`

Expected result: reducer tests preserve the old live update behavior.

### Task 7: Rebuild Dashboard Page With Existing Markup Semantics

**Files:**
- Create: `frontend/src/routes/DashboardPage.tsx`
- Create: `frontend/src/components/AppShell.tsx`
- Create: `frontend/src/components/HeroHeader.tsx`
- Create: `frontend/src/components/DeviceCards.tsx`
- Create: `frontend/src/components/SearchSelect.tsx`
- Create: `frontend/src/components/DevicePicker.tsx`
- Create: `frontend/src/components/BundlePicker.tsx`
- Create: `frontend/src/components/SessionForm.tsx`
- Create: `frontend/src/components/HomeTabs.tsx`
- Create: `frontend/src/components/SessionList.tsx`
- Create: `frontend/src/components/DetailPanel.tsx`
- Create: `frontend/src/components/SummaryGrid.tsx`
- Create: `frontend/src/components/MetricChartGrid.tsx`
- Create: `frontend/src/components/MetricChart.tsx`
- Create: `frontend/src/components/AlertsPanel.tsx`
- Create: `frontend/src/components/LogsPanel.tsx`
- Create: `frontend/src/components/ComparePanel.tsx`
- Create: `frontend/src/components/ToastHost.tsx`
- Create: `frontend/src/hooks/useCollectionLock.ts`

- [ ] Port the header exactly:

```tsx
export function HeroHeader({ state, onStartTunnel }: {
  state: DashboardState;
  onStartTunnel: () => void;
}) {
  return (
    <header className="hero">
      <div>
        <p className="eyebrow">Canary</p>
        <h1>{state.app_name}</h1>
        <p className="subtitle">
          基于 <code>pymobiledevice3</code> 的 iOS 实时性能监控平台，提供设备管理、实时采集、日志、告警、报告与会话对比。
        </p>
      </div>
      <div className="hero-meta">
        <div className="meta-card">
          <span>Role</span>
          <strong>{state.role}</strong>
          <div className="meta-sub">{state.node_name}</div>
        </div>
        <div className="meta-card">
          <span>Adapter</span>
          <strong id="adapter-mode">{state.adapter_mode}</strong>
        </div>
        {state.collection_enabled && (
          <div className="meta-card">
            <span>Tunneld</span>
            <strong id="tunneld-state">{state.tunneld_running ? "running" : "stopped"}</strong>
          </div>
        )}
        {state.collection_enabled && (
          <button id="start-tunnel-btn" className="secondary-btn" type="button" onClick={onStartTunnel}>
            启动 Tunneld
          </button>
        )}
      </div>
    </header>
  );
}
```

- [ ] Implement `DashboardPage` with the same left panel and right detail panel structure as the old template:
  - `control-mode-banner`;
  - `collection-section`;
  - `nodes-section`;
  - `home-tabs`;
  - `sessions-tab-panel`;
  - `compare-tab-panel`;
  - `detail-panel`;
  - `session-detail-view`;
  - `compare-detail-view`.

- [ ] Keep form labels, placeholders, button text, tab text, empty text, and hint text exactly as in `src/canary/templates/index.html`.

- [ ] Initialize the metric checkboxes as all checked in this exact visible order, matching the current template instead of deriving defaults from settings:
  - `CPU`;
  - `内存`;
  - `网络`;
  - `屏幕帧率`;
  - `耗电`.

- [ ] Preserve initial boot behavior:
  - fetch sessions on load;
  - fetch devices only when `bootstrap.collection_enabled` is true;
  - fetch nodes only when `bootstrap.show_nodes` is true;
  - after initial data loads, show the home detail state with empty chart/log/alert regions and the original hint text.

- [ ] Preserve nodes auto-refresh when nodes are visible:

```ts
useEffect(() => {
  if (!showNodes) return undefined;
  const refreshMs = Math.max(sessionHeartbeatIntervalMs, 15_000);
  const timer = window.setInterval(() => {
    void queryClient.invalidateQueries({ queryKey: ["nodes"] });
  }, refreshMs);
  return () => window.clearInterval(timer);
}, [queryClient, sessionHeartbeatIntervalMs, showNodes]);
```

- [ ] Implement `SearchSelect` with:
  - trigger button;
  - `aria-haspopup="listbox"`;
  - `aria-expanded`;
  - `role="listbox"`;
  - each selectable option uses `role="option"` and the same visible title/meta text as the current button options;
  - ArrowUp/ArrowDown active option movement;
  - Enter/Space selection;
  - Escape close;
  - outside-click close.

- [ ] Implement device/app picker behavior exactly:
  - refresh devices keeps the previous selected device if it is still present, otherwise selects the first device;
  - changing device clears the current bundle unless the old bundle belongs to the same selected device;
  - app loading uses a request token or abort controller so a slower old `/api/devices/{udid}/apps` response cannot overwrite the latest selected device;
  - bundle search filters by app name and bundle id after trimming and lowercasing;
  - bundle options include `仅采集设备级指标` when the search box is empty;
  - bundle loading text remains `应用列表加载中...`;
  - bundle error text remains `应用列表加载失败，请稍后重试或仅采集设备级指标`;
  - no-match text remains `没有找到匹配的应用`;
  - no-app text remains `当前设备没有可选应用`.

- [ ] Implement `SessionForm` payload generation exactly:

```ts
const thresholds: Record<string, number> = {};
const cpuThreshold = readNonNegativeThreshold(thresholdCpu, "CPU 告警阈值", 100);
const memoryThreshold = readNonNegativeThreshold(thresholdMemory, "内存告警阈值（MB）");
const tempThreshold = readNonNegativeThreshold(thresholdTemp, "设备电池温度告警阈值（℃）");
if (cpuThreshold !== null) thresholds.cpu_usage = cpuThreshold;
if (memoryThreshold !== null) thresholds.phys_footprint_mb = memoryThreshold;
if (tempThreshold !== null) thresholds.battery_temp_c = tempThreshold;

const payload: SessionCreateRequest = {
  device_udid: selectedDeviceUdid,
  bundle_id: selectedBundleId || null,
  session_name: sessionName || null,
  metrics: selectedMetrics,
  duration_sec: durationSec ? Number(durationSec) : null,
  thresholds,
};
```

- [ ] Implement collection lock with React state and document-level event handlers:

```ts
export function useCollectionLock(locked: boolean, onBlocked: () => void) {
  useEffect(() => {
    function lockedTarget(target: EventTarget | null) {
      return target instanceof Element ? target.closest("[data-collection-locked='true']") : null;
    }

    function onPointerDown(event: PointerEvent) {
      if (!locked) return;
      const target = lockedTarget(event.target);
      if (!target) return;
      event.preventDefault();
      event.stopPropagation();
      onBlocked();
    }

    function onKeyDown(event: KeyboardEvent) {
      if (!locked || event.key === "Tab") return;
      const target = lockedTarget(event.target);
      if (!target) return;
      event.preventDefault();
      event.stopPropagation();
      onBlocked();
    }

    document.addEventListener("pointerdown", onPointerDown, true);
    document.addEventListener("keydown", onKeyDown, true);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown, true);
      document.removeEventListener("keydown", onKeyDown, true);
    };
  }, [locked, onBlocked]);
}
```

- [ ] Run: `npm --prefix frontend run test`

Expected result: component and utility tests pass.

### Task 8: Rebuild Live Session Start, Stop, Polling, And Compare Flows

**Files:**
- Modify: `frontend/src/routes/DashboardPage.tsx`
- Modify: `frontend/src/hooks/useLiveSession.ts`
- Modify: `frontend/src/hooks/useSessions.ts`
- Modify: `frontend/src/components/DetailPanel.tsx`
- Modify: `frontend/src/components/ComparePanel.tsx`
- Test: `frontend/src/routes/DashboardPage.test.tsx`

- [ ] Start session flow:
  - validate selected device;
  - validate non-negative number inputs;
  - lock collection controls before POST;
  - POST `/api/sessions`;
  - invalidate sessions query;
  - select created session;
  - unlock controls if POST fails.

- [ ] Stop session flow:
  - set `stopping` to session id;
  - set `frozen` to true;
  - close WebSocket immediately;
  - set local status to `stopping`;
  - POST `/api/sessions/{id}/stop` up to 3 attempts with 500 ms delay;
  - poll `/api/sessions/{id}` every 500 ms up to 20 attempts;
  - when terminal, clear stopping/frozen, render final detail, refresh sessions;
  - on timeout, clear stopping/frozen, fetch latest detail once, refresh sessions.

- [ ] Detail polling:
  - when selected detail is live and status is queued/starting/running/stopping, poll `/api/sessions/{id}` every 3000 ms;
  - stop polling when selected id changes or session reaches terminal state.

- [ ] Compare flow:
  - close any active socket;
  - clear current session detail;
  - stop heartbeat and detail polling;
  - switch home tab to compare;
  - if either select is empty, render `请选择两个已结束会话`;
  - GET `/api/compare?left=...&right=...`;
  - render same summary cards and metric diff rows.

- [ ] Reset-home/back behavior:
  - clear `currentSessionId`, `detail`, `compareDetail`, `stopping`, and `frozen`;
  - set `detailMode` to `home`;
  - switch home tab back to `sessions`;
  - close any active WebSocket;
  - stop heartbeat and detail polling;
  - clear summary/chart/alert/log/compare regions;
  - show the original chart/alert/log hint text again.

- [ ] Session list behavior:
  - show only the latest 10 sessions on the dashboard, matching `state.sessions.slice(0, 10)`;
  - compare selectors include sessions whose status is `finished` or `error`;
  - session cards set the selected active class on click;
  - the `查看更多` link navigates to `/reports`;
  - when collection is locked, session cards, tabs, compare controls, and `查看更多` receive the locked interaction state.

- [ ] Add Dashboard tests with mocked API client:

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import DashboardPage from "./DashboardPage";

describe("DashboardPage", () => {
  it("renders the original core headings and controls", async () => {
    render(<DashboardPage />);
    expect(await screen.findByText("设备与会话")).toBeInTheDocument();
    expect(screen.getByText("采集报告")).toBeInTheDocument();
    expect(screen.getByText("会话对比")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "开始采集" })).toBeInTheDocument();
  });

  it("shows validation when starting without a device", async () => {
    render(<DashboardPage />);
    await userEvent.click(screen.getByRole("button", { name: "开始采集" }));
    expect(await screen.findByText("请先选择设备")).toBeInTheDocument();
  });
});
```

- [ ] Run: `npm --prefix frontend run test -- DashboardPage.test.tsx`

Expected result: dashboard renders expected controls and preserves the old validation message.

### Task 9: Rebuild Reports List Route

**Files:**
- Create: `frontend/src/routes/ReportsPage.tsx`
- Create: `frontend/src/components/ReportsList.tsx`
- Create: `frontend/src/components/DeleteReportDialog.tsx`
- Test: `frontend/src/routes/ReportsPage.test.tsx`

- [ ] Render the same report header:
  - backlink text `返回首页`;
  - eyebrow `All Reports`;
  - h1 `全部采集报告`;
  - subtitle `查看历史会话列表，点击任意报告可直接进入该报告详情页。`.

- [ ] Fetch all sessions with `GET /api/reports/sessions`. Do not use `GET /api/sessions` here, because the dashboard endpoint intentionally defaults to the most recent 100 sessions while the old `/reports` page listed all sessions.

- [ ] Render each card with the same text:

```tsx
<article
  className="session-card report-entry"
  tabIndex={0}
  role="link"
  onClick={() => openReport(reportUrl(session.id))}
  onKeyDown={(event) => {
    if (event.target !== event.currentTarget) return;
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      openReport(reportUrl(session.id));
    }
  }}
>
  <div className="title">{session.session_name}</div>
  <div className="meta">
    {session.node_name ? `${session.node_name} · ` : ""}
    {session.device_udid} · {session.bundle_id || "仅设备级采集"}
  </div>
  <div className="meta report-entry-meta">
    <span className="status-pill">{statusLabel(session.status)}</span>
    <span>采样点: {session.sample_count || 0}</span>
    <span>开始: {session.started_at || "-"}</span>
    <span>结束: {session.ended_at || "-"}</span>
  </div>
  <div className="report-entry-actions">
    <a
      className="secondary-link report-entry-action report-view-link"
      href={reportUrl(session.id)}
      target="_blank"
      rel="noopener noreferrer"
      onClick={(event) => event.stopPropagation()}
    >
      查看详情
    </a>
    <button
      type="button"
      className="danger-btn report-entry-action report-delete-btn"
      onClick={(event) => {
        event.preventDefault();
        event.stopPropagation();
        openDeleteDialog(session);
      }}
    >
      删除
    </button>
  </div>
</article>
```

- [ ] Implement delete dialog with:
  - title `确认删除报告？`;
  - text `确定删除“${session.session_name}”吗？删除后该条记录将不再展示。`;
  - cancel button `取消`;
  - confirm button `确定`;
  - Enter confirms;
  - Escape closes;
  - backdrop click closes;
  - browser `pageshow` closes any stale open dialog;
  - focus returns to the last focused element.

- [ ] On confirm:
  - disable confirm and cancel buttons;
  - DELETE `/api/sessions/{id}`;
  - invalidate sessions query;
  - close modal;
  - update count from rendered data.

- [ ] Add route tests:

```tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import ReportsPage from "./ReportsPage";

describe("ReportsPage", () => {
  it("renders report cards and count", async () => {
    render(<ReportsPage />);
    expect(await screen.findByText("全部采集报告")).toBeInTheDocument();
    expect(await screen.findByText(/共 1 条/)).toBeInTheDocument();
    expect(screen.getByText("查看详情")).toBeInTheDocument();
    expect(screen.getByText("删除")).toBeInTheDocument();
  });

  it("opens delete confirmation", async () => {
    render(<ReportsPage />);
    await userEvent.click(await screen.findByRole("button", { name: "删除" }));
    expect(await screen.findByText("确认删除报告？")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "确定" })).toBeInTheDocument();
  });
});
```

- [ ] Run: `npm --prefix frontend run test -- ReportsPage.test.tsx`

Expected result: reports route has feature parity with the old inline script.

### Task 10: Preserve Python Report Rendering

**Files:**
- Keep: `src/canary/templates/report.html`
- Modify: `src/canary/app.py`
- Modify: `tests/test_api.py`

- [ ] Keep `src/canary/templates/report.html` in place because `ReportRenderer` loads it directly.

- [ ] Remove `src/canary/templates/index.html` and `src/canary/templates/reports_list.html` only after:
  - React dashboard passes tests;
  - React reports page passes tests;
  - backend `/` and `/reports` serve SPA shell;
  - `/reports/{session_id}` still serves a generated HTML report.

- [ ] Update assertions in `tests/test_api.py::ApiTests::test_mock_session_flow`:
  - keep assertions for `/reports/{session_id}` report content;
  - change `/` assertions from old template text to SPA shell and bundled asset markers;
  - change `/reports` assertions from server-rendered report card text to SPA shell.

Suggested assertions:

```python
index_page = client.get("/")
self.assertEqual(index_page.status_code, 200)
self.assertIn('<div id="root"', index_page.text)
self.assertNotIn("截图", index_page.text)
self.assertNotIn("拉取 Crash", index_page.text)
self.assertNotIn("工件", index_page.text)

reports_page = client.get("/reports")
self.assertEqual(reports_page.status_code, 200)
self.assertIn('<div id="root"', reports_page.text)
```

- [ ] Add a new API assertion to keep report list data covered:

```python
sessions = client.get("/api/sessions").json()
self.assertIn(created["session_name"], [session["session_name"] for session in sessions])

report_sessions = client.get("/api/reports/sessions").json()
self.assertIn(created["session_name"], [session["session_name"] for session in report_sessions])
```

- [ ] Run: `PYTHONPATH=src pytest tests/test_api.py::ApiTests::test_mock_session_flow -v`

Expected result: report HTML remains Python-rendered, while app shell routes are React-rendered.

### Task 11: End-To-End Browser Verification

**Files:**
- Create: `frontend/e2e/dashboard.spec.ts`
- Create: `frontend/e2e/reports.spec.ts`
- Modify: `frontend/playwright.config.ts`

- [ ] Configure Playwright base URL:

```ts
import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:8000",
    trace: "on-first-retry",
  },
});
```

- [ ] Add dashboard E2E coverage:

```ts
import { expect, test } from "@playwright/test";

test("dashboard renders the existing workflow controls", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /Canary|iOS/i })).toBeVisible();
  await expect(page.getByRole("heading", { name: "设备与会话" })).toBeVisible();
  await expect(page.getByRole("button", { name: "刷新设备" })).toBeVisible();
  await expect(page.getByRole("button", { name: "开始采集" })).toBeVisible();
  await expect(page.getByRole("button", { name: "采集报告" })).toBeVisible();
  await expect(page.getByRole("button", { name: "会话对比" })).toBeVisible();
});

test("mock session can start and show live detail", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /先选择设备|未命名设备|iPhone|Mock/i }).click();
  await page.getByRole("option").first().click();
  await page.getByRole("button", { name: /仅采集设备级指标|先选择设备/ }).click();
  await page.getByText(/com\.|仅采集设备级指标/).first().click();
  await page.getByPlaceholder("例如：5.7版本").fill("E2E Mock Session");
  await page.getByRole("button", { name: "开始采集" }).click();
  await expect(page.getByText("指标曲线")).toBeVisible();
  await expect(page.getByRole("button", { name: /停止|停止中/ })).toBeVisible();
});
```

- [ ] Add reports E2E coverage:

```ts
import { expect, test } from "@playwright/test";

test("reports page renders React report list shell", async ({ page }) => {
  await page.goto("/reports");
  await expect(page.getByRole("heading", { name: "全部采集报告" })).toBeVisible();
  await expect(page.getByText(/共 \d+ 条/)).toBeVisible();
});
```

- [ ] Run backend in mock mode:

```bash
PYTHONPATH=src CANARY_MOCK=1 CANARY_PORT=8000 python3 -m canary.app --profile standalone
```

- [ ] In another terminal, run:

```bash
npm --prefix frontend run build
npm --prefix frontend run test:e2e
```

Expected result: the production FastAPI-served SPA passes browser tests.

### Task 12: Documentation And Cleanup

**Files:**
- Modify: `README.md`
- Modify: `CONTRIBUTING.md`
- Modify: `CHANGELOG.md`
- Delete after parity: `src/canary/static/main.js`
- Delete after parity: `src/canary/static/modules/*.js`
- Delete after parity: `src/canary/static/style.css`
- Delete after parity: `src/canary/templates/index.html`
- Delete after parity: `src/canary/templates/reports_list.html`
- Keep: `src/canary/templates/report.html`

- [ ] Update README tech stack:

```md
- **前端**: React / TypeScript / Vite
```

- [ ] Add development commands:

````md
### 前端开发

```bash
PYTHONPATH=src CANARY_MOCK=1 CANARY_PORT=8000 python3 -m canary.app --profile standalone
npm --prefix frontend install
npm --prefix frontend run dev
```

打开 `http://127.0.0.1:5173`。

### 打包前端进 Python 包

```bash
npm --prefix frontend run build
PYTHONPATH=src CANARY_MOCK=1 python3 -m canary.app --profile standalone
```
````

- [ ] Update contributing notes:
  - backend tests use `PYTHONPATH=src pytest`;
  - frontend unit tests use `npm --prefix frontend run test`;
  - frontend production build uses `npm --prefix frontend run build`;
  - E2E tests need mock backend running.

- [ ] Remove legacy app-shell templates and static JS only after all tests pass.

- [ ] Run full verification:

```bash
npm --prefix frontend run generate:api
npm --prefix frontend run test
npm --prefix frontend run build
PYTHONPATH=src pytest -v
```

Expected result: frontend unit tests pass, Vite build succeeds, Python tests pass.

- [ ] Commit `src/canary/web/index.html` and `src/canary/web/assets/*` together with frontend source changes. These built assets are versioned on purpose so `pip install` / `canary --profile standalone` works without requiring Node.js at runtime.

## Suggested Commit Sequence

1. `chore(frontend): add vite react typescript scaffold`
2. `feat(api): expose bootstrap state and typed response models`
3. `feat(app): serve packaged frontend shell`
4. `feat(frontend): add typed api client and shared utilities`
5. `feat(frontend): port dashboard view`
6. `feat(frontend): port live session behavior`
7. `feat(frontend): port reports list`
8. `test(frontend): add browser parity coverage`
9. `docs: document frontend development workflow`
10. `chore: remove legacy dashboard templates and static modules`

## Verification Matrix

| Area | Command | Expected Result |
| --- | --- | --- |
| OpenAPI generation | `npm --prefix frontend run generate:api` | `schema.ts` regenerates without errors |
| Frontend unit tests | `npm --prefix frontend run test` | all Vitest tests pass |
| Frontend build | `npm --prefix frontend run build` | `src/canary/web/index.html` and assets are written |
| Python API tests | `PYTHONPATH=src pytest tests/test_api.py tests/test_api_auth.py -v` | existing API/auth behavior passes |
| Full Python suite | `PYTHONPATH=src pytest -v` | all backend tests pass |
| Production app shell | `PYTHONPATH=src CANARY_MOCK=1 python3 -m canary.app --profile standalone` | `http://127.0.0.1:8000/` loads React app |
| Reports page | browser `/reports` | React reports list loads |
| Report detail | browser `/reports/{session_id}` | Python self-contained report HTML loads |
| Live session | browser mock flow | start, live chart/log/alert updates, stop, final detail, report link all work |
| Token mode | `CANARY_API_TOKEN=test-secret-123` | `/?token=test-secret-123` allows API and WebSocket calls |
| Visual parity | compare migrated screenshots with `docs/frontend-migration-baseline/*.png` | no intentional layout/copy/behavior drift |

## Risk Controls

- Do not change backend business logic during the frontend migration.
- Keep Python report rendering intact until the React app is fully verified.
- Preserve current CSS class names first; visual restyling belongs in a separate branch.
- Capture baseline screenshots before touching the frontend, then compare migrated screens against them before deleting legacy files.
- Keep chart rendering as SVG with the existing math first; switching to ECharts can be a separate enhancement after parity.
- Keep generated API types in source so reviewers can see contract changes.
- Avoid changing API response shapes while adding `response_model`; if FastAPI validation reveals a mismatch, fix the response model to match the existing payload rather than changing the payload.
- Keep `/reports/{session_id}` as a backend route because distributed collectors upload report HTML and users expect offline report pages.

## Self-Review

- Spec coverage: the plan covers one-command runtime, separate frontend source, FastAPI SPA hosting, bootstrap state, API token compatibility, dashboard parity, reports-list parity, Python report preservation, live WebSocket behavior, tests, packaging, docs, and cleanup.
- Placeholder scan: all tasks list concrete files, commands, and expected behavior.
- Type consistency: frontend type aliases come from `schema.ts`; backend response models use existing `schemas.py` models and `dict[str, Any]` for dynamic metric payloads.
