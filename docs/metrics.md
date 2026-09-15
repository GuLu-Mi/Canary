# 指标说明

本文定义当前新建会话的指标范围、单位和计算方式。操作步骤见 [使用指南](../GETTING_STARTED.md)，设备覆盖见 [兼容性与验证范围](compatibility.md)。

## 指标与来源

| 指标 | iOS | Android | 单位 |
| --- | --- | --- | --- |
| CPU 使用率 | Instruments Sysmontap 累计进程 CPU 时间 | `/proc/<pid>/stat` 与 `/proc/stat` 的区间计数 | %，整机口径 |
| 内存占用 | Instruments `physFootprint` | `dumpsys meminfo` 的 PSS | MiB |
| 常驻内存 | Instruments `memResidentSize` | `/proc/<pid>/status` 的 RSS | MiB |
| 屏幕帧率 | Instruments Graphics | SurfaceFlinger FrameTimeline 的 DisplayFrame | FPS |
| 网络 | Instruments 目标进程网络数据 | 当前 Android 用户下的应用 UID 收发计数 | KiB/s |
| 应用累计耗电 | Instruments Energy 的耗电影响分 | 暂不支持 | 分 |

CPU 和内存默认覆盖应用主进程，包括该进程的线程，不汇总应用的其他进程。Android 通过 API 指定进程时，CPU 和内存覆盖所选进程；网页没有进程选择入口。网络仍按应用 UID 统计，屏幕帧率仍覆盖整台设备。

## CPU 计算与统计

CPU 使用率表示进程用户态和内核态运行时间占整机 CPU 时间的比例，范围为 0–100%。六核设备上一个核心持续满载约为 16.7%。大小核按运行时间等权计算，这个比例不表示实际算力或耗电比例。

### 有效区间

以下 `Δ` 表示相邻两次有效快照之差。

| 平台 | 区间使用率 | 平均值的时间权重 | 图表时间定位 |
| --- | --- | --- | --- |
| iOS | `100 × Δ(cpuTotalUser + cpuTotalSystem) / (ΔprocAge × 核心数)` | 设备端 `ΔprocAge`，纳秒转秒 | helper 收到原生快照时的电脑单调时间 |
| Android | `200 × Δ进程ticks / Δ(total_before + total_after)` | 相邻两轮设备 uptime 中点之差 | 完整 shell 调用起止时间的电脑端中点 |

iOS 的 CPU 累计时间和进程年龄使用同一设备快照，按纳秒处理。核心数暂时查询失败会重试；必需的累计计数、年龄或身份字段缺失时 CPU 不可用，内存仍可独立采集。首条快照只建立基线，身份变化、计数回退、断流和无效窗口不能跨区间计算。

Android 每轮通过一次设备端 shell 读取进程身份、RSS、整机 CPU 计数和 uptime。进程计数由前后两次整机计数夹住，以计数中点计算使用率；关键计数先用 shell 内置读取，再输出结果。电脑端 ADB 返回延迟不参与 CPU 比率和平均值权重。

Android 整机计数合计 `/proc/stat` 的 user、nice、system、idle、iowait、irq、softirq、steal；guest / guest_nice 已包含在其他项中，不重复相加。在线 CPU 状态会影响整机计数增长率。

Android 窗口校验规则：

- 同轮读取时差加 20ms 的 uptime 量化余量，不得超过 `min(100ms, 请求间隔的 10%)`。
- 相邻两轮计数中点的不确定性不得超过整机计数增量的 5%。
- 同轮 uptime 可因显示精度而相等，跨轮必须递增。
- 跨轮窗口超过 `max(5 秒, 请求间隔的 3 倍)` 时重建基线。
- 身份变化、设备重启、计数回退和无效窗口产生缺口。CPU 单项失败不丢弃成功读取的 RSS；临时失败恢复后先重建基线。

### 均值、峰值和告警

CPU 汇总只纳入质量为 `valid`、使用率有限且位于 0–100%、窗口时长有限且大于零的区间：

```text
平均值 = Σ(使用率 × 窗口秒数) / Σ窗口秒数
峰值 = 有效区间中的最高使用率
```

例如 0% 持续 1 秒、100% 持续 1 秒、0% 持续 8 秒，均值为 10%。无效区间、首条基线及缺失数据不计入 CPU 均值或告警，不补零、不插值。真实测得的有效 0% 保留。详情、报告和会话对比复用同一汇总口径；CPU 差值单位是“百分点”。

公式与真机精度是不同的验证事项。CPU 负载对照及 iOS 字段兼容性仍有待完成的项目，见 [验收步骤](validation.md#acceptance)。

## 内存与网络

- `1 MiB = 1,048,576 字节`，`1 KiB/s = 1,024 字节/秒`。这些是二进制单位。
- iOS Footprint 与 Android PSS 定义不同，不直接跨平台计算差值。RSS 是当前驻留在物理内存中的页面，可作为补充参考。
- Android 页面内存告警针对 RSS；iOS 针对 Footprint，以阈值输入框标题为准。
- Android 网络输出接收、发送与合计速率。共享 UID、VPN、其他 Android 用户和系统权限可能改变计数可用性或范围；不能把共享 UID 的流量当成唯一应用的流量。
- Android 网络来源不可用时会尝试其他来源。来源切换会清除旧基线并标记新的采集阶段；速率时间窗口使用成功读取命令的中点，排除之前失败探测耗时，不跨来源或故障区间做差。

## 屏幕帧率

Android 通过 Perfetto 读取每秒实际呈现的 DisplayFrame。采集随会话启停，不需要选择应用图层或开启 HWUI 设置；要求 Android 12+ 且系统提供 FrameTimeline。

屏幕帧率与面板刷新率、应用渲染帧率、视频解码帧率的含义不同。30 FPS 视频可能在 120 Hz 屏幕上重复显示同一帧，开发者选项的刷新率不能直接用于校验实际新帧数。

切换全屏、画中画、桌面或其他应用后，采集范围仍为整台设备。CPU、内存和网络继续采集所选应用，应用进程退出时相关应用指标可能中断。

延迟上报的帧会修订原时间窗口。有效窗口内没有新呈现帧时可以为零；数据源缺失、追踪丢包或读取失败保留缺口。异常追踪须确认清理后才能重建，停止期间不会启动新追踪；旧追踪清理无法确认或能力明确缺失时保持不可用。

## 耗电

iOS 的应用累计耗电是耗电影响分，不是电量百分比或毫安时。非有限读数不计入累计值；中断时结束旧能耗分组。Android 暂不提供此指标。

## 更新间隔、缺口与恢复

Android CPU / RSS 通常约 1 秒更新一次，PSS 约 5 秒，网络约 2 秒；屏幕帧率以 1 秒窗口统计，通常延后约 2 秒显示。iOS sysmon 请求间隔默认 1000ms。实际间隔受设备和读取耗时影响，样本保留时间戳及窗口长度。

临时异常记录状态和缺口，可恢复的数据源自动重试。Android 帧率及 iOS 数据流使用 1/2/5/10/30 秒退避，成功样本重置退避；其他采集路径有各自的重试规则。明确不支持的能力不会因重试变为可用。停止、进程变化或设备身份变化按会话生命周期处理，不跨失效阶段计算 CPU / 网络差值。

实时曲线和报告使用完整会话时间轴，以样本和结构化状态事件共同表示等待、有效零值、缺口及不可用状态。图表渲染时可以抽稀显示，但不能因显示优化删除完整历史，或用零值连过故障区间。

## 会话对比与历史定义

对比差值为 B − A。平台、指标 ID、单位、范围、来源、语义版本、归一化方式或聚合方式不一致时，不计算数值差值。对照测试应使用相同设备、应用、进程范围和测试步骤。

会话保留创建时的指标定义。2026-09-15 的单位统一保留二进制换算、指标 ID 和阈值数值；新会话显示 MiB / KiB/s，历史会话保留原标注。更新后需要重启服务并新建会话，正在运行的采集器不会自动替换，也不会重新计算历史数据。

## 实现与参考

- 指标定义与可比性：[metric_catalog.py](../src/canary/metric_catalog.py)、[Android Provider](../src/canary/adapters/android.py)。
- CPU 区间实现：[iOS CPU](../src/canary/collectors/ios_cpu.py)、[Android 进程快照](../src/canary/collectors/android_proc.py)。
- Android 数据源：[FrameTimeline](https://perfetto.dev/docs/data-sources/frametimeline)、[Linux `/proc`](https://www.kernel.org/doc/html/latest/filesystems/proc.html)、[Android 刷新率](https://source.android.com/docs/core/graphics/multiple-refresh-rate)。
- iOS 时间单位的上游参考：[pymobiledevice3 v10.7.0](https://github.com/doronz88/pymobiledevice3/releases/tag/v10.7.0)。该版本说明不证明当前锁定版本或所有 iPhone 都提供所需字段。
