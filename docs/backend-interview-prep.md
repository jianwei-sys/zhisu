# 智宿后端 —— 面试速查（后端内容全景 + 可追问细节）

> 用途：面试前/中被问到「这个项目后端怎么做的」时，能讲清楚架构、接口、AI 编排、WebSocket、认证、部署，以及踩过的坑。
> 数据均按 2026-10-20 实测代码核对，**REST 端点数是按代码 grep 实数的（已纠正旧记录高估的 10 个）**。

---

## 0. 一句话定位 + 技术栈

**智宿**是高校宿舍/校园生活 SaaS 的后端：学生/教师/管理员多角色，覆盖认证、RBAC、宿舍、工单、水电费、消息通知、组织（院系班级）、知识库、AI 问答、WebSocket 推送。

- **Web**：FastAPI 0.141 + Uvicorn（含 `[standard]`）+ Pydantic v2（`pydantic-settings`）
- **DB**：SQLAlchemy 2.x async + aiomysql（MySQL 8.0）；Alembic 迁移；38 张表
- **缓存/消息**：Redis（`redis.asyncio`），用作 JWT refresh family 存储、WebSocket 多实例广播（Pub/Sub）、AI 对话 checkpointer（RediSearch）
- **向量/AI**：Qdrant（向量库）+ Ollama（本地 LLM `qwen2.5:7b` + `nomic-embed-text` 嵌入）；LangChain 1.x + **LangGraph 1.2** 编排 AI 流水线
- **部署**：docker-compose（mysql / redis-stack / qdrant / ollama / backend / nginx）

---

## 1. 架构与目录分层

```
app/
  core/        # 横切：config、response(R[T]信封)、exceptions(BizException/ErrCode)、envelope(EnvelopeRoute)、trace_id 中间件
  db/          # session(异步 engine)、redis(模块级异步客户端单例)
  models/      # SQLAlchemy ORM（分 system/org/knowledge/... 子模块，38 表）
  schemas/     # Pydantic 入参/出参
  services/    # 业务逻辑（直连 DB，repository/tasks 目录为空，未实现分层仓储）
  repositories/# 空（规划中的仓储层，未落地）
  api/v1/      # 路由层（auth/rbac/dorm/ticket/utility/message/org/knowledge/ai/ws + deps 依赖注入）
  ai/          # LangGraph 编排(graph) + LLM 封装(llm) + 记忆持久化(memory)
  ws/          # WebSocket 连接管理器(manager: TopicConnectionManager)
main.py        # FastAPI 入口 + lifespan（探活/启停 ws/启停 ai checkpointer）
```

**分层边界**：router → service → model，DTO 用 schema 隔离。全局统一响应由 `EnvelopeRoute`（自定义 `APIRoute`）在响应层自动包 `R[T]` 信封，**业务端点无需逐个包**。

> 面试点：为什么用自定义 `route_class` 而不是直接在端点 return `R.ok(...)`？—— 避免 70+ 端点逐个改造、保证一致；按 `media_type=application/json` 判断是否需要包（曾因误用 `isinstance(JSONResponse)` 漏包带 `response_model` 的接口，后改判 media_type 修掉）。

---

## 2. 接口全景（实测）

**总数：REST 106 个在 `/api/v1` 下 + 根级 2 个（`/`、`/health`）= 108；另 1 个 WebSocket `/api/v1/ws`。**

> ⚠️ 纠正：旧记录写「116/118」是把 ticket(实为 6)、message(实为 17) 估高了，按代码实数为 108。面试按实测数字讲更稳。

按域（实测）：

| 域 | 端点数 | 关键路由 |
|---|---|---|
| auth | 5 | `POST /login`、`POST /refresh`、`POST /logout`、`POST /logout-all`、`GET /me` |
| rbac | 4 | `GET /me/permissions`、`GET /roles`、`POST /roles/{id}/permissions`、`POST /users/{id}/roles` |
| dorm | 9 | `GET/POST /buildings`、楼详情/改；`GET/POST /rooms`、房详情/改/删（**缺入住/排床/调宿 API**） |
| ticket | 6 | `POST/GET ""`、详情、改、删、`GET /{id}/flows` |
| utility | 22 | meters 5、readings 4、**bills 5**（含 `POST /bills/generate`）、payments 3、prices 5 |
| message | 17 | notifications 6、notices 5、threads 6（含回复） |
| org | 20 | colleges/classes/students/teachers 各 5（CRUD） |
| knowledge | 16 | categories 5、documents 6（含 `reindex`）、chunks 5 |
| ai | 7 | `POST /chat`、`POST /chat/stream`(SSE)、`/chat/sessions*` 2、`/kb/{id}/embed`、`/kb/reindex-all`、`/health` |
| ws | 1 | `WS /ws?token=&topic=user:{uid}|ticket:{id}` |

**两种路由注册风格（细节加分项）**：
- 绝大多数域用装饰器 `@router.get/post/...`。
- `org.py`、`knowledge.py` 用编程式 `router.add_api_route(...)`：`org` 抽了 `_routes()` 泛型工厂给 4 个实体批量注册；`knowledge` 用 `_register_*_routes()` 分 category/document/chunk 注册。

---

## 3. 认证与授权（重点，容易被深挖）

**登录契约**：`POST /login` 返回 `access_token` + `user` + `permissions`（不再是只返 token）。

**双 Token + Refresh Family**：
- access token（短时效，JWT，payload 内嵌**权限快照哈希 `perms_hash`**）。
- refresh token 存 **Redis family**：每次签发一对，family key 记录该用户所有有效 refresh；`POST /refresh` 消费时 `srem` 旧 refresh 并续期 TTL（`expire`），实现「旋转即失效旧令牌」。
- refresh 通过 **HttpOnly Cookie** 下发（非 body），降低 XSS 窃取风险。
- `POST /logout-all`：整族 `srem` 作废 + 踢掉所有会话。

**权限即时失效（`perms_hash`）**：
- 登录时把「角色→权限码」算哈希写进 access token，并落库 `sys_user.perms_hash`。
- 依赖注入 `deps` 每次请求比对 `token 内 perms_hash` 与 `库里 perms_hash`；RBAC 改角色/权限时重算并写库 → **所有已发 token 立即失效**，迫使重新登录。

**RBAC 数据范围 `resolve_data_scope`**：支持 `1=全部 / 2=本院(college) / 3=本人(self)`，但 `3` 在 dorm/utility/kb 未完全落地（`DormBuilding` 无 `college_id`）。

> 面试点（诚实讲缺陷）：`rotate_refresh` 的 `sismember→srem` 非原子（TOCTOU），高并发 refresh 复用有极小双令牌窗口，理想用 Lua 原子化或看 `srem` 返回值判消费成功。

---

## 4. AI 知识库问答（LangGraph 编排，重点）

**整体**：用户问题 → LangGraph `StateGraph`（9 节点）→ 走知识库检索增强（RAG）或闲聊 → 流式返回。

**9 个节点 + 路由（实测 `graph.py:build_graph`）**：

```
START → condense(多轮压缩)
      → classify_and_screen(意图分类 + 输入护栏；意图命中 10min 进程内缓存省一次 LLM)
      → 条件路由 _route_screen:
            small_talk/direct → respond_direct → END
            输入护栏拦截      → safe_response → END
            kb_qa            → retrieve(Qdrant 向量检索)
                              → rerank(重排)
                              → generate(LLM 流式生成)
                              → guard_and_grade(输出护栏 + 评分)
                              → 条件路由 _route_final:
                                    guard_blocked        → safe_response → END
                                    needs_human/置信度<0.4 → human_handoff → END
                                    正常                 → respond_direct → END
```

- **关键路径 LLM 调用**：kb_qa ≈ 串行 5~6 次（意图分类命中缓存省 1 次）；`guard_and_grade` 内输出护栏+评分用 `asyncio.gather` **真并行**。
- **检索/向量**：`OllamaEmbeddings` 生成向量 → `QdrantVectorStore` 存/查；Qdrant 集合 `zhisu_kb`，按 `audience`/`building_scope` 做元数据过滤（**手写过滤，未用 Qdrant 官方 retriever 封装**）。
- **流式**：`POST /chat/stream` 用 SSE（`StreamingResponse`，未引 sse_starlette 避免新依赖）；`graph.astream(stream_mode="messages")` 过滤 `langgraph_node=="generate"` 的 token，事件 `delta`/`done`/`error`。
- **降级策略（亮点）**：每个节点 `try/except` 包裹，任一 LLM/检索异常落到安全默认（safe_response / human_handoff），**绝不 500**。

**对话记忆持久化（即任务 B）**：
- 用 `langgraph-checkpoint-redis` 的 **`AsyncRedisSaver`**（异步），`g.compile(checkpointer=get_checkpointer())`。
- 复用项目同款 `redis.asyncio.Redis.from_url(REDIS_DSN)` 连接，`await asetup()` 建 RediSearch 索引。
- 实现「**重启不丢会话 + 多 worker 实例共享对话记忆**」；包缺失/Redis 无 search 模块/不可达 → 自动回退内存 `MemorySaver` 不崩。
- `build_graph()` 在每次请求内调用（非 import 冻结），保证拿到初始化后的 checkpointer 单例。
- **踩坑**：redis-py 8.1.0 同步客户端连本机 redis-stack AUTH 握手失败，异步客户端同 DSN 正常 → 必须 `AsyncRedisSaver`；且部署 Redis 必须带 RediSearch（compose 已换 `redis/redis-stack`）。验证实测 `SHARED_OK`（两 saver 实例读回同一 thread_id）。

> 面试点：为什么不用 LangChain 的 `ConversationBufferMemory`？—— 需要**多轮 + 跨重启/跨实例**，LangGraph checkpointer 把状态按 `thread_id`（=session）落 Redis，天然契合；且流式、节点编排、降级比裸 memory 清晰。

---

## 5. WebSocket（多实例互通，重点）

**端点**：`WS /api/v1/ws?token=&topic=user:{uid}|ticket:{id}`，token 走 query（因浏览器 WS 不支持自定义头）。

**管理器 `TopicConnectionManager`（`ws/manager.py`）**：
- 基于 **Redis Pub/Sub**（`redis.asyncio`）实现多 uvicorn 实例互通：某实例收到消息 → `publish(topic, payload)` → 所有实例订阅该 topic 的协程收到 → 本地 `send` 给连在本实例的 socket。
- **topic 设计**：`user:{uid}`（个人通知/公告）、`ticket:{id}`（工单房间）。
- **离线补推**：用户不在线时消息进离线队列（capped 50），上线后补推。
- **在线集合**：`ws:online:{topic}` Redis set 判定实时/离线。
- **心跳**：ping/pong 保活。
- **业务接入（曾坏，已修）**：`services/message.py` 发通知时 `await manager.publish(f"user:{uid}", ...)`；`services/ticket.py` 在创建/流转/更新工单后 `manager.publish(f"ticket:{id}", ...)`。
- **nginx 透传**：`location = /api/v1/ws` 精确匹配 + 升级头（曾因尾斜杠 mismatch 导致经 nginx 的 WS 升级失败，已修）。

> 面试点（诚实缺陷）：`ws:online` 集合无 TTL，若实例崩溃未走 `stop()` 清理，会残留并误判在线 → 消息经 Redis 发布却无人收听 → 永久丢失且无离线兜底（P1）。

---

## 6. 数据层

- **ORM**：SQLAlchemy 2.x async（`AsyncSession`），连接池模块级单例；MySQL 8.0 + aiomysql。
- **迁移**：Alembic，当前基线 `0001_initial`（**空基线不可信**）+ `0002_perms_hash`（手写，加 `sys_user.perms_hash`）。新增表/列须手写 migration，禁止盲跑 `autogenerate`。
- **软删除**：`is_deleted` 仅部分表有，ORM 无全局过滤，需手工加条件。
- **测试隔离**：集成测试用独立库 `zhisu_test`/`zhisu_sse_test`（drop/create_all），与主库 `zhisu` 物理隔离；测试用 FakeRedis / 真实 Redis 区分。

---

## 7. 部署与运维

- **docker-compose**：mysql / **redis-stack**(7.4) / qdrant / ollama / backend / nginx。`redis-stack` 是因为 AI checkpointer 需要 RediSearch 模块（普通 redis 无 → 回退内存版）。
- **Dockerfile**：`python:3.14-slim`（与 pyproject/README 对齐）；`.dockerignore` 排除 `venv/.env/data/uploads/.workbuddy/docs/scripts`，防密钥泄露与打入 Windows venv。
- **nginx**：反向代理 + WS 升级头；`/health` 探 MySQL+Redis（**不探 Qdrant/Ollama**，AI 依赖挂了 health 仍 200 —— 已知缺口）。
- **可观测**：`trace_id` 中间件（请求头透传 + 响应头回写）、统一异常 → `R.fail` 信封；无 metrics/结构化日志/CI（待补）。

---

## 8. 关键亮点 / 踩坑（讲故事用）

1. **统一响应信封 + 全局异常**：`EnvelopeRoute` 响应层自动包 `R[T]`；4 个异常处理器曾因 `JSONResponse(status_code, content)` 参数顺序反，把真实异常全掩盖成 500，改 `JSONResponse(content, status_code=)` 修掉。
2. **sync vs async Redis AUTH 坑**：同步 `redis.Redis` 连本机 redis-stack AUTH 失败，异步 `redis.asyncio.Redis` 正常 → AI 记忆必须用 `AsyncRedisSaver`。
3. **意图分类缓存**：10min 进程内 TTL 缓存，降时延；护栏每次实时（防绕过注入）。
4. **AI 全节点降级**：任一 LLM 异常不 500，落 safe/human。
5. **WS 多实例**：Redis Pub/Sub 解耦实例，离线补推 + 心跳。

---

## 9. 已知功能缺口 & 待修 bug（诚实面对，体现工程判断）

**功能缺口（不是 bug，是没做全）**：
- dorm **入住/排床/调宿** API 缺失（模型有 `DormBed`/`DormAssignment`，但无接口）。
- utility **阶梯计费伪实现**：`UtilPrice.tier_no/tier_start` 不参与计算，只有「免费额度+单价」。
- 知识库**缺自助运营 API**（重索引靠脚本 `scripts/seed_knowledge.py`，无面向前端的录入/管理接口；且 `reindex` 不清理旧 Qdrant 向量 → 孤儿累积）。

**待修 P1 bug**：
- `generate_bill` 并发同房间+账期 → 重复账单（无唯一约束兜底）。
- 宿舍入住/退宿不触发 `_recalc_building_stats` → 床位统计漂移。
- `rotate_refresh` 非原子（TOCTOU）。
- `ws:online` 无 TTL → 崩溃丢消息。
- 权限每次请求实时多表 join 无缓存。

---

## 10. 面试官可能追问（自测清单）

1. **为什么选 FastAPI + LangGraph，而不是 Django / 裸 LangChain？**
   → 异步原生契合 WS/AI 流式；LangGraph 用图把多轮状态、降级、条件路由显式化，比链更可控可观测。
2. **多实例下 WebSocket 怎么保证消息不丢、能互通？**
   → Redis Pub/Sub 广播 + 在线集合判定 + 离线队列补推；讲清 topic 设计与崩溃残留的已知缺陷。
3. **AI 对话记忆怎么持久化、怎么跨实例共享？**
   → AsyncRedisSaver + RediSearch 索引，thread_id 作会话键；讲 sync/async AUTH 坑与 redis-stack 前提。
4. **权限改了怎么让已登录用户立即失效？**
   → perms_hash 入 token + 落库，deps 比对；RBAC 变更重算写库即失效。
5. **refresh token 怎么防重放/泄漏？**
   → Redis family 集合 + 旋转 srem + HttpOnly Cookie；承认 TOCTOU 非原子缺陷与改进方向（Lua）。
6. **RAG 检索怎么做？为什么手写过滤？**
   → Ollama 嵌入 + Qdrant 向量 + 元数据 audience/building 过滤；手写是因场景简单可控，未引官方 retriever。
7. **流式怎么实现？**
   → SSE StreamingResponse + astream messages 过滤 generate 节点 token；为何不引 sse_starlette（减依赖）。
8. **你们怎么保证全局响应格式一致？**
   → EnvelopeRoute 响应层拦截；讲漏包 bug 与 media_type 修复。
9. **数据库迁移怎么管理？基线可信吗？**
   → Alembic，基线不可信，手写 migration；讲 autogenerate 风险。
10. **如果明天上线，你还差什么？**
    → 如实讲：3 个功能缺口 + 并发/一致性 P1 bug + 可观测性（metrics/CI/health 探 AI 依赖）。

---

*附：本文件数据基于 2026-10-20 代码实测；REST 端点总数已按代码核对纠正为 108（旧记 116/118 高估）。面试时以实测为准。*
