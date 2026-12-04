# 二期架构与数据模型

```mermaid
flowchart LR
  UI[Vue 3 / Pinia] --> N[Nginx]
  N --> API[FastAPI / JWT]
  API --> S[商城、订单、个人与会话服务]
  API --> G[LangGraph 路由与规划]
  G --> E[导购、比价、售后专家]
  E --> S
  E --> R[混合召回与重排]
  R --> V[Qdrant]
  R --> M[本地中文 ONNX 模型]
  S --> P[(PostgreSQL)]
  R --> P
  S --> C[(Redis)]
  R --> C
  G --> L[DeepSeek]
  G --> H[回答、证据与工具消息]
  H --> P
  H --> UI
```

一期使用本地模拟目录、单模型工具循环和最小网页。二期沿用公开编号、关键词和型号边界、优惠门槛、订单状态及物流记录。商品事实、用户归属和历史成交快照进入 PostgreSQL。模型语义决策由 LangGraph 协调；Decimal 计算、鉴权和售后状态迁移由业务层执行。Vue 通过 HTTP 及 SSE 消费同一后端。模块化单体允许三个专家直接复用经过接口测试的业务服务。

## 编排、检索与接口边界

路由器给出意图与最多三个任务。Planner 检查前序依赖，把已就绪的任务并行交给对应专家。每个专家只能调用自身白名单内、通过 Pydantic 校验的工具。回答节点使用本轮证据，按实际引用生成卡片、报价、售后草稿或带版本的引用。会话 ID 与用户 ID 由已认证请求传入；模型参数不能指定另一个身份。用户确认售后草稿时才发生业务写入。

| 专家 | 允许的工具 |
| --- | --- |
| 导购 | `search_products`、`product_detail`、`retrieve`、`my_favorites`、`compare_products` |
| 比价 | `search_products`、`product_detail`、`coupons`、`retrieve`、`compare_products`、`quote_coupons` |
| 售后 | `my_orders`、`order_detail`、`retrieve`、`after_sale_status`、`prepare_after_sale` |

索引构建从当前商品和知识文件清洗、切分，保留来源编号、版本及字符区间。查询先用 PostgreSQL 限定当前商品版本、类目和价格，在 Qdrant 合并 BM25 稀疏检索和 BGE 向量检索结果，交给本地交叉编码器重排。去重、相关性阈值与数据库复核在返回引用前执行。低相关候选可以为空。

| 对外资源（发布网关统一加 `/api`） | 范围 |
| --- | --- |
| `/health`、`/ready`、`/docs`、`/openapi.json` | 运行状态和具体的请求、响应、参数契约 |
| `/auth/register`、`/auth/login`、`/auth/me` | 注册、签发 JWT、读取当前用户 |
| `/products`、`/products/{id}`、`/compare`、`/coupons`、`/coupons/quote`、`/retrieval` | 公开商品、对比、报价及检索 |
| `/orders`、`/orders/{id}`、`/orders/{id}/after-sale` | 本人订单、物流、模拟申请与进度 |
| `/me/preferences`、`/me/favorites`、`/me/favorites/{code}` | 已确认偏好的读取/替换/清除，收藏的读取/添加/移除 |
| `/sessions`、`/sessions/{id}`、`/sessions/{id}/messages`、`/sessions/{sid}/messages/{mid}/feedback` | 本人会话生命周期、历史和反馈 |
| `/chat/stream`、`/chat/{run_id}/cancel` | 开始 SSE 回答、中断本人执行 |

P4 修订 `p4_0001` 增加三张表。`user_preferences` 以用户主键关联 JSONB 设置，`favorites` 以用户和商品联合主键去重，`after_sales` 对订单有唯一外键，类型和状态受检查约束。三类数据随所属记录级联清理。回答反馈存于原消息 payload。下面保留 P1 七表基线及事务约定。

## 请求和资源的生命周期

Uvicorn 从 `app.main:app` 启动。开发配置按进程环境、项目根目录的 `.env`、默认值的顺序解析。测试直接向 `app.factory.create_app` 传入配置。每个应用实例在 FastAPI lifespan 中创建一个异步 SQLAlchemy Engine、一份会话工厂和一个 Redis 客户端，退出时逆序关闭。启动中途失败时，已经创建的资源同样会释放。

`app.storage.database.get_session` 为每个请求提供独立的 AsyncSession，用毕关闭。写入服务应在返回成功响应前完成事务。未提交的改动在会话关闭时回滚。并行任务各自获取会话。

`/health` 检查进程。`/ready` 分别执行 PostgreSQL `SELECT 1` 和 Redis `PING`。两项探测并行、各有超时，HTTP 响应只包含就绪状态及故障依赖名。业务持久化使用 PostgreSQL。Redis 客户端支持带 TTL 的读写、删除和认证。键按 `shopping:<用途>:<标识>` 命名，测试探针使用随机后缀。

## 七表数据字典

基线修订为 `p1a_0001`，以空库为起点。各表均使用 UUID 主键，应用生成新记录的 UUID。创建时间使用带时区的 PostgreSQL 时间戳。商品、券和订单还各有唯一的公开业务编号，用于沿用一期数据、接口和展示顺序。

| 表 | 字段与含义 | 关键约束及删除行为 |
| --- | --- | --- |
| `users` | `username`、`password_hash`、`created_at` | 用户名唯一。存在该用户的订单时禁止删除用户 |
| `products` | `public_code`、`name`、`category`、`price`、`sales`、`rating`、`stock`；`tags`、`colors`、`specifications`、`description`、`review_summary`、`selling_points` | 价格、销量、库存非负，好评率 0～100。类目、价格和公开编号组成复合索引 |
| `coupons` | `public_code`、`name`、`category`、`min_spend`、`discount` | 类目为空表示全品类。门槛与优惠额均大于零 |
| `orders` | `public_code`、`user_id`、`status`、`tracking`、`created_at` | 外键指向用户；按用户与创建时间建立索引。物流 JSONB 数组保留一期原始时间文本及节点顺序 |
| `order_items` | `order_id`、`product_id`、`product_code`、`product_name`、`unit_price`、`quantity` | 数量大于零，成交单价非负。随订单删除。商品删除仅置空商品外键，历史编号、名称、数量与成交价保留 |
| `sessions` | `user_id`、`title`、`created_at`、`last_active_at` | 归属用户。按用户、最近活跃时间和 UUID 建复合索引。用户删除时级联删除其会话 |
| `messages` | `session_id`、`position`、`role`、`content`、`payload`、`created_at` | 会话外键级联删除。会话内序号从 1 开始且唯一。角色支持 user、assistant、system、tool。纯结构化消息允许正文为 null |

金额单位为人民币元。价格、门槛、优惠额和订单明细单价统一采用 `Decimal` 和 `NUMERIC(12,2)`。修订 `p1a_0002` 为四列各加一条有限值 CHECK，保留原有的正数、非负数条件。后续 Pydantic 金额字段也必须拒绝 NaN 和正负无穷。商品标签、颜色、规格及卖点存为 JSONB，消息的结构化信息可保存在 `payload`。用户、订单、会话和消息的归属关系由外键表达；订单、会话和消息的查询均在 SQL 中按登录用户筛选。

修订 `p1d_0001` 用会话创建时间与已有消息最新时间的较晚值回填活跃时间，后续创建默认取数据库时间。新索引支持本人会话的稳定倒序分页。

批次 D 追加消息时，在短事务内锁住所属会话行、分配序号并写入，按序号恢复历史。等待模型的操作放在事务外。批次 B 已按一期商品目录生成订单明细快照，每单数量设为 1。模拟归属和导入方式见 README。

## 迁移与运行权限

`backend/migrations/versions` 保存各版本独立的 DDL，Alembic 对照业务模型元数据检查结构漂移。迁移账号负责建表和授权，业务账号获得七张业务表的 SELECT、INSERT、UPDATE、DELETE 权限。新建或重建表后运行授权脚本。FastAPI 只接受专用业务账号。迁移账号可独立执行 Alembic。业务账号没有迁移版本表写权限，授权脚本同时取消本项目数据库的公共临时建表权限。首次初始化、测试环境和各命令的运行目录见 [README](../README.md)。
