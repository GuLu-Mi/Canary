# Android FrameTimeline 回归夹具

这里的三份 `.perfetto-trace` 是真实三星 Android 16 屏幕采集输入，用于回放解析与窗口修订问题，不是运行时输出目录。测试由 [test_android_frametimeline.py](../../test_android_frametimeline.py) 直接读取这些文件，应随测试一并提交。

## 来源与用途

关联设备记录为三星 S25 Ultra（SM-S938U）、Android 16 / API 36、DramaBox。三个文件均于 2026-09-11 在提交 `c79c491` 中首次收录。现有记录没有逐文件保存独立采样时间、完整设备构建号、采集命令和脱敏脚本，不能将首次提交日期当成精确采样时间。

| 文件 | 回归场景 | 当前测试断言 |
| --- | --- | --- |
| `samsung_android16_screen_frames.perfetto-trace` | 分块解码实际 DisplayFrame，无需应用元数据 | 8 个窗口、合计 960 帧，窗口帧率约 120 |
| `samsung_android16_detached_screen_frames.perfetto-trace` | 缺少启动确认的独立追踪记录 | 8 个窗口、合计 205 帧，保留真实尾部窗口长度 |
| `samsung_android16_idle_resume_frames.perfetto-trace` | 桌面/画中画结束、等待后返回应用的迟到帧修订 | 181 个最终窗口、合计 5626 帧；一个原为 1 帧的窗口修订为 2 帧，后续数据继续处理 |

上述计数是这些文件的解码期望，不是设备刷新率、采集精度或其他设备的性能承诺。

## 回放

按 [贡献指南](../../../CONTRIBUTING.md#开发环境) 安装测试依赖后，在仓库根目录执行：

```bash
uv run --no-sync python -m pytest tests/test_android_frametimeline.py -q
```

只检查三个真实输入的回放：

```bash
uv run --no-sync python -m pytest tests/test_android_frametimeline.py -q \
  -k 'real_samsung or detached_samsung or real_idle_resume'
```

## 文件校验

2026-09-15 文档整理时校验，文件内容未改动。

| 文件 | 字节数 | SHA-256 |
| --- | --- | --- |
| `samsung_android16_screen_frames.perfetto-trace` | 55619 | `e3d3e3ff9e87f632eebef7181ce3a23200bc6e8f078c174f3e0266266c203baf` |
| `samsung_android16_detached_screen_frames.perfetto-trace` | 12567 | `f443bfa551c3a7601ee2a96fa9882ecd7928cbd8c76c13164f276a0cc1801722` |
| `samsung_android16_idle_resume_frames.perfetto-trace` | 395760 | `68dc7492d89aa7c8b31b2fff5e5f4df517699fdd0172e9e8bb59bc7eb6737524` |

## 新增与替换

现有仓库没有为这三份文件保留独立的自动重新采样脚本。新增夹具时，从屏幕采集流程保存能复现问题的 FrameTimeline 输入，并同时记录采集脚本/命令、代码版本、设备/系统和实际取样日期。裁剪时保留问题依赖的事件顺序、时间关系和必要的开始/结束信息，先验证裁剪后的文件仍能复现问题。

提交前检查设备标识、账户、应用和其他系统元数据，仅保留回归必需内容，并说明实际做过的脱敏处理。当前回放测试只证明解析行为，不能证明整个二进制文件已通过隐私审计。人工构造的协议数据应注明合成来源；原始完整追踪、屏幕截图和会话报告留在本地，不整份复制进夹具目录。
