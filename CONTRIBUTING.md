# 贡献指南 / Contributing Guide

[中文](#中文) | [English](#english)

---

## 中文

感谢你对本项目的关注！欢迎提交 Issue 和 Pull Request。

### 开发环境搭建

```bash
# 1. Fork 并克隆项目
git clone https://github.com/GuLu-Mi/Canary/.git
cd canary

# 2. 创建虚拟环境
python3 -m venv .venv
source .venv/bin/activate

# 3. 安装开发依赖
pip install -e ".[device,test]"
npm --prefix frontend install

# 4. 验证安装
npm --prefix frontend run test
PYTHONPATH=src pytest -v
```

### 运行测试

CI 使用 `uv.lock` 固定 Python 依赖。需要复现同一环境时，运行 `uv sync --locked --extra device --extra test`，再使用 `.venv` 中的 Python 执行下面的命令。

```bash
# 运行所有测试
PYTHONPATH=src pytest -v

# 运行单个测试文件
PYTHONPATH=src pytest tests/test_database.py -v

# 使用 Mock 模式运行 API 测试
CANARY_MOCK=1 PYTHONPATH=src pytest tests/test_api.py -v

# 前端单元测试
npm --prefix frontend run test

# 前端生产构建
npm --prefix frontend run build

# E2E 测试需先启动 Mock 后端
PYTHONPATH=src CANARY_MOCK=1 CANARY_PORT=8000 python3 -m canary.app
npm --prefix frontend run test:e2e
```

### 同步 OpenAPI 类型

修改了 `src/canary/schemas.py` 或任何 API 路由的 `response_model` 后，请重新生成前端 TS 类型：

```bash
npm --prefix frontend run generate:api
```

该命令会：

1. 调用 `scripts/export_openapi.py` 导出最新 OpenAPI schema 到 `frontend/src/api/openapi.json`
2. 通过 `openapi-typescript` 生成 `frontend/src/api/schema.ts`

PR 提交时请把更新后的 `openapi.json` 和 `schema.ts` 一并提交。

### 代码规范

- Python 代码遵循 PEP 8
- 使用类型注解（Type Hints）
- 函数和类需要有 docstring
- 测试文件命名格式：`test_<模块名>.py`

### 提交 PR 流程

1. 从 `main` 分支创建新分支：`git checkout -b feature/your-feature`
2. 进行修改并确保测试通过
3. 提交时写清楚 commit message
4. 推送到你的 fork 并创建 Pull Request
5. 在 PR 描述中说明改了什么、为什么改

### 报告 Bug

请在 Issue 中提供：

- Python 版本和操作系统
- pymobiledevice3 版本
- iOS 设备型号和系统版本
- 复现步骤
- 错误日志

---

## English

Thanks for your interest in this project! Issues and Pull Requests are welcome.

### Development Setup

```bash
# 1. Fork and clone
git clone https://github.com/GuLu-Mi/Canary/.git
cd canary

# 2. Create virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 3. Install dependencies
pip install -e ".[device,test]"
npm --prefix frontend install

# 4. Verify installation
npm --prefix frontend run test
PYTHONPATH=src pytest -v
```

### Running Tests

CI installs Python dependencies from `uv.lock`. To reproduce that environment, run `uv sync --locked --extra device --extra test`, then use the Python interpreter in `.venv` for the commands below.

```bash
# Run all tests
PYTHONPATH=src pytest -v

# Run a single test file
PYTHONPATH=src pytest tests/test_database.py -v

# Run API tests with Mock mode
CANARY_MOCK=1 PYTHONPATH=src pytest tests/test_api.py -v

# Frontend unit tests
npm --prefix frontend run test

# Frontend production build
npm --prefix frontend run build

# E2E tests need the Mock backend running first
PYTHONPATH=src CANARY_MOCK=1 CANARY_PORT=8000 python3 -m canary.app
npm --prefix frontend run test:e2e
```

### Sync OpenAPI Types

After editing `src/canary/schemas.py` or any route's `response_model`, regenerate the frontend TS types:

```bash
npm --prefix frontend run generate:api
```

This command:

1. Calls `scripts/export_openapi.py` to dump the latest OpenAPI schema to `frontend/src/api/openapi.json`.
2. Runs `openapi-typescript` to regenerate `frontend/src/api/schema.ts`.

Please commit the refreshed `openapi.json` and `schema.ts` together with your PR.

### Code Style

- Follow PEP 8 for Python code
- Use type hints
- Write docstrings for functions and classes
- Test file naming: `test_<module_name>.py`

### Pull Request Process

1. Create a branch from `main`: `git checkout -b feature/your-feature`
2. Make your changes and ensure all tests pass
3. Write clear commit messages
4. Push to your fork and create a Pull Request
5. Describe what changed and why in the PR description

### Bug Reports

Please include in your Issue:

- Python version and OS
- pymobiledevice3 version
- iOS device model and version
- Steps to reproduce
- Error logs
