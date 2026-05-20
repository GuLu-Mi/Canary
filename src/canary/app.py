from __future__ import annotations

import asyncio
import hmac
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .adapters.base import AdapterError
from .runtime import Runtime, build_runtime
from .schemas import (
    AppInfo,
    CollectorNodeHeartbeat,
    CollectorOkResponse,
    CollectorReportResponse,
    CompareSessionResponse,
    DashboardState,
    DeleteSessionResponse,
    DeviceInfo,
    HealthResponse,
    SessionCreateRequest,
    SessionDetailResponse,
    SessionHeartbeatResponse,
    SessionIdResponse,
    SessionSummary,
    SharedSessionUploadRequest,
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
        if runtime.sync_service:
            await runtime.sync_service.start()
        try:
            yield
        finally:
            if runtime.sync_service:
                await runtime.sync_service.stop()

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

    def rt(request: Request) -> Runtime:
        return request.app.state.runtime

    def ensure_agent_authorized(x_agent_token: str | None) -> None:
        expected = app_settings.agent_token
        if expected and not hmac.compare_digest(x_agent_token or "", expected):
            raise HTTPException(status_code=403, detail="invalid agent token")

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

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def index_page():
        return spa_index_response()

    @app.get("/api/bootstrap", response_model=DashboardState)
    async def bootstrap(request: Request) -> DashboardState:
        return await dashboard_state(request)

    @app.get("/reports/{session_id}", response_class=HTMLResponse)
    async def report_page(request: Request, session_id: str):
        rt_instance = rt(request)
        report_path = rt_instance.db.get_session_report_path(session_id)
        if report_path:
            path = Path(report_path)
            if path.exists():
                return HTMLResponse(content=path.read_text(encoding="utf-8"))
        try:
            return HTMLResponse(content=rt_instance.reports.render_session_report_html(rt_instance.db, session_id))
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/reports", response_class=HTMLResponse, include_in_schema=False)
    async def reports_page():
        return spa_index_response()

    @app.get("/api/health", response_model=HealthResponse)
    async def health(request: Request):
        runtime = rt(request)
        return {
            "ok": True,
            "role": app_settings.role,
            "node_id": app_settings.node_id,
            "adapter_mode": runtime.adapter.mode,
            "tunneld_running": await runtime.sessions.tunneld_running() if app_settings.collection_enabled else False,
            "collection_enabled": app_settings.collection_enabled,
        }

    @app.get("/api/nodes", response_model=list[CollectorNodeHeartbeat])
    async def list_nodes(request: Request):
        runtime = rt(request)
        return runtime.db.list_collector_nodes()

    @app.get("/api/devices", response_model=list[DeviceInfo])
    async def list_devices(request: Request):
        runtime = rt(request)
        try:
            devices = await runtime.sessions.refresh_devices()
        except (RuntimeError, AdapterError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return [device.model_dump() for device in devices]

    @app.get("/api/devices/{udid}/apps", response_model=list[AppInfo])
    async def list_apps(request: Request, udid: str):
        runtime = rt(request)
        try:
            return await runtime.sessions.list_apps(udid)
        except (RuntimeError, AdapterError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/tunnels/start", response_model=TunnelStartResponse)
    async def start_tunneld(request: Request):
        runtime = rt(request)
        try:
            started = await runtime.sessions.start_tunneld()
            return {"started": started}
        except (RuntimeError, AdapterError) as exc:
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
    async def start_session(request: Request, payload: SessionCreateRequest):
        runtime = rt(request)
        try:
            return await runtime.sessions.start_session(payload)
        except (RuntimeError, AdapterError) as exc:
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

    @app.post("/api/collector/heartbeat", response_model=CollectorOkResponse)
    async def collector_heartbeat(
        request: Request,
        payload: CollectorNodeHeartbeat,
        x_agent_token: str | None = Header(default=None),
    ):
        ensure_agent_authorized(x_agent_token)
        runtime = rt(request)
        runtime.db.upsert_collector_node(payload.model_dump())
        return {"ok": True}

    @app.post("/api/collector/reports", response_model=CollectorReportResponse)
    async def collector_reports(
        request: Request,
        payload: SharedSessionUploadRequest,
        x_agent_token: str | None = Header(default=None),
    ):
        ensure_agent_authorized(x_agent_token)
        runtime = rt(request)
        runtime.db.upsert_collector_node(payload.node.model_dump())
        report_path = runtime.settings.reports_dir / f"{payload.session.id}.html"
        report_path.write_text(payload.report_html, encoding="utf-8")
        runtime.db.import_shared_session(payload.model_dump(), str(report_path))
        return {"ok": True, "session_id": payload.session.id}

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
        try:
            rt_instance.sessions.touch_session_heartbeat(session_id)
            detail = rt_instance.sessions.get_session_detail(session_id)
            await websocket.send_json({"type": "snapshot", "detail": detail})
            while True:
                message = await queue.get()
                await websocket.send_json(message)
        except (WebSocketDisconnect, asyncio.CancelledError):
            pass
        except Exception:
            logger.exception("WebSocket error for session %s", session_id)
            with suppress(Exception):
                await websocket.close()
        finally:
            rt_instance.event_bus.unsubscribe(session_id, queue)

    return app


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Canary")
    parser.add_argument(
        "--profile", "-p",
        default=None,
        help="配置 profile 名称，加载对应的 .env.{profile} 文件",
    )
    args = parser.parse_args()

    settings = Settings.from_env(profile=args.profile)
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
