# Canary

Canary 是一款 iOS / Android 性能测试工具，支持 CPU、内存、屏幕帧率、网络等指标的实时采集与分析。通过 USB 连接真机，在浏览器中操作，数据保存在本地。

## 功能

- 应用选择：按名称或包名搜索，也可检测手机当前打开的应用。
- 实时曲线：查看指标读数、缩放时间范围、聚焦单项指标。
- 会话档案：保存采集记录、统计数据、告警和日志。
- 会话对比：比较两次采集的平均值与峰值。
- 报告导出：下载离线 HTML，或打印保存为 PDF。
- 外观设置：支持多套配色及跟随系统主题。

## 快速开始

需要 Git 和 [uv](https://docs.astral.sh/uv/getting-started/installation/)。在终端执行：

```bash
git clone https://github.com/GuLu-Mi/Canary.git
cd Canary
uv run --extra device canary
```

启动后访问 [http://127.0.0.1:18000](http://127.0.0.1:18000)。uv 自动管理 Python 和依赖，仓库包含已构建的前端资源，无需安装 Node.js。

设备连接要求：

- **iPhone**：USB 连接、信任电脑并开启开发者模式。iOS 17+ 还需启动开发服务隧道。
- **Android**：安装 ADB，开启 USB 调试并完成授权。

安装、设备配置和采集步骤见 [使用指南](GETTING_STARTED.md)。

## 采集指标

| 指标 | iOS | Android |
| --- | --- | --- |
| CPU 使用率 | 应用主进程占整机 CPU 时间的比例 | 应用主进程占整机 CPU 时间的比例 |
| 内存占用 | Footprint，MiB | PSS，MiB |
| 常驻内存 | RSS，MiB | RSS，MiB |
| 屏幕帧率 | 设备屏幕，Instruments Graphics | 设备屏幕，SurfaceFlinger FrameTimeline |
| 网络 | 应用目标进程，KiB/s | 应用 UID，KiB/s |
| 耗电 | 应用累计耗电影响分 | 暂不支持 |

屏幕帧率采集范围为整台设备，CPU、内存和网络的采集范围为所选应用。指标定义、计算方式及平台差异见 [指标说明](docs/metrics.md)。

## 兼容性

- 已验证的运行环境为 macOS，Python 要求 3.11+。
- Android 最低适配版本为 Android 10；屏幕帧率要求 Android 12+ 且系统提供 FrameTimeline。
- Android 已有三星 S25 Ultra / Android 16 的采集与场景验证，以及 S24 / Android 14 的兼容性修复和短时采样记录。各项覆盖范围见 [兼容性与验证范围](docs/compatibility.md)。
- Windows、Linux 尚未完成真机验证。

## 文档

- [使用指南](GETTING_STARTED.md)
- [指标说明](docs/metrics.md)
- [兼容性与验证范围](docs/compatibility.md)
- [验证记录与验收步骤](docs/validation.md)
- [贡献指南](CONTRIBUTING.md)
- [更新日志](CHANGELOG.md)

## 许可证

[GPL-3.0-or-later](LICENSE)。

设备访问基于 [pymobiledevice3](https://github.com/doronz88/pymobiledevice3) 和 ADB，部分采集实现参考了 [SoloX](https://github.com/smart-test-ti/SoloX)。前端使用 React、TypeScript 和 ECharts。
