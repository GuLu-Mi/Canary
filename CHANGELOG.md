# Changelog / 更新日志

本文件记录项目的所有重要变更。格式基于 [Keep a Changelog](https://keepachangelog.com/)。

All notable changes to this project will be documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/).

## [0.1.0] - 2025-07-01

### 新增 / Added

- 基于 pymobiledevice3 的 iOS 实时性能采集（CPU、内存、电池、网络、FPS、能耗）
- Web 控制台，支持 WebSocket 实时数据推送
- USB 设备自动发现与应用列表查询
- iOS 17+ Tunnel 原生支持
- 会话管理（创建/停止/删除/心跳检测/客户端断连自动停止）
- PID 动态监测（App 退出/重启自动处理）
- 阈值告警系统
- HTML 报告生成（自包含 SVG 图表）
- 会话对比功能
- 分布式模式（采集节点 + 中心平台，心跳同步 + 报告上传）
- Mock 模式（无需真实设备即可体验完整功能）
- 采集流自动重试机制（最多 3 次）
