# Android 首版实现与验证记录

验证日期：2026-09-11。当前版本为 **macOS 上、已验证设备的 Android 预览支持**，保留 iOS 的本地采集流程。

## 屏幕帧率当前实现与迟到帧修复（2026-09-11）

Android 新任务使用 `android_screen_fps`，由 Perfetto FrameTimeline 统计设备屏幕实际呈现的 DisplayFrame。新建、实时页、档案和报告统一显示“屏幕帧率 · 设备屏幕”。CPU、内存与网络保持所选应用范围。采集使用每个会话自己的随机 key 随任务启动/停止，不追踪应用图层或窗口，不需附加 APK、root 或手动 Perfetto 命令。

用户反馈的准确场景：桌面关闭画中画 → 等待 → 重新启动 App → 出现热启动广告。正式任务在约 57 秒收到迟到帧后被旧逻辑永久停用 FPS。独立录制同样复现：第 108 秒收到一帧，其真实呈现时间比读取进度早约 9 秒。官方 `flushPendingPresentFences` 会在后续合成时检查呈现 fence；read-complete 只表示当前缓冲区读完，不能保证设备此前的帧已全部上报。

现在常规窗口仍约延后 2 秒展示；迟到帧按真实设备时间补正原来那一秒的完整帧数。DB 原位更新、实时页面原位替换，保持时间、顺序、epoch 和采样点数量不变；不把旧帧挪进当前窗口，也不因有效帧迟到停采。帧的 start/end 分别发送，中间读完一次缓冲区也不代表 end 丢失；最终停止后仍会检查确实缺失的尾部、截断、丢包等问题。

故障原始 trace 回放得到 181 个窗口、5,626 个实际帧。其中一个窗口从 1 修正到 2 FPS，之后的数据持续读到结束。数据库仍为 181 个采样点，WebSocket 多发送一条修订，共 182 条样本事件。脱敏 fixture `samsung_android16_idle_resume_frames.perfetto-trace` 保留实际 DisplayFrame、控制事件和必要统计，去除应用图层名称与 PID；与原始数据逐窗口结果相同。

按用户最新要求，已删除旧数据兼容：历史 iOS 导入器、旧 Android epoch 修正、Surface/HWUI 旧指标和范围映射、旧图层状态改写、无 definitions 的图表推导、无 elapsed_sec 的时间推导、旧数据写入接口与命名修补。新建会话必须使用 CapturePlan。没有主动删除用户已有数据库或会话；旧测试记录不再保证可以正常读取展示。

最终验证：后端 272 passed、1 skipped、3 subtests passed；前端 141 passed；浏览器 6 passed；API 类型生成、TypeScript/Vite 构建、diff 检查通过。独立复核覆盖 split-read、修订幂等性和真实故障 trace 完整链路，无剩余已复现阻断。最终实机短测输出 8 个窗口，约 120 FPS，读到结束尾部，进程正常退出且无残留 trace。更早的连续两分钟播放验证没有覆盖关闭画中画后停留桌面，不能代替本轮故障回归。

协议依据：[FrameTimeline 官方实现](https://android.googlesource.com/platform/frameworks/native/+/refs/heads/main/services/surfaceflinger/FrameTimeline/FrameTimeline.cpp)、[Perfetto 读取行为](https://github.com/google/perfetto/blob/v49.0/src/tracing/service/tracing_service_impl.cc)。

以下为前几轮实现与验证的历史记录，不代表当前代码保留这些兼容或采集路径。

## 创建页修正与历史档案恢复（2026-09-11）

本次修正按用户反馈简化创建流程：Android 应用列表显示应用名和包名，后台补全并缓存名称；创建页不再查询指标能力或要求选择帧率来源、图层及实验选项。指标可以立即勾选，系统自动跟随应用画面，数据读取失败原因显示在实时图表中。名称查询在采集期间暂停。

最终验证：后端 193 passed、1 skipped、3 subtests passed；前端 112 passed；浏览器 E2E 6 passed；构建及 API 契约检查通过。本次没有连接真机，新增自动选择与名称读取主要通过回归测试及本地 AAPT2 资源解析验证。

旧 iOS 记录未被当前服务读取的原因是启动目录从 `data/` 切换到了 `data-v2/`。已使用 SQLite backup 备份两个数据库，再将 24 条旧 iOS 会话及原始样本恢复至当前目录。当前共有 25 条会话（24 iOS / 1 Android）；原数据库、原报告及现有 Android 会话保持完整。旧指标保留历史语义，不与新版不同口径的数据计算差异。

备份与导入记录：`artifacts/archive-recovery/20260911-151952/`。恢复后已重启 8000 端口服务，并通过 HTTP 确认档案数量、旧会话详情、报告与新版静态资源均正常。

随后已将完整数据库从 `data-v2/` 统一回默认 `data/`，旧库移入 `artifacts/data-directory-consolidation/` 作为备份。日常仅使用 `uv run --extra device canary`，无需额外环境变量。

以下为前一轮 Android 接入时的原始验证记录。

## 已实现

- USB ADB 设备发现、授权/离线状态、当前 Android 用户、应用列表和应用名称解析。
- 每次采集前探测指标能力；明确选择主进程或指定进程、帧率来源和内容图层。
- 进程 CPU、RSS、PSS 及最近内存分类，SurfaceFlinger 内容图层帧率、显式选择的 HWUI 界面帧率，应用 UID 接收/发送/合计网络速率。
- 各采样任务独立调度，命令设超时与输出上限；停止时等待清理。进程重启、图层重建、用户/应用身份变化和来源中断有明确状态及缺口。
- 帧率按实际观测窗口统计新增记录。500 毫秒轮询的命令耗时持续超过预算时，调整到 750 / 1000 毫秒；仍无法满足预算则停用该来源，其他指标继续。
- 创建、实时曲线、会话档案、离线 HTML、打印和语义一致的指标对比已贯通。指标定义、采集范围和初始目标随会话保存。
- 保留普通滚轮翻页、Option/Alt 加滚轮独立缩放、实际结束时间轴、主题与字号调整。Android 耗电不开放，不恢复电池温度。

## 自动验证

| 检查 | 结果 |
|---|---|
| 后端完整测试 | 167 passed，1 skipped，3 subtests passed |
| 前端单元测试 | 17 个文件，105 passed |
| 浏览器端到端测试 | 6 passed，涵盖 iOS 与 Android Mock 采集、停止、报告及既有 UI 交互 |
| TypeScript / Vite | 构建通过，资源已更新到 Python 包内 |
| OpenAPI | 项目虚拟环境生成结果与前端契约一致 |
| Python wheel | 构建通过，并核查 Android 模块、报告模板和 HTML 引用的前端资源均在包内 |
| 代码复核 | Android 与共享集成分别复核，已修复本轮发现的问题 |

后端跳过的是需显式环境开关的浏览器/PDF 测试。本轮另行用真实 Android 报告执行了浏览器与 A4 打印检查：桌面 1440 像素、手机 390 像素均无横向溢出或 JavaScript 错误；三页 A4 已逐页检查，图表位于页面范围内，单位不再拆行，内存分类标题与表格保持同页。

生命周期回归覆盖满队列停止、并发停止、错误退出时排空已接收数据、iOS 中断后的速率窗口、仅采进程指标时的 Android 用户身份检查，以及慢身份检查不能误停 FPS、停用 FPS 后不能发布残留尾部样本。

## 真机验证

设备：Samsung S25 Ultra，型号 SM-S938U，Android 16 / API 36。宿主：macOS。应用：DramaBox（`com.storymatrix.drama`）。通过 USB 授权连接，无 root、辅助 APK 或被测应用改造。

本轮只运行读取命令和 Canary 采集流程，没有自动操作手机、修改系统设置或清空全局性能统计。采集使用隔离的数据目录，原有数据库和 8000 端口服务保持原样。

| 场景 | 结果 |
|---|---|
| 20 秒完整链路 | CPU、RSS、PSS、Surface FPS、UID 网络均有样本，正常结束并生成报告 |
| 30 分钟稳定性 | 正常结束，保存 8,025 条样本；自然发生的进程/图层变化后能够继续采集 |
| 后续 40 秒集成复测 | 正常结束，144 条 CPU、内存和网络样本；APK 应用名解析为 DramaBox；两个候选图层时要求明确选择 |
| 最终帧率定向复测 | 当时目标图层已无有效记录，预检返回 `no_target_frames`，未启动错误来源；不能计作最终帧率真机验证通过 |
| 最终代码 25 秒复验 | CPU、RSS、PSS、UID 网络正常结束，共 90 条样本并生成报告；FPS 因当前无有效图层而未纳入 |

30 分钟样本数量：CPU 1,797；RSS 1,799；PSS 360；Surface FPS 1,372；网络接收、发送、合计各 899。

| 30 分钟采样任务 | 命令往返与解析耗时 P95 | 起始轮询周期 |
|---|---:|---:|
| CPU / RSS | 292 ms | 1,000 ms |
| PSS | 272 ms | 5,000 ms |
| Surface FPS | 291 ms | 500 ms |
| UID 网络 | 68 ms | 2,000 ms |

这些耗时包含电脑调度、ADB 往返及读取处理，不是被测应用受到的性能干扰。FPS 超出最初周期的一半，是本轮增加自动降频的依据。

30 分钟运行在最终生命周期边界修复和自动降频加入之前启动，因此它证明的是主体采集链路的持续运行，不能把这次长测描述为最终代码的完整 30 分钟复验。自动降频及相关终止行为已通过回归测试，其真机复测仍需目标内容持续可见并提供有效图层记录。

## 尚未验证及使用边界

- 其他 Android 厂商/版本、Linux/Windows 宿主尚未做真实 USB 闭环。Android 10/API 29 是适配目标下限，不代表全部设备已验证。
- 未完成可重复的采集开/关 A/B 实验、受控的 120 Hz 场景和多应用并行网络传输对照，不宣称采集对应用没有干扰。
- 30 分钟内 FPS 有效观测窗口约 1,777 秒，占总时长约 98.7%；有明确缺口，未达到理想稳定场景 99% 覆盖目标，不宣称连续无损。
- FPS 是选定图层或 HWUI 记录在电脑观测窗口内的新增速率；观测延迟可能造成短窗口波动，不能当作精确视频解码帧率或显示刷新率。未实现 Perfetto 精确帧时间分析。
- 网络只使用可验证的应用 UID 计数；共享 UID 可能包含其他应用。权限、VPN 和厂商统计实现的差异仍需按设备验证。
- HWUI 与 Surface 来源各自标记，不自动互换；Android 耗电保持不支持。

## 当前项目启动

历史记录已恢复，并与新记录统一到默认 `data/` 目录。日常在项目目录运行：

```bash
uv run --extra device canary
```

访问 [本地工作台](http://127.0.0.1:8000)。连接 Android 无需运行 iOS 的 tunneld。完整说明见 [GETTING_STARTED.md](GETTING_STARTED.md)。

本机证据保存在 `artifacts/android-validation/` 和 `output/playwright/`。真机摘要与报告用于本地验证，不应把原始设备诊断输出直接发布到公开仓库。

## 小窗失焦帧率修复验证（2026-09-11）

- 设备：三星 S25 Ultra（SM-S938U），Android 16，DramaBox（com.storymatrix.drama）。用户手动保持小窗播放并点选桌面，采集端不操作手机界面。
- 实际输出：焦点为三星桌面；DramaBox MainActivity 的 `mHasSurface`、`isOnScreen`、`isVisible` 均为 true。旧逻辑只接受获得焦点的 Activity，因此误判。
- 修复后直接运行采集器的帧率采样路径，连续得到 26.90、27.04、26.59、25.38 FPS。只读采样结果写入临时文件，没有新增会话或更换数据库。
- 完全后台的另一份实际输出中，两个 DramaBox 窗口均 `mHasSurface=false`、`isVisible=false`；修复后的筛选不接受任何残留图层。
- 提取后的窗口字段保存在 `tests/fixtures/android/samsung_android16_dramabox_*.txt`，回归覆盖小窗失焦、旧焦点与隐藏状态冲突、精确 Activity 归属、重复窗口实例和重新显示后恢复。分屏/画中画另有自动测试，本次没有逐一真机操作这些模式。

帧率仍是应用画面的新增呈现记录；没有替换为屏幕刷新率，也没有混入桌面帧数据。窗口格式依据 [Android 16 WindowState](https://github.com/aosp-mirror/platform_frameworks_base/blob/android16-release/services/core/java/com/android/server/wm/WindowState.java)。内存名称统一时保留计算口径，参见 [Android 内存指标说明](https://developer.android.com/topic/performance/memory/guide/tools-overview) 与 [Apple 内存 Footprint 说明](https://developer.apple.com/videos/play/wwdc2022/10106/)。

## 已处于画中画时启动采集（2026-09-11，补充修复）

前一节验证了小窗失焦，但没有覆盖同一 Activity 同时存在多个窗口实例的情况。本轮真实采集 `336b989ecd374b9f80401eaf66753645` 起始约 37 秒没有 FPS，之后切换画面才恢复；原因是可见画中画窗口与隐藏旧窗口的 Activity 名相同，而内容图层本身不带 WindowState token，旧筛选因无法区分而同时拒绝。

修复使用 SurfaceFlinger 的 layer ID / parentId 追溯内容图层所属的窗口 token，区分同名实例；不通过列表顺序或“同名中有一个可见”来猜测。缺失或冲突的归属信息仍保守处理。

在用户保持画中画播放、焦点在桌面时，运行 `plan.layer_id=None` 的新采集器完整启动流程，首次样本出现在 1.57 秒；连续四次为 24.41、24.91、24.99、24.92 FPS。采样前后均核实桌面拥有焦点。验证未向用户数据库新增会话，也未停止现有任务。

本轮提取的真实窗口与图层分别保存为 `tests/fixtures/android/samsung_android16_dramabox_pip_duplicate_windows.txt` 和 `samsung_android16_dramabox_pip_layers.txt`。回归覆盖画中画冷启动、逐级父图层、旧隐藏窗口、缺失/循环/冲突的父子关系和失效窗口；初次检测失败再恢复的情况继续沿用采集器的重建基线机制。

## 多指标误断线修复（2026-09-11）

同一记录在约 73 秒处，CPU/RSS 前后样本间隔为 0.995 秒，PSS 为 4.946 秒，网络为 2.009 秒；这些指标没有任何 gap 状态，进程没有变化。旧采集器在帧率图层变化时更新了全局 source_epoch，导致其他指标也携带新分段标记，图表因此插入断线。这不是设备端同时断采。

现在各指标只继承自己来源的分段；帧率换层和帧时间回退只重建帧率基线，进程替换和设备重启仍保留必要的全局断点。读取既有记录时，只对状态事件能明确证明属于帧率换层的误用分段做显示修正，原始记录不改写。该记录 CPU、RSS、PSS 和网络各 4 处错误分段被去除，帧率 3 处来源变化保留，全部时间戳和数值一致。

日志页面和导出报告按最近接收的日志在前显示；内部 API/数据库的事件追加顺序保持一致。
