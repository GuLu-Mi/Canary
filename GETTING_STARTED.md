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
9. [第 8 步：分布式部署（可选）](#8-分布式部署可选)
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
git clone https://github.com/GuLu-Mi/Canary/.git
cd canary
```

仓库主要目录：

```
canary/
├── src/canary/              # Python 后端源码
│   ├── app.py               # FastAPI 应用与所有路由（HTTP + WebSocket）
│   ├── cli.py               # canary-init 交互式配置向导
│   ├── settings.py          # 环境变量与 profile 解析
│   ├── runtime.py           # 进程启动后构造的运行时对象（数据库、事件总线、报告引擎等）
│   ├── session_runner.py    # 一次采集会话的生命周期、PID 监测、重试逻辑
│   ├── adapters/
│   │   ├── mock.py          # Mock 适配器：无设备时生成模拟数据
│   │   └── pymobiledevice3_cli.py  # 通过 pymobiledevice3 CLI 与 iOS 通信
│   ├── templates/report.html # 自包含 HTML 报告模板（仅这一个仍由 Python 渲染）
│   └── web/                 # 前端构建产物落点（npm run build 后才会有内容）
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

> `data/` 和 `artifacts/` 第一次启动后才会出现，包含 SQLite 文件、上传报告等本地状态。**清理后再启动 = 全新环境**。

---

### 2. 创建 Python 虚拟环境并安装依赖

强烈建议为本项目单独建一个虚拟环境，避免污染系统 Python：

```bash
python3 -m venv .venv
source .venv/bin/activate    # Windows 上是 .venv\Scripts\activate
```

激活后，命令提示符前会出现 `(.venv)`。

**只想跑 Mock 模式 / 后端逻辑 / 写测试：**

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
canary-init --help 2>/dev/null || which canary-init  # 验证 wizard 命令安装成功
```

---

### 3. 零设备 Mock 模式 5 分钟体验

Mock 模式不依赖任何 iOS 设备，是验证项目能跑、熟悉 UI、调试前端最快的方式。

**前置：先构建一次前端**（首次必须）：

```bash
npm --prefix frontend run build
```

构建完成后，`src/canary/web/index.html` 和 `src/canary/web/assets/` 会出现。

**启动：**

```bash
CANARY_MOCK=1 canary --profile standalone
```

输出里看到类似：

```
Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
```

打开浏览器 `http://127.0.0.1:8000`，操作流程：

1. 顶部「Adapter」徽章应该显示 `mock`
2. 左侧「设备」下拉应该出现一台 `Mock iPhone`，点击选中
3. 「应用」下拉里会出现几个模拟 App，比如 `com.canary.demo`，选一个
4. 「采集指标」勾选 **CPU / 内存 / 网络 / 屏幕帧率 / 耗电**（默认全部勾选）
5. 点击「**开始采集**」
6. 右侧详情面板会切到该会话，CPU、内存、网络等曲线开始实时绘制
7. 等 30 ~ 60 秒后点「**停止**」
8. 顶部菜单的「**采集报告**」（`/reports`）会列出这次会话，点进任意会话卡片即可看到自包含 HTML 报告（独立路由 `/reports/{session_id}`，Python 渲染，可离线分享）

**整个过程中实际发生了什么？**

- 浏览器加载 SPA 后，先调 `GET /api/bootstrap` 拿当前角色、节点、adapter 模式、默认指标等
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

iOS 17 起，CPU/内存/FPS 等 DVT 能力**必须**经过 trusted tunnel。两种方式：

**方式 A：单独开一个终端窗口，手动启动 tunneld（推荐，最稳定）**

```bash
sudo python3 -m pymobiledevice3 remote tunneld
```

- 必须 `sudo`（要创建 TUN/TAP 接口）
- **保持这个窗口运行不要关闭**，整个采集期间都需要它
- 第一次运行会要求输入密码

**方式 B：网页里点「启动 Tunneld」按钮（托管模式）**

- 在 Canary 首页右上角找到「启动 Tunneld」
- 后端会以子进程方式启动 tunneld
- 优点：少开一个终端；缺点：Canary 退出时 tunneld 也会被回收，需要 sudo 免密配置或 macOS 弹窗授权

**4.4 启动 Canary 后做一次真机采集**

```bash
# 关掉 Mock 环境变量（如果之前设置过）
unset CANARY_MOCK

# 启动后端
canary --profile standalone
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
- `pymobiledevice3 developer dvt sysmon process monitor -u <UDID>` 单独跑能看到数据吗？如果不能，是底层 pymobiledevice3 / tunnel 的问题，不是 Canary 的问题

---

### 5. 生成与查看报告 / 阈值告警 / 会话对比

**报告**：每次会话停止后，后端会把指标聚合、用 `templates/report.html` 渲染成**自包含 HTML**（所有 SVG 图表、样式都内联，**可离线分享给同事**）。

- 仪表盘右上「**查看更多**」 → `/reports` 看完整历史会话列表
- 单个报告 URL：`/reports/{session_id}`
- 报告页里可点「删除」清理历史会话

**阈值告警**：开始采集前，在表单里填三个阈值：

- **CPU 告警阈值**（%）：默认 100，超出后会在告警面板红色提示
- **内存告警阈值**（MB）：物理内存超出后告警
- **设备电池温度阈值**（℃）：注意是设备温度，不是 App

告警事件会以 `alert.event` 形式通过 WebSocket 推送到前端，沉淀进会话报告。

**会话对比**：

1. 左侧切到「**会话对比**」标签
2. 在两个下拉里各选一个**已结束**的会话
3. 右侧详情面板会展示两个会话的统计差异（Min/Max/Avg 等）

---

### 6. 前端开发模式（修改 UI 时使用）

**为什么需要 dev 模式？**

`npm run build` 一次构建大约 5 ~ 15 秒，每改一行 UI 就重跑会很慢。Vite dev server 提供热模块替换（HMR），改完保存浏览器立刻刷新。

**双终端工作流：**

终端 1（Mock 后端，长期挂着）：

```bash
PYTHONPATH=src CANARY_MOCK=1 CANARY_PORT=8000 python3 -m canary.app --profile standalone
```

终端 2（Vite dev server）：

```bash
npm --prefix frontend install     # 首次或依赖变更时
npm --prefix frontend run dev
```

打开 `http://127.0.0.1:5173`（注意是 **5173**，不是 8000）。Vite 会把 `/api/*` 和 `/ws/*` 反向代理到 8000 端口。

**项目里几个关键概念：**

| 概念 | 在哪 | 干什么 |
| --- | --- | --- |
| `TanStack Query` | `frontend/src/hooks/*` | 服务端状态（设备、会话、节点列表）；自动缓存与失效 |
| `openapi-fetch` + `schema.ts` | `frontend/src/api/` | 端到端类型化的 HTTP 客户端，调错路径/字段会直接 TS 报错 |
| `React Router` | `frontend/src/App.tsx` | `/` → Dashboard，`/reports` → ReportsPage |
| 事件 reducer | `frontend/src/lib/session-detail.ts` | 把 WebSocket 推过来的 `metric.sample / log.event / alert.event` 合并进会话快照 |
| 图表逻辑 | `frontend/src/lib/chart.ts` | 纯函数生成 SVG polyline / 坐标轴；从老 JS 直接 1:1 移植 |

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

当你想把项目当成「单一二进制」分发或部署时：

```bash
npm --prefix frontend run build
```

`vite.config.ts` 里把 `outDir` 设为 `../src/canary/web`，构建后：

```
src/canary/web/
├── index.html
└── assets/
    ├── index-<hash>.js
    └── index-<hash>.css
```

`pyproject.toml` 已经把 `web/index.html` 和 `web/assets/*` 声明为 package data，所以：

```bash
pip install -e .         # 或 pip install -e ".[device]"
canary --profile standalone
```

直接 `canary` 命令就能跑（**不需要再开 Vite dev server**）。FastAPI 内部：

- `/assets/*` 由 `StaticFiles` 提供
- `/`、`/reports`、其他未知非 API 路径都返回 `web/index.html`，由前端路由接管
- `/reports/{session_id}` **不**走 SPA，由 Python 渲染独立的报告 HTML

> 如果忘了 build 就启动，会看到一个 503 提示页「Frontend assets are missing」。

---

### 8. 分布式部署（可选）

Canary 支持「**1 中控 + N 采集节点**」拓扑：

- **中控（control）**：不连任何手机，只负责接收节点心跳、汇总报告、提供统一的 Web UI
- **采集节点（collector）**：连本机的 iPhone 做真采集，结束后把报告上传到中控

**8.1 中控机：**

```bash
canary-init
# 选 1) control
# 设置 Host 0.0.0.0、Port 8000、Agent Token（请用强密钥）
```

生成 `.env.control` 后启动：

```bash
canary --profile control
```

**8.2 采集节点：**

```bash
canary-init
# 选 2) collector
# 设置 Center URL (例如 http://192.168.1.244:8000)
# 设置同样的 Agent Token
```

生成 `.env.collector` 后启动：

```bash
canary --profile collector
```

采集节点启动后会定时给中控发心跳（默认 30s）；采集结束的报告会通过 `POST /api/collector/reports` 上传到中控的 `artifacts/reports/`。

**8.3 公网部署的最小安全实践**

如果中控暴露在公网，**务必**额外设置 API token：

```bash
# 在 .env.control / .env.collector 里
CANARY_API_TOKEN=请用一个长随机字符串
```

设置后所有 `/api/*` 与 `/ws/*` 都需要 `Authorization: Bearer <token>`。前端首次访问时支持通过 `?token=...` 在 URL 里传入，会自动缓存到 `sessionStorage`。

---

### 9. 跑测试与提 PR

**后端：**

```bash
PYTHONPATH=src pytest -v
PYTHONPATH=src pytest tests/test_api.py::ApiTests::test_mock_session_flow -v   # 跑单个
```

**前端单测：**

```bash
npm --prefix frontend run test
```

**前端 E2E（Playwright）**：需要 Mock 后端在 8000 端口：

```bash
# 终端 1
PYTHONPATH=src CANARY_MOCK=1 CANARY_PORT=8000 python3 -m canary.app --profile standalone

# 终端 2
npm --prefix frontend run test:e2e
```

详细的 PR 流程、代码规范、bug 报告模板见 [CONTRIBUTING.md](CONTRIBUTING.md)。

---

### 常见问题 FAQ

**Q：8000 端口被占用怎么办？**
A：换一个端口启动，例如 `CANARY_PORT=8010 canary --profile standalone`，浏览器访问 `http://127.0.0.1:8010`。前端 dev 模式同时要改 `frontend/vite.config.ts` 的 proxy target，或者临时设环境变量。

**Q：打开 `http://127.0.0.1:8000` 看到「Frontend assets are missing」503？**
A：你还没跑过 `npm --prefix frontend run build`，`src/canary/web/index.html` 不存在。先 build 一次。或者用 5173 走 dev server。

**Q：API 全部 401 unauthorized？**
A：你在 `.env` 里设了 `CANARY_API_TOKEN`，但前端没带。最简单的办法是访问 `http://127.0.0.1:8000/?token=你的token`，前端会把它缓存到 sessionStorage。

**Q：Mock 模式下 `/api/devices` 返回了什么？**
A：返回一台固定的 Mock iPhone（UDID 是固定字符串），`/api/devices/{udid}/apps` 返回几个虚构的 bundle id，所有指标流都是后端定时生成的伪随机值。源码见 `src/canary/adapters/mock.py`。

**Q：tunneld 启动失败？**
A：先单独在终端跑 `sudo python3 -m pymobiledevice3 remote tunneld`：
- 报权限错 → 是不是没加 `sudo`
- 报 Python 找不到 pymobiledevice3 → 是不是用了系统 Python，而你装在 `.venv` 里。可以在 `.env` 里指定 `CANARY_PYTHON=/path/to/.venv/bin/python`
- 报端口/网络相关错 → 通常是上次没退干净的 tunneld 残留，`ps aux | grep tunneld` 找出来 kill

**Q：iOS 17+ 真机连上了，设备列表也有，但点开始采集后所有曲线都是空？**
A：99% 是 tunnel 没建立或 App 被切后台。命令行单独验证一下：
```bash
pymobiledevice3 developer dvt sysmon process monitor --udid <UDID> -f json
```
有数据说明底层没问题，回 Canary 重启采集；没数据说明 tunnel 没就绪。

**Q：数据库锁错（database is locked）？**
A：SQLite 已经开了 WAL 模式，单进程下不会出。如果你同时跑了多个 `canary` 进程指向同一个 `data/` 目录，停掉其他实例，或者用不同的 `CANARY_DATA_DIR` 分开。

**Q：怎么从一个完全干净的环境重新开始？**
A：
```bash
# 停掉所有 canary / tunneld 进程
rm -rf data/ artifacts/             # 删掉本地数据库和报告
rm -rf src/canary/web/              # 删掉前端构建产物
rm -rf frontend/node_modules/       # 如果连前端依赖也想重装
```

**Q：`npm run generate:api` 报错说找不到 canary 模块？**
A：脚本里设了 `PYTHONPATH=../src`，确保你在 `frontend/` 目录下跑，或者用 `npm --prefix frontend run generate:api`（在仓库根目录跑），并且当前虚拟环境装了 `fastapi`、`pydantic`、`python-dotenv` 等依赖（`pip install -e .` 即可）。

**Q：可以用 Docker 跑吗？**
A：可以，但真机采集场景下 Docker for Mac 默认不能直通 USB，所以容器只适合跑 control 中控或 Mock 模式。

---

### 下一步去哪

- [CONTRIBUTING.md](CONTRIBUTING.md) — 完整的代码规范、PR 流程、bug 报告模板
- [CHANGELOG.md](CHANGELOG.md) — 版本历史
- 关键源码导览（建议按顺序看）：
  1. `src/canary/app.py` — 所有 HTTP 路由 + WebSocket 入口
  2. `src/canary/session_runner.py` — 一次会话的生命周期、重试、PID 监测
  3. `src/canary/adapters/mock.py` — 最小可读的 adapter 实现，是理解 adapter 协议的入门
  4. `src/canary/adapters/pymobiledevice3_cli.py` — 真机 adapter，封装 pymobiledevice3 CLI
  5. `frontend/src/routes/DashboardPage.tsx` — 前端主界面的组合入口
  6. `frontend/src/hooks/useLiveSession.ts` — WebSocket 接入 + 事件 reducer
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
9. [Step 8: Distributed deployment (optional)](#step-8-distributed-deployment-optional)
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
git clone https://github.com/GuLu-Mi/Canary/.git
cd canary
```

Top-level layout:

```
canary/
├── src/canary/              # Python backend source
│   ├── app.py               # FastAPI app + all HTTP/WebSocket routes
│   ├── cli.py               # canary-init interactive wizard
│   ├── settings.py          # Env vars and profile resolution
│   ├── runtime.py           # Process-wide runtime (DB, event bus, report engine)
│   ├── session_runner.py    # Session lifecycle, PID watch, retry
│   ├── adapters/
│   │   ├── mock.py          # Mock adapter for offline development
│   │   └── pymobiledevice3_cli.py
│   ├── templates/report.html # Self-contained HTML report template (Python-rendered)
│   └── web/                 # Built SPA lands here after `npm run build`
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

---

### Step 3: 5-minute Mock-mode tour (no device required)

Mock mode is the fastest path to a working UI with realistic data flow.

**First, build the frontend once** (required on first run):

```bash
npm --prefix frontend run build
```

That populates `src/canary/web/index.html` and `src/canary/web/assets/`.

**Launch:**

```bash
CANARY_MOCK=1 canary --profile standalone
```

You should see:

```
Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
```

Open `http://127.0.0.1:8000` and:

1. The "Adapter" badge in the header should read `mock`.
2. The Device dropdown should list one `Mock iPhone`. Select it.
3. The App dropdown lists a few mock bundle ids like `com.canary.demo`. Pick one.
4. Tick all the metric checkboxes (CPU / Memory / Network / FPS / Energy) — they default to all-on.
5. Click **Start Session**.
6. Live charts begin streaming on the right; wait 30 ~ 60 seconds.
7. Click **Stop**.
8. Click **All Reports** (top-right link to `/reports`). Open any card to see the standalone HTML report at `/reports/{session_id}` — Python-rendered, fully self-contained, sharable offline.

**What just happened under the hood?**

- The SPA called `GET /api/bootstrap` on load to learn the role, adapter mode, defaults, and heartbeat interval.
- Picking a device triggered `GET /api/devices/{udid}/apps`.
- Click-to-start sent `POST /api/sessions`; the backend created the session and spawned the background collector.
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

Most DVT capabilities on iOS 17+ require a trusted tunnel.

**Option A: Manual tunneld in a separate terminal (most reliable)**

```bash
sudo python3 -m pymobiledevice3 remote tunneld
```

- `sudo` is mandatory (it creates a TUN/TAP interface).
- Keep this terminal open during the entire capture session.

**Option B: Click "Start Tunneld" in the web UI (managed mode)**

- Canary spawns tunneld as a child process.
- Pros: one fewer terminal. Cons: tunneld dies with Canary; needs passwordless sudo or a macOS auth prompt.

**4.4 Start Canary and run a real session**

```bash
unset CANARY_MOCK              # if it was set earlier
canary --profile standalone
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
- Try `pymobiledevice3 developer dvt sysmon process monitor --udid <UDID> -f json` — if that's also empty, the issue is below Canary, in pymobiledevice3 / tunnel.

---

### Step 5: Reports, threshold alerts, and session compare

**Reports**: when a session ends, the backend aggregates metrics and renders a fully self-contained HTML page (all SVG charts and CSS inlined — safe to email).

- Click **All Reports** in the top right → `/reports`.
- Each report has its own URL: `/reports/{session_id}`.
- Delete from the list to drop history.

**Threshold alerts**: in the start-session form, three threshold inputs:

- **CPU threshold (%)** — default 100.
- **Memory threshold (MB)** — physical footprint.
- **Battery temperature (°C)** — device temperature, not app.

Alerts arrive over WebSocket as `alert.event` and end up in the saved report.

**Session compare**:

1. Switch the left tab to **Compare**.
2. Pick two **finished** sessions from the two dropdowns.
3. The right panel shows side-by-side min/max/avg deltas.

---

### Step 6: Frontend development workflow

**Why dev mode?** `npm run build` takes 5 ~ 15 seconds each time. Vite's HMR refreshes the browser on save.

**Two terminals:**

Terminal 1 — Mock backend (long-running):

```bash
PYTHONPATH=src CANARY_MOCK=1 CANARY_PORT=8000 python3 -m canary.app --profile standalone
```

Terminal 2 — Vite dev server:

```bash
npm --prefix frontend install     # only on first run / dep changes
npm --prefix frontend run dev
```

Open `http://127.0.0.1:5173` (note: 5173, not 8000). Vite proxies `/api` and `/ws` to 8000.

**Key concepts:**

| Concept | Location | Purpose |
| --- | --- | --- |
| `TanStack Query` | `frontend/src/hooks/*` | Server state (devices, sessions, nodes); caching + invalidation |
| `openapi-fetch` + `schema.ts` | `frontend/src/api/` | Typed HTTP client; wrong paths/fields fail TS compile |
| `React Router` | `frontend/src/App.tsx` | `/` → Dashboard, `/reports` → ReportsPage |
| Event reducer | `frontend/src/lib/session-detail.ts` | Merges `metric.sample / log.event / alert.event` into the live detail |
| Chart logic | `frontend/src/lib/chart.ts` | Pure SVG polyline/axis builders, ported 1:1 from legacy JS |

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

To ship Canary as a single command:

```bash
npm --prefix frontend run build
```

`vite.config.ts` writes the output to `../src/canary/web`. After building:

```
src/canary/web/
├── index.html
└── assets/
    ├── index-<hash>.js
    └── index-<hash>.css
```

`pyproject.toml` declares `web/index.html` and `web/assets/*` as package data, so:

```bash
pip install -e .
canary --profile standalone
```

is enough — no Vite, no Node. FastAPI internally:

- mounts `/assets/*` via `StaticFiles`;
- returns `web/index.html` for `/`, `/reports`, and any unmatched non-API path (React Router takes over);
- keeps `/reports/{session_id}` Python-rendered (not SPA).

> If you forget to build first, the app returns a 503 page that says "Frontend assets are missing".

---

### Step 8: Distributed deployment (optional)

Canary supports a **one control plane + N collector nodes** topology:

- **Control plane** — no phones attached; aggregates heartbeats, hosts the UI, stores uploaded reports.
- **Collector node** — attaches to local iPhones, runs real captures, uploads reports to the control plane.

**8.1 Control plane:**

```bash
canary-init
# Pick 1) control
# Host 0.0.0.0, Port 8000, Agent Token = a strong secret
canary --profile control
```

**8.2 Collector node:**

```bash
canary-init
# Pick 2) collector
# Center URL: http://<control-ip>:8000
# Agent Token: same as the control plane
canary --profile collector
```

The collector heartbeats every 30 seconds by default. When a session finishes, the collector POSTs the rendered report to `/api/collector/reports`.

**8.3 Public-facing safety net**

When the control plane is on the public internet, **also** set:

```bash
CANARY_API_TOKEN=<long random string>
```

That gates `/api/*` and `/ws/*` behind `Authorization: Bearer <token>`. The frontend accepts `?token=...` in the URL and caches it to `sessionStorage` for follow-up requests.

---

### Step 9: Run tests and open a PR

**Backend:**

```bash
PYTHONPATH=src pytest -v
PYTHONPATH=src pytest tests/test_api.py::ApiTests::test_mock_session_flow -v
```

**Frontend unit:**

```bash
npm --prefix frontend run test
```

**Frontend E2E (Playwright)** — needs the Mock backend on port 8000:

```bash
# Terminal 1
PYTHONPATH=src CANARY_MOCK=1 CANARY_PORT=8000 python3 -m canary.app --profile standalone

# Terminal 2
npm --prefix frontend run test:e2e
```

Code style, PR process, and bug-report template are in [CONTRIBUTING.md](CONTRIBUTING.md).

---

### FAQ

**Q: Port 8000 is taken.**
A: Launch with `CANARY_PORT=8010 canary --profile standalone`. For frontend dev, also update the proxy target in `frontend/vite.config.ts`.

**Q: `http://127.0.0.1:8000` returns 503 "Frontend assets are missing".**
A: You haven't run `npm --prefix frontend run build` yet, so `src/canary/web/index.html` doesn't exist. Build once, or use the 5173 dev server.

**Q: All API calls return 401.**
A: You set `CANARY_API_TOKEN` but the frontend isn't sending it. Easiest fix: visit `http://127.0.0.1:8000/?token=<your-token>` once — the SPA caches it in sessionStorage.

**Q: What does `/api/devices` return in mock mode?**
A: A single fake `Mock iPhone` with a stable UDID. `/api/devices/{udid}/apps` returns a handful of synthetic bundle ids, and all metric streams are pseudo-random values generated server-side. See `src/canary/adapters/mock.py`.

**Q: tunneld fails to start.**
A: Run `sudo python3 -m pymobiledevice3 remote tunneld` standalone first:
- Permission error → missing `sudo`.
- "No module named pymobiledevice3" → you're using system Python while it's installed in `.venv`. Set `CANARY_PYTHON=/path/to/.venv/bin/python` in your `.env`.
- Address-in-use → leftover tunneld; `ps aux | grep tunneld` and kill it.

**Q: Real iOS 17+ device shows up but charts stay empty.**
A: 99% it's an inactive tunnel or the app got backgrounded. Sanity check with:
```bash
pymobiledevice3 developer dvt sysmon process monitor --udid <UDID> -f json
```
If that also returns nothing, the issue is in tunnel setup, not Canary.

**Q: "database is locked".**
A: SQLite is in WAL mode so a single process won't hit this. If you have multiple `canary` processes pointing at the same `data/` directory, stop the extras or split with different `CANARY_DATA_DIR` values.

**Q: How do I reset to a clean state?**
A:
```bash
# Stop all canary / tunneld processes first
rm -rf data/ artifacts/
rm -rf src/canary/web/
rm -rf frontend/node_modules/
```

**Q: `npm run generate:api` complains it can't import canary.**
A: The script sets `PYTHONPATH=../src`. Make sure the active virtualenv has the project installed (`pip install -e .`) and that you run the command from the repo root via `npm --prefix frontend run generate:api`.

**Q: Can I run this in Docker?**
A: Yes for control plane and mock mode. Real-device capture is hard inside Docker for Mac (no native USB passthrough).

---

### Where to go next

- [CONTRIBUTING.md](CONTRIBUTING.md) — coding standards, PR process, bug report template.
- [CHANGELOG.md](CHANGELOG.md) — version history.
- Suggested code reading order:
  1. `src/canary/app.py` — all routes and the WebSocket endpoint.
  2. `src/canary/session_runner.py` — session lifecycle, retry, PID watch.
  3. `src/canary/adapters/mock.py` — minimal adapter contract, easiest entry point.
  4. `src/canary/adapters/pymobiledevice3_cli.py` — real adapter wrapping pymobiledevice3 CLI.
  5. `frontend/src/routes/DashboardPage.tsx` — top-level composition of the dashboard.
  6. `frontend/src/hooks/useLiveSession.ts` — WebSocket plumbing + reducer integration.
- Upstream capabilities: [pymobiledevice3](https://github.com/doronz88/pymobiledevice3).

Happy hacking — please open issues or PRs to improve this guide.
