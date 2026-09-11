# Android 支持说明

设备连接步骤见 [使用指南](GETTING_STARTED.md#android)。

## 系统要求

- Android 10 / API 29 及以上。
- USB 调试已开启并授权。
- 电脑已安装 Android SDK Platform-Tools（ADB）。

屏幕帧率要求 Android 12 / API 31 及以上，且设备提供 FrameTimeline 数据源。无需 root 或辅助 APK。

## 指标来源

| 指标 | 数据来源 | 采集范围 | 更新间隔 |
| --- | --- | --- | --- |
| CPU 使用率 | 进程 CPU 时间 / 整机 CPU 时间 | 应用主进程 | 约 1 秒 |
| 常驻内存 RSS | `/proc/<pid>/status` | 应用主进程 | 约 1 秒 |
| 内存占用 PSS | `dumpsys meminfo` | 应用主进程 | 约 5 秒 |
| 屏幕帧率 | SurfaceFlinger FrameTimeline | 设备屏幕 | 1 秒窗口，约延后 2 秒显示 |
| 网络 | 当前 Android 用户下的 UID 收发计数 | 应用 UID | 约 2 秒 |

实际间隔受 ADB 命令耗时影响，采样记录保留时间戳和窗口长度。Android 暂不支持耗电采集。

## 屏幕帧率

Canary 通过 Perfetto 读取每秒实际呈现的 DisplayFrame。采集随任务启动和停止，无需选择应用图层或开启 HWUI 设置。数据源说明见 [Perfetto FrameTimeline 文档](https://perfetto.dev/docs/data-sources/frametimeline)。

采集范围为设备屏幕，切换全屏、画中画或桌面后保持不变。该指标与面板刷新率、视频解码帧率的含义不同。

系统延迟上报的帧会补入原时间窗口。有效窗口内没有新呈现帧时，数值可为零；数据源缺失或读取失败时，图表保留缺口并显示原因。

CPU、内存和网络仍采集所选应用。应用进程退出时，相关指标可能中断。

## 验证环境

| 电脑系统 | 设备 | Android 版本 | 应用 |
| --- | --- | --- | --- |
| macOS | 三星 S25 Ultra（SM-S938U） | 16 | DramaBox |

已覆盖设备发现、应用名称读取、指标采集、报告生成，以及全屏播放、画中画失焦、返回应用和热启动广告切换。回归数据位于 `tests/fixtures/android/`，用于检查延迟帧、记录截断、进程变化和停止清理等情况。

## 已知限制

- 其他厂商、系统版本及 Windows / Linux 运行环境尚未完成真机验证。
- 尚未完成多机型长时间稳定性测试、采集开销对照测试及外部仪器的帧数校验。
- 部分系统会限制进程内存或 UID 网络数据读取。共享 UID、VPN 和厂商实现差异也可能影响应用流量的可用性。
- Android PSS 与 iOS Footprint 的统计方式不同，不支持直接跨平台计算差值。
