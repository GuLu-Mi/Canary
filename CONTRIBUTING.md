# 贡献指南

安装和使用步骤见 [使用指南](GETTING_STARTED.md)。以下说明开发环境、测试流程和提交要求。

## 开发环境

依赖：Git、uv、Node.js 22。

Fork 并克隆仓库后，在项目目录执行：

```bash
uv sync --locked --extra device --extra test
npm --prefix frontend ci
```

Python 和前端依赖分别由 `uv.lock`、`frontend/package-lock.json` 固定。测试命令使用 `uv run --no-sync`，复用已安装的开发依赖。

## 测试与构建

```bash
uv run --no-sync python -m pytest -q
npm --prefix frontend test
npm --prefix frontend run generate:api
npm --prefix frontend run build
```

修改 API 路由或 schema 后，重新生成并提交 `frontend/src/api/openapi.json` 和 `frontend/src/api/schema.ts`。

前端构建输出到 `src/canary/web/`，随 Python 包分发。修改前端时需同时提交源码和构建产物；source map 仅用于本地调试，不包含在安装包中。

### 浏览器测试

安装 Playwright Chromium：

```bash
cd frontend
npx playwright install chromium
cd ..
```

在项目根目录启动测试服务：

```bash
PYTHONPATH=src CANARY_PORT=8767 uv run --no-sync python tests/e2e_server.py
```

在另一个终端运行：

```bash
PLAYWRIGHT_BASE_URL=http://127.0.0.1:8767 npm --prefix frontend run test:e2e
```

测试服务使用 `tests/` 中的设备替身，默认写入临时目录。`CANARY_DATA_DIR` 和 `CANARY_ARTIFACTS_DIR` 会覆盖默认路径，运行测试时应使用独立目录。测试结束后按 `Ctrl+C` 退出服务。

离线报告与打印布局检查：

```bash
CANARY_TEST_REPORT_BROWSER=1 uv run --no-sync python -m pytest tests/test_report.py -q
```

该检查需要 Chromium，覆盖离线打开、图表缩放、结束时间和 A4 / Letter 打印布局。

### 前端热更新

启动 Python 服务后，在另一个终端执行：

```bash
npm --prefix frontend run dev
```

开发页面地址为 `http://127.0.0.1:5173`，API 和 WebSocket 代理到 `18000`。修改后端端口时，需同步调整 `frontend/vite.config.ts` 和 `frontend/.env.development` 中的报告地址。

### 依赖审计

```bash
# 运行依赖
npm --prefix frontend audit --omit=dev --registry=https://registry.npmjs.org

# 包含开发依赖
npm --prefix frontend audit --registry=https://registry.npmjs.org
```

审计结果随锁文件和漏洞数据库变化。记录审计日期、工具版本、对应提交及告警摘要；有待处理的告警放入带日期的维护记录或 Issue。开发依赖不随 Python 运行环境安装。开发服务仅监听本机，依赖升级需通过测试、构建和 API 类型检查。

<a id="configuration"></a>
## 可选配置

在项目根目录创建 `.env`，参考 [.env.example](.env.example)。环境变量优先于 `.env`，修改后重启服务。

例如修改端口：

```dotenv
CANARY_PORT=8001
```

启动命令仍为 `uv run --extra device canary`，访问地址以启动日志为准。

| 变量 | 默认值 / 用途 |
| --- | --- |
| `CANARY_HOST` | `127.0.0.1` |
| `CANARY_PORT` | `18000` |
| `CANARY_API_TOKEN` | 默认不启用；设置后对受保护的 API 和 WebSocket 请求校验令牌，见下节 |
| `CANARY_DATA_DIR` | 项目 `data/`，存放 SQLite 数据库 |
| `CANARY_ARTIFACTS_DIR` | 项目 `artifacts/`，报告位于其 `reports/` 子目录 |
| `CANARY_ADB_PATH` | ADB 可执行文件的绝对路径，默认自动查找 |
| `CANARY_AAPT2_PATH` | aapt2 可执行文件的绝对路径，用于 Android 应用名解析 |
| `CANARY_PYTHON` | 运行 pymobiledevice3 的解释器，默认为当前虚拟环境 |
| `CANARY_SYSMON_INTERVAL_MS` | `1000`，iOS sysmon 采样间隔 |
| `CANARY_SESSION_CLIENT_TIMEOUT_SEC` | `90`，页面心跳超时时间 |

也可运行 `uv run --extra device canary-init` 交互配置端口。

ADB / aapt2 按显式配置、PATH、Android SDK 环境变量、macOS 默认 SDK 目录的顺序查找。自定义数据目录前，应结束采集并完成备份。

<a id="api-token"></a>
### API Token

在 `.env` 中设置 `CANARY_API_TOKEN`，或通过同名环境变量提供令牌，然后重启 Canary。下面的 `YOUR_TOKEN` 都是占位符，使用时替换为同一个自定义令牌。

浏览器首次访问：

```text
http://127.0.0.1:18000/?token=YOUR_TOKEN
```

前端将令牌保存在当前标签页的 `sessionStorage` 中，并为 API 请求添加 Bearer 认证，为 WebSocket 添加 `token` 查询参数。HTTP API 调用示例：

```bash
curl -H 'Authorization: Bearer YOUR_TOKEN' http://127.0.0.1:18000/api/devices
```

更换令牌前先停止采集。修改配置并重启服务后，在原标签页的浏览器开发者工具 Console 执行以下命令，再访问带新令牌的地址；仅修改地址不会覆盖已缓存的旧令牌。

```javascript
sessionStorage.removeItem("canary_api_token");
```

禁用认证时移除配置中的令牌，清除标签页缓存，并从不带 `token` 的地址重新进入。报告页面、静态资源、健康检查及初始化接口不在这项认证的保护范围内。当前页面退出时的自动停止请求也不携带令牌；启用认证时应先在页面内点击「停止采集」，否则依赖心跳超时停止。

### Android 指定进程

网页默认采集应用主进程，没有进程选择控件。API 的 `CaptureRequest.process_pid` 可指定属于目标应用的进程；服务端会检查进程和应用身份。此时 CPU、RSS、PSS 使用所选进程，网络仍按应用 UID 统计，屏幕帧率仍按设备统计。接口字段见运行服务的 `/docs` 和 [生成的 OpenAPI 契约](frontend/src/api/openapi.json)。

## 代码结构

```text
src/canary/
  adapters/          设备发现、应用查询与采集准备
  collectors/        数据读取、解析与采样事件
  session_runner.py  任务生命周期、持久化与报告生成
  db.py              SQLite 存储
  app.py             HTTP / WebSocket 接口
  templates/         报告模板
  report_assets/     离线报告图表库
  web/               前端构建产物
frontend/src/        React / TypeScript 源码
tests/               Python 测试、设备数据 fixture 与测试服务
frontend/e2e/        浏览器测试
```

采集器输出标准样本、指标状态和日志事件。数据不可用时保留缺口与原因；指标来源或范围变化时需明确标记。修改指标定义时，同步检查实时曲线、档案、报告和对比功能。

设备 Provider 负责发现、应用身份与采集准备；Collector 读取设备数据；SessionRunner 处理生命周期、持久化和事件推送。SQLite 中的样本与状态事件共同生成完整时间轴，图表缺口不能用日志文字猜测或补零。报告与会话对比复用后端定义及汇总，前端只负责展示与交互。项目使用单个本地服务，不包含远程采集节点或产品 Mock 模式；测试替身位于 `tests/`。

## 文档与验证材料

| 内容 | 维护位置 |
| --- | --- |
| 安装、设备连接、日常操作和排障 | [使用指南](GETTING_STARTED.md) |
| 指标范围、单位、计算公式和缺口规则 | [指标说明](docs/metrics.md) |
| 系统要求、机型矩阵和已知限制 | [兼容性与验证范围](docs/compatibility.md) |
| 按日期记录的验证结果及验收步骤 | [验证记录](docs/validation.md) |
| 用户可感知的功能和行为变化 | [更新日志](CHANGELOG.md) |
| 可复用的最小设备输入 | `tests/fixtures/`；Android 来源见 [夹具说明](tests/fixtures/android/README.md) |

公开 `docs/` 文件由根 `.gitignore` 的白名单管理；新增公开文档时同步修改规则并补文档入口。设计草稿、实施计划、诊断原件和代理记录放在被忽略的 `docs/local/` 或 `.superpowers/`，不作为当前功能说明。生成报告、截图、数据库和本地配置也不提交。

每条验证记录写明日期、代码提交或补丁标识、主机/设备/依赖版本、命令与场景、结果、跳过项和未验证范围。自动化通过、真机能采样、精度对照和稳定性验证分别记录。保留历史结果，不把旧测试数量改成当前数量；记录不完整时明确缺失信息，不补写未经验证的结论。脱敏后确有回归价值的最小样本才进入夹具目录。

## Pull Request

- 从最新 `main` 创建分支。
- 说明改动原因、行为变化和测试结果。
- 提交更新后的 API 类型及前端构建产物。
- 设备相关改动附上机型、系统、应用和测试场景。
- 不提交 `.env`、采集数据、报告或未脱敏的设备诊断文件。

<a id="feedback"></a>
## 问题反馈

通过 [GitHub Issues](https://github.com/GuLu-Mi/Canary/issues) 提交问题，建议包含：

- 项目版本或 commit。
- 电脑系统、手机型号及系统版本。
- 被测应用、复现步骤、预期行为与实际结果。
- 相关指标状态、会话事件和终端日志。

上传日志或报告前，移除序列号、账户信息等敏感内容。
