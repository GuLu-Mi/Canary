# Canary

[中文](#中文) · [English](#english)

## 中文

Canary 是运行在电脑本机的 iOS / Android 性能采集工具。手机通过 USB 连接电脑，在浏览器中创建任务、查看实时曲线、管理会话档案和对比报告。运行时只需一个 Python 本地服务。

### 支持范围

| 项目 | iOS | Android |
|---|---|---|
| 连接方式 | USB + pymobiledevice3；iOS 17+ 通常需要 trusted tunnel | USB + Android SDK Platform Tools（ADB） |
| CPU | 主进程，按设备核心数归一化到 0–100% | 主进程或指定进程，占整机 CPU 时间的百分比 |
| 内存 | 内存占用（Footprint）、常驻内存（RSS），MB | 内存占用（PSS）、常驻内存（RSS），MiB |
| 帧率 | 设备屏幕，来自 Instruments Graphics | 设备屏幕，来自 SurfaceFlinger FrameTimeline（Android 12+） |
| 网络 | 目标进程流量，KB/s | 当前 Android user 下的应用 UID，KiB/s；含接收、发送、合计 |
| 耗电 | 应用累计耗电影响分 | 暂不支持 |

两端统一显示“屏幕帧率 · 设备屏幕”。Android 统计整个屏幕实际呈现的帧，切换到画中画、小窗或桌面不需要更换采集目标。CPU、内存和网络仍采集所选应用；内存旁保留 Footprint / PSS / RSS，说明实际统计口径。

Footprint 与 PSS 都用于观察内存占用，但计算方式不同；RSS 表示常驻内存。相同名称不表示两平台数值可直接相减，比较功能仍按平台、来源和范围判断是否可比。

Android 首批适配以 macOS + Android 10 / API 29 及以上的 USB 设备为目标；屏幕帧率需要 Android 12 / API 31 及以上且系统提供 FrameTimeline，Android 10–11 仍可采集其他指标。实际数据以实时读取情况为准。三星 S25 Ultra / Android 16 / DramaBox 是当前真机验证对象。其他厂商、系统构建和应用渲染方式仍需要各自验证。无需 root、辅助 APK 或修改被测应用。

### 快速启动

安装 uv 后，在项目目录执行下面的命令。项目需要 Python 3.11+；Node.js 只在开发或重新构建前端时使用。

```bash
uv run --extra device canary
```

打开 [本地工作台](http://127.0.0.1:8000)。仅连接 Android 时可以安装 `python -m pip install -e .`；另行安装 Android SDK Platform Tools，确保 `adb devices -l` 能看到设备。

默认连接真实设备，数据库统一保存在项目的 `data/platform.sqlite3`，报告保存在 `artifacts/reports/`。日常启动不需要设置 `CANARY_MOCK` 或 `CANARY_DATA_DIR`。

演示模式同时提供模拟 iPhone 和 Android，无需连接手机，也不会调用 ADB：

```bash
CANARY_MOCK=1 CANARY_DATA_DIR="$PWD/data-demo" canary
```

完整操作步骤见 [GETTING_STARTED.md](GETTING_STARTED.md)。

### Android 使用流程

1. 安装 Android SDK Platform Tools，打开手机的开发者选项和 USB 调试。
2. USB 连接电脑，在手机上允许这台电脑调试；打开被测应用。
3. 点击「刷新设备」，选择 Android 设备和应用。页面显示未授权、离线、缺少依赖等连接状态；选择应用后可直接勾选指标。
4. 按需选择 CPU → 内存 → 屏幕帧率 → 网络，然后开始采集。读不到数据的原因显示在实时图表中。
5. 开始采集，在实时页面停止。档案中保留当次应用名、设备名、指标定义及初始采集目标，可导出离线 HTML 或打印。

应用列表统一显示应用名和包名，优先列出可从桌面打开的应用。首次连接时在后台逐项读取并缓存应用名，选择和勾选指标无需等待。可选的 `aapt2` 来自 Android SDK Build Tools；优先只读取 APK 名称资源，读取失败或工具缺失时保留包名。开始采集前会暂停名称读取。

### 帧率与数据口径

- **屏幕帧率**：Android 通过 Perfetto 持续读取 SurfaceFlinger FrameTimeline，按设备时间统计每秒实际呈现的 DisplayFrame。采集自动随任务启动和停止，无需额外命令、APK、root 或 HWUI 设置。
- 全屏、画中画、分屏、桌面都属于同一设备屏幕；帧率不再依赖应用 PID、窗口焦点或图层名称。它表示屏幕整体呈现，不是被测视频的解码帧率，也不直接使用设备的 60 / 120 Hz 刷新率配置。
- 帧率以 1 秒窗口聚合，通常约 2 秒后显示；系统延迟提交的帧会修正对应秒的数据。数据源有效但没有新呈现帧时可为 0；来源缺失、超时或数据不完整时显示原因，不以 0 替代失败。
- CPU / RSS 默认约 1 秒；PSS 约 5 秒；网络约 2 秒。命令延迟会影响实际采样间隔，数据保存实际时间和窗口长度。
- Android 网络只使用可验证的应用 UID 当前计数。没有权限或来源不可用时不降级成整台手机流量。多个应用共用 UID、无法单独统计时，实时图表会说明原因。
- 平均速率按有效窗口加权；内存按连续有效时间段计算；中断不算作有效覆盖。CPU 核心数不可读时，iOS 不发布未经归一化的 CPU 值。
- 对比必须具有一致的平台、来源、范围、单位、归一化方式和语义版本，否则展示不能比较的原因，不计算误导性的差值。

### 工作台交互

创建页只显示创建任务表单。实时采集和档案详情由同一套图表展示，普通滚轮翻页，Option / Alt + 滚轮只缩放当前图表。时间轴按实际结束时间显示。柔白、暖米、鼠尾草、雾蓝、石墨及跟随系统外观可随时切换。

一次只运行一个采集任务。断流、应用退出和恢复均会记录状态及数据缺口。关闭页面后，心跳超时会自动停止采集。报告保存在本机，可离线查看。

### 配置

运行 `canary-init` 创建本地 `.env`，或参考 [.env.example](.env.example)。环境变量优先于 `.env`。

| 变量 | 用途 |
|---|---|
| `CANARY_PORT` | 本地端口，默认 8000 |
| `CANARY_DATA_DIR` | SQLite 数据目录，默认 `data/` |
| `CANARY_ARTIFACTS_DIR` | 报告目录的上级目录，默认 `artifacts/` |
| `CANARY_MOCK=1` | 两个平台的模拟模式 |
| `CANARY_ADB_PATH` | 可选 ADB 可执行文件完整路径 |
| `CANARY_AAPT2_PATH` | 可选 aapt2 可执行文件完整路径，用于读取应用名 |
| `CANARY_PYTHON` | 运行 pymobiledevice3 的 Python 路径 |
| `CANARY_SYSMON_INTERVAL_MS` | iOS sysmon 采样间隔，默认 1000 |

ADB / aapt2 会从显式配置、PATH、Android SDK 环境变量以及 macOS 默认 SDK 目录发现。Android 不需要 iOS tunneld。iOS 17+ 使用虚拟环境中的解释器启动隧道并保持终端运行：

```bash
sudo "$PWD/.venv/bin/python" -m pymobiledevice3 remote tunneld
```

创建页会持续展示该命令，支持复制和重新检查。

### 开发与验证

后端为 FastAPI / SQLite，前端为 React / TypeScript / ECharts。设备 Provider 负责发现和能力预检，Collector 产生标准采样及状态事件，SessionRunner 统一管理生命周期、持久化和报告。

```text
浏览器 → 本地 FastAPI → 会话管理 / 数据库 / 报告
                         ├─ iOS Provider → Instruments / pymobiledevice3
                         └─ Android Provider → ADB / proc / SurfaceFlinger / UID
```

```bash
python -m pip install -e '.[device,test]'
python -m pytest -q
npm --prefix frontend install
npm --prefix frontend test
npm --prefix frontend run generate:api
npm --prefix frontend run build
```

前端产物构建到 `src/canary/web/` 并包含在 Python 包中。API 类型生成使用项目 `.venv/bin/python`。开发时可另启 `npm --prefix frontend run dev`；修改后端端口时同时修改 Vite 代理及报告 origin。

浏览器测试使用独立 Mock 数据目录和端口：

```bash
# 终端 1
CANARY_MOCK=1 CANARY_PORT=8767 CANARY_DATA_DIR="$PWD/data-e2e" canary
# 终端 2
PLAYWRIGHT_BASE_URL=http://127.0.0.1:8767 npm --prefix frontend run test:e2e
```

Android 只读诊断脚本会区分命令成功、有效目标记录和持续新增记录；保存时去除序列号及无关应用/系统网络明细：

```bash
python scripts/probe_android.py --serial '<adb serial>' \
  --package com.storymatrix.drama --seconds 15 \
  --output artifacts/android-probes/device.json
```

### 许可证

[GPL-3.0-or-later](LICENSE)。iOS 集成使用 [pymobiledevice3](https://github.com/doronz88/pymobiledevice3)；Android 实现参考 SoloX 的采集思路，但帧率选择、数据口径和生命周期独立实现。

## English

Canary is a local iOS / Android performance capture tool. Connect a phone by USB and use the browser dashboard to collect metrics, inspect sessions, compare compatible results, and export self-contained reports. The runtime is one local Python service.

```bash
uv run --extra device canary
```

Android requires SDK Platform Tools and authorized USB debugging. Optional `aapt2` resolves APK app labels. iOS 17+ usually requires a trusted tunnel started with the same virtual environment. Mock mode includes both platforms and never invokes ADB.

Android captures process CPU, RSS/PSS, device screen FPS from SurfaceFlinger FrameTimeline, and verified application UID traffic. FrameTimeline requires Android 12+ and measures actual presented display frames rather than the configured refresh rate. Device screen FPS continues across app, picture-in-picture, and home screen transitions; CPU, memory, and network retain the selected app scope. Unknown values remain missing, and incompatible sources are not numerically compared. Android energy and battery temperature are not collected.

The default database is `data/platform.sqlite3`; normal startup needs no environment overrides. The first hardware validation target is Samsung S25 Ultra / Android 16 / DramaBox on macOS. Other Android 10+ devices are capability-probed rather than assumed compatible.

See [GETTING_STARTED.md](GETTING_STARTED.md) for setup and troubleshooting, and [CONTRIBUTING.md](CONTRIBUTING.md) for contribution guidelines.
