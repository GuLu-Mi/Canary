# Canary

[English](#english) | [中文](#中文)

---

<a id="中文"></a>

## 中文

基于 [pymobiledevice3](https://github.com/doronz88/pymobiledevice3) 的 **本地 iOS 实时性能采集工具，支持 iOS 17+**。

### 功能特性

- **实时采集** — CPU、内存、网络、FPS、应用耗电与设备支持时的电池温度；设备不提供温度时明确显示原因
- **Studio 工作台** — 创建任务、连续性能轨道、会话档案和 A/B 对比分页展示，WebSocket 实时推送
- **外观切换** — 柔白、暖米（默认）、鼠尾草、雾蓝、石墨及跟随系统；图表同步换色并记住选择
- **设备与应用发现** — USB 连接自动识别设备，一键选择目标 App
- **iOS 17+ Tunnel 支持** — 创建页持续展示隧道启动命令，支持复制与重新检查连接；DVT 能力优先走 trusted tunnel
- **会话管理** — 创建/停止/删除，心跳检测，客户端断连自动停止
- **阈值告警** — 自定义 CPU、内存、电池温度阈值，超标实时告警
- **报告导出** — 在档案详情的「导出」菜单下载自包含 HTML，或打印 / 保存 PDF；包含图表、采样缺口、日志与告警，可离线查看
- **会话对比** — 多次采集结果横向对比
- **Mock 模式** — 无需真实设备即可体验完整 UI 和流程
- **PID 动态监测** — App 退出或重启时自动处理，无需手动干预
- **采集流自动重试** — 子流中断后自动重试（最多 3 次），并记录采样缺口

### 技术栈

- **后端**: Python 3.11+ / FastAPI / uvicorn / WebSocket / Pydantic v2
- **前端**: React 19 / TypeScript 5 / Vite 5 / React Router 7 / TanStack Query 5 / openapi-fetch / ECharts
- **类型契约**: 后端 OpenAPI → 通过 `openapi-typescript` 自动生成 `frontend/src/api/schema.ts`，前后端共享类型
- **数据库**: SQLite（WAL 模式）
- **设备交互**: pymobiledevice3 CLI
- **测试**: pytest（后端单元/集成）/ Vitest（前端单元）/ Playwright（前端 E2E）

### 架构

```
┌─────────────────────────────────────────────────┐
│                  Web 浏览器                       │
│            (WebSocket 实时数据流)                  │
└──────────────────────┬──────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────┐
│              FastAPI 本地服务                       │
│  ┌──────────┐ ┌───────────┐ ┌────────────────┐  │
│  │ 会话管理  │ │ 事件总线   │ │  报告生成器     │  │
│  └─────┬────┘ └───────────┘ └────────────────┘  │
│        │                                         │
│  ┌─────▼──────────────────────────────────────┐  │
│  │           适配器层 (Adapter)                 │  │
│  │  ┌─────────────────┐ ┌──────────────────┐  │  │
│  │  │ Pymobiledevice3 │ │  Mock Adapter    │  │  │
│  │  │   CLI Adapter   │ │  (模拟数据)       │  │  │
│  │  └────────┬────────┘ └──────────────────┘  │  │
│  └───────────┼────────────────────────────────┘  │
└──────────────┼───────────────────────────────────┘
               │
┌──────────────▼───────────────────────────────────┐
│          pymobiledevice3 CLI                      │
│     (USB 连接 → iOS 设备)                         │
└──────────────────────────────────────────────────┘
```

### 快速开始

**环境要求**: Python 3.11+；如果要开发或重新构建前端，还需要 Node.js 18+

```bash
# 1. 克隆项目
git clone https://github.com/GuLu-Mi/Canary.git
cd canary

# 2. 安装依赖
pip install -e ".[device]"

# 如不需连接真实的 iOS 设备 (Mock 模式)，只需要执行：
pip install -e .

# 3. 初始化配置（交互式向导，按提示操作即可）
canary-init

# 4. 启动
canary

# 或使用 Mock 模式体验（无需真实设备）
CANARY_MOCK=1 canary
```

打开浏览器访问 `http://127.0.0.1:8000`。

仓库通常已经带有一份可运行的前端构建产物。如果你清理过 `src/canary/web/`、刚改过前端，或启动后看到 `Frontend assets are missing`，运行：

```bash
npm --prefix frontend install
npm --prefix frontend run build
```

Mock 模式会显示一台 `Mock iPhone 16 Pro`，应用列表包含 `com.demo.shopping`、`com.demo.video`、`com.demo.superapp`。

> **注意**：如果设备系统为 iOS 17+，DVT 指标通常需要先开启 trusted tunnel，详见 [iOS 17+ Tunnel 说明](#ios-17-tunnel-说明)。

### Studio 使用流程

“采集”页只展示创建任务表单，开始按钮位于表单下方。开始后进入性能轨道，底部控制条可停止采集；切换外观不会中断任务。CPU、物理内存、FPS 和网络共用时间轴、光标与缩放范围，扩展指标可展开，也可聚焦单个指标。

历史记录从“档案”打开，支持查看详情、独立 HTML 报告和删除。“对比”选择 A/B 两次已结束会话，显示均值和峰值差异（B − A），CPU 差值使用百分点。

### 指标、报告与告警口径

- **CPU**：`cpu_usage`，能拿到 CPU 核心数时会归一化到 0~100；否则保留 pymobiledevice3 原始值
- **内存**：展示 `phys_footprint_mb` 和 `resident_size_mb`，内存阈值对应物理内存 `phys_footprint_mb`
- **网络**：`app_network_kbps`，由 pcapd 按约 1 秒窗口聚合为 KB/s，空闲窗口补 0
- **FPS**：`app_fps`
- **耗电**：展示 `app_energy_impact` 与 `battery_temp_c`，不是电量百分比
- **阈值告警**：输入为空表示关闭；CPU 阈值最大 100；同一指标告警 10 秒节流
- **会话对比**：支持 `finished` 和 `error` 终态会话，对比平均值、峰值和“右侧 - 左侧”的差异

### 前端架构

项目前端是独立的 React + Vite 工程，但**最终运行时只有一个 FastAPI 进程**：

- **开发态**：`frontend/` 下的 Vite dev server（默认 `http://127.0.0.1:5173`）+ 独立运行的 FastAPI（默认 `http://127.0.0.1:8000`），Vite 把 `/api`、`/ws` 反向代理到后端；独立 HTML 报告由 `VITE_CANARY_REPORT_ORIGIN` 指回 8000
- **生产态**：仓库带有一份已构建 SPA；`npm --prefix frontend run build` 会刷新 `src/canary/web/`（`index.html` + `assets/`）。FastAPI 启动后：
  - `/assets/*` 由 `StaticFiles` 挂载到 `web/assets/`
  - `/`、`/reports`、以及未匹配 API/WS 的路径返回 `web/index.html`（SPA fallback）
  - `/reports/{session_id}` 仍由 Python 渲染**自包含 HTML 报告**，报告内嵌 `report_assets/echarts.min.js`、图表数据、采样缺口、日志和告警
- **类型契约**：后端在 `scripts/export_openapi.py` 中导出 OpenAPI schema；前端 `npm run generate:api` 会生成 `src/api/schema.ts`，配合 `openapi-fetch` 形成端到端类型化的 API 客户端
- **关键后端端点**：
  - `GET /api/bootstrap` — 替代旧 Jinja 模板里的 `window.__APP_STATE__`，前端启动时一次拉取
  - `GET /api/reports/sessions` — `/reports` 页所用，返回所有历史会话（不像 `/api/sessions` 默认截取最近 100 条）

### 前端开发

```bash
# 终端 1：以 Mock 模式启动后端
PYTHONPATH=src CANARY_MOCK=1 CANARY_PORT=8000 python3 -m canary.app

# 终端 2：启动前端 dev server
npm --prefix frontend install
npm --prefix frontend run dev
```

打开 `http://127.0.0.1:5173`。

`frontend/.env.development` 默认设置：

```bash
VITE_CANARY_REPORT_ORIGIN=http://127.0.0.1:8000
```

如果后端端口不是 8000，需要同时更新 `frontend/vite.config.ts` 的 proxy target 和这个报告 origin。

> 修改了 `src/canary/schemas.py` 或 API 路由的响应模型后，请重新生成 TS 类型：
> ```bash
> npm --prefix frontend run generate:api
> ```

### 打包前端进 Python 包

构建产物落到 `src/canary/web/`，`pyproject.toml` 已将 `templates/*.html`、`report_assets/*.js`、`web/index.html` 和 `web/assets/*` 声明为 package data，因此 `pip install` 后即可单进程运行：

```bash
npm --prefix frontend run build
PYTHONPATH=src CANARY_MOCK=1 python3 -m canary.app
```

### 配置管理

配置保存在项目根目录 `.env`，运行 `canary-init` 可生成本地配置：

```text
=== Canary - Local Configuration / 本地配置 ===
    Local address / 本机地址: 127.0.0.1
  Port / 端口 [8000]:
```

按回车使用默认端口，然后运行 `canary`。如果 `.env` 已存在，向导会先询问是否覆盖。

也可以复制配置样例后编辑：

```bash
cp .env.example .env
```

配置优先级为 **环境变量 > `.env` > 代码默认值**。例如 `CANARY_MOCK=1 canary` 会临时启用 Mock 模式。

采样数据库默认保存在 `data/platform.sqlite3`，报告保存在 `artifacts/reports/`。高级配置见 `.env.example`。

#### 常用环境变量

| 变量 | 作用 |
|---|---|
| `CANARY_MOCK=1` | 使用 Mock adapter，无需真实 iOS 设备 |
| `CANARY_PORT=8000` | 指定服务端口 |
| `CANARY_DEVICE_SELECTOR=auto|udid|tunnel` | 强制真机命令用 UDID 或 tunnel |
| `CANARY_PREFER_TUNNEL=0|1` | iOS 17+ DVT 服务是否优先走 tunnel，默认 `1` |
| `CANARY_PYTHON=/path/to/python` | 指定运行 pymobiledevice3 的 Python 解释器 |
| `CANARY_SYSMON_INTERVAL_MS=1000` | sysmon 采样间隔 |
| `CANARY_PID_REFRESH_SECONDS=5` | 目标 App PID 轮询间隔 |



### API 认证

可选的 `CANARY_API_TOKEN` 用于普通 API 与 WebSocket 认证，在 `.env` 中设置：

```dotenv
CANARY_API_TOKEN=your-secret-token
```

HTTP 请求使用 `Authorization: Bearer <token>` 或 `?token=...`。浏览器首次访问 `http://127.0.0.1:8000/?token=...` 后会将 token 缓存到 `sessionStorage`，后续 API 请求和 WebSocket 自动携带。

页面、报告、静态资源、health 和 bootstrap 保持现有的免认证访问行为。未设置 token 时，接口无需认证。

### iOS 17+ Tunnel 说明

设备系统在 iOS 17+ 时，CPU、内存、FPS、应用耗电、PID 解析等 DVT 能力通常依赖 trusted tunnel。代码默认 `CANARY_PREFER_TUNNEL=1`，iOS 17+ 的 developer/DVT 命令会优先使用 `--tunnel <UDID>`。平台支持两种方式：

1. 提前在系统里启动 `pymobiledevice3 remote tunneld`
2. 在页面里点「启动 Tunneld」托管后台进程；托管模式实际运行 `sudo -n python -m pymobiledevice3 remote tunneld`，不会交互输入密码，当前终端没有 sudo 缓存时请改用手动命令

推荐步骤：

1. 插上手机，确认 `pymobiledevice3 usbmux list` 能看到设备
2. **新开一个终端窗口**，以管理员权限运行（该进程需保持运行，不要关闭此窗口）：
   ```bash
   sudo python3 -m pymobiledevice3 remote tunneld
   ```
3. 打开目标 App 并保持在前台
4. 回到网页点击「开始采集」

### 运行测试

```bash
# 后端单元 / 集成测试
pip install -e ".[device,test]"
PYTHONPATH=src pytest -v

# 前端单元测试 (Vitest)
npm --prefix frontend run test

# 前端生产构建（CI 推荐顺序）
npm --prefix frontend run build

# 前端 E2E (Playwright)：需先构建前端，并在 8000 端口启动 Mock 后端
npm --prefix frontend run build

# 终端 1
PYTHONPATH=src CANARY_MOCK=1 CANARY_PORT=8000 python3 -m canary.app

# 终端 2
npm --prefix frontend run test:e2e
```

### 许可证

本项目使用 [GPL-3.0](LICENSE) 许可证发布。

### 更多信息

- [新手入门 / Getting Started](GETTING_STARTED.md)
- [更新日志 / Changelog](CHANGELOG.md)
- [贡献指南 / Contributing](CONTRIBUTING.md)

---

<a id="english"></a>

## English

A real-time **iOS performance monitoring platform, native iOS 17+ support**.

### Features

- **Real-time Metrics** — CPU, memory, network, FPS, app energy, and battery temperature
- **Web Console** — Browser-based UI with WebSocket live streaming
- **Device & App Discovery** — Auto-detect USB-connected devices, one-click app selection
- **iOS 17+ Tunnel Support** — DVT capabilities prefer trusted tunnel automatically
- **Session Management** — Create/stop/delete sessions, heartbeat detection, auto-stop on client disconnect
- **Threshold Alerts** — Custom CPU, memory, and battery-temperature thresholds with real-time alerts
- **HTML Reports** — Self-contained ECharts reports with chart data, metric gaps, logs, and alerts
- **Session Comparison** — Side-by-side comparison of multiple sessions
- **Mock Mode** — Full UI experience without a real device
- **PID Monitoring** — Automatically handles app exit/restart without manual intervention
- **Auto Retry** — Process-bound streams retry on failure (up to 3 times) and record metric gaps


### Tech Stack

- **Backend**: Python 3.11+ / FastAPI / uvicorn / WebSocket / Pydantic v2
- **Frontend**: React 19 / TypeScript 5 / Vite 5 / React Router 7 / TanStack Query 5 / openapi-fetch / ECharts
- **Type Contract**: Backend OpenAPI → `openapi-typescript` auto-generates `frontend/src/api/schema.ts`, shared by both sides
- **Database**: SQLite (WAL mode)
- **Device Interaction**: pymobiledevice3 CLI
- **Testing**: pytest (backend) / Vitest (frontend unit) / Playwright (frontend E2E)

### Architecture

```
┌─────────────────────────────────────────────────┐
│                  Web Browser                     │
│            (WebSocket live stream)               │
└──────────────────────┬──────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────┐
│              FastAPI Server                       │
│  ┌──────────┐ ┌───────────┐ ┌────────────────┐  │
│  │ Session   │ │ Event Bus │ │ Report Engine  │  │
│  │ Manager   │ │           │ │                │  │
│  └─────┬────┘ └───────────┘ └────────────────┘  │
│        │                                         │
│  ┌─────▼──────────────────────────────────────┐  │
│  │           Adapter Layer                     │  │
│  │  ┌─────────────────┐ ┌──────────────────┐  │  │
│  │  │ Pymobiledevice3 │ │  Mock Adapter    │  │  │
│  │  │   CLI Adapter   │ │  (simulated)     │  │  │
│  │  └────────┬────────┘ └──────────────────┘  │  │
│  └───────────┼────────────────────────────────┘  │
└──────────────┼───────────────────────────────────┘
               │
┌──────────────▼───────────────────────────────────┐
│          pymobiledevice3 CLI                      │
│     (USB → iOS Device)                            │
└──────────────────────────────────────────────────┘
```

### Quick Start

**Requirements**: Python 3.11+; Node.js 18+ if you develop or rebuild the frontend

```bash
# 1. Clone the repository
git clone https://github.com/GuLu-Mi/Canary.git
cd canary

# 2. Install dependencies
pip install -e ".[device]"

# If you don't need a real iOS device (Mock mode), just run:
pip install -e .

# 3. Initialize configuration (interactive wizard)
canary-init

# 4. Start the platform
canary

# Or try Mock mode (no real device needed)
CANARY_MOCK=1 canary
```

Open your browser at `http://127.0.0.1:8000`.

The repository normally includes a runnable frontend build. If you cleaned `src/canary/web/`, changed frontend code, or see `Frontend assets are missing`, run:

```bash
npm --prefix frontend install
npm --prefix frontend run build
```

Mock mode shows one `Mock iPhone 16 Pro`; the app list contains `com.demo.shopping`, `com.demo.video`, and `com.demo.superapp`.

> **Note**: For iOS 17+ devices, DVT metrics usually require a trusted tunnel first. See [iOS 17+ Tunnel](#ios-17-tunnel).

### Metrics, Reports, And Alerts

- **CPU**: `cpu_usage`, normalized to 0~100 when CPU core count is known; otherwise Canary keeps the raw pymobiledevice3 value.
- **Memory**: `phys_footprint_mb` and `resident_size_mb`; the memory threshold maps to `phys_footprint_mb`.
- **Network**: `app_network_kbps`, aggregated by pcapd in roughly one-second KB/s windows; idle windows emit 0.
- **FPS**: `app_fps`.
- **Energy**: `app_energy_impact` and `battery_temp_c`; this is not battery percentage.
- **Threshold alerts**: blank fields disable the alert; CPU threshold is capped at 100; repeated alerts for the same metric are throttled to one every 10 seconds.
- **Session compare**: supports terminal `finished` and `error` sessions, comparing average, peak, and "right minus left" deltas.

### Frontend Architecture

The frontend is a standalone React + Vite project, but **the user-facing runtime is still a single FastAPI process**:

- **Development**: The Vite dev server (default `http://127.0.0.1:5173`) runs alongside FastAPI (default `http://127.0.0.1:8000`). Vite proxies `/api` and `/ws` to the backend; standalone HTML reports point back to 8000 through `VITE_CANARY_REPORT_ORIGIN`.
- **Production**: The repository includes a built SPA; `npm --prefix frontend run build` refreshes `src/canary/web/` (`index.html` + `assets/`). FastAPI then:
  - mounts `/assets/*` via `StaticFiles` from `web/assets/`;
  - serves `/`, `/reports`, and any unmatched non-API path with `web/index.html` (SPA fallback);
  - keeps `/reports/{session_id}` rendered by Python as a **self-contained HTML report** that embeds `report_assets/echarts.min.js`, chart payloads, metric gaps, logs, and alerts.
- **Type contract**: `scripts/export_openapi.py` dumps the OpenAPI schema. `npm run generate:api` regenerates `src/api/schema.ts`, which together with `openapi-fetch` gives the frontend an end-to-end typed API client.
- **Key backend endpoints**:
  - `GET /api/bootstrap` — replaces the old `window.__APP_STATE__` Jinja injection; fetched once at app startup.
  - `GET /api/reports/sessions` — used by `/reports`, returns the full session history (unlike `/api/sessions`, which defaults to the latest 100).

### Frontend Development

```bash
# Terminal 1: start the backend in mock mode
PYTHONPATH=src CANARY_MOCK=1 CANARY_PORT=8000 python3 -m canary.app

# Terminal 2: start the Vite dev server
npm --prefix frontend install
npm --prefix frontend run dev
```

Open `http://127.0.0.1:5173`.

`frontend/.env.development` defaults to:

```bash
VITE_CANARY_REPORT_ORIGIN=http://127.0.0.1:8000
```

If the backend is not on port 8000, update both `frontend/vite.config.ts` proxy targets and this report origin.

> After editing `src/canary/schemas.py` or any API route's `response_model`, regenerate the TS types:
> ```bash
> npm --prefix frontend run generate:api
> ```

### Build Frontend Into The Python Package

Build output lands in `src/canary/web/`. `pyproject.toml` declares `templates/*.html`, `report_assets/*.js`, `web/index.html`, and `web/assets/*` as package data, so `pip install` is enough to ship the SPA and standalone report runtime inside the wheel:

```bash
npm --prefix frontend run build
PYTHONPATH=src CANARY_MOCK=1 python3 -m canary.app
```

### Configuration

Settings live in `.env` at the project root. Run `canary-init` to choose a local port (default 8000) and create the file; then run `canary`. The wizard asks before overwriting an existing `.env`.

Alternatively, copy and edit the sample:

```bash
cp .env.example .env
```

Priority: **environment variables > `.env` > code defaults**. For example, `CANARY_MOCK=1 canary` temporarily enables Mock mode.

The local database defaults to `data/platform.sqlite3`, and reports go to `artifacts/reports/`. See `.env.example` for advanced settings.

#### Common Environment Variables

| Variable | Purpose |
|---|---|
| `CANARY_MOCK=1` | Use the Mock adapter without a real iOS device |
| `CANARY_PORT=8000` | Override the backend port |
| `CANARY_DEVICE_SELECTOR=auto|udid|tunnel` | Force real-device commands to use UDID or tunnel |
| `CANARY_PREFER_TUNNEL=0|1` | Prefer tunnel for iOS 17+ DVT services; default is `1` |
| `CANARY_PYTHON=/path/to/python` | Python interpreter used to run pymobiledevice3 |
| `CANARY_SYSMON_INTERVAL_MS=1000` | sysmon sampling interval |
| `CANARY_PID_REFRESH_SECONDS=5` | target app PID polling interval |



### API Authentication

Optionally set `CANARY_API_TOKEN` in `.env` to authenticate regular API calls and WebSockets:

```dotenv
CANARY_API_TOKEN=your-secret-token
```

HTTP accepts `Authorization: Bearer <token>` or `?token=...`. Visit `http://127.0.0.1:8000/?token=...` once; the frontend caches it in `sessionStorage` and attaches it to later API requests and WebSocket URLs.

Pages, reports, static assets, health, and bootstrap retain their existing unauthenticated access. Without a token, endpoints require no authentication.

### iOS 17+ Tunnel

On iOS 17+, DVT capabilities such as CPU, memory, FPS, app energy, and PID lookup usually require a trusted tunnel. Canary defaults to `CANARY_PREFER_TUNNEL=1`, so iOS 17+ developer/DVT commands prefer `--tunnel <UDID>`. Two options:

1. Start `pymobiledevice3 remote tunneld` beforehand
2. Click "Start Tunneld" in the web UI; managed mode runs `sudo -n python -m pymobiledevice3 remote tunneld`, so it never asks for a password interactively. If the current terminal has no sudo timestamp, use the manual command instead.

Recommended steps:

1. Connect your iPhone and verify with `pymobiledevice3 usbmux list`
2. **Open a new terminal window** and run with admin privileges (keep this process running):
   ```bash
   sudo python3 -m pymobiledevice3 remote tunneld
   ```
3. Open the target app and keep it in the foreground
4. Go to the web UI and click "Start Session"

### Running Tests

```bash
# Backend unit / integration tests
pip install -e ".[device,test]"
PYTHONPATH=src pytest -v

# Frontend unit tests (Vitest)
npm --prefix frontend run test

# Frontend production build (recommended order in CI)
npm --prefix frontend run build

# Frontend E2E (Playwright): build frontend assets and start the mock backend on port 8000 first
npm --prefix frontend run build

# Terminal 1
PYTHONPATH=src CANARY_MOCK=1 CANARY_PORT=8000 python3 -m canary.app

# Terminal 2
npm --prefix frontend run test:e2e
```

### License

This project is licensed under [GPL-3.0](LICENSE).

### More Info

- [Getting Started](GETTING_STARTED.md)
- [Changelog](CHANGELOG.md)
- [Contributing Guide](CONTRIBUTING.md)
