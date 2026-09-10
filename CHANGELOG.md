# Changelog / 更新日志

本文件记录项目的所有重要变更。格式基于 [Keep a Changelog](https://keepachangelog.com/)。

All notable changes to this project will be documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

### 变更 / Changed

- 统一为本地采集工具：`canary-init` 生成 `.env`，`canary` 启动本机网页；数据库直接采用本地 schema，不提供旧数据或配置迁移。
- Unified local workflow: `canary-init` writes `.env`; `canary` starts the local UI. The database uses a fresh local schema without legacy data/config migration.

- 将 Web 控制台从 Jinja + 原生 JavaScript/CSS 迁移为 React 19 + TypeScript 5 + Vite 5 单页应用，FastAPI 仍作为唯一用户运行时进程提供打包后的 SPA。
- `/` 与 `/reports` 改为 React 路由，由 FastAPI 通过 SPA fallback 返回 `src/canary/web/index.html`；`/reports/{session_id}` 保持 Python 自包含报告渲染（可离线查看）。
- 前端引入 React Router 7、TanStack Query 5、`openapi-fetch` 实现路由、服务端状态管理与类型化 API 调用；构建产物输出至 `src/canary/web/` 并通过 `pyproject.toml` 的 package data 一并打入 wheel。
- Frontend migrated from Jinja templates + vanilla JS/CSS to a React 19 + TypeScript 5 + Vite 5 SPA. FastAPI remains the single user runtime, serving the compiled SPA.
- `/` and `/reports` are now React routes served by FastAPI via SPA fallback (`src/canary/web/index.html`). `/reports/{session_id}` keeps Python-rendered self-contained reports (offline-viewable).
- The frontend now uses React Router 7, TanStack Query 5, and `openapi-fetch` for routing, server state, and end-to-end typed API calls. Build output is written to `src/canary/web/` and shipped inside the wheel through `pyproject.toml` package data.

### 新增 / Added

- 新增 `GET /api/bootstrap` 端点，替代旧 `window.__APP_STATE__` 模板注入，前端启动时一次拉取（本机 Adapter 模式、tunneld 状态、默认指标、会话心跳间隔等）。
- 新增 `GET /api/reports/sessions` 端点，供 `/reports` 页加载完整历史会话（区别于 `/api/sessions` 默认返回最近 100 条）。
- 新增 `scripts/export_openapi.py`，配合前端 `npm run generate:api` 生成 `frontend/src/api/schema.ts`，构建 OpenAPI → TypeScript 的类型契约。
- 新增前端 SPA 资源挂载（`/assets`）和未知路径 SPA fallback；API token 中间件跳过 `/api/bootstrap`、`/assets`、`/reports/*`。
- 新增 Vitest 单元测试与 Playwright E2E 覆盖（包含 token 缓存、事件 reducer、图表渲染、Dashboard 与 Reports 路由）。
- 新增 `GETTING_STARTED.md` 中英双语新手入门文档。
- New `GET /api/bootstrap` endpoint replaces the legacy `window.__APP_STATE__` template injection; fetched once at app startup.
- New `GET /api/reports/sessions` endpoint powers `/reports` (returns all sessions, unlike `/api/sessions` which defaults to the latest 100).
- New `scripts/export_openapi.py` plus `npm run generate:api` generate `frontend/src/api/schema.ts`, forming a typed OpenAPI → TypeScript contract.
- SPA asset mount (`/assets`) and SPA fallback for unknown paths. The API token middleware skips `/api/bootstrap`, `/assets`, and `/reports/*`.
- Vitest unit tests and Playwright E2E coverage (token caching, session event reducer, chart rendering, Dashboard and Reports routes).
- New `GETTING_STARTED.md` bilingual onboarding guide.

### 移除 / Removed

- 移除分布式角色、节点管理、节点心跳、报告上传/导入/同步、上传快照兼容、Agent Token、profile 配置和节点界面；删除 `/api/nodes` 与 `/api/collector/*` 接口。
- Removed distributed roles, node management/heartbeats, report upload/import/sync, uploaded snapshots, Agent Token, profile configuration, node UI, `/api/nodes`, and `/api/collector/*`.

- 移除旧 Jinja 模板 `index.html` 与 `reports_list.html`，以及 `src/canary/static/` 下的原生 JS/CSS 模块（仅保留 `report.html` 用于报告渲染）。
- Removed the legacy `index.html` / `reports_list.html` Jinja templates and the vanilla JS/CSS modules under `src/canary/static/` (only `report.html` remains, used by the report renderer).

## [0.1.0] - 2026-04-10

### 新增 / Added

- 基于 pymobiledevice3 的 iOS 实时性能采集（CPU、内存、电池、网络、FPS、能耗）
- Web 控制台，支持 WebSocket 实时数据推送
- USB 设备自动发现与应用列表查询
- iOS 17+ Tunnel 原生支持
- 会话管理（创建/停止/删除/心跳检测/客户端断连自动停止）
- PID 动态监测（App 退出/重启自动处理）
- 阈值告警系统
- HTML 报告生成（自包含 SVG 图表）
- 会话对比功能
- 分布式模式（采集节点 + 中心平台，心跳同步 + 报告上传）
- Mock 模式（无需真实设备即可体验完整功能）
- 采集流自动重试机制（最多 3 次）
