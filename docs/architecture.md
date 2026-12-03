# P1 后端与数据模型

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
