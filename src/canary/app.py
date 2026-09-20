from __future__ import annotations

import asyncio
import hmac
import logging
import re
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .adapters.base import AdapterError
from .runtime import Runtime, build_runtime
from .schemas import (
    AppInfo,
    DiscoveryResult,
    AppListResponse,
    AppMetadataResponse,
    ForegroundAppResponse,
    CapabilityResponse,
    CapturePlan,
    CompareSessionResponse,
    DashboardState,
    DeleteSessionResponse,
    DeviceInfo,
    HealthResponse,
    CaptureRequest,
    SessionDetailResponse,
    SessionHeartbeatResponse,
    SessionIdResponse,
    SessionSummary,
    TunnelStartResponse,
)
from .settings import Settings

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or Settings.from_env()
    package_dir = Path(__file__).resolve().parent
    static_dir = package_dir / "static"
    web_dir = package_dir / "web"
    web_assets_dir = web_dir / "assets"
    web_index = web_dir / "index.html"
    runtime = build_runtime(app_settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.runtime = runtime
        try:
            yield
        finally:
            await runtime.sessions.shutdown()

    app = FastAPI(title=app_settings.app_name, lifespan=lifespan)
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
    if web_assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(web_assets_dir)), name="assets")

    # ------ 可选的 API Token 认证中间件 ------
    # 设置环境变量 CANARY_API_TOKEN 后启用。
    # 跳过: 静态文件、HTML 页面（/、/reports）、健康检查（/api/health）、WebSocket。
    _API_TOKEN_SKIP_PREFIXES = ("/assets", "/static", "/docs", "/openapi.json")
    _API_TOKEN_SKIP_PATHS = {"/", "/api/health", "/api/bootstrap"}

    @app.middleware("http")
    async def optional_api_token_auth(request: Request, call_next):
        token = app_settings.api_token
        if token is None:
            return await call_next(request)
        path = request.url.path
        # 跳过静态资源、HTML 页面和健康检查
        if path in _API_TOKEN_SKIP_PATHS or path.startswith(("/static", "/reports")):
            return await call_next(request)
        if any(path.startswith(p) for p in _API_TOKEN_SKIP_PREFIXES):
            return await call_next(request)
        # 检查 Authorization header 或 query 参数
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            provided = auth_header[7:]
        else:
            provided = request.query_params.get("token", "")
        if not hmac.compare_digest(provided, token):
            return JSONResponse(status_code=401, content={"detail": "unauthorized: invalid or missing API token"})
        return await call_next(request)

    @app.exception_handler(LookupError)
    async def lookup_error(request: Request, exc: LookupError):
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(ValueError)
    async def validation_error(request: Request, exc: ValueError):
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    def rt(request: Request) -> Runtime:
        return request.app.state.runtime

    def spa_index_response() -> HTMLResponse | FileResponse:
        if web_index.exists():
            return FileResponse(str(web_index))
        return HTMLResponse(
            "<!doctype html><title>Canary</title><h1>Frontend assets are missing</h1>"
            "<p>Run npm --prefix frontend run build before starting the packaged app.</p>",
            status_code=503,
        )

    async def dashboard_state(request: Request) -> DashboardState:
        rt_instance = rt(request)
        tunneld_running = await rt_instance.sessions.tunneld_running()
        # Device discovery can wait on USB/ADB timeouts. The capture page loads
        # provider status and devices separately through /api/devices.
        return DashboardState(
            app_name=app_settings.app_name,
            adapter_mode=rt_instance.adapter.mode,
            tunneld_running=tunneld_running,
            tunneld_command=rt_instance.sessions.tunneld_command(),
            default_metrics=list(app_settings.default_metrics),
            session_heartbeat_interval_sec=app_settings.session_heartbeat_interval_sec,
        )

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def index_page():
        return spa_index_response()

    @app.get("/api/bootstrap", response_model=DashboardState)
    async def bootstrap(request: Request) -> DashboardState:
        return await dashboard_state(request)

    @app.get("/reports/{session_id}", response_class=HTMLResponse)
    async def report_page(request: Request, session_id: str, download: bool = False):
        rt_instance = rt(request)
        try:
            html = rt_instance.reports.render_session_report_html(rt_instance.db, session_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        headers = {}
        if download:
            safe_session_id = re.sub(r"[^a-zA-Z0-9_-]", "_", session_id)
            headers["Content-Disposition"] = f'attachment; filename="canary-report-{safe_session_id}.html"'
        return HTMLResponse(content=html, headers=headers)

    @app.get("/reports", response_class=HTMLResponse, include_in_schema=False)
    async def reports_page():
        return spa_index_response()

    @app.get("/api/health", response_model=HealthResponse)
    async def health(request: Request):
        runtime = rt(request)
        return {
            "ok": True,
            "adapter_mode": runtime.adapter.mode,
            "tunneld_running": await runtime.sessions.tunneld_running(),
        }

    @app.get("/api/devices", response_model=DiscoveryResult)
    async def list_devices(request: Request, refresh: bool = False):
        runtime = rt(request)
        try:
            return await runtime.sessions.discover(force=refresh)
        except (RuntimeError, AdapterError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/devices/{device_id}/apps", response_model=AppListResponse)
    async def list_apps(request: Request, device_id: str):
        runtime = rt(request)
        try:
            return await runtime.sessions.list_apps(device_id)
        except (RuntimeError, AdapterError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/devices/{device_id}/apps/{app_id}/metadata", response_model=AppMetadataResponse)
    async def app_metadata(request: Request, device_id: str, app_id: str, user_id: int | None = None):
        return await rt(request).sessions.app_metadata(device_id, app_id, user_id)

    @app.get("/api/devices/{device_id}/foreground-app", response_model=ForegroundAppResponse)
    async def foreground_app(request: Request, device_id: str):
        result = await rt(request).sessions.foreground_app(device_id)
        return JSONResponse(content=result.model_dump(), headers={"Cache-Control": "no-store"})

    @app.get("/api/devices/{device_id}/capabilities", response_model=CapabilityResponse)
    async def capabilities(request: Request, device_id: str, app_id: str, user_id: int | None = None, process_pid: int | None = None):
        return await rt(request).sessions.capabilities(device_id, app_id, user_id, process_pid)

    @app.post("/api/sessions/preflight", response_model=CapturePlan)
    async def preflight(request: Request, payload: CaptureRequest):
        return await rt(request).sessions.preflight(payload)

    @app.post("/api/tunnels/start", response_model=TunnelStartResponse)
    async def start_tunneld(request: Request):
        runtime = rt(request)
        try:
            started = await runtime.sessions.start_tunneld()
            return {"started": started}
        except (RuntimeError, AdapterError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/sessions", response_model=list[SessionSummary])
    async def list_sessions(request: Request, limit: int | None = 100):
        runtime = rt(request)
        return runtime.sessions.list_sessions(limit=limit)

    @app.get("/api/reports/sessions", response_model=list[SessionSummary])
    async def list_report_sessions(request: Request):
        runtime = rt(request)
        return runtime.sessions.list_sessions(limit=None)

    @app.post("/api/sessions", response_model=SessionSummary)
    async def start_session(request: Request, payload: CaptureRequest):
        runtime = rt(request)
        try:
            return await runtime.sessions.start_session(payload)
        except (RuntimeError, AdapterError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/sessions/{session_id}", response_model=SessionDetailResponse)
    async def session_detail(request: Request, session_id: str):
        runtime = rt(request)
        try:
            return runtime.sessions.get_session_detail(session_id)
        except RuntimeError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/sessions/{session_id}/stop", response_model=SessionSummary | SessionIdResponse)
    async def stop_session(request: Request, session_id: str):
        runtime = rt(request)
        try:
            return await runtime.sessions.stop_session(session_id)
        except RuntimeError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/sessions/{session_id}/heartbeat", response_model=SessionHeartbeatResponse)
    async def session_heartbeat(request: Request, session_id: str):
        runtime = rt(request)
        try:
            return runtime.sessions.touch_session_heartbeat(session_id)
        except RuntimeError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.delete("/api/sessions/{session_id}", response_model=DeleteSessionResponse)
    async def delete_session(request: Request, session_id: str):
        runtime = rt(request)
        try:
            return await runtime.sessions.delete_session(session_id)
        except RuntimeError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/compare", response_model=CompareSessionResponse)
    async def compare(request: Request, left: str, right: str):
        runtime = rt(request)
        try:
            return runtime.sessions.compare_sessions(left, right)
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.api_route(
        "/api/{full_path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
        include_in_schema=False,
    )
    async def unknown_api(full_path: str):
        raise HTTPException(status_code=404, detail="not found")

    @app.get("/{full_path:path}", response_class=HTMLResponse, include_in_schema=False)
    async def spa_fallback(full_path: str):
        if full_path.startswith(("api/", "ws/", "assets/", "static/")):
            raise HTTPException(status_code=404, detail="not found")
        return spa_index_response()

    @app.websocket("/ws/sessions/{session_id}")
    async def session_socket(websocket: WebSocket, session_id: str):
        # WebSocket 鉴权：与 HTTP 中间件保持一致
        if app_settings.api_token:
            ws_token = websocket.query_params.get("token", "")
            if not hmac.compare_digest(ws_token, app_settings.api_token):
                await websocket.close(code=1008, reason="unauthorized")
                return
        await websocket.accept()
        rt_instance = websocket.app.state.runtime
        queue = rt_instance.event_bus.subscribe(session_id)
        tasks: list[asyncio.Task] = []

        async def forward_events():
            while True:
                await websocket.send_json(await queue.get())

        async def wait_for_disconnect():
            while True:
                if (await websocket.receive())["type"] == "websocket.disconnect":
                    return

        try:
            rt_instance.sessions.touch_session_heartbeat(session_id)
            detail = rt_instance.sessions.get_session_detail(session_id)
            await websocket.send_json({"type": "snapshot", "detail": detail})
            tasks = [asyncio.create_task(forward_events()), asyncio.create_task(wait_for_disconnect())]
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        except (WebSocketDisconnect, asyncio.CancelledError):
            pass
        except Exception:
            logger.exception("WebSocket error for session %s", session_id)
            with suppress(Exception):
                await websocket.close()
        finally:
            for task in tasks:
                task.cancel()
            try:
                await asyncio.gather(*tasks, return_exceptions=True)
            finally:
                rt_instance.event_bus.unsubscribe(session_id, queue)

    return app


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Canary")
    parser.parse_args()

    settings = Settings.from_env()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
