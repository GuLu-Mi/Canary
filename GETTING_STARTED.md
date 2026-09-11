# Canary 启动与使用

Canary 在接着手机的电脑上运行。启动本地 Python 服务后，浏览器访问本机地址即可；正式使用不需要再启动 Vite。

## 1. 安装与启动

在项目目录执行：

```bash
uv run --extra device canary
```

uv 会管理项目环境和依赖；已有 `.venv` 不需要手动重新创建。连接 Android 还需安装 ADB。

浏览器打开 [http://127.0.0.1:8000](http://127.0.0.1:8000)。仓库包含已构建前端；修改前端或提示资源缺失时执行：

```bash
npm --prefix frontend install
npm --prefix frontend run build
```

默认使用真实设备，会话保存在 `data/platform.sqlite3`，报告位于 `artifacts/reports/`。日常启动无需设置环境变量。

只有明确要使用独立的演示/测试数据时，才需要指定其他数据目录。

## 2. 连接 Android

1. 安装 Android SDK Platform Tools。已安装 Android Studio 的 Mac 通常已有 `~/Library/Android/sdk/platform-tools/adb`。
2. 在手机开启开发者选项及 USB 调试，用 USB 连接电脑，并在手机上允许这台电脑调试。
3. 在终端检查设备状态：

```bash
adb devices -l
```

如果 ADB 不在 PATH，可以使用完整路径，或在 `.env` 中设置：

```dotenv
CANARY_ADB_PATH=/Users/yourname/Library/Android/sdk/platform-tools/adb
```

`device` 表示已连接，`unauthorized` 表示手机尚未授权，`offline` 表示连接异常。工作台会显示这些状态；点击「刷新设备」会强制重新查找。

4. 打开手机上的目标应用，在工作台选择设备和应用。
5. 直接选择 CPU、内存、屏幕帧率和网络。Android 的耗电不开放；数据读取失败的原因会显示在实时图表中。
6. 点击开始采集。普通滚轮用于页面滚动，Option / Alt + 滚轮只缩放所在图表。

应用列表与 iOS 一样显示应用名和包名。首次连接会在后台补全名称并缓存，等待名称时也能选择应用和勾选指标；开始采集后会暂停名称读取。可选的 `aapt2` 来自 Android SDK Build Tools，可以通过 `CANARY_AAPT2_PATH` 指定完整路径。工具缺失或名称读取失败时保留包名。

## 3. Android 屏幕帧率

创建页勾选「屏幕帧率」即可，采集随任务自动启动和停止，不需要手动运行 Perfetto、开启 HWUI 分析或安装辅助 APK。

需要 Android 12 或更新系统并支持 FrameTimeline。采集范围是整台设备的屏幕；切换小窗、画中画、桌面或让应用退到后台时，仍统计当前屏幕的实际呈现帧。CPU、内存和网络保持所选应用的范围。

帧率按每秒实际呈现帧数计算，通常约 2 秒后显示；系统延迟提交的帧会修正对应秒的数据。帧率不是直接读取 60 / 120 Hz 的刷新率设置。系统无法提供数据或 USB 读取失败时，实时图表会显示原因，其他可用指标继续采集。

## 4. 连接 iPhone

1. 安装上述 `.[device]` 依赖。
2. USB 连接 iPhone，在手机上信任电脑，打开开发者模式及被测应用。
3. iOS 17+ 通常需要先开 trusted tunnel。在另一个终端执行：

```bash
sudo "$PWD/.venv/bin/python" -m pymobiledevice3 remote tunneld
```

保持该终端运行。工作台创建页也会持续展示正确解释器对应的命令，支持复制和重新检查。Android 不需要这个隧道。

如果出现 `No module named pymobiledevice3`，说明运行命令的 Python 与安装依赖的虚拟环境不同。请使用项目 `.venv/bin/python`，或设置 `CANARY_PYTHON`。

## 5. 档案、报告与对比

停止后在会话档案里查看记录。列表使用应用名、设备名，详情保留具体指标来源及采集范围。导出菜单可下载离线 HTML 或打印/保存 PDF；HTML 内含图表，不依赖本地服务继续运行。

同一次任务中的 CPU/RSS/PSS 可能是主进程或明确选定的进程，网络是应用 UID，屏幕帧率是设备整体。它们的范围不同。切换 Android user、应用卸载或更新时要重新选择目标。

对比页只为相同平台、来源、范围、单位和语义的指标计算差异。平台、来源、范围、单位或语义不一致时，会说明不能比较的原因。

## 6. 常见问题

| 情况 | 处理方式 |
|---|---|
| 看不到 Android | 检查 ADB 路径、USB 调试授权与连接状态，然后刷新设备 |
| 看得到应用但指标不可用 | 在手机上打开应用，重新检查；某些厂商限制 `/proc`、FrameTimeline 或 UID 计数读取 |
| 只有 RSS，没有 PSS | 两者独立探测；保留可用指标，不以 RSS 冒充 PSS |
| 网络没有数据 | 当前系统未暴露可验证的应用 UID 计数；不会改用整机流量 |
| 应用使用共享 UID | 无法单独统计当前应用时，在实时图表说明原因 |
| 屏幕帧率不可用 | 需要 Android 12+ 且提供 FrameTimeline；按实时图表中的原因检查系统支持与 USB 连接 |
| 静止屏幕 FPS 很低或为 0 | 数据源有效时表示本窗口实际呈现帧较少；帧率不等于刷新率设置 |
| 采集自动停止 | 同时只允许一个任务；页面关闭后心跳超时、设备断开或应用身份改变可能停止任务 |
| 页面提示前端资源缺失 | 执行 `npm --prefix frontend run build` |

## 7. 无设备体验与开发

```bash
# 无设备演示，包含 iOS 和 Android
CANARY_MOCK=1 CANARY_DATA_DIR="$PWD/data-demo" .venv/bin/canary

# 后端验证
.venv/bin/python -m pip install -e '.[device,test]'
.venv/bin/python -m pytest -q

# 前端验证
npm --prefix frontend test
npm --prefix frontend run generate:api
npm --prefix frontend run build
```

浏览器测试先在独立端口启动 Mock 服务，再运行：

```bash
# 终端 1
CANARY_MOCK=1 CANARY_PORT=8767 CANARY_DATA_DIR="$PWD/data-e2e" .venv/bin/canary
# 终端 2
PLAYWRIGHT_BASE_URL=http://127.0.0.1:8767 npm --prefix frontend run test:e2e
```

前端开发可启动 `npm --prefix frontend run dev`，默认访问 5173、代理到 8000；更换后端端口时同时更新 Vite 代理和 `VITE_CANARY_REPORT_ORIGIN`。类型生成脚本使用项目 `.venv`，避免系统 Python 的依赖版本与服务不一致。

## English quick reference

Run `uv run --extra device canary` from the project directory and open localhost:8000. The default database is `data/platform.sqlite3`; no environment overrides are needed for normal use.

Android: install Platform Tools, enable and authorize USB debugging, open the app, then select supported metrics. Optional aapt2 resolves app labels. iOS 17+: start pymobiledevice3 trusted tunnel with the same virtualenv Python. Android does not require tunneld.

Mock mode includes both platforms. Reports work offline; comparisons enforce matching metric semantics. See [README.md](README.md) for the support matrix and metric definitions.
