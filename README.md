# Shopping Agent

模拟淘宝商城 AI 导购智能体。P1.1 提供 FastAPI 后端、健康检查、Swagger UI 和自动化测试。P1.2 集中管理应用配置。

## 配置开发环境

需要 Python 3.13 和 Git。以下命令在项目根目录通过 PowerShell 执行。先确认 `python --version` 显示 `Python 3.13.x`，再执行后续命令。已有 `backend/.venv` 时可以跳过 `python -m venv .venv`。

```powershell
python --version
Set-Location backend
python -m venv .venv
.\.venv\Scripts\python.exe -c "import sys; print(sys.version); print(sys.executable); print(sys.prefix != sys.base_prefix)"
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

解释器路径应以 `backend\.venv\Scripts\python.exe` 结尾，最后一行解释器检查应显示 `True`。直接调用项目解释器即可使用虚拟环境。macOS 或 Linux 上先运行 `cd backend`，并将安装、启动和测试命令中的虚拟环境解释器路径替换为 `./.venv/bin/python`。

## 应用配置

在项目根目录准备 `.env`。已有文件时直接编辑所需的设置。新检出时可在 PowerShell 运行以下命令。

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
```

| 配置 | 默认值 | 用途 |
| --- | --- | --- |
| `APP_NAME` | `Shopping Agent` | Swagger UI 和 OpenAPI 文档使用的应用名称 |
| `APP_ENV` | `development` | 标记运行环境，可用值为 `development`、`testing` 和 `production` |

每项设置优先使用系统环境变量，其次使用项目根目录 `.env` 中的值，最后使用默认值。修改配置后重启后端即可生效。`APP_ENV` 的值超出上述范围时，应用启动会报配置校验错误。`.env` 由 Git 忽略，`.env.example` 用于共享示例。

## 启动后端

在 `backend` 目录运行：

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- [健康检查](http://127.0.0.1:8000/health) 返回 HTTP 200 和 `{"status": "ok"}`。
- [Swagger UI](http://127.0.0.1:8000/docs) 展示 API 文档。页面的前端资源由 FastAPI 默认配置引用，浏览器需要能访问相应的 CDN。
- [OpenAPI 规范](http://127.0.0.1:8000/openapi.json) 列出 `GET /health`。

使用 `Ctrl+C` 停止服务。

## 运行测试

在 `backend` 目录运行：

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

pytest 检查健康接口的 HTTP 状态码和 JSON 响应，并验证配置默认值、读取优先级、运行环境校验、配置对象共享、文件定位和重启后的文档标题。运行测试无需单独启动 Uvicorn。

## 项目说明

- `backend/app/main.py` 创建应用并注册路由。
- `backend/app/core/config.py` 定义并加载应用配置。
- `backend/app/api/health.py` 定义健康接口。
- `backend/tests/test_health.py` 验证接口契约。
- `frontend/` 和 `data/` 预留给后续阶段。Git 不记录空目录。
- [架构](docs/architecture.md) 和 [开发约束](AGENTS.md) 记录后续开发边界。
