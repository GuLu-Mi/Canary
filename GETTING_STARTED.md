# 使用指南

## 安装与启动

### 环境要求

- macOS。
- Git、[uv](https://docs.astral.sh/uv/getting-started/installation/)。
- iPhone 或 Android 真机，以及支持数据传输的 USB 线。

Python 要求 3.11+，由 uv 自动管理。首次安装需要联网下载依赖。

### 安装 Git 和 uv

检查 Git 是否可用：

```bash
git --version
```

macOS 未安装 Git 时，可运行 `xcode-select --install` 安装命令行开发工具。

安装 uv：

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

安装后重新打开终端，运行 `uv --version` 检查是否可用。其他安装方式见 [uv 文档](https://docs.astral.sh/uv/getting-started/installation/)。已安装的工具可跳过对应步骤。

### 启动 Canary

```bash
git clone https://github.com/GuLu-Mi/Canary.git
cd Canary
uv run --extra device canary
```

首次启动会创建 `.venv` 并安装依赖。出现以下日志后，访问 [http://127.0.0.1:8000](http://127.0.0.1:8000)：

```text
Uvicorn running on http://127.0.0.1:8000
```

服务运行期间保持终端打开。仓库包含前端构建产物，无需单独启动前端服务。

## 连接设备

<a id="iphone"></a>
### iPhone

1. 使用 USB 连接 iPhone，解锁并选择「信任此电脑」。Mac 出现配件连接提示时选择允许。
2. 在「设置 → 隐私与安全性 → 开发者模式」中开启开发者模式，按提示重启并确认。入口未显示时，参考 [Apple 开发者模式说明](https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device) 完成设备配对。
3. 打开被测应用。
4. 在 Canary 中点击「刷新设备」，选择 iPhone。

#### iOS 17+ 开发服务隧道

iOS 17 及以上需要通过隧道访问开发服务。创建页提供「复制命令」按钮，复制后在另一个终端执行，并输入 Mac 登录密码。

也可在项目目录执行：

```bash
sudo "$PWD/.venv/bin/python" -B -m pymobiledevice3 remote tunneld
```

隧道启动后，返回页面点击「重新检查连接」。采集期间保持隧道运行，多次采集可复用同一隧道进程。详细要求见 [pymobiledevice3 文档](https://github.com/doronz88/pymobiledevice3)。

<a id="android"></a>
### Android

#### 安装 ADB

在 [Android Studio](https://developer.android.com/studio) 的「Tools → SDK Manager → SDK Tools」中安装：

- **Android SDK Platform-Tools**：包含 ADB，用于连接设备。
- **Android SDK Build-Tools**（可选）：包含 `aapt2`，用于读取应用名称。

安装方式见 [Android SDK Manager 文档](https://developer.android.com/studio/intro/update#sdk-manager)。已有独立 ADB 的环境可直接使用，无需安装 Android Studio。

Canary 自动查找 PATH 和 SDK 目录中的工具，macOS 默认 SDK 路径为 `~/Library/Android/sdk`。自定义路径见 [工具路径配置](#tool-paths)。工具安装完成后，重新启动 Canary。

#### 开启 USB 调试

1. 开启手机开发者选项。通常在「关于手机」中连续点击版本号；三星设备的入口为「关于手机 → 软件信息 → 编译编号」。
2. 开启「USB 调试」，通过 USB 连接电脑。
3. 解锁手机，在调试授权弹窗中选择允许。
4. 打开被测应用，在 Canary 中点击「刷新设备」并选择设备。

页面显示未授权时，需先完成手机上的授权；显示离线时，检查数据线并重新连接。相关设置见 [Android USB 调试文档](https://developer.android.com/studio/run/device)。

Android 最低适配版本为 10。屏幕帧率要求 Android 12+ 且系统提供 FrameTimeline，无需开启 HWUI 呈现模式分析。

## 创建采集任务

在「采集」页选择设备和应用，填写任务信息：

| 字段 | 说明 |
| --- | --- |
| 设备 | 选择已连接的手机 |
| 应用 | 支持按应用名或包名搜索 |
| 会话名 | 可选。留空时使用应用名和开始时间，例如「抖音 @ 2026-09-11 14:30:00」 |
| 持续时间（秒） | 到时自动停止；留空或填 `0` 表示手动停止 |
| 采集指标 | CPU、内存、屏幕帧率、网络；iOS 另支持耗电 |
| 告警设置 | 可选。设置 CPU 和内存告警阈值，指标及单位以输入框标题为准 |

Android 应用名称在后台逐项读取并缓存。缺少 `aapt2` 或名称读取失败时显示包名，不影响采集。

点击「开始采集」进入实时页面，然后在手机上执行测试操作。一次只能运行一个任务；采集期间保持 USB 连接、电脑唤醒和采集页面打开。

## 实时数据

「性能轨道」按 CPU、内存、屏幕帧率、网络、耗电排列。选择内存后会显示「内存占用」和「常驻内存」两条曲线。

| 操作 | 方式 |
| --- | --- |
| 滚动页面 | 鼠标滚轮或触控板 |
| 缩放图表 | 按住 Option / Alt 并滚动，仅缩放鼠标所在图表 |
| 移动时间范围 | 缩放后拖动图表 |
| 查看读数 | 悬停曲线，或在图表中使用左右方向键；Esc 返回最新 |
| 切换图表视图 | 在「图表视图」中选择指标或「多轨总览」 |
| 查看告警与日志 | 展开「会话事件」，日志按最新在上排列 |
| 切换主题 | 页面右上角「外观」 |

各指标更新间隔不同：Android PSS 通常约 5 秒更新一次，屏幕帧率通常约延后 2 秒显示。数据不可用时，图表会显示原因并保留曲线缺口。

### 停止采集

点击「停止采集」，或等待设定的持续时间结束。任务结束后可查看完整记录并导出报告。

关闭页面后，默认约 90 秒未收到心跳会自动停止任务。正常结束测试时，应先停止采集，再关闭页面或退出服务。

## 会话档案

点击侧栏「档案」查看采集记录。列表按日期排列，显示会话名、应用、设备、时长、采样点数和状态。

点击会话名或「查看详情」打开完整曲线、统计数据、会话事件和初始采集目标。详情左上角的「返回会话档案」可返回列表。

## 导出报告

在已结束的会话详情中，打开右上角「导出」菜单。

### HTML

选择「下载 HTML」保存报告。文件包含数据和图表脚本，可直接用浏览器离线打开，支持缩放和悬停查看读数。

### PDF

选择「打印 / 保存 PDF」，在浏览器打印窗口中：

1. 选择「另存为 PDF」或「存储为 PDF」。
2. 设置纸张与方向，建议 A4 纵向。
3. 按需关闭「页眉和页脚」，移除浏览器附加的日期、网址及页码。
4. 检查分页并保存。

未自动弹出打印窗口时，可点击报告中的「打印报告」。PDF 为静态报告，交互曲线保留在 HTML 中。

## 会话对比

进入侧栏「对比」，选择基准会话 A 和对照会话 B，点击「对比」。两者必须为不同的已结束会话，差值按 B − A 计算。

版本对比建议使用相同设备、应用和测试步骤。平台、来源、范围或单位等口径不一致的指标会说明差异，不计算数值差值。

<a id="metrics"></a>
## 指标说明

| 指标 | 定义 |
| --- | --- |
| CPU 使用率 | 目标主进程占整机 CPU 时间的比例，范围 0–100% |
| 内存占用 | iOS 为 Footprint；Android 为 PSS，共享内存按比例分摊 |
| 常驻内存 | RSS，进程当前驻留在物理内存中的页面 |
| 屏幕帧率 | 设备屏幕的帧率；Android 统计每秒实际呈现的 DisplayFrame |
| 网络 | iOS 为目标进程流量；Android 为应用 UID 的收发流量合计 |
| 应用累计耗电 | iOS 的耗电影响分，非电量百分比或毫安时 |

CPU 统计当前目标进程的用户态和内核态时间，不包含应用的其他进程。使用 Android 进程选择功能时，范围为所选进程。六核设备上一个核心持续满载约为 16.7%；大小核按运行时间等权计算，这个百分比不表示实际算力或耗电比例。与其他工具对照时，需要统一进程、测量时段和单核 / 整机口径。

CPU 平均值按有效区间的时长加权，峰值为有效采样区间中的最高值。例如 0% 持续 1 秒、100% 持续 1 秒、0% 持续 8 秒，平均值为 10%。开始采集或中断恢复后，需要先建立计数基线；缺失数据保留缺口，不补成 0%，也不计入平均值或告警。真实空闲的有效区间仍记录为 0%。iOS 核心数读取失败时会自动重试；设备不提供必需的 CPU 计数字段时，CPU 显示不可用，内存继续采集。对比中的 CPU 差值单位为「百分点」。

内存测试通常关注「内存占用」的峰值和长期趋势，RSS 可作为补充参考。Footprint 与 PSS 的统计方式不同，不宜直接跨平台比较。

屏幕帧率与面板刷新率不同。例如 30 FPS 视频可以在 120 Hz 屏幕上重复显示同一帧；开发者选项显示的刷新率不等于应用或屏幕实际产生的新帧数。参见 [Android 刷新率说明](https://source.android.com/docs/core/graphics/multiple-refresh-rate)。

Android 切换到画中画、桌面或其他应用后，屏幕帧率仍为设备整体数据；CPU、内存和网络继续采集所选应用。应用进程退出时，相关应用指标可能中断。

<a id="daily"></a>
## 启动、退出与更新

后续启动，在项目目录执行：

```bash
uv run --extra device canary
```

访问 [http://127.0.0.1:8000](http://127.0.0.1:8000)。iOS 17+ 采集需同时保持开发服务隧道运行。

退出时先停止采集，再在服务终端按 `Ctrl+C`。隧道进程同样通过 `Ctrl+C` 退出。

更新前结束采集并退出服务，然后执行：

```bash
git pull --ff-only
uv run --extra device canary
```

存在本地修改时，更新前先提交或备份。

## 数据与备份

默认路径均位于项目目录：

| 路径 | 内容 |
| --- | --- |
| `data/platform.sqlite3` | 会话、原始采样和事件 |
| `artifacts/reports/` | 自动生成的 HTML 报告 |
| 浏览器下载目录 | 手动下载的 HTML；PDF 保存位置由打印窗口指定 |

备份前结束任务并退出服务，然后复制 `data/` 和 `artifacts/`。建议同时记录项目版本；当前不提供旧格式数据迁移。

## 常见问题

### 找不到 uv

安装后重新打开终端。仍提示 `command not found` 时，按安装器提示将 uv 加入 PATH，并通过 `uv --version` 检查。

### 无法打开页面

检查服务终端是否仍在运行，访问地址是否与启动日志一致。`Address already in use` 表示端口被占用；可使用已启动的实例，或通过 [可选配置](CONTRIBUTING.md#configuration) 修改端口。

### iPhone 无法连接或应用列表为空

检查 USB 连接、设备解锁状态、信任授权和开发者模式。iOS 17+ 还需启动隧道并点击「重新检查连接」。采集前打开被测应用。

`No module named pymobiledevice3` 通常表示解释器不匹配。使用 `uv run --extra device canary` 启动，并复制页面提供的隧道命令，保留其中的解释器路径。

<a id="tool-paths"></a>
### Android 工具路径配置

缺少 ADB 时，安装 Platform-Tools 后重启 Canary。应用仅显示包名时，检查 Build-Tools 是否安装，并等待后台名称读取完成。

自定义安装路径可写入项目根目录的 `.env`。以下为示例，需替换为实际路径：

```dotenv
CANARY_ADB_PATH=/Users/username/Library/Android/sdk/platform-tools/adb
CANARY_AAPT2_PATH=/Users/username/Library/Android/sdk/build-tools/36.0.0/aapt2
```

保存后重启服务。默认 SDK 路径通常无需配置。

### Android 未授权或离线

解锁手机并允许 USB 调试，必要时重新连接数据线。默认 SDK 路径下，可执行：

```bash
"$HOME/Library/Android/sdk/platform-tools/adb" devices -l
```

`device` 表示连接正常，`unauthorized` 表示尚未授权，`offline` 表示设备离线。处理后点击「刷新设备」。

### 指标没有数据

查看图表状态与「会话事件」，检查应用是否运行及设备连接是否正常。部分系统限制 CPU、PSS 或 UID 网络信息读取；屏幕帧率需要 Android 12+ 和 FrameTimeline 支持。其他可用指标会继续采集。

### 任务自动停止

检查持续时间、页面心跳、电脑休眠和 USB 连接状态。停止原因记录在会话事件中。需要手动控制时，将持续时间留空或设为 `0`。

### 档案记录缺失

检查是否使用原来的项目目录，以及 `.env` 或环境变量中是否设置了 `CANARY_DATA_DIR`。不同项目副本和数据目录的档案相互独立。

### 前端资源缺失

完整仓库应包含 `src/canary/web/`。检查下载是否完整；修改过前端源码时，按 [贡献指南](CONTRIBUTING.md) 重新构建。

其他问题可提交到 [GitHub Issues](https://github.com/GuLu-Mi/Canary/issues)，并附上设备型号、系统版本、复现步骤和相关日志。
