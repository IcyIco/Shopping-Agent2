# Shopping Agent

模拟淘宝商城 AI 导购智能体。P1 批次 A 提供可独立测试的 FastAPI 后端、PostgreSQL 与 Redis 连接管理、七表模型和 Alembic 迁移。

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

## 开发依赖与启动

将 `.env` 中的密码占位值替换为本机生成的密码。Compose 使用 `POSTGRES_USER` 初始化数据库。Alembic 也使用这个账号。新环境用 `POSTGRES_APP_USER` 和 `POSTGRES_APP_PASSWORD` 配置普通业务账号。Redis 使用 `REDIS_PASSWORD` 认证。以下命令适用于新建的开发库，已有库先核对表和迁移记录。

```powershell
docker compose up -d --wait
Set-Location backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m scripts.grant_app_access --env development
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

所有环境的 FastAPI 都要求填写独立的 `POSTGRES_APP_USER` 和 `POSTGRES_APP_PASSWORD`。已有单账号配置须先在本地 `.env` 中补齐应用凭据，再用管理员迁移、运行授权脚本，最后启动 FastAPI。已有普通账号保留原密码。项目专用数据库的 `PUBLIC` 临时建表权限由授权脚本收回，业务连接只需业务表的读写权限。

- [存活检查](http://127.0.0.1:8000/health) 返回 HTTP 200 和 `{"status":"ok"}`。
- [就绪检查](http://127.0.0.1:8000/ready) 使用应用凭据并行验证两个依赖。均可用时返回 200，有故障时返回 503 和各依赖状态。每项探测的超时由 `DEPENDENCY_TIMEOUT` 控制，单位为秒。
- [Swagger UI](http://127.0.0.1:8000/docs) 和 [OpenAPI](http://127.0.0.1:8000/openapi.json) 列出两个接口。

## 测试与迁移复现

在项目根目录运行以下 PowerShell 命令。生成器只在首次运行时创建 Git 忽略的 `.env.test`，其中包含独立的随机密码。测试使用独立 Compose 项目、两个命名卷和回环端口 15432、16379。Compose 会优先读取当前 shell 已导出的同名变量，请在没有导出开发库连接变量的终端运行。

```powershell
.\backend\.venv\Scripts\python.exe -B backend/scripts/init_test_env.py
docker compose -p shopping-agent-test --env-file .env.test up -d --wait
Set-Location backend
.\.venv\Scripts\python.exe -m alembic -x env=test upgrade head
.\.venv\Scripts\python.exe -m scripts.grant_app_access --env test
.\.venv\Scripts\python.exe -m alembic -x env=test check
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m pytest --integration
```

普通测试离线运行。`--integration` 单独选跑真实 PostgreSQL 与 Redis 用例。缺少完整测试配置或依赖不可用时，显式集成测试会失败。配置和连接模块不会因导入而加载开发库凭据。开发入口 `app.main:app` 加载开发配置，测试通过应用工厂传入测试配置。

在新建且可丢弃的测试库中，可用 `alembic -x env=test downgrade base` 回退七表，随后重新执行升级和授权。回退会删除测试库中的业务数据。停止本组服务时，从项目根目录运行 `docker compose -p shopping-agent-test --env-file .env.test stop`，测试卷保留。

[七表数据字典与事务约定](docs/architecture.md) · [开发约束](AGENTS.md)
