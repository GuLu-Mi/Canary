# 新手入门 / Getting Started

[中文](#中文) | [English](#english)

本指南面向**第一次接触本项目**的同学，从零开始把你带到「能在浏览器里看到 Canary、能跑通一次采集、能动手改前端」的状态。预计阅读 + 实操 30 ~ 60 分钟。

This guide is written for **first-time contributors and users**. It takes you from an empty machine to "Canary running in the browser, one successful collection finished, and the frontend ready for editing" — roughly 30 to 60 minutes including hands-on steps.

---

<a id="中文"></a>

## 中文

### 目录

1. [第 0 步：你需要准备什么](#0-你需要准备什么)
2. [第 1 步：拿到代码、看懂仓库布局](#1-拿到代码看懂仓库布局)
3. [第 2 步：创建 Python 虚拟环境并安装依赖](#2-创建-python-虚拟环境并安装依赖)
4. [第 3 步：零设备 Mock 模式 5 分钟体验](#3-零设备-mock-模式-5-分钟体验)
5. [第 4 步：连接真实 iOS 设备](#4-连接真实-ios-设备)
6. [第 5 步：生成与查看报告 / 阈值告警 / 会话对比](#5-生成与查看报告--阈值告警--会话对比)
7. [第 6 步：前端开发模式（修改 UI 时使用）](#6-前端开发模式修改-ui-时使用)
8. [第 7 步：构建并把前端嵌入 Python 包](#7-构建并把前端嵌入-python-包)
9. [第 8 步：本地配置与访问认证](#8-本地配置与访问认证)
10. [第 9 步：跑测试与提 PR](#9-跑测试与提-pr)
11. [常见问题 FAQ](#常见问题-faq)
12. [下一步去哪](#下一步去哪)

---

### 0. 你需要准备什么

**操作系统**

- **macOS 13+**：首选平台，pymobiledevice3 与 iOS 通信支持最完整
- **Linux**：可用，但需要自行安装 `libimobiledevice` / `usbmuxd` 系统包，并确保 `usbmuxd` 服务在跑
- **Windows**：仅推荐用 Mock 模式做前端 / 后端逻辑开发；真机采集需要 iTunes 提供的 USB 驱动，且 iOS 17+ tunneld 在 Windows 上未稳定支持

**软件**

| 软件 | 版本 | 用途 | 检查 |
| --- | --- | --- | --- |
| Python | 3.11+ | 运行后端 | `python3 --version` |
| Node.js | 20+ | 前端开发与构建 | `node --version` |
| npm | 10+（随 Node 一同安装） | 安装前端依赖 | `npm --version` |
| Git | 任意现代版本 | 拉代码、提 PR | `git --version` |

> 如果 `python3 --version` 显示低于 3.11，推荐用 [pyenv](https://github.com/pyenv/pyenv) 安装 3.11：
> ```bash
> brew install pyenv
> pyenv install 3.11.9
> pyenv local 3.11.9
> ```
> Node 推荐用 [nvm](https://github.com/nvm-sh/nvm)：`nvm install 20 && nvm use 20`。

**硬件（可选，做真机采集才需要）**

- 一台 iPhone / iPad，iOS 13 以上即可，iOS 17+ 走 tunnel 流程
- 一根**数据线**（带数据传输能力，不是只能充电的线）
- 在 iOS 设备上：
  - 解锁屏幕
  - 信任此电脑（首次插上时弹窗）
  - **iOS 16+** 还需在 **设置 → 隐私与安全性 → 开发者模式** 中开启「开发者模式」并重启

---

### 1. 拿到代码、看懂仓库布局

```bash
git clone https://github.com/GuLu-Mi/Canary.git
cd canary
```

仓库主要目录：

```
canary/
├── src/canary/              # Python 后端源码
│   ├── app.py               # FastAPI 应用与所有路由（HTTP + WebSocket）
│   ├── cli.py               # canary-init 交互式配置向导
│   ├── settings.py          # 环境变量与 .env 配置
│   ├── runtime.py           # 进程启动后构造的运行时对象（数据库、事件总线、报告引擎等）
│   ├── session_runner.py    # 一次采集会话的生命周期、PID 监测、重试逻辑
│   ├── metric_stream_helper.py # 网络/FPS 采集 helper（由真机 adapter 子进程调用）
│   ├── adapters/
│   │   ├── mock.py          # Mock 适配器：无设备时生成模拟数据
│   │   └── pymobiledevice3_cli.py  # 通过 pymobiledevice3 CLI 与 iOS 通信
│   ├── templates/report.html # 自包含 HTML 报告模板（仅这一个仍由 Python 渲染）
│   ├── report_assets/       # 报告页内嵌运行时（例如 echarts.min.js）
│   └── web/                 # 前端构建产物落点（仓库带一份可启动产物，build 会刷新）
├── frontend/                # 独立的 React + Vite 工程
│   ├── src/
│   │   ├── routes/          # DashboardPage / ReportsPage
│   │   ├── components/      # 所有 UI 组件
│   │   ├── hooks/           # useLiveSession、useSessions、useBootstrap 等
│   │   ├── lib/             # 纯函数：图表、格式化、状态、会话事件 reducer
│   │   ├── api/             # 类型化 API 客户端（openapi-fetch + schema.ts）
│   │   └── styles/app.css   # 全部样式
│   ├── e2e/                 # Playwright E2E 用例
│   └── vite.config.ts       # 构建输出 → ../src/canary/web/
├── scripts/export_openapi.py# 把后端 OpenAPI schema 导出给前端生成 TS 类型
├── tests/                   # pytest 后端测试
├── data/                    # 运行时数据库（自动生成，已被 .gitignore）
├── artifacts/               # 报告产物（自动生成，已被 .gitignore）
└── pyproject.toml
```

> `data/` 和 `artifacts/` 第一次启动后才会出现，包含 SQLite 文件、采集报告等本地状态。**清理后再启动 = 全新环境**。

---

### 2. 创建 Python 虚拟环境并安装依赖

强烈建议为本项目单独建一个虚拟环境，避免污染系统 Python：

```bash
python3 -m venv .venv
source .venv/bin/activate    # Windows 上是 .venv\Scripts\activate
```

激活后，命令提示符前会出现 `(.venv)`。

**只想跑 Mock 模式 / 后端逻辑：**

```bash
pip install -e .
```

**还要连真机采集：**

```bash
pip install -e ".[device]"
```

`device` 这个 extras 会额外装上 `pymobiledevice3>=4.0.0`。

**前端依赖：**

```bash
npm --prefix frontend install
```

验证安装：

```bash
canary --help                # 应该能看到帮助信息
which canary-init            # 验证 wizard 命令安装成功
```

> `canary-init` 是交互式配置向导，不是 argparse 命令；不要用 `canary-init --help` 做探活，否则它会直接进入问答流程。

---

### 3. 零设备 Mock 模式 5 分钟体验

Mock 模式不依赖任何 iOS 设备，是验证项目能跑、熟悉 UI、调试前端最快的方式。

**前置：确认有前端构建产物**：

```bash
npm --prefix frontend run build
```

仓库通常已经带一份可启动的 `src/canary/web/index.html` 与 `src/canary/web/assets/`。如果你是全新构建、刚改过前端，或看到 503「Frontend assets are missing」，再跑上面的 build 刷新它们。

**启动：**

```bash
CANARY_MOCK=1 canary
```

输出里看到类似：

```
Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
```

打开浏览器 `http://127.0.0.1:8000`，操作流程：

1. 顶部「Adapter」徽章应该显示 `mock`
2. 左侧「设备」下拉应该出现一台 `Mock iPhone`，点击选中
3. 「应用」下拉里会出现几个模拟 App，比如 `com.demo.shopping`、`com.demo.video`、`com.demo.superapp`，选一个
4. 「采集指标」勾选 **CPU / 内存 / 网络 / 屏幕帧率 / 耗电**（默认全部勾选）
5. 点击「**开始采集**」
6. 右侧详情面板会切到该会话，CPU、内存、网络等曲线开始实时绘制
7. 等 30 ~ 60 秒后点「**停止**」
8. 侧栏「**档案**」（`/reports`）会列出这次会话，点击记录进入详情；顶部「**导出**」可下载自包含 HTML，或打印 / 保存 PDF。图表分别缩放，时间轴结束于本次采集的实际结束时间。

**整个过程中实际发生了什么？**

- 浏览器加载 SPA 后，先调 `GET /api/bootstrap` 拿本机 adapter 模式、默认指标等
- 选中设备后调 `GET /api/devices/{udid}/apps` 拉应用列表
- 点「开始采集」时前端 `POST /api/sessions`，后端创建会话并启动后台采集任务
- 详情面板开启 WebSocket `ws://127.0.0.1:8000/ws/sessions/{id}`，Mock 适配器每秒推送一条指标，前端 reducer 累积成时间序列绘图
- 「停止」走 `POST /api/sessions/{id}/stop`，前端 freeze 当前快照、关闭 WS、轮询 `/api/sessions/{id}` 直到状态变 `finished`
- 报告由后端从数据库读出聚合数据、用 `templates/report.html` 渲染为自包含 HTML

> **快速重置**：`Ctrl+C` 停止后端，删除 `data/` 与 `artifacts/` 文件夹即可清空所有历史会话。

---

### 4. 连接真实 iOS 设备

走完 Mock 流程后再来真机，会顺利很多。

**4.1 确认设备能被识别**

插上 iPhone，确保已解锁、已点过「信任此电脑」，运行：

```bash
pymobiledevice3 usbmux list
```

应能看到一行包含 UDID、设备名的输出。如果报错或为空：

- 拔插数据线、换 USB 端口
- 关掉 iCloud 同步类后台进程
- macOS 系统设置里检查「隐私与安全性 → USB 配件」权限

**4.2 iOS 16+ 开发者模式**

在 iPhone 上：**设置 → 隐私与安全性 → 开发者模式 → 打开 → 重启**。重启后才会生效。

**4.3 iOS 17+ Tunnel（核心步骤）**

iOS 17 起，CPU、内存、FPS、应用耗电、PID 解析等 DVT 能力通常**必须**经过 trusted tunnel。代码默认 `CANARY_PREFER_TUNNEL=1`：当设备版本是 iOS 17+ 且调用 developer/DVT 服务时，会优先用 `--tunnel <UDID>`；普通设备列表仍来自 `usbmux list`。

**方式 A：单独开一个终端窗口，手动启动 tunneld（推荐，最稳定）**

选择 iOS 17+ 真机后，如果隧道尚未启动，创建页会持续显示启动指引。点击「复制命令」，在终端执行该命令并保持终端运行，再点击「重新检查连接」。页面给出的命令使用当前项目配置的 Python 路径，优先复制该命令。

```bash
sudo python3 -m pymobiledevice3 remote tunneld
```

- 必须 `sudo`（要创建 TUN/TAP 接口）
- **保持这个窗口运行不要关闭**，整个采集期间都需要它
- 第一次运行会要求输入密码

**方式 B：网页里点「启动 Tunneld」按钮（托管模式）**

- 在 Canary 首页右上角找到「启动 Tunneld」
- 后端会以子进程方式运行 `sudo -n python -m pymobiledevice3 remote tunneld`
- `-n` 表示**不会弹出交互式密码输入**；如果当前终端没有 sudo 缓存、也没有配置免密 sudo，这个按钮会失败并提示你改用手动命令
- 优点：少开一个终端；缺点：Canary 退出时托管的 tunneld 也会被回收

**4.4 启动 Canary 后做一次真机采集**

```bash
# 关掉 Mock 环境变量（如果之前设置过）
unset CANARY_MOCK

# 启动后端
canary
```

浏览器打开 `http://127.0.0.1:8000`：

1. Adapter 徽章应该显示 `pymobiledevice3`，不再是 `mock`
2. 设备下拉里应该出现你的真机
3. 应用下拉里会列出已安装的 App（首次拉取可能 5 ~ 10 秒）
4. **把目标 App 保持在前台**（很多 DVT 指标只在 App 前台时有数据）
5. 勾选指标，点「开始采集」

**iOS 17+ 没看到数据？检查清单：**

- tunneld 终端窗口是否还在跑？
- App 是不是被切到后台或被系统休眠了？
- 目标 App 的 PID 能否解析？先试：
  ```bash
  pymobiledevice3 developer dvt process-id-for-bundle-id --tunnel <UDID> <bundle_id>
  ```
- sysmon 能否单独产出 JSONL？把上一步得到的 PID 填进去：
  ```bash
  pymobiledevice3 developer dvt sysmon process monitor process \
    --tunnel <UDID> \
    --filter pid=<PID> \
    --choose first \
    --interval 1000 \
    --key pid \
    --key cpuUsage \
    --key physFootprint \
    --output /tmp/canary-sysmon.jsonl
  ```
  如果这两步都没有数据，问题通常在 pymobiledevice3 / Developer Mode / tunnel，而不是 Canary 本身。

**可选调试环境变量：**

- `CANARY_DEVICE_SELECTOR=auto|udid|tunnel`：强制真机命令用 UDID 或 tunnel；默认 `auto`
- `CANARY_PREFER_TUNNEL=0|1`：iOS 17+ DVT 服务是否优先走 tunnel；默认 `1`
- `CANARY_PYTHON=/path/to/python`：指定运行 pymobiledevice3 的 Python 解释器，常用于 `.venv`
- `CANARY_SYSMON_INTERVAL_MS=1000`：sysmon 采样间隔
- `CANARY_PID_REFRESH_SECONDS=5`：目标 App PID 轮询间隔

---

### 5. 生成与查看报告 / 阈值告警 / 会话对比

**报告**：每次会话停止后，后端会把指标聚合、用 `templates/report.html` 渲染成**自包含 HTML**。报告会内嵌 ECharts runtime、图表数据、采样缺口信息、样式、日志和告警，打开 `/reports/{session_id}` 时不依赖 Vite dev server，可离线分享给同事。

- 首页「**采集报告**」标签下方的「**查看更多**」 → `/reports` 看完整历史会话列表
- 单个报告 URL：`/reports/{session_id}`
- 报告页里可点「删除」清理历史会话

**阈值告警**：开始采集前，在表单里填三个阈值；不填就是不启用该项告警：

- **CPU 告警阈值**（%）：对应 `cpu_usage`，前端和后端都会限制不能大于 100
- **内存告警阈值**（MB）：对应 `phys_footprint_mb`，也就是物理内存
- **设备电池温度阈值**（℃）：对应 `battery_temp_c`，注意是设备电池温度，不是 App

告警事件会以 `alert.event` 形式通过 WebSocket 推送到前端，并沉淀进会话报告。同一个指标的告警有 10 秒节流，避免告警面板被高频采样刷爆。

**指标含义**：

- `CPU` → `cpu_usage`：优先按设备 CPU 核心数归一化到 0~100；如果核心数拿不到，就保留 pymobiledevice3 原始值
- `内存` → `phys_footprint_mb` 与 `resident_size_mb`
- `网络` → `app_network_kbps`，由 pcapd 按约 1 秒窗口聚合为 KB/s；空闲窗口会补 0
- `屏幕帧率` → `app_fps`
- `耗电` → `app_energy_impact` 与 `battery_temp_c`；这里的“耗电”是应用累计能耗影响值 + 设备电池温度，不是电量百分比

前端和报告会隐藏一些原始或调试指标，例如 `battery_level`、`battery_current_ma`、`virtual_size_mb` 和 `energy.*`，避免新手把底层原始值误认为最终产品指标。

**会话生命周期与异常恢复**：

- 会话状态依次可能是 `queued → starting → running → stopping → finished`，失败时进入 `error`
- 前端会通过 WebSocket 订阅实时事件，同时定时调用 `/api/sessions/{id}/heartbeat`
- 如果浏览器页面关闭或长时间没有客户端活动，后端会自动停止采集，日志里会出现「客户端连接已断开且心跳超时」
- 页面刷新/关闭时，前端会尽量用 `sendBeacon` 或 `fetch(..., keepalive)` 请求停止当前采集
- 如果目标 App 退出，后端会把 PID 置空，暂停 CPU/内存/网络/FPS/耗电这类进程级指标，并记录 `pid-lost`
- 如果目标 App 重新回到前台并拿到新 PID，后端会重启对应采集流，并记录 `pid-changed`
- sysmon/network/graphics/energy 子流异常退出时会自动重试；已经产生过样本后再中断，会在详情和报告里表现为采样缺口（gap）

**会话对比**：

1. 左侧切到「**会话对比**」标签
2. 在两个下拉里各选一个**已结束**的会话（`finished` 或 `error` 都会出现在可选列表里）
3. 右侧详情面板会展示两个会话的平均值、峰值，以及「右侧 - 左侧」的差异

---

### 6. 前端开发模式（修改 UI 时使用）

**为什么需要 dev 模式？**

`npm run build` 一次构建大约 5 ~ 15 秒，每改一行 UI 就重跑会很慢。Vite dev server 提供热模块替换（HMR），改完保存浏览器立刻刷新。

**双终端工作流：**

终端 1（Mock 后端，长期挂着）：

```bash
PYTHONPATH=src CANARY_MOCK=1 CANARY_PORT=8000 python3 -m canary.app
```

终端 2（Vite dev server）：

```bash
npm --prefix frontend install     # 首次或依赖变更时
npm --prefix frontend run dev
```

打开 `http://127.0.0.1:5173`（注意是 **5173**，不是 8000）。Vite 会把 `/api/*` 和 `/ws/*` 反向代理到 8000 端口。

开发模式下，普通 API 和 WebSocket 会走 Vite proxy；但独立 HTML 报告不是 React 路由的一部分，应该从后端 8000 打开。仓库里的 `frontend/.env.development` 已经设置：

```bash
VITE_CANARY_REPORT_ORIGIN=http://127.0.0.1:8000
```

如果你把后端端口改成了 8010，也要同步改这个值，否则报告导出和打印会指向错误端口。

**项目里几个关键概念：**

| 概念 | 在哪 | 干什么 |
| --- | --- | --- |
| `TanStack Query` | `frontend/src/hooks/*` | 后端状态（设备、会话列表）；自动缓存与失效 |
| `openapi-fetch` + `schema.ts` | `frontend/src/api/` | 端到端类型化的 HTTP 客户端，调错路径/字段会直接 TS 报错 |
| `React Router` | `frontend/src/App.tsx` | `/` → Dashboard，`/reports` → ReportsPage |
| 事件 reducer | `frontend/src/lib/session-detail.ts` | 把 WebSocket 推过来的 `snapshot / session.event / metric.sample / log.event / alert.event` 合并进会话快照 |
| 图表逻辑 | `frontend/src/lib/chart.ts` + `components/EChart.tsx` | 生成 ECharts option、dataZoom、采样缺口 markArea 和降采样后的实时曲线 |

**改完后端 schema 一定要同步类型：**

```bash
npm --prefix frontend run generate:api
```

这条命令会：

1. 调 `scripts/export_openapi.py` 把后端 OpenAPI 导出为 `frontend/src/api/openapi.json`
2. 用 `openapi-typescript` 把它转成 `frontend/src/api/schema.ts`

不跑这条命令的话，TypeScript 看到的是过期的接口定义，可能编译能过但运行时拿不到字段。

---

### 7. 构建并把前端嵌入 Python 包

当你想刷新前端构建产物，或把项目当成「单一命令」分发/部署时：

```bash
npm --prefix frontend run build
```

`vite.config.ts` 里把 `outDir` 设为 `../src/canary/web`。仓库带有一份已构建产物，跑 build 会用最新前端代码覆盖它：

```
src/canary/web/
├── index.html
└── assets/
    ├── index-<hash>.js
    └── index-<hash>.css
```

`pyproject.toml` 已经把 `templates/*.html`、`report_assets/*.js`、`web/index.html` 和 `web/assets/*` 声明为 package data，所以：

```bash
pip install -e .         # 或 pip install -e ".[device]"
canary
```

直接 `canary` 命令就能跑（**不需要再开 Vite dev server**）。FastAPI 内部：

- `/assets/*` 由 `StaticFiles` 提供
- `/`、`/reports`、其他未知非 API 路径都返回 `web/index.html`，由前端路由接管
- `/reports/{session_id}` **不**走 SPA，由 Python 渲染独立的报告 HTML

> 如果忘了 build 就启动，会看到一个 503 提示页「Frontend assets are missing」。

---

### 8. 本地配置与访问认证

运行 `canary-init`，按提示选择端口，生成 `.env` 后运行 `canary`。默认地址为 `http://127.0.0.1:8000`。也可以复制 `.env.example` 到 `.env` 后手动修改。

配置优先级为 **环境变量 > `.env` > 默认值**。数据保存在本机，可用 `CANARY_DATA_DIR` 和 `CANARY_ARTIFACTS_DIR` 指定数据库与报告目录。

需要 API 访问认证时，在 `.env` 设置：

```dotenv
CANARY_API_TOKEN=your-secret-token
```

浏览器访问 `http://127.0.0.1:8000/?token=...` 后，前端会缓存 token 并用于 API 和 WebSocket。页面、报告、静态资源、health 和 bootstrap 保持免认证访问。

---

### 9. 跑测试与提 PR

**后端：**

```bash
# 首次跑完整后端测试建议安装 device extras 和测试工具；
# tests/test_metric_stream_helper.py 会 import pymobiledevice3。
pip install -e ".[device,test]"

PYTHONPATH=src pytest -v
PYTHONPATH=src pytest tests/test_api.py::ApiTests::test_mock_session_flow -v   # 跑单个
```

**前端单测：**

```bash
npm --prefix frontend run test
```

**前端 E2E（Playwright）**：默认访问 `http://127.0.0.1:8000`，需要 Mock 后端在 8000 端口，并确保 `src/canary/web/` 有可用构建产物：

```bash
# 终端 1
npm --prefix frontend run build
PYTHONPATH=src CANARY_MOCK=1 CANARY_PORT=8000 python3 -m canary.app

# 终端 2
npm --prefix frontend run test:e2e
```

详细的 PR 流程、代码规范、bug 报告模板见 [CONTRIBUTING.md](CONTRIBUTING.md)。

---

### 常见问题 FAQ

**Q：8000 端口被占用怎么办？**
A：打包模式可换端口启动，例如 `CANARY_PORT=8010 canary`，浏览器访问 `http://127.0.0.1:8010`。前端 dev 模式的 proxy 目前写在 `frontend/vite.config.ts`，如果后端不用 8000，需要同步改 proxy target 和 `frontend/.env.development` 的 `VITE_CANARY_REPORT_ORIGIN`。

**Q：打开 `http://127.0.0.1:8000` 看到「Frontend assets are missing」503？**
A：`src/canary/web/index.html` 不存在。仓库通常带有一份构建产物；如果你清理过它或切换分支后缺失，先跑 `npm --prefix frontend run build`。或者用 5173 走 dev server。

**Q：API 全部 401 unauthorized？**
A：你在 `.env` 里设了 `CANARY_API_TOKEN`，但前端没带。最简单的办法是访问 `http://127.0.0.1:8000/?token=你的token`，前端会把它缓存到 sessionStorage。

**Q：Mock 模式下 `/api/devices` 返回了什么？**
A：返回一台固定的 `Mock iPhone 16 Pro`（UDID 是 `MOCK-00008140`），`/api/devices/{udid}/apps` 返回 `com.demo.shopping`、`com.demo.video`、`com.demo.superapp`，所有指标流都是后端定时生成的伪随机值。源码见 `src/canary/adapters/mock.py`。

**Q：tunneld 启动失败？**
A：先单独在终端跑 `sudo python3 -m pymobiledevice3 remote tunneld`：
- 报权限错 → 是不是没加 `sudo`
- 报 Python 找不到 pymobiledevice3 → 是不是用了系统 Python，而你装在 `.venv` 里。可以在 `.env` 里指定 `CANARY_PYTHON=/path/to/.venv/bin/python`
- 网页按钮失败 → 代码走 `sudo -n`，不会交互输入密码；请手动启动或配置 sudo 免密
- 报端口/网络相关错 → 通常是上次没退干净的 tunneld 残留，`ps aux | grep tunneld` 找出来 kill

**Q：iOS 17+ 真机连上了，设备列表也有，但点开始采集后所有曲线都是空？**
A：通常是 tunnel 没建立、Developer Mode 没生效、App 没在前台，或 PID 没解析出来。命令行单独验证一下：
```bash
pymobiledevice3 developer dvt process-id-for-bundle-id --tunnel <UDID> <bundle_id>
```
能拿到 PID 后，再按第 4 步里的 sysmon 命令检查底层采样。

**Q：数据库锁错（database is locked）？**
A：SQLite 已经开了 WAL 模式，单进程下不会出。如果你同时跑了多个 `canary` 进程指向同一个 `data/` 目录，停掉其他实例，或者用不同的 `CANARY_DATA_DIR` 分开。

**Q：怎么从一个完全干净的环境重新开始？**
A：
```bash
# 停掉所有 canary / tunneld 进程
rm -rf data/ artifacts/             # 删掉本地数据库和报告
rm -rf src/canary/web/              # 可选：删掉前端构建产物；删完必须重新 npm run build
rm -rf frontend/node_modules/       # 如果连前端依赖也想重装
```

**Q：`npm run generate:api` 报错说找不到 canary 模块？**
A：脚本里设了 `PYTHONPATH=../src`，确保你在 `frontend/` 目录下跑，或者用 `npm --prefix frontend run generate:api`（在仓库根目录跑），并且当前虚拟环境装了 `fastapi`、`pydantic`、`python-dotenv` 等依赖（`pip install -e .` 即可）。

**Q：完整 `pytest` 报 `No module named pymobiledevice3`？**
A：完整测试会 import `src/canary/metric_stream_helper.py`，这个模块依赖 `pymobiledevice3`。先跑 `pip install -e ".[device]"`，或者只跑不涉及真机 helper 的测试子集。

**Q：可以用 Docker 跑吗？**
A：本项目的使用方式是在连接 iPhone 的电脑上直接启动 Python 服务。Mock 模式可用于容器内开发；macOS 真机采集请在宿主机运行。

---

### 下一步去哪

- [CONTRIBUTING.md](CONTRIBUTING.md) — 完整的代码规范、PR 流程、bug 报告模板
- [CHANGELOG.md](CHANGELOG.md) — 版本历史
- 关键源码导览（建议按顺序看）：
  1. `src/canary/app.py` — 所有 HTTP 路由 + WebSocket 入口
  2. `src/canary/session_runner.py` — 一次会话的生命周期、重试、PID 监测
  3. `src/canary/adapters/mock.py` — 最小可读的 adapter 实现，是理解 adapter 协议的入门
  4. `src/canary/adapters/pymobiledevice3_cli.py` — 真机 adapter，封装 pymobiledevice3 CLI
  5. `src/canary/metric_stream_helper.py` — 网络/FPS 子进程采样 helper
  6. `src/canary/chart_metadata.py` — 采样缺口和指标状态推导
  7. `frontend/src/routes/DashboardPage.tsx` — 前端主界面的组合入口
  8. `frontend/src/hooks/useLiveSession.ts` — WebSocket 接入 + 事件 reducer
  9. `frontend/src/lib/chart.ts` — ECharts option、采样缺口和时间轴逻辑
- 上游能力参考：[pymobiledevice3](https://github.com/doronz88/pymobiledevice3)

祝你玩得开心 — 有问题欢迎开 Issue 或直接提 PR 改进本文档。

---

<a id="english"></a>

## English

### Table of Contents

1. [Step 0: Prerequisites](#step-0-prerequisites)
2. [Step 1: Get the code and understand the layout](#step-1-get-the-code-and-understand-the-layout)
3. [Step 2: Create a Python virtual environment and install](#step-2-create-a-python-virtual-environment-and-install)
4. [Step 3: 5-minute Mock-mode tour (no device required)](#step-3-5-minute-mock-mode-tour-no-device-required)
5. [Step 4: Connect a real iOS device](#step-4-connect-a-real-ios-device)
6. [Step 5: Reports, threshold alerts, and session compare](#step-5-reports-threshold-alerts-and-session-compare)
7. [Step 6: Frontend development workflow](#step-6-frontend-development-workflow)
8. [Step 7: Build the frontend into the Python package](#step-7-build-the-frontend-into-the-python-package)
9. [Step 8: Local configuration and authentication](#step-8-local-configuration-and-authentication)
10. [Step 9: Run tests and open a PR](#step-9-run-tests-and-open-a-pr)
11. [FAQ](#faq)
12. [Where to go next](#where-to-go-next)

---

### Step 0: Prerequisites

**Operating system**

- **macOS 13+** — best-supported, full pymobiledevice3 + iOS 17 tunnel compatibility.
- **Linux** — works, but you must install `libimobiledevice` / `usbmuxd` system packages and keep the `usbmuxd` daemon running.
- **Windows** — recommended only for Mock-mode and frontend/backend logic work; real-device capture needs iTunes USB drivers and iOS 17+ tunneld isn't stable on Windows.

**Software**

| Tool | Version | Why | Check |
| --- | --- | --- | --- |
| Python | 3.11+ | Backend runtime | `python3 --version` |
| Node.js | 20+ | Frontend dev / build | `node --version` |
| npm | 10+ (bundled with Node) | Install frontend deps | `npm --version` |
| Git | Any modern version | Clone, PR | `git --version` |

> If your Python is older than 3.11, use [pyenv](https://github.com/pyenv/pyenv):
> ```bash
> brew install pyenv
> pyenv install 3.11.9
> pyenv local 3.11.9
> ```
> For Node, use [nvm](https://github.com/nvm-sh/nvm): `nvm install 20 && nvm use 20`.

**Hardware (only needed for real-device capture)**

- An iPhone / iPad on iOS 13+; iOS 17+ takes the tunnel path.
- A **data-capable** USB cable (not a charge-only one).
- On the iOS device:
  - Screen unlocked.
  - Tap "Trust This Computer" on the first connection.
  - **iOS 16+**: enable **Settings → Privacy & Security → Developer Mode** and reboot.

---

### Step 1: Get the code and understand the layout

```bash
git clone https://github.com/GuLu-Mi/Canary.git
cd canary
```

Top-level layout:

```
canary/
├── src/canary/              # Python backend source
│   ├── app.py               # FastAPI app + all HTTP/WebSocket routes
│   ├── cli.py               # canary-init interactive wizard
│   ├── settings.py          # Environment variables and .env settings
│   ├── runtime.py           # Process-wide runtime (DB, event bus, report engine)
│   ├── session_runner.py    # Session lifecycle, PID watch, retry
│   ├── metric_stream_helper.py # Network/FPS helper spawned by the real-device adapter
│   ├── adapters/
│   │   ├── mock.py          # Mock adapter for offline development
│   │   └── pymobiledevice3_cli.py
│   ├── templates/report.html # Self-contained HTML report template (Python-rendered)
│   ├── report_assets/       # Runtime embedded into standalone reports, e.g. echarts.min.js
│   └── web/                 # Built SPA; repo includes a runnable build, `npm run build` refreshes it
├── frontend/                # Standalone React + Vite project
│   ├── src/
│   │   ├── routes/          # DashboardPage / ReportsPage
│   │   ├── components/      # All UI components
│   │   ├── hooks/           # useLiveSession, useSessions, useBootstrap, ...
│   │   ├── lib/             # Pure functions: chart, format, status, reducer
│   │   ├── api/             # Typed client (openapi-fetch + schema.ts)
│   │   └── styles/app.css   # Stylesheet
│   ├── e2e/                 # Playwright tests
│   └── vite.config.ts       # Build outDir → ../src/canary/web/
├── scripts/export_openapi.py
├── tests/                   # pytest backend tests
├── data/                    # Runtime SQLite DB (gitignored, auto-created)
├── artifacts/               # Reports (gitignored, auto-created)
└── pyproject.toml
```

> `data/` and `artifacts/` are auto-created after the first launch. Deleting them resets the local state.

---

### Step 2: Create a Python virtual environment and install

```bash
python3 -m venv .venv
source .venv/bin/activate    # Windows: .venv\Scripts\activate
```

**For Mock mode / backend / tests only:**

```bash
pip install -e .
```

**For real-device capture:**

```bash
pip install -e ".[device]"
```

**Frontend dependencies:**

```bash
npm --prefix frontend install
```

Sanity-check:

```bash
canary --help
which canary-init
```

> `canary-init` is an interactive wizard, not an argparse-style command. Do not use `canary-init --help` as a health check; it will enter the wizard flow.

---

### Step 3: 5-minute Mock-mode tour (no device required)

Mock mode is the fastest path to a working UI with realistic data flow.

**First, make sure frontend assets exist**:

```bash
npm --prefix frontend run build
```

The repository usually includes a runnable `src/canary/web/index.html` and `src/canary/web/assets/`. Run the build command after frontend changes, on a fresh packaging pass, or whenever the backend returns 503 "Frontend assets are missing".

**Launch:**

```bash
CANARY_MOCK=1 canary
```

You should see:

```
Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
```

Open `http://127.0.0.1:8000` and:

1. The "Adapter" badge in the header should read `mock`.
2. The Device dropdown should list one `Mock iPhone`. Select it.
3. The App dropdown lists mock bundle ids such as `com.demo.shopping`, `com.demo.video`, and `com.demo.superapp`. Pick one.
4. Tick all the metric checkboxes (CPU / Memory / Network / FPS / Energy) — they default to all-on.
5. Click **Start Session**.
6. Live charts begin streaming on the right; wait 30 ~ 60 seconds.
7. Click **Stop**.
8. In the **采集报告** tab, click **查看更多** to open `/reports`. Open any card to see the standalone HTML report at `/reports/{session_id}` — Python-rendered, fully self-contained, sharable offline.

**What just happened under the hood?**

- The SPA called `GET /api/bootstrap` on load to learn the local adapter mode, defaults, and heartbeat interval.
- Picking a device triggered `GET /api/devices/{udid}/apps`.
- Click-to-start sent `POST /api/sessions`; the backend created the session and started the local capture task.
- The detail panel opened `ws://127.0.0.1:8000/ws/sessions/{id}`. The mock adapter pushed one sample per second; the React reducer merged them into time-series state.
- Stop went through `POST /api/sessions/{id}/stop`, then the frontend polled `/api/sessions/{id}` until the status became `finished`.
- The report was rendered from aggregated DB data through `templates/report.html`.

> **Reset quickly**: `Ctrl+C`, then `rm -rf data/ artifacts/`.

---

### Step 4: Connect a real iOS device

Do the Mock tour first; real-device flow is much smoother once you know the UI.

**4.1 Verify the device is recognised**

Plug in the iPhone, unlock it, accept the "Trust" prompt, then:

```bash
pymobiledevice3 usbmux list
```

Output must include the UDID. If it doesn't:

- Re-seat the cable, try a different USB port.
- Quit iCloud / backup background processes.
- macOS: check **Privacy & Security → USB Accessories**.

**4.2 iOS 16+ Developer Mode**

On the iPhone: **Settings → Privacy & Security → Developer Mode → On → Reboot**. The toggle only takes effect after the reboot.

**4.3 iOS 17+ Tunnel (critical)**

On iOS 17+, DVT capabilities such as CPU, memory, FPS, app energy, and PID lookup usually require a trusted tunnel. Canary defaults to `CANARY_PREFER_TUNNEL=1`: when a device is iOS 17+ and a developer/DVT command is used, the adapter prefers `--tunnel <UDID>`; regular device discovery still comes from `usbmux list`.

**Option A: Manual tunneld in a separate terminal (most reliable)**

```bash
sudo python3 -m pymobiledevice3 remote tunneld
```

- `sudo` is mandatory (it creates a TUN/TAP interface).
- Keep this terminal open during the entire capture session.

**Option B: Click "Start Tunneld" in the web UI (managed mode)**

- Canary runs `sudo -n python -m pymobiledevice3 remote tunneld` as a child process.
- `-n` means there is **no interactive password prompt**. If the current terminal has no sudo timestamp and passwordless sudo is not configured, the button fails and tells you to run the manual command instead.
- Pros: one fewer terminal. Cons: managed tunneld dies with Canary.

**4.4 Start Canary and run a real session**

```bash
unset CANARY_MOCK              # if it was set earlier
canary
```

In the browser:

1. The Adapter badge should now read `pymobiledevice3`.
2. The device dropdown shows your real iPhone.
3. The app dropdown lists installed apps (first fetch may take 5 ~ 10 seconds).
4. **Keep the target app in the foreground** — many DVT metrics only emit when the app is active.
5. Tick metrics, click **Start Session**.

**iOS 17+ shows empty charts? Checklist:**

- Is the tunneld terminal still running?
- Did the target app get backgrounded or suspended?
- Can pymobiledevice3 resolve the target app PID?
  ```bash
  pymobiledevice3 developer dvt process-id-for-bundle-id --tunnel <UDID> <bundle_id>
  ```
- Can sysmon write JSONL when you plug in that PID?
  ```bash
  pymobiledevice3 developer dvt sysmon process monitor process \
    --tunnel <UDID> \
    --filter pid=<PID> \
    --choose first \
    --interval 1000 \
    --key pid \
    --key cpuUsage \
    --key physFootprint \
    --output /tmp/canary-sysmon.jsonl
  ```
  If both checks fail, the problem is usually in pymobiledevice3 / Developer Mode / tunnel setup, not Canary.

**Optional debugging environment variables:**

- `CANARY_DEVICE_SELECTOR=auto|udid|tunnel`: force real-device commands to use UDID or tunnel; default is `auto`
- `CANARY_PREFER_TUNNEL=0|1`: prefer tunnel for iOS 17+ DVT services; default is `1`
- `CANARY_PYTHON=/path/to/python`: Python interpreter used to run pymobiledevice3, useful for `.venv`
- `CANARY_SYSMON_INTERVAL_MS=1000`: sysmon sampling interval
- `CANARY_PID_REFRESH_SECONDS=5`: target app PID polling interval

---

### Step 5: Reports, threshold alerts, and session compare

**Reports**: when a session ends, the backend aggregates metrics and renders a fully self-contained HTML page. The report embeds the ECharts runtime, chart payloads, metric gap metadata, styles, logs, and alerts, so `/reports/{session_id}` does not depend on the Vite dev server and can be shared offline.

- In the **采集报告** tab, click **查看更多** → `/reports`.
- Each report has its own URL: `/reports/{session_id}`.
- Delete from the list to drop history.

**Threshold alerts**: in the start-session form, three threshold inputs are available; leaving a field blank disables that alert:

- **CPU threshold (%)** — maps to `cpu_usage`; frontend and backend reject values above 100.
- **Memory threshold (MB)** — maps to `phys_footprint_mb`.
- **Battery temperature (°C)** — maps to `battery_temp_c`; this is device battery temperature, not app temperature.

Alerts arrive over WebSocket as `alert.event` and end up in the saved report. Each metric is throttled to one alert every 10 seconds.

**Metric meanings**:

- `CPU` → `cpu_usage`: normalized to 0~100 when device CPU core count is known; otherwise Canary keeps the raw pymobiledevice3 value.
- `Memory` → `phys_footprint_mb` and `resident_size_mb`.
- `Network` → `app_network_kbps`, aggregated by pcapd in roughly one-second windows; idle windows emit 0.
- `FPS` → `app_fps`.
- `Energy` → `app_energy_impact` and `battery_temp_c`; this is app energy impact plus device battery temperature, not battery percentage.

The UI and report hide some raw/debug metrics such as `battery_level`, `battery_current_ma`, `virtual_size_mb`, and `energy.*`, so first-time users do not confuse low-level payload fields with product metrics.

**Session lifecycle and recovery behavior**:

- A session can move through `queued → starting → running → stopping → finished`, or end as `error`.
- The frontend subscribes to live events over WebSocket and periodically calls `/api/sessions/{id}/heartbeat`.
- If the browser closes or client activity times out, the backend automatically stops collection and records a warning log.
- On page refresh/close, the frontend tries to stop the live session with `sendBeacon` or `fetch(..., keepalive)`.
- If the target app exits, Canary clears the PID, pauses process-bound metrics, records `pid-lost`, and keeps device-level collection alive where applicable.
- If the app returns to foreground and a new PID is found, Canary restarts the process streams and records `pid-changed`.
- If sysmon/network/graphics/energy streams exit unexpectedly, Canary retries them. If a stream had already produced samples, the UI and report show that interruption as a metric gap.

**Session compare**:

1. Switch the left tab to **Compare**.
2. Pick two ended sessions; both `finished` and `error` sessions are selectable.
3. The right panel shows average, peak, and "right minus left" deltas.

---

### Step 6: Frontend development workflow

**Why dev mode?** `npm run build` takes 5 ~ 15 seconds each time. Vite's HMR refreshes the browser on save.

**Two terminals:**

Terminal 1 — Mock backend (long-running):

```bash
PYTHONPATH=src CANARY_MOCK=1 CANARY_PORT=8000 python3 -m canary.app
```

Terminal 2 — Vite dev server:

```bash
npm --prefix frontend install     # only on first run / dep changes
npm --prefix frontend run dev
```

Open `http://127.0.0.1:5173` (note: 5173, not 8000). Vite proxies `/api` and `/ws` to 8000.

In dev mode, normal API calls and WebSockets go through the Vite proxy. Standalone HTML reports are different: they are served by the Python backend on port 8000. The repository's `frontend/.env.development` already sets:

```bash
VITE_CANARY_REPORT_ORIGIN=http://127.0.0.1:8000
```

If you move the backend to another port, update this value too; otherwise "Open report" will point at the wrong origin.

**Key concepts:**

| Concept | Location | Purpose |
| --- | --- | --- |
| `TanStack Query` | `frontend/src/hooks/*` | Backend state (devices, sessions); caching + invalidation |
| `openapi-fetch` + `schema.ts` | `frontend/src/api/` | Typed HTTP client; wrong paths/fields fail TS compile |
| `React Router` | `frontend/src/App.tsx` | `/` → Dashboard, `/reports` → ReportsPage |
| Event reducer | `frontend/src/lib/session-detail.ts` | Merges `snapshot / session.event / metric.sample / log.event / alert.event` into the live detail |
| Chart logic | `frontend/src/lib/chart.ts` + `components/EChart.tsx` | Builds ECharts options, dataZoom behavior, metric gap mark areas, and downsampled live curves |

**Whenever you change backend schemas, regenerate the types:**

```bash
npm --prefix frontend run generate:api
```

This script:

1. Runs `scripts/export_openapi.py` to dump the latest OpenAPI to `frontend/src/api/openapi.json`.
2. Runs `openapi-typescript` to regenerate `frontend/src/api/schema.ts`.

Skipping this step leaves the frontend looking at a stale contract — TypeScript may still compile but runtime fields will be missing.

---

### Step 7: Build the frontend into the Python package

To refresh the frontend build output or ship Canary as a single command:

```bash
npm --prefix frontend run build
```

`vite.config.ts` writes the output to `../src/canary/web`. The repository includes a runnable build; running this command refreshes it from the latest frontend code:

```
src/canary/web/
├── index.html
└── assets/
    ├── index-<hash>.js
    └── index-<hash>.css
```

`pyproject.toml` declares `templates/*.html`, `report_assets/*.js`, `web/index.html`, and `web/assets/*` as package data, so:

```bash
pip install -e .
canary
```

is enough — no Vite, no Node. FastAPI internally:

- mounts `/assets/*` via `StaticFiles`;
- returns `web/index.html` for `/`, `/reports`, and any unmatched non-API path (React Router takes over);
- keeps `/reports/{session_id}` Python-rendered (not SPA).

> If you forget to build first, the app returns a 503 page that says "Frontend assets are missing".

---

### Step 8: Local configuration and authentication

Run `canary-init` to choose a port and create `.env`, then start `canary`. The default address is `http://127.0.0.1:8000`. You can also copy `.env.example` to `.env` and edit it manually.

Priority: **environment variables > `.env` > defaults**. Data stays on this computer. Use `CANARY_DATA_DIR` and `CANARY_ARTIFACTS_DIR` to choose database and report locations.

For optional API authentication, set this in `.env`:

```dotenv
CANARY_API_TOKEN=your-secret-token
```

Open `http://127.0.0.1:8000/?token=...` once. The frontend caches the token for API requests and WebSockets. Pages, reports, static assets, health, and bootstrap remain accessible without authentication.

---

### Step 9: Run tests and open a PR

**Backend:**

```bash
# For the full backend suite, install device extras and test tools first.
# tests/test_metric_stream_helper.py imports pymobiledevice3.
pip install -e ".[device,test]"

PYTHONPATH=src pytest -v
PYTHONPATH=src pytest tests/test_api.py::ApiTests::test_mock_session_flow -v
```

**Frontend unit:**

```bash
npm --prefix frontend run test
```

**Frontend E2E (Playwright)** — defaults to `http://127.0.0.1:8000`, so it needs the Mock backend on port 8000 and usable `src/canary/web/` assets:

```bash
# Terminal 1
npm --prefix frontend run build
PYTHONPATH=src CANARY_MOCK=1 CANARY_PORT=8000 python3 -m canary.app

# Terminal 2
npm --prefix frontend run test:e2e
```

Code style, PR process, and bug-report template are in [CONTRIBUTING.md](CONTRIBUTING.md).

---

### FAQ

**Q: Port 8000 is taken.**
A: In packaged mode, launch with `CANARY_PORT=8010 canary` and open `http://127.0.0.1:8010`. In frontend dev mode, the proxy target is currently hard-coded in `frontend/vite.config.ts`; if the backend is not on 8000, also update that proxy and `frontend/.env.development`'s `VITE_CANARY_REPORT_ORIGIN`.

**Q: `http://127.0.0.1:8000` returns 503 "Frontend assets are missing".**
A: `src/canary/web/index.html` is missing. The repository normally includes a build; if you cleaned it or switched branches and it disappeared, run `npm --prefix frontend run build`. Or use the 5173 dev server.

**Q: All API calls return 401.**
A: You set `CANARY_API_TOKEN` but the frontend isn't sending it. Easiest fix: visit `http://127.0.0.1:8000/?token=<your-token>` once — the SPA caches it in sessionStorage.

**Q: What does `/api/devices` return in mock mode?**
A: A single `Mock iPhone 16 Pro` with UDID `MOCK-00008140`. `/api/devices/{udid}/apps` returns `com.demo.shopping`, `com.demo.video`, and `com.demo.superapp`; all metric streams are pseudo-random values generated server-side. See `src/canary/adapters/mock.py`.

**Q: tunneld fails to start.**
A: Run `sudo python3 -m pymobiledevice3 remote tunneld` standalone first:
- Permission error → missing `sudo`.
- "No module named pymobiledevice3" → you're using system Python while it's installed in `.venv`. Set `CANARY_PYTHON=/path/to/.venv/bin/python` in your `.env`.
- Web UI button fails → Canary uses `sudo -n`, which never asks for a password interactively; start tunneld manually or configure passwordless sudo.
- Address-in-use → leftover tunneld; `ps aux | grep tunneld` and kill it.

**Q: Real iOS 17+ device shows up but charts stay empty.**
A: Usually the tunnel is inactive, Developer Mode is not ready, the app is backgrounded, or the PID cannot be resolved. First sanity check:
```bash
pymobiledevice3 developer dvt process-id-for-bundle-id --tunnel <UDID> <bundle_id>
```
If that returns a PID, use the sysmon command in Step 4 to validate lower-level sampling.

**Q: "database is locked".**
A: SQLite is in WAL mode so a single process won't hit this. If you have multiple `canary` processes pointing at the same `data/` directory, stop the extras or split with different `CANARY_DATA_DIR` values.

**Q: How do I reset to a clean state?**
A:
```bash
# Stop all canary / tunneld processes first
rm -rf data/ artifacts/
rm -rf src/canary/web/              # optional; rebuild with npm run build afterwards
rm -rf frontend/node_modules/
```

**Q: `npm run generate:api` complains it can't import canary.**
A: The script sets `PYTHONPATH=../src`. Make sure the active virtualenv has the project installed (`pip install -e .`) and that you run the command from the repo root via `npm --prefix frontend run generate:api`.

**Q: Full `pytest` fails with `No module named pymobiledevice3`.**
A: The full suite imports `src/canary/metric_stream_helper.py`, which depends on `pymobiledevice3`. Run `pip install -e ".[device]"` first, or run a subset that does not touch the real-device helper.

**Q: Can I run this in Docker?**
A: Run the Python service directly on the computer connected to your iPhone. Containers can be used for Mock development; use the host for real-device capture on macOS.

---

### Where to go next

- [CONTRIBUTING.md](CONTRIBUTING.md) — coding standards, PR process, bug report template.
- [CHANGELOG.md](CHANGELOG.md) — version history.
- Suggested code reading order:
  1. `src/canary/app.py` — all routes and the WebSocket endpoint.
  2. `src/canary/session_runner.py` — session lifecycle, retry, PID watch.
  3. `src/canary/adapters/mock.py` — minimal adapter contract, easiest entry point.
  4. `src/canary/adapters/pymobiledevice3_cli.py` — real adapter wrapping pymobiledevice3 CLI.
  5. `src/canary/metric_stream_helper.py` — network/FPS subprocess sampling helper.
  6. `src/canary/chart_metadata.py` — metric gap and collection-state derivation.
  7. `frontend/src/routes/DashboardPage.tsx` — top-level composition of the dashboard.
  8. `frontend/src/hooks/useLiveSession.ts` — WebSocket plumbing + reducer integration.
  9. `frontend/src/lib/chart.ts` — ECharts options, metric gaps, and time-axis logic.
- Upstream capabilities: [pymobiledevice3](https://github.com/doronz88/pymobiledevice3).

Happy hacking — please open issues or PRs to improve this guide.
