# 架构

Shopping Agent 采用模块化单体和分层架构。后端由一个 FastAPI 应用提供 API，按业务能力逐步划分模块。

## P1.1 后端

Uvicorn 加载 `app.main:app`。`app/main.py` 创建 FastAPI 实例，通过 `include_router()` 注册 `app/api/health.py` 提供的 APIRouter。路由模块声明 HTTP 方法、路径和处理函数。FastAPI 将处理函数返回的字典序列化为 JSON。

`GET /health` 检查应用是否能处理请求，返回 HTTP 200 和 `{"status": "ok"}`。FastAPI 同时提供 `/docs` 和 `/openapi.json`。测试从同一应用入口导入 `app`，通过 TestClient 验证健康接口。

## P1.2 应用配置

Python 首次导入 `app/core/config.py` 时创建共享的 `settings` 实例。`app/main.py` 导入该实例，将 `settings.app_name` 交给 FastAPI 作为应用标题。后续需要配置的模块可从 `app.core.config` 导入同一个对象。Swagger UI 和 OpenAPI 规范都使用这个标题。更新配置后，重启后端进程即可加载新值。

`app/core/config.py` 使用 Pydantic Settings 集中声明 `app_name` 和 `app_env` 两个字符串字段。模块从 `config.py` 的实际位置向上定位项目根目录，读取该目录的 `.env`。每项设置依次采用系统环境变量、`.env` 中的值、类中声明的默认值。`APP_ENV` 接受 `development`、`testing` 或 `production`。无效值会导致配置校验失败，应用无法启动。

根目录的 `.env.example` 提供配置示例，`.env` 保存本地配置并由 Git 忽略。测试通过临时配置和独立 Python 进程验证读取优先级、运行环境校验、配置对象共享、不同工作目录下的文件定位以及重启后的文档标题。

## 后续规划

| 部分 | 计划职责 |
| --- | --- |
| API 层 | HTTP 路由、请求校验、响应与错误映射 |
| 应用层 | 编排导购用例及智能体工作流，按后续里程碑引入 LangGraph 和大模型 |
| 领域层 | 承载商品、优惠和订单等业务规则 |
| 基础设施层 | 接入 PostgreSQL 持久化、Redis 缓存和 RAG 检索所需的外部设施 |
| 前端 | 使用 Vue 3 通过 HTTP API 提供导购交互 |

应用层协调领域逻辑和外部接口调用，领域规则保持独立于 HTTP 框架与基础设施实现。具体模块和契约随里程碑落地。
