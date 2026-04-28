# 基于 pymobiledevice3 的 iOS 性能平台设计

## 1. 目标

我们要做的是一款“像 SoloX，但只做 iOS”的性能测试平台，重点不是简单包装几个命令，而是做成一个可持续演进的 Web 平台：

- 能管理多台 iPhone / iPad
- 能绑定被测 App，发起实时性能采集会话
- 能查看实时图表、日志、告警和测试报告
- 能通过 API 接入自动化测试和 CI
- 能在 iOS 17+ 的 tunnel 机制下稳定工作

这份设计基于两个参考：

- [`pymobiledevice3`](https://github.com/doronz88/pymobiledevice3): 提供 iOS 设备连接、开发者服务、日志、PCAP、DVT sysmon、energy、battery、screenshot 等底层能力
- [`SoloX`](https://github.com/smart-test-ti/SoloX): 提供平台形态参考，重点是“Web 化、实时采集、报告、告警、比对、API”

## 2. 参考项目关键信息

### 2.1 pymobiledevice3 能提供什么

根据项目 README 和 CLI recipe，`pymobiledevice3` 已经明确提供或暴露了这些与性能平台直接相关的能力：

- 设备发现与连接：`usbmux list`
- iOS 17+ 开发者服务隧道：`remote tunneld`、`lockdown start-tunnel`、`remote start-tunnel`
- 应用查询：`apps list`、`apps query`
- 日志：`syslog live`、`developer dvt oslog`
- 进程性能：`developer dvt sysmon process single/monitor`
- 能耗信息：`developer dvt energy PID...`
- 电池监控：`diagnostics battery monitor`
- 抓包：README 中明确列出了 `Network sniffing (PCAP)`
- 截图：`developer dvt screenshot`
- 设备信息：`developer dvt device-information`
- 崩溃日志：`crash pull`

同时，官方文档明确说明：

- 从 iOS 17.0 开始，很多 `developer dvt` 命令都要求先建立 trusted tunnel
- `lockdown start-tunnel` 适用于 iOS 17.4+，`remote start-tunnel` 适用于 17.0-17.3.1
- 隧道建立命令需要提升权限，因为需要创建 TUN/TAP 接口

这意味着，`Tunnel Manager` 不是平台的附属功能，而是 iOS 17+ 平台设计的核心基础设施。

### 2.2 SoloX 值得借鉴什么

从 `SoloX` README 可以抽出几个产品层面的关键点：

- 它是 Web 工具，而不是单纯命令行
- 支持实时收集 CPU、Memory、Battery、Network、FPS 等指标
- 支持报告看板、阈值告警、对比模式、Python/API 调用
- 它的技术栈偏轻：以 Python Web 服务为核心，前端做可视化

但 `SoloX` 的 iOS 方案在 README 中明确提到不支持 iOS 17，这恰好说明我们的设计价值点就在于：

- 直接围绕 `pymobiledevice3` 的 tunnel / DVT 能力构建
- 把 iOS 17+ 真正作为一等公民支持

## 3. 设计原则

### 3.1 产品原则

- 只做 iOS，所有领域模型和页面都围绕 iOS 设计
- 先做稳定指标，再做炫酷指标
- 优先支持真实接入实验室与 CI，而不是单机 Demo
- 平台与采集端解耦，便于扩展为多台采集机

### 3.2 技术原则

- 首发仅推荐 `macOS` 作为采集节点宿主
- 采集链路按“设备节点隔离”设计，避免一台设备故障拖垮整个服务
- 尽量通过长连接流式采集，而不是频繁短命令轮询
- 采集服务与控制平面分离，便于未来横向扩展
- 对 `FPS/Jank` 保持谨慎，不在 MVP 中做稳定承诺

这里有一个设计上的主动取舍：

- 虽然 `pymobiledevice3` 在不同主机系统上都可运行，但从官方 tunnel 支持矩阵看，`macOS` 的兼容性最稳
- 因此第一版平台建议把“采集节点”限定为 `macOS`

这是一个工程判断，不是 `pymobiledevice3` 的绝对限制。

## 4. 平台范围

### 4.1 MVP 必做

- 设备接入与状态管理
- iOS 17+ tunnel 自动维护
- App 选择与 PID 解析
- 实时 CPU / Memory / Battery / Energy / Syslog / Oslog
- 手动截图、崩溃日志拉取
- 会话管理与报告生成
- 阈值告警
- API 与 Python SDK
- Web Dashboard

### 4.2 Phase 2

- PCAP 抓包与流量汇总
- 多设备统一管理
- 会话对比
- 基线分析
- CI 结果回传
- 数据导出

### 4.3 Phase 3 / 实验能力

- FPS / Jank
- 更细粒度的 app network attribution
- launch time / cold start 指标
- trace 深度分析

## 5. 指标能力映射

| 指标/能力 | 目标粒度 | pymobiledevice3 支撑方式 | MVP 结论 |
| --- | --- | --- | --- |
| 设备发现 | 设备级 | `usbmux list` | 支持 |
| 设备基础信息 | 设备级 | `developer dvt device-information` | 支持 |
| App 查询 | App 级 | `apps list/query` | 支持 |
| PID 发现 | 进程级 | `developer dvt sysmon process single` | 支持 |
| CPU | 进程级 | `developer dvt sysmon process monitor` | 支持 |
| Memory | 进程级 | `developer dvt sysmon process monitor` 中的 `physFootprint` 等字段 | 支持 |
| Energy | 进程级 | `developer dvt energy PID...` | 支持 |
| Battery | 设备级 | `diagnostics battery monitor` | 支持 |
| Syslog | 设备级 | `syslog live` | 支持 |
| Oslog | 设备/App 级 | `developer dvt oslog` | 支持 |
| Screenshot | 设备/App 级 | `developer dvt screenshot` | 支持 |
| Crash | App 级 | `crash pull` | 支持 |
| Network | 设备级优先 | README 中列出 `Network sniffing (PCAP)` | Phase 2 |
| FPS/Jank | App/UI 级 | 官方 README/recipe 未明确给出稳定命令 | 实验能力 |
| GPU | App/UI 级 | 当前公开资料里没有稳定路径 | 暂不承诺 |

### 为什么 FPS/Jank 不放进 MVP

因为在官方 README、CLI recipe、iOS 17 tunnel 指南里，我没有看到一个像 `sysmon`、`energy`、`battery` 这样明确、稳定、可直接落平台化的 FPS 命令入口。

所以比较稳妥的路线是：

- 第一阶段把 CPU / Memory / Energy / Battery / Logs 做扎实
- 第二阶段用 `core-profile-session` 或其他可替换插件深入研究 FPS/Jank
- 在系统架构里预留 `DisplaySampler` 插槽，但不让整个产品成败依赖它

## 6. 产品形态

### 6.1 用户视角下的平台模块

- 设备中心
- 应用中心
- 实时监控
- 日志与工件
- 报告中心
- 对比分析
- 告警中心
- 开放 API / SDK

### 6.2 核心页面

#### 设备中心

- 设备列表
- 设备在线状态
- iOS 版本、型号、芯片、连接方式
- tunnel 状态
- 最近一次采集时间

#### 实时监控页

- 当前会话状态
- CPU / Memory / Energy / Battery 趋势图
- 日志流
- 异常事件流
- 截图按钮

#### 报告页

- 测试基本信息
- 指标统计摘要
- 时间轴
- 告警记录
- 崩溃/日志/截图/PCAP 附件
- 与基线对比

## 7. 总体架构

我建议采用“控制平面 + 采集节点”的双层架构，而不是把所有逻辑都塞进一个 Python Web 进程。

### 7.1 架构图

```mermaid
flowchart LR
    U["用户 / CI / Python SDK"] --> W["Web UI / OpenAPI"]
    W --> C["Control Plane"]
    C --> DB["PostgreSQL / TimescaleDB"]
    C --> OBJ["S3 / MinIO Artifacts"]
    C --> WS["Realtime Gateway"]

    subgraph MAC1["Collector Node (macOS)"]
        AG1["Collector Agent"]
        TM1["Tunnel Manager"]
        PR1["Process Resolver"]
        SM1["Samplers:<br/>Sysmon / Energy / Battery / Oslog / Syslog / Pcap"]
    end

    C <--> AG1
    AG1 --> TM1
    AG1 --> PR1
    AG1 --> SM1
    SM1 --> WS
    SM1 --> DB
    SM1 --> OBJ

    D["iPhone / iPad"] <--> TM1
```

### 7.2 为什么这样拆

如果直接做成一个像 SoloX 那样的单体服务，前期当然更快，但在 iOS 场景里会很快遇到几个问题：

- tunnel 是长生命周期资源，需要单独守护
- 一台设备的 `sysmon` / `oslog` / `battery` 流可能卡住，不能影响其他设备
- 真实实验室通常会把设备挂在多台 Mac mini 上
- 控制面和采集面生命周期完全不同

因此更稳的方案是：

- `Control Plane` 负责用户、项目、会话、规则、报告、权限
- `Collector Agent` 负责设备本地连接、tunnel、指标采集、工件上传

## 8. 模块设计

### 8.1 Control Plane

建议使用：

- `FastAPI` 作为 API 层
- `WebSocket` 作为实时数据推送层
- `PostgreSQL + TimescaleDB` 存元数据和时序指标
- `Redis` 做会话状态缓存、实时广播或轻量任务协调
- `MinIO / S3` 存截图、PCAP、崩溃日志、HTML 报告

子模块如下：

- `device-service`
- `session-service`
- `metric-service`
- `report-service`
- `alert-service`
- `artifact-service`
- `auth-service`

### 8.2 Collector Agent

Collector 是整个系统的关键，建议每台采集机部署一个 Agent。

Collector 内部再拆成这些组件：

- `DeviceDiscovery`
- `TunnelManager`
- `AppResolver`
- `ProcessResolver`
- `SamplerSupervisor`
- `ArtifactManager`
- `Uploader`

每个设备启动会话时，再创建一个独立的 `SessionWorker`：

- 管理一个 device + 一个 bundle id
- 维护 PID
- 启动多个 sampler
- 负责重连与失败恢复

### 8.3 Tunnel Manager

这是最重要的基础模块。

职责：

- 判断 iOS 版本
- 判断应该走 `lockdown start-tunnel` 还是 `remote start-tunnel`
- 管理 tunnel 生命周期
- 缓存 `RSD Address`、`RSD Port`
- 向其他采集模块提供统一的 `device_connection_context`

建议实现：

- 首选常驻 `tunneld` 模式
- 单设备失败时支持回退到手动 start-tunnel
- 定时做 tunnel 健康检查
- tunnel 断开时自动重建并广播 session degraded 事件

### 8.4 Process Resolver

SoloX 这类工具经常被忽略的一点是：iOS App 的 PID 不是静态的。

所以平台不能只在开始采集时拿一次 PID，而要有持续解析能力：

- 会话开始时用 bundle id 找当前 pid
- 如果进程退出或重启，自动刷新 pid
- PID 变更时重新绑定 `energy` 等依赖 pid 的采集器

### 8.5 Sampler 体系

统一定义一个抽象接口：

```python
class Sampler(Protocol):
    name: str
    sample_interval: float | None

    async def start(self, session_ctx) -> None: ...
    async def stop(self) -> None: ...
    async def health(self) -> dict: ...
```

建议内置这些 sampler：

- `SysmonSampler`
- `EnergySampler`
- `BatterySampler`
- `SyslogSampler`
- `OslogSampler`
- `PcapSampler`
- `ScreenshotAction`
- `CrashPullAction`

说明：

- `Sampler` 不一定都按固定频率采样
- 日志类更适合流式事件模型
- 截图、拉 crash 更适合作为 action，而不是长期 sampler

## 9. 对 pymobiledevice3 的接入策略

这里是一个关键设计决定。

### 9.1 不建议一开始就深度绑定内部 Python API

原因有三个：

- `pymobiledevice3` 的 CLI 能力公开、文档清晰，更适合快速验证
- 某些内部模块接口未必像 CLI 一样稳定
- 它是 `GPL-3.0`，如果你的目标是闭源商业化，直接作为进程内依赖需要特别谨慎

### 9.2 建议采用“双适配层”

#### 方案 A：CLI Adapter

优先用子进程调用 CLI，适合 MVP：

- 升级独立
- 更接近官方支持路径
- 便于故障隔离
- 适合先把系统打通

#### 方案 B：Python Adapter

对高频、高性能、需要更细粒度控制的能力，再逐步补 Python 适配：

- 减少文本解析开销
- 更好控制流式采集
- 方便做高级重试和上下文管理

最终建议：

- MVP 先以 `CLI Adapter` 为主
- 对 `sysmon`、`battery`、`oslog` 这类高频路径，再按需做 Python Adapter

## 10. 数据模型

建议最少包含以下表或实体。

### 10.1 基础实体

- `collector_node`
- `device`
- `app_profile`
- `test_project`
- `session`
- `session_target`

### 10.2 时序与事件

- `metric_sample`
- `log_event`
- `alert_event`
- `session_event`

### 10.3 工件

- `artifact`
- `report`

### 10.4 示例字段

#### device

- `id`
- `udid`
- `name`
- `product_type`
- `os_version`
- `chip`
- `collector_node_id`
- `connection_type`
- `tunnel_status`
- `last_seen_at`

#### session

- `id`
- `project_id`
- `device_id`
- `bundle_id`
- `pid`
- `status`
- `started_at`
- `ended_at`
- `baseline_session_id`

#### metric_sample

- `id`
- `session_id`
- `device_id`
- `metric_name`
- `metric_scope` (`device` / `process` / `app`)
- `ts`
- `value_numeric`
- `value_json`
- `unit`
- `tags`

## 11. 会话流程

### 11.1 启动流程

1. 设备接入 Collector
2. DeviceDiscovery 更新设备状态
3. TunnelManager 建立或复用 tunnel
4. 用户在 UI 选择 device + bundle id
5. AppResolver / ProcessResolver 获取 pid
6. SessionWorker 创建
7. 启动 `sysmon`、`energy`、`battery`、`syslog`、`oslog`
8. 指标写入时序库并推送到实时页面

### 11.2 运行中

- 周期检测 PID 是否变化
- 周期检测 tunnel 是否可用
- 超阈值触发 alert
- 用户可触发 screenshot / crash pull

### 11.3 结束流程

1. 停止所有采集器
2. 做指标聚合
3. 生成 HTML / PDF 报告
4. 上传工件
5. 更新 session 状态

## 12. API 设计建议

建议分成三层 API：

- 控制 API
- 实时流 API
- 自动化 API

### 12.1 控制 API

```http
GET    /api/devices
GET    /api/devices/{device_id}
POST   /api/sessions
POST   /api/sessions/{session_id}/stop
POST   /api/sessions/{session_id}/actions/screenshot
POST   /api/sessions/{session_id}/actions/pull-crash
GET    /api/sessions/{session_id}
GET    /api/reports/{report_id}
```

### 12.2 实时流 API

```http
GET /ws/sessions/{session_id}/stream
```

推送消息类型：

- `metric.sample`
- `log.event`
- `alert.event`
- `session.event`

### 12.3 自动化 API

```http
POST /api/automation/run-session
```

请求体示例：

```json
{
  "device_udid": "00008110-xxxx",
  "bundle_id": "com.example.app",
  "metrics": ["cpu", "memory", "battery", "energy", "syslog"],
  "duration_sec": 300,
  "thresholds": {
    "cpu_avg": 70,
    "memory_peak_mb": 800
  }
}
```

## 13. 报告设计

报告页建议包含：

- 基本信息：设备、系统、App、构建版本、会话时长
- 总览卡片：CPU 平均值/峰值、Memory 平均值/峰值、Battery 变化、Energy 摘要
- 趋势图：按时间维度展示
- 告警时间轴
- 日志摘要
- 工件列表：截图、PCAP、crash
- 基线对比

为了像 SoloX 一样“拿来就能看”，MVP 就应该支持：

- Web 可视化报告
- 单文件 HTML 导出

## 14. 告警设计

告警规则建议支持三类：

- 绝对阈值：例如 CPU > 80%
- 区间统计：例如 60 秒内 memory 平均值 > 500 MB
- 趋势型：例如电流持续上升且温度超过阈值

告警动作建议先做：

- UI 高亮
- session 事件记录
- webhook

## 15. 推荐技术栈

### 控制平面

- Backend: `FastAPI`
- ORM: `SQLAlchemy`
- DB: `PostgreSQL + TimescaleDB`
- Cache / PubSub: `Redis`
- Realtime: `WebSocket`
- Report: `Jinja2 + Playwright` 或 `Jinja2 + WeasyPrint`

### 前端

- `React`
- `Vite` 或 `Next.js`
- 图表：`ECharts`
- 表格：`TanStack Table`

### 采集节点

- Python 3.11+
- `pymobiledevice3`
- `uv` 或 `pip-tools` 管理依赖
- systemd / launchd 托管采集进程

## 16. 目录结构建议

```text
ios-performance-platform/  <!-- legacy name, now "canary" -->
  apps/
    web/
  services/
    control-plane/
  agents/
    collector/
  libs/
    domain/
    adapters/
      pymobiledevice3_cli/
      pymobiledevice3_python/
  infra/
    docker/
    scripts/
  docs/
```

## 17. 分阶段实施路线

### Phase 0: 技术验证

目标：

- 用 1 台 iPhone 在 macOS 上跑通 tunnel
- 跑通 `sysmon`、`energy`、`battery`、`syslog`
- 验证 bundle id 到 pid 的解析链路

交付：

- PoC collector
- 样本数据
- 指标字段字典

### Phase 1: MVP

目标：

- 单节点、多设备接入
- Web 实时监控
- 会话开始/停止
- 告警
- 报告

交付：

- 可用平台
- 基础 API
- HTML 报告

### Phase 2: 实验室版

目标：

- 多 macOS Collector
- PCAP
- 对比分析
- CI 接入

交付：

- Lab 管理能力
- 自动化能力

### Phase 3: 高级性能分析

目标：

- FPS/Jank 实验模块
- 更细粒度网络归因
- 更强的事件时间轴

## 18. 关键风险与应对

### 18.1 iOS 17+ tunnel 稳定性

风险：

- 隧道中断会直接影响所有 DVT 采集

应对：

- 独立 TunnelManager
- 健康检查 + 自动重建
- Session 状态机中明确 `degraded`

### 18.2 PID 漂移

风险：

- App 重启后，能耗和进程指标会绑错对象

应对：

- 持续 PID 解析
- PID 变更自动重绑 sampler

### 18.3 Network 指标归因难

风险：

- 通过 PCAP 能拿到设备流量，但未必天然能精准归因到 App

应对：

- MVP 先支持设备级流量
- App 级归因放到 Phase 2/3

### 18.4 FPS/Jank 风险高

风险：

- 当前公开资料里，没有看到像 CPU/Memory 那样稳定直出的官方入口

应对：

- 设计预留插件位
- 明确列为实验能力

### 18.5 GPL-3.0 许可风险

风险：

- `pymobiledevice3` 是 GPL-3.0，若你的平台准备对外分发且闭源，需要非常谨慎

应对：

- MVP 先用 sidecar/CLI adapter 降低耦合
- 正式商业化前让法务做许可证评估

这里不是法律意见，但这是必须尽早确认的项目边界。

## 19. 我推荐的最终方案

如果目标是“尽快做出一个真能用、像 SoloX 的 iOS 性能平台”，我建议这样定版：

- 平台形态：Web
- 架构模式：`Control Plane + macOS Collector`
- 采集核心：`pymobiledevice3`
- 接入方式：`CLI Adapter` 起步，热点能力再补 Python Adapter
- 首发指标：CPU / Memory / Energy / Battery / Syslog / Oslog / Screenshot / Crash
- 首发宿主：只支持 macOS Collector
- 实验指标：FPS / Jank / App-level Network Attribution

这条路线的好处是：

- 与 `pymobiledevice3` 的能力边界一致
- 对 iOS 17+ 友好
- 不会因为 FPS 一项把整个项目拖进高风险区
- 很适合后续接 CI、实验室和批量设备管理

## 20. 下一步建议

如果继续往下做，我建议下一步直接进入实现层，不再停留在概念设计：

1. 先做 `Collector PoC`
2. 验证 1 台 iPhone 的 tunnel + sysmon + battery + oslog
3. 定义统一的 metric schema
4. 再起 `FastAPI + WebSocket` 控制平面
5. 最后接 Web 实时看板

## 21. 参考链接

- [`pymobiledevice3` README](https://github.com/doronz88/pymobiledevice3)
- [`pymobiledevice3` CLI recipes](https://raw.githubusercontent.com/doronz88/pymobiledevice3/master/docs/guides/cli-recipes.md)
- [`pymobiledevice3` iOS 17+ tunnels`](https://raw.githubusercontent.com/doronz88/pymobiledevice3/master/docs/guides/ios17-tunnels.md)
- [`pymobiledevice3` discussion: iOS 17 资源采集`](https://github.com/doronz88/pymobiledevice3/discussions/621)
- [`SoloX` README](https://github.com/smart-test-ti/SoloX)
