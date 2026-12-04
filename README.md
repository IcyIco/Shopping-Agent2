# Shopping Agent

教学商城导购系统，包含 Vue 3 商城、FastAPI、三专家 LangGraph 工作流、中文混合检索、个人偏好和模拟售后。

**完整启动**　在仓库根目录运行 `python deploy.py`。Docker Compose 就绪后访问 `http://127.0.0.1:8080`，接口文档在 `/api/docs`。首次运行会生成 Git 忽略的 `.env.release`、初始化独立数据卷并校验两套检索模型。注册即可浏览商城、管理收藏和偏好。模拟账号的初始密码保存在该配置的 `SEED_DEMO_A_PASSWORD` 和 `SEED_DEMO_B_PASSWORD`。需要真实对话时在该文件填写 `DEEPSEEK_API_KEY`，再运行一次启动命令。

[部署、评测及验收手册](docs/release.md) · [最终验收结果](docs/acceptance.md) · [架构与数据模型](docs/architecture.md)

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
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

所有环境的 FastAPI 都要求填写独立的 `POSTGRES_APP_USER` 和 `POSTGRES_APP_PASSWORD`。已有单账号配置须先在本地 `.env` 中补齐应用凭据，再用管理员迁移、运行授权脚本，最后启动 FastAPI。已有普通账号保留原密码。项目专用数据库的 `PUBLIC` 临时建表权限由授权脚本收回，业务连接只需业务表的读写权限。

- [存活检查](http://127.0.0.1:8000/health) 返回 HTTP 200 和 `{"status":"ok"}`。
- [就绪检查](http://127.0.0.1:8000/ready) 使用应用凭据并行验证两个依赖。均可用时返回 200，有故障时返回 503 和各依赖状态。每项探测的超时由 `DEPENDENCY_TIMEOUT` 控制，单位为秒。
- [Swagger UI](http://127.0.0.1:8000/docs) 和 [OpenAPI](http://127.0.0.1:8000/openapi.json) 提供接口说明、请求示例结构、响应模型和状态码。可通过 Swagger 的 Authorize 输入登录返回的访问令牌。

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

如果库中已有正文为 null 的结构化消息，回退 `p1d_0001` 会被原结构的非空约束阻止。升级和正常运行允许这些消息。在新建且可丢弃的测试库中，可用 `alembic -x env=test downgrade base` 回退七表，随后重新执行升级和授权。回退会删除测试库中的业务数据。停止本组服务时，从项目根目录运行 `docker compose -p shopping-agent-test --env-file .env.test stop`，测试卷保留。

## 商城样本、种子导入与公开接口

二期独立保存一期的三份原始 JSON，包含 24 件商品、5 张券和 5 笔订单。种子导入器把原始商品与补充详情按公开编号关联。完整目录再加入六类各 16 件商品，共 120 件。新增规格、评价和库存等均为教学模拟数据。图文卖点使用项目内六张分类示意图，在详情响应中提供图片地址和替代文字。

首次导入时，在 Git 忽略的项目根 `.env` 中填写两个独立的本地密码 `SEED_DEMO_A_PASSWORD` 和 `SEED_DEMO_B_PASSWORD`。测试 CLI 对应 `.env.test`。模拟用户为 `demo_a`、`demo_b`，数据库仅保存 Argon2id 哈希。运行以下命令前按上文完成迁移和业务账号授权，在 `backend` 目录选用所需数据集。

```powershell
.\.venv\Scripts\python.exe -m scripts.seed_catalog --env development --dataset original
.\.venv\Scripts\python.exe -m scripts.seed_catalog --env development --dataset full
```

空库可直接执行 `full`，已载入 `original` 时执行 `full` 只补 96 件。再次导入会核对已存在的记录，遇到编号或内容冲突整批回滚。已有账号保留原密码。两个模拟用户按显式映射分别拥有 3 笔和 2 笔订单。每单数量 1，成交单价与名称取一期目录快照；物流状态、事件顺序和原始时间文本来自一期。完整库上执行 `original` 会保留扩充记录。固定样本验收在隔离测试事务内进行。

| 接口 | 输入与结果 |
| --- | --- |
| `GET /products` | 支持 `category`、`keyword`、多值 `tags`、含端点的 `min_price` / `max_price`、多值 `spec=规格名=值` 及四种排序。返回 `items`、`total`、`page`、`page_size`、`status`。页码从 1 开始，默认每页 6 件，最多 100 件。状态 `no_match` 表示没有匹配商品，`budget_mismatch` 表示匹配商品均超出给定价格范围。请求超出末页时返回空列表和真实总数。 |
| `GET /products/{product_id}` | 按一期公开编号查询，含价格、库存、规格、长描述、教学评价和图文卖点。合法但不存在的编号返回 404，缺货商品仍可查看。 |
| `GET /coupons` | 支持 `category`、`amount` 和 `eligible_only`。筛选类目时包含全品类券，按门槛和公开编号排序。提供消费金额后返回资格与差额；未提供时这两个字段为 null。 |

金额对外序列化为两位小数字符串。输入校验拒绝非法参数、非有限金额以及含有非零分以下金额的输入。SQL 负责确定性的类目、规格、价格判断和排序；文本匹配使用完整目录里的类目和标签词表，按最长标签优先处理中文复合词，保留完整名称、编号及拉丁型号边界语义。所有文本条件与预算条件生效后才计算总数并分页。业务调用方可直接使用 `app.services.catalog` 的三个异步查询函数及 `app.schemas.catalog` 的参数模型。

## 用户认证与本人订单

启动 FastAPI 前，在项目根目录的私有 `.env` 配置 `JWT_SECRET_KEY`。使用密码学随机源生成至少 32 字节的密钥，例如 Python 的 `secrets.token_hex(32)`；开发与测试各用一个密钥。测试配置生成器会向新建的 `.env.test` 写入随机密钥，既有测试配置需要补充该字段。`JWT_ACCESS_MINUTES` 默认 30，可配置为 1～10080 分钟。更换密钥后需重启应用，旧签名令牌随之失效。

| 接口 | 请求及返回 |
| --- | --- |
| `POST /auth/register` | JSON 字段 `username`、`password`。用户名去除首尾空白、区分大小写，最长 100 字符。注册密码 8～1024 字符，保留空格。成功返回 201 和 `id`、`username`、`created_at`。重名返回 409。 |
| `POST /auth/login` | 相同的 JSON 字段。成功返回 200、`access_token`、`token_type=bearer` 与以秒为单位的 `expires_in`。用户名或密码错误统一返回 401。 |
| `GET /auth/me` | 返回当前用户的公开账号字段。 |
| `GET /orders` | 返回本人订单摘要，字段为公开订单号 `id`、`status`、`created_at`，外层包含 `total`、`page`、`page_size` 和 `items`。页码从 1 开始，每页默认 20、最多 100，按创建时间降序、公开订单号升序排列。 |
| `GET /orders/{order_id}` | 返回本人订单摘要、有序物流节点和订单明细快照。每条明细返回 `product_code`、`product_name`、两位小数的 `unit_price` 及 `quantity`。空物流返回空数组。 |

后三个接口通过请求头 `Authorization: Bearer <access_token>` 鉴权。缺失、过期、无效令牌或用户已不存在时返回 401。合法格式的陌生订单号和他人的订单号均返回相同的 404；参数格式错误返回 422。商品和优惠三个接口继续公开。两名模拟用户沿用批次 B 的哈希，用首次种子导入时对应的本地密码登录。修改种子配置不会重置已有账号密码。

## 本人会话和消息历史

所有会话接口使用与订单相同的 Bearer JWT。响应中的会话 ID 为 UUID。新会话的活跃时间取创建时间，成功改标题或追加消息后更新。读取详情和历史不会影响排序。

| 接口 | 请求及结果 |
| --- | --- |
| `POST /sessions` | 发送 `{}` 或 `{"title":"选购耳机"}`。成功返回 201 和 `id`、`title`、`created_at`、`last_active_at`。标题可省略，填写时为去除首尾空白后的 1～200 字符。 |
| `GET /sessions` | 页码 `page` 从 1 开始，`page_size` 默认 20、最多 100。返回 `total`、`page`、`page_size`、`items`。按活跃时间、会话 ID 均降序排列。 |
| `GET /sessions/{session_id}` | 返回本人会话元数据。 |
| `PATCH /sessions/{session_id}` | 发送含非空 `title` 的 JSON，返回更新后的会话。 |
| `DELETE /sessions/{session_id}` | 删除会话和所属消息，成功返回 204 空响应。 |
| `GET /sessions/{session_id}/messages` | `after_position` 默认为 0，`limit` 默认 50、最多 200。返回 `items` 和 `next_after`，按序号升序读取。还有下一页时把游标传为 `after_position`，读到末尾时返回 null。之后轮询可沿用上次读到的末条序号。 |

归属条件由 SQL 执行。格式正确的他人会话 ID 与缺失 ID 均返回 404 和相同的 `detail`。会话列表展示当前活跃顺序，翻页间有新活动时，页内位置可能变化。消息序号在单个会话内固定，可用于增量恢复。

### 服务端追加消息

调用 `app.services.sessions.append_messages(session_factory, user_id, session_id, entries)`。传入应用的 `app.state.sessions` 和已验证的用户 ID。`entries` 是已准备好的 `MessageInput` 列表，返回值为提交完成后的消息列表。每条包含角色、文本及 JSONB `payload`。正文为 null 时可完整保留结构化内容。角色为 `user`、`assistant`、`system` 或 `tool`。消息写入仅向服务端代码开放。

助手的 `payload.tool_calls` 保存含调用 ID 的有序调用列表，可保留函数名和参数原文。工具结果在 `payload.tool_call_id` 中引用同一会话中较早的 `tool_calls[].id`，每个调用接收一个结果，多个结果可按完成顺序写入。商品卡片数组保留项目及展示顺序。每批追加在独立事务内锁定会话行、分配连续序号并更新活跃时间。事务提交后即可在新的数据库连接或 HTTP 请求中恢复历史。外部工具和模型调用应放在追加事务之外。

### 错误响应与请求日志

客户端可用响应头 `X-Request-ID` 定位一次请求。请求日志记录服务端生成的 UUID、匹配的路由模板、状态码及耗时（毫秒）。未匹配的路径记为 `<unmatched>`。请求头、原始 URL、查询串、正文和异常参数均不写入请求日志。已处理的业务错误使用 `{"detail":"说明"}`，校验错误返回 422 和含位置、类型、说明的 `detail` 列表。意外错误返回 500，可凭请求 ID 查询错误类型。

## P2 知识库与混合检索

检索使用现有 PostgreSQL 商品目录和 `data/knowledge/store.json` 中的 36 条教学商城知识。内容包括六类选购指南、模拟售后政策及优惠活动规则。政策仅适用于此教学商城。

### 运行与重建

先按 P1 步骤完成迁移、授权和 `full` 种子导入。安装更新后的 `backend/requirements.txt`。在项目根目录的私有 `.env` 和 `.env.test` 分别设置 `RETRIEVAL_MODEL_DIR`，可指向同一个 E 盘模型下载目录。开发环境 `QDRANT_PORT=6333`，独立测试环境 `QDRANT_PORT=16333`。既有 `.env.test` 需手动补入该端口供 Compose 使用。

```powershell
docker compose --profile retrieval up -d qdrant
docker compose -p shopping-agent-test --env-file .env.test --profile retrieval up -d qdrant
Set-Location backend
.\.venv\Scripts\python.exe -m scripts.fetch_retrieval_models
.\.venv\Scripts\python.exe -m scripts.build_retrieval --env development
```

首次下载约 321 MB，脚本固定模型提交并校验文件内容。已通过校验的文件可离线复用。开发索引只读取开发业务库。若要为独立测试服务长期保留索引，先向测试库导入完整种子，再执行 `scripts.build_retrieval --env test`；自动化测试自行准备和清理临时索引。

构建会清洗 Unicode 和空白，再按 180 字符窗口、32 字符重叠切分。每个片段记录来源、内容版本及原文字符区间。BGE-small-zh-v1.5 生成 512 维归一化向量。BM25 使用中文单字、相邻双字和完整拉丁数字词，文长归一化参数为 k1=1.2、b=0.75，逆文档频率由 Qdrant 计算。

更新知识文件或商品文案后重新运行构建。输入指纹、模型版本和片段数量均匹配时直接复用当前索引。内容变更时在新集合内重算 BM25 文长统计，沿用未变片段的稠密向量。点数校验通过后原子切换别名。命令输出 `embedded` 与 `reused`，表示实际编码及复用片段数。已发布的旧集合保留供在途查询完成，长期运行需定期清理已退出使用的历史集合。

### 查询与引用

公开接口 `GET /retrieval` 接受 `query`、`kind=all|product|knowledge`、`category`、`min_price`、`max_price` 和 `limit`（1～10）。价格区间含端点，提供价格条件只返回商品。指定类目时仅保留该类目的商品或知识。调用示例：

```text
GET /retrieval?query=P102
GET /retrieval?query=地铁里轰隆隆，想安静听播客&category=耳机&min_price=150&max_price=220
GET /retrieval?query=尺寸买错了想换一个，应该怎么做&kind=knowledge
```

服务端可直接 `await app.state.retrieval.search(RetrievalQuery(...))`。两路召回先应用 SQL 核实的商品资格与类目条件，Qdrant 以 RRF 融合排名，再由本地量化 BGE-reranker-base 对查询和候选片段逐对打分。输出按得分排序，同一来源只展示最佳片段。完整商品编号以数据库中的编号为准；其他查询按重排阈值筛除低相关证据。

响应含 `status`、`index_version`、`cache_hit` 和 `items`。每项含 `source_id`、`title`、`excerpt`、`citation`、`start`、`end` 及相关分数；商品另带当次 PostgreSQL 查询的价格与库存。引文格式为 `类型:来源编号@内容版本#起点-终点`，采用清洗后来源正文的字符偏移，起点包含、终点不含。后续回答可直接摘引 `excerpt` 并附 `citation`。空结果返回 `no_match`；索引尚未发布、模型或 Qdrant 不可用时返回 503。

Redis 保存查询向量 24 小时、检索结果和热点商品详情各 5 分钟。结果键绑定索引代次、参数及 SQL 核实的候选商品版本、价格和库存。商品详情以行 ID 和 PostgreSQL 行版本区分更新。改价或库存变更即可反映到查询，文案变化的旧片段会被排除直到重建。Redis 不可用时直接计算。

固定验收查询在 `data/evaluation/retrieval.json`。有依据的问题按 Top-3 是否包含可引用的预期来源验收，无依据样例检查空结果。样例中的 `evaluation_note` 保留曾出现的错排和干扰来源，供后续 Agent 评估证据选择。从 `backend` 运行 `python -m pytest --integration tests/test_retrieval.py` 可在独立 PostgreSQL、Redis、Qdrant 与真实模型上复验结果、引用、缓存和失败发布。完整回归继续沿用上文的两条 pytest 命令。

## P3 导购 Agent 与 SSE

P3 交付时完成模拟模型、真实 TCP 和浏览器验证。真实 DeepSeek 验收因当时未配置密钥而暂缓，外部调用次数为 0。

开发环境通过私有 `.env` 的 `DEEPSEEK_API_KEY` 和 `DEEPSEEK_MODEL`（默认 `deepseek-flash`）接入 DeepSeek。应用启动及既有商城查询可独立于模型运行。此模式会将本轮问题、必要的最近对话及获准查询的业务证据发送给该模型。服务日志记录调用阶段、状态、用量和耗时，LangSmith 在线追踪在图执行期间关闭。

先登录并创建会话，再携带 Bearer JWT 调用 `POST /chat/stream`，JSON 请求体含 `session_id` 和 `message`。响应为 `text/event-stream`。客户端可用支持 POST 与 Authorization 的流式 HTTP 客户端读取。每帧数据使用一行 JSON。

| 事件 | 客户端行为 |
| --- | --- |
| `start`、`route`、`plan`、`expert` | 记录本轮 run_id，展示意图、任务及专家交接。 |
| `tool_call`、`tool_result` | 用 call_id 配对，展示工具名、状态、来源编号和耗时。 |
| `token`、`replace` | 增量追加文本；收到 replace 时替换本轮暂显文本。 |
| `done` | 消息已提交，以返回的展示顺序渲染 cards、citations、source_ids；usage 含已报告的 Token、请求尝试数和有用量回执的次数。 |
| `ping`、`cancelled`、`error` | ping 保活。取消或提交冲突时按 discard_partial 丢弃本地草稿，重新读取会话历史。 |

`POST /chat/{run_id}/cancel` 中断本人的执行，成功返回 204。关闭流同样会停止生成；一旦进入最终数据库提交阶段，服务先完成该短事务。本人会话内并发开始第二轮返回 409，缺失会话与他人会话统一返回 404。当前部署为单进程，活动执行和显式取消路由在进程内管理；多进程并发提交由数据库序号校验拒绝过期结果。

LangGraph 的 Router 一次模型请求完成意图判断与任务拆解；Planner 调度依赖已满足的任务。导购、比价和售后咨询专家各有只读工具清单。独立专家和独立工具调用可并行，后序任务能读取前序证据。订单归属从已认证的请求注入到 SQL 服务。P2 知识引用沿用来源版本和片段区间，商品卡片使用 PostgreSQL 核实的事实。回答中的编号按出现顺序绑定到本轮已读取的证据。工具缺少依据时可以澄清或说明未知。系统不提供真实交易和售后办理能力。

每轮最多 3 个任务，每位专家最多 2 轮工具决策，每轮最多 3 个调用。单次模型请求上限 25 秒，读工具每次 12 秒，图执行上限 95 秒。临时错误最多重试一次，连续失败触发 30 秒熔断；已输出文本的失败流进入降级。整轮落库含用户消息、配对的工具调用与结果、最终回答和执行记录。取消的半轮不会混入下轮上下文。模型可见最近的对话和上一轮卡片顺序，后续涉及动态事实时重新查工具。

P4 商城前端位于 `frontend`。在该目录运行 `npm ci` 和 `npm run dev`，打开终端显示的本地地址。开发服务器把 `/api` 和 `/media` 转发到后端，默认端口为 8000，可用 `SHOP_API_TARGET` 指定。页面支持注册和登录，JWT 存在当前标签页的 sessionStorage 中，退出或令牌失效后清除。使用 `npm run build` 进行类型检查并生成静态文件。

从 `backend` 使用项目解释器运行 `python -m scripts.smoke_agent` 可验证混合查询和多轮追问。通过实际登录创建临时会话，最多发送 30 次提供商请求，结束后清理会话。缺少密钥时输出 `pending_key`。日常 pytest 使用受控对话模型。

## P4 商城与个人业务

- 在 `backend` 依次运行 `python -m alembic upgrade head`、`python -m scripts.grant_app_access --env development` 和 `python -m scripts.build_retrieval --env development`。迁移增加 `user_preferences`、`favorites`、`after_sales`，对话反馈复用消息 JSONB。
- 商品详情可收藏、加入对比、试算优惠。公开的 `POST /compare` 接受 2 至 4 个商品编号，按输入顺序对比。公开的 `POST /coupons/quote` 支持同一商品 1 至 99 件，最多叠加一张全品类券和一张对应类目券。两券均按优惠前小计判断门槛，最高减至零。省略券列表时自动取各组最优惠的一张，空列表按原价计算。
- 个人中心可管理收藏、预算、品牌、类目及备注。导购在新会话读取已保存的偏好和最近 12 件收藏，本轮明确提出的条件优先。商品推荐、对比、试算、本人售后查询及草稿复用同一组服务。聊天页支持流式 Markdown、来源、卡片、执行进度、中断、历史会话和反馈。
- 模拟售后以整笔本人订单为单位，已取消订单不能申请，已签收可申请仅退款、退货退款或换货，其余在途或待发货订单可申请仅退款。导购可备好草稿，由用户在订单详情确认。每单可有一个申请，提交后可模拟受理、完成或提前撤销，撤销后可重新申请。操作只更新本地演示状态。

浏览器验收脚本位于 `backend/tests/browser_storefront.py` 和 `frontend/tests/storefront.cjs`。先构建前端并启动隔离的测试服务。从 `backend` 设置 `PYTHONPATH` 为本目录，使用项目解释器运行 `tests/browser_storefront.py`。`PLAYWRIGHT_MODULE` 可指定已安装的 Node Playwright 模块，`BROWSER_EXECUTABLE` 可指定本机 Edge 或 Chromium。脚本在回环地址提供生产构建，使用真实测试数据库与知识索引、脚本对话模型和临时用户，结束后清理本轮数据。

[七表数据字典与事务约定](docs/architecture.md) · [开发约束](AGENTS.md)
