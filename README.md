# Canary

[English](#english) | [中文](#中文)

---

<a id="中文"></a>

## 中文

基于 [pymobiledevice3](https://github.com/doronz88/pymobiledevice3) 的 **iOS 实时性能采集平台，支持 iOS 17+**。

### 功能特性

- **实时采集** — CPU、内存、电池、网络、FPS 五大指标
- **Web 控制台** — 浏览器打开即用，WebSocket 实时推送
- **设备与应用发现** — USB 连接自动识别设备，一键选择目标 App
- **iOS 17+ Tunnel 支持** — 原生兼容 iOS 17 的 tunnel 机制
- **会话管理** — 创建/停止/删除，心跳检测，客户端断连自动停止
- **阈值告警** — 自定义 CPU/内存等指标阈值，超标实时告警
- **HTML 报告** — 自包含 SVG 图表报告，可离线查看
- **会话对比** — 多次采集结果横向对比
- **分布式模式** — 采集节点 + 中心平台，多机协作
- **Mock 模式** — 无需真实设备即可体验完整 UI 和流程
- **PID 动态监测** — App 退出或重启时自动处理，无需手动干预
- **采集流自动重试** — 采集中断自动重试（最多 3 次），提升稳定性

### 技术栈

- **后端**: Python 3.11+ / FastAPI / uvicorn / WebSocket
- **前端**: React / TypeScript / Vite
- **数据库**: SQLite（WAL 模式）
- **设备交互**: pymobiledevice3 CLI

### 架构

```
┌─────────────────────────────────────────────────┐
│                  Web 浏览器                       │
│            (WebSocket 实时数据流)                  │
└──────────────────────┬──────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────┐
│              FastAPI 服务端                       │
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

**环境要求**: Python 3.11+

```bash
# 1. 克隆项目
git clone https://github.com/GuLu-Mi/Canary/.git
cd canary

# 2. 安装依赖
pip install -e ".[device]"

# 如不需连接真实的 iOS 设备 (Mock 模式)，只需要执行：
pip install -e .

# 3. 初始化配置（交互式向导，按提示操作即可）
canary-init

# 4. 启动
canary --profile standalone

# 或使用 Mock 模式体验（无需真实设备）
CANARY_MOCK=1 canary --profile standalone
```

打开浏览器访问 `http://127.0.0.1:8000`。

> **注意**：如果设备系统为 iOS 17+，启动前还需先开启 Tunnel 服务，详见 [iOS 17+ Tunnel 说明](#ios-17-tunnel-说明)。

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

### 配置管理

项目通过 `.env` 配置文件管理启动参数。

#### 方式一：交互式向导（推荐）

运行 `canary-init`，按提示选择角色并填写参数，向导会自动生成对应的 `.env.{role}` 文件：

```bash
$ canary-init

=== Canary - Configuration Wizard ===

  Select role / 选择角色:
    1) control      - Control server / 中控服务端
    2) collector    - Collector node / 采集节点
    3) standalone   - Standalone mode / 单机模式
  > 2

  Host / 绑定地址 [127.0.0.1]:
  Port / 端口 [8000]:
  Node ID / 节点标识 [MacBook-Pro]:
  ...

  Configuration saved to / 配置已保存至:
    .env.collector
```

#### 方式二：手动编辑

项目提供了示例文件，复制后修改即可：

```bash
# 中控服务端
cp .env.control.example .env.control

# 采集节点
cp .env.collector.example .env.collector
```

用任意文本编辑器（记事本、VS Code 等）打开 `.env.control` 或 `.env.collector`，修改对应的值。

#### 配置优先级

**环境变量 > `.env.{profile}` 文件 > `.env` 文件 > 代码默认值**

这意味着在 CI/Docker 等场景中，环境变量仍然可以覆盖文件中的配置。

### 分布式模式

支持把项目拆成「中心平台 + 采集节点」两种角色：

- **中心平台 (control)**: 不直接连接手机，汇总节点心跳、共享报告和历史会话
- **采集节点 (collector)**: 只识别本机 iPhone，采集结束后自动同步报告到中心

#### 启动中心平台

```bash
# 先生成配置（仅首次）
canary-init    # 选择 control

# 启动
canary --profile control  
```

<details>
<summary>或使用环境变量（无需配置文件）</summary>

```bash
CANARY_ROLE=control \
CANARY_HOST=0.0.0.0 \
CANARY_PORT=8000 \
CANARY_AGENT_TOKEN=shared-secret \
canary
```
</details>

#### 启动采集节点

```bash
# 先生成配置（仅首次）
canary-init    # 选择 collector，填入中控地址等信息

# 启动
canary --profile collector
```

<details>
<summary>或使用环境变量（无需配置文件）</summary>

```bash
CANARY_ROLE=collector \
CANARY_NODE_ID=mac-mini-a \
CANARY_NODE_NAME="Mac mini A" \
CANARY_CENTER_URL=http://your-control-plane:8000 \
CANARY_AGENT_TOKEN=shared-secret \
canary
```
</details>

### API 认证

平台支持通过 `CANARY_API_TOKEN` 保护 HTTP 和 WebSocket 接口。设置后，所有 API 请求需携带此 Token 才能访问：

```bash
# 在 .env 文件或环境变量中设置
CANARY_API_TOKEN=your-secret-token
```

未设置时接口无需认证（适合本地开发和 Mock 模式）。

### iOS 17+ Tunnel 说明

设备系统在 iOS 17+，很多 DVT 能力依赖 tunnel。平台支持两种方式：

1. 提前在系统里启动 `pymobiledevice3 remote tunneld`
2. 在页面里点「启动 Tunneld」托管后台进程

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
npm --prefix frontend run test
npm --prefix frontend run build
PYTHONPATH=src pytest -v
```

### 许可证

本项目使用 [GPL-3.0](LICENSE) 许可证发布。

### 更多信息

- [更新日志 / Changelog](CHANGELOG.md)
- [贡献指南 / Contributing](CONTRIBUTING.md)

---

<a id="english"></a>

## English

A real-time **iOS performance monitoring platform, native iOS 17+ support**.

### Features

- **Real-time Metrics** — CPU, Memory, Battery, Network, FPS
- **Web Console** — Browser-based UI with WebSocket live streaming
- **Device & App Discovery** — Auto-detect USB-connected devices, one-click app selection
- **iOS 17+ Tunnel Support** — Native compatibility with iOS 17 tunnel mechanism
- **Session Management** — Create/stop/delete sessions, heartbeat detection, auto-stop on client disconnect
- **Threshold Alerts** — Custom thresholds for CPU/memory/etc. with real-time alerts
- **HTML Reports** — Self-contained SVG chart reports, viewable offline
- **Session Comparison** — Side-by-side comparison of multiple sessions
- **Distributed Mode** — Collector nodes + control plane for multi-machine setups
- **Mock Mode** — Full UI experience without a real device
- **PID Monitoring** — Automatically handles app exit/restart without manual intervention
- **Auto Retry** — Collection stream auto-retries on failure (up to 3 times)


### Tech Stack

- **Backend**: Python 3.11+ / FastAPI / uvicorn / WebSocket
- **Frontend**: React / TypeScript / Vite
- **Database**: SQLite (WAL mode)
- **Device Interaction**: pymobiledevice3 CLI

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

**Requirements**: Python 3.11+

```bash
# 1. Clone the repository
git clone https://github.com/GuLu-Mi/Canary/.git
cd canary

# 2. Install dependencies
pip install -e ".[device]"

# If you don't need a real iOS device (Mock mode), just run:
pip install -e .

# 3. Initialize configuration (interactive wizard)
canary-init

# 4. Start the platform
canary --profile standalone

# Or try Mock mode (no real device needed)
CANARY_MOCK=1 canary --profile standalone
```

Open your browser at `http://127.0.0.1:8000`.

> **Note**: For iOS 17+ devices, you must start the Tunnel service first. See [iOS 17+ Tunnel](#ios-17-tunnel).

### Frontend Development

```bash
PYTHONPATH=src CANARY_MOCK=1 CANARY_PORT=8000 python3 -m canary.app --profile standalone
npm --prefix frontend install
npm --prefix frontend run dev
```

Open `http://127.0.0.1:5173`.

### Build Frontend Into The Python Package

```bash
npm --prefix frontend run build
PYTHONPATH=src CANARY_MOCK=1 python3 -m canary.app --profile standalone
```

### Configuration

The project uses `.env` profile files to manage startup parameters. No more manual `export` / `set` before every launch.

#### Option 1: Interactive Wizard (Recommended)

Run `canary-init` and follow the prompts. The wizard generates a `.env.{role}` file automatically:

```bash
$ canary-init

=== Canary - Configuration Wizard ===

  Select role / 选择角色:
    1) control      - Control server / 中控服务端
    2) collector    - Collector node / 采集节点
    3) standalone   - Standalone mode / 单机模式
  > 2

  Host / 绑定地址 [127.0.0.1]:
  Port / 端口 [8000]:
  Node ID / 节点标识 [MacBook-Pro]:
  ...

  Configuration saved to / 配置已保存至:
    .env.collector
```

#### Option 2: Manual Editing

Copy the provided example files and edit them with any text editor:

```bash
# Control server
cp .env.control.example .env.control

# Collector node
cp .env.collector.example .env.collector
```

#### Configuration Priority

**Environment variables > `.env.{profile}` file > `.env` file > Code defaults**

Environment variables always take precedence, so CI/Docker workflows remain unaffected.

### Distributed Mode

The platform supports a **control plane + collector nodes** architecture:

- **Control Plane**: Aggregates heartbeats, shared reports, and session history from all nodes
- **Collector Node**: Detects locally connected iPhones, auto-syncs reports to the control plane

#### Start Control Plane

```bash
# Generate config (first time only)
canary-init    # select control

# Start
canary --profile control
```

<details>
<summary>Or use environment variables (no config file needed)</summary>

```bash
CANARY_ROLE=control \
CANARY_HOST=0.0.0.0 \
CANARY_PORT=8000 \
CANARY_AGENT_TOKEN=shared-secret \
canary
```
</details>

#### Start Collector Node

```bash
# Generate config (first time only)
canary-init    # select collector, fill in center URL etc.

# Start
canary --profile collector
```

<details>
<summary>Or use environment variables (no config file needed)</summary>

```bash
CANARY_ROLE=collector \
CANARY_NODE_ID=mac-mini-a \
CANARY_NODE_NAME="Mac mini A" \
CANARY_CENTER_URL=http://your-control-plane:8000 \
CANARY_AGENT_TOKEN=shared-secret \
canary
```
</details>

### API Authentication

The platform supports securing HTTP and WebSocket endpoints with `CANARY_API_TOKEN`. When set, all API requests must include this token:

```bash
# Set in .env file or as environment variable
CANARY_API_TOKEN=your-secret-token
```

When not set, endpoints are open (suitable for local development and Mock mode).

### iOS 17+ Tunnel

The device system is on iOS 17+ requires a tunnel for most DVT capabilities. Two options:

1. Start `pymobiledevice3 remote tunneld` beforehand
2. Click "Start Tunneld" in the web UI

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
npm --prefix frontend run test
npm --prefix frontend run build
PYTHONPATH=src pytest -v
```

### License

This project is licensed under [GPL-3.0](LICENSE).

### More Info

- [Changelog](CHANGELOG.md)
- [Contributing Guide](CONTRIBUTING.md)
