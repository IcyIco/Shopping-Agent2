# 发布、质量验证与排错

## 从空环境启动

安装 Docker（Linux 容器模式）、Compose v2+ 和 Python 3。发布启动器仅使用 Python 标准库。首次构建需要能访问 Docker 镜像仓库、PyPI、npm 和 Hugging Face。镜像占用空间计入 Docker 数据磁盘。在 Windows 上可先确认该磁盘和模型缓存位于目标盘。

在仓库根目录执行：

```sh
python deploy.py
```

脚本以独占创建方式生成本机私有的 `.env.release`，其中有随机的数据库、Redis、JWT 和两个教学账号凭据。重复运行沿用同一文件。网关默认监听 `http://127.0.0.1:8080`，个人注册账号初始无订单。要体验订单和售后，使用 `demo_a` 或 `demo_b` 及该文件对应的种子密码。交互式接口文档位于 `/api/docs`。

| 配置 | 用法 |
| --- | --- |
| `DEEPSEEK_API_KEY`、`DEEPSEEK_MODEL` | 在本机发布配置填写密钥后重跑启动器。默认模型为 `deepseek-flash`。开发模式读取仓库根目录的 `.env`。 |
| `WEB_PORT` | 修改本机网关端口。独立验收可执行 `python deploy.py --project shopping-agent-qa --env-file .env.qa`，并为新项目指定空闲端口。 |
| `MODEL_VOLUME` | 默认使用按项目隔离的 `models` 命名卷。已有固定版本权重时也可设为绝对宿主目录，例如 `E:/Codex/downloads/shopping-retrieval`。初始化验证文件摘要，API 只读挂载。 |
| `CHAT_REQUESTS_PER_MINUTE` | 默认每个已登录账号每分钟 12 次聊天入口请求。 |
| `INPUT_HIT_USD_PER_MILLION`、`INPUT_MISS_USD_PER_MILLION`、`OUTPUT_USD_PER_MILLION` | 每百万 token 的美元估算单价。默认取 Flash 峰时参考单价。更换模型或计价方案时更新。 |

发布采用 `compose.release.yaml`。本地开发和 pytest 沿用原有 `compose.yaml` 与独立测试库。发布只向宿主开放网关，数据库、Redis、Qdrant 和 API 使用内部服务名通信。构建上下文用白名单排除本地配置和虚拟环境。基础镜像固定到摘要，前端依赖使用 npm 锁文件，后端按项目版本清单安装并执行 `pip check`。

### 初始化、持久化与重复运行

1. PostgreSQL、Redis 和 Qdrant 通过各自的健康检查。
2. 一次性 `init` 服务用管理员执行 Alembic 和现有授权脚本，再用普通业务连接按事务导入完整种子。API 容器只取得业务账号。
3. 校验并按需下载两个固定版本的 ONNX 模型及其 tokenizer。随后发布 Qdrant 索引别名。相同语料和模型版本复用已有索引。数据冲突会终止导入并保留现有内容。
4. 初始化成功退出后启动 API 和 Nginx。PostgreSQL、Redis、Qdrant、模型各有持久卷。停止服务可运行 `docker compose --env-file .env.release -f compose.release.yaml stop`。再次运行启动器即可继续使用同一套数据。

生产构建的 Vue 由 Nginx 提供。其 `/api/` 代理关闭 buffering 和缓存，读超时 115 秒，后端整轮上限 95 秒。Uvicorn 通过 ASGI root path 向 Swagger 和静态文件挂载提供正确的代理路径。

## 可观测与可靠性

每个 HTTP 请求生成新的 UUID，在 `X-Request-ID` 中返回。应用向标准错误输出 JSON 事件。HTTP、缓存、Agent 阶段共享 `trace_id`。同轮模型与工具调用另带 `run_id`，并行工具带 `call_id` 和任务编号。可以用请求 ID 查询日志，再用 `run_id` 与用户本人历史消息的 `payload` 对应。HTTP 耗时包含流式响应生命周期。应用请求日志只记方法和路由模板；输入、令牌、账号密码和私有推理不进入这些事件。

```sh
docker compose --env-file .env.release -f compose.release.yaml logs --no-log-prefix api | docker compose --env-file .env.release -f compose.release.yaml exec -T api python -m scripts.metrics
```

输出包括请求状态分布、模型尝试数、未计价次数、工具及模型的平均与最大耗时，以及按商品、查询向量、检索结果、会话上下文区分的缓存命中、未命中和不可用次数。日志读取范围决定统计窗口。总 token 采用服务商上报值；估算成本区分命中输入、未命中输入和输出。缺少输入或输出用量的尝试标记为未计价，缺少输入缓存细分时按未命中价估算。实际账单由服务商计算。[DeepSeek 定价](https://api-docs.deepseek.com/quick_start/pricing/)

会话缓存键包含本人 ID、会话 ID 和消息序号。读取时先查 PostgreSQL 归属及最新序号，已删除会话或其他账号无法复用缓存。对话生成时重新核实动态事实。工具和模型的超时、有限重试、熔断与半轮取消沿用现有 LangGraph 流程。Redis 故障时热点读缓存回源。聊天配额无法核实时返回 503；超过配额返回 429 及 `Retry-After`。Nginx 对登录及注册按来源 IP 共用速率限制。

## 运行回归与评测

原有开发与测试库的启动顺序、模型目录设置和浏览器用例见 [README](../README.md)。在 `backend` 用项目解释器执行 `python -m pytest` 和 `python -m pytest --integration`。前端在 `frontend` 执行 `npm ci` 和 `npm run build`，该命令包含 TypeScript 检查。

以下命令在仓库根目录使用同一发布配置。使用自定义项目名时，为每条 Compose 命令加同一 `-p` 参数。

```sh
docker compose --env-file .env.release -f compose.release.yaml run --rm quality python -m scripts.verify_release
docker compose --env-file .env.release -f compose.release.yaml run --rm quality python -m scripts.evaluate --mode offline
docker compose --env-file .env.release -f compose.release.yaml run --rm quality python -m scripts.smoke_agent
docker compose --env-file .env.release -f compose.release.yaml run --rm quality python -m scripts.evaluate --mode live --judge --max-calls 200
```

网关验证使用两个种子账号、临时会话和真实 HTTP 接口。在无密钥配置下，验证程序只锁定自己新建的会话，先从 Nginx 收到 SSE 首帧，再释放锁并核对已提交的降级回答。该检查可以区分真正的增量传输与响应结束时的一次性返回。

### 分数的含义

- 评测库位于 `data/evaluation`。其中 17 个检索案例复用固定 Top-3 回归样本，12 个 Agent 场景覆盖商品、叠券、订单权限、多专家、追问、已确认偏好和澄清。
- `offline` 不访问外部对话模型。它用明确给定的工具输入，运行实际 PostgreSQL、Redis、向量检索与重排，比较结构化事实、来源、空结果和持久偏好。单纯需要语言理解的案例标记 `pending_model`。预期来源进入前三即算命中，同时报告 Top-1 与倒数排名，便于保留排位不理想的样例。
- `live` 把自然语言问题交给运行中的同一套应用代码。工具输入来自真实模型。使用单独临时会话和教学账号，偏好用例使用独立临时用户，结束后清理。跨轮案例先实际运行上一轮。规则分别对意图、专家分工、可并行任务、工具调用、引用与业务事实评分。单个案例全部适用检查通过才计入通过数。确定性生成温度为 0，提供商可能更新模型别名对应的版本。
- `--judge` 单独调用模型，根据问题、验收要点、实际工具证据与回答，对准确性、检索、兜底、引用四维给出 0～4 分及一句评语。不适用维度为 null，仅有效分数参加均值。裁判故障单列；规则评分与裁判评分各自保留。同一提供商担任回答者和裁判可能有同源偏差，需结合事实检查与失败样例解读。
- `--case mixed --case follow-up` 可缩小范围。`--max-calls` 包含回答、重试和裁判请求。密钥缺失标记 `pending_key`，达到上限后余下案例标记 `pending_budget`。报告包含逐案检查、实际来源、失败项及可用的用量。运行真实评测会产生 API 费用。
- 在本地可运行 `python -m scripts.evaluate --output 报告路径.json`。容器内可用 `docker compose ... run --rm -T quality python -m scripts.evaluate --mode offline > evaluation.json` 将标准输出保存到宿主机。JSON 事件走标准错误。给定案例会使用教学目录中的固定事实，在修改过商品或订单的数据库上，分数可能变化。

## 排错

| 现象 | 定位和处理 |
| --- | --- |
| `init` 退出失败 | 查看 `docker compose --env-file .env.release -f compose.release.yaml logs init`。按日志区分凭据、迁移、种子冲突、权重下载和索引问题。修正原因后重跑启动器。 |
| 模型下载失败 | 检查到 Hugging Face 的连接或准备带相同修订、通过摘要校验的本地目录。已验证文件在下次启动复用。 |
| 更改数据库密码后无法就绪 | 既有 PostgreSQL 卷保留原角色与口令。恢复该卷对应的本地配置，或由管理员显式轮换角色口令后同步配置。 |
| 对话提示尚未配置或调用失败 | 检查当前栈使用的环境文件、模型名、网络和账户额度，重跑启动器加载变更。商城、订单和本地检索可独立验收。 |
| 无搜索结果或意外引用 | 查看报告中的原文来源、版本及范围，核对商品筛选与索引初始化输出。保留错例用于后续质量评估。 |
| SSE 停顿 | 先用网关验收命令检查代理首帧，再用返回的请求 ID 检查模型和工具耗时。接口返回 429 时按响应头等待。 |
| 启动端口冲突 | 在对应环境文件调整 `WEB_PORT` 后重跑；不同栈使用不同项目名和宿主端口。 |

当前交付用于单机教学。运行状态和主动取消以单个 API 进程为单位，归属、并发提交与金额仍由数据库约束。公网 TLS、多副本调度、真实支付、真实退款以及课程展示材料均在本次交付范围之外。
