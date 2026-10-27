# 智宿后端 项目全景梳理（2026-10-27 代码实测）

> 本文档结论全部由仓库当前代码实测得出（OpenAPI 构建 + 源码核对 + git 状态），不引用外部设计文档。
> 实测口径：`app.main:app` 成功构建 OpenAPI，路径 70 条、操作 118 个；`app/` 下 Python 代码 6977 行。

---

## 一、项目基本情况

智宿是一套面向高校宿舍场景的「AI + 宿舍综合管理」后端服务。学生、教师、宿管、管理员四类角色，覆盖住宿管理、报修工单、水电计量收费、消息通知、组织档案、知识库与 AI 问答。

| 项 | 实测值 |
|---|---|
| 语言与框架 | Python 3.14 + FastAPI 0.141 + Uvicorn（ASGI） |
| 数据层 | SQLAlchemy 2.0 async + aiomysql，MySQL，Alembic 迁移 |
| 缓存与会话 | Redis（异步客户端），JWT 会话态、WS 广播、AI checkpointer 三处复用 |
| AI | LangChain 1.4 + LangGraph 1.2 编排，Qdrant 向量库，Ollama 本地推理（qwen2.5:7b + nomic-embed-text） |
| 实时 | WebSocket，Redis Pub/Sub 多实例互通，离线补推，心跳 |
| 代码规模 | app 层 6977 行，其中 services 2067、api 1475、models 873、schemas 785、ai 624、scripts 565 |
| 数据模型 | 38 张表，分 9 个域文件 + base 基类 |
| 接口 | REST 118 个操作分布在 70 条路径上，另有 1 个 WebSocket 端点 |
| 测试 | 7 个测试文件 914 行，约 30 个用例 |
| 版本状态 | 最新提交 `0317533 feat: 修理bug`；工作区有 11 个已改未提交文件、6 个未跟踪文件，AI 流式与 WS 推送修复尚未入库 |

---

## 二、分层架构与代码分布

```
请求 → api/v1（路由 + 依赖：鉴权/权限/数据范围）
     → services（业务规则 + 状态机 + 事务）
     → models（ORM，async session）
           ↑
       core（config / response / exceptions / envelope）
       db（async engine / redis 单例）
```

| 目录 | 行数 | 职责 | 实测状态 |
|---|---|---|---|
| `app/core` | 217 | 配置、统一响应 R[T]、异常与错误码、EnvelopeRoute 自动包信封 | 完整 |
| `app/db` | 45 | 异步 engine、Redis 单例 | 完整 |
| `app/models` | 873 | 38 张表 ORM | 完整 |
| `app/schemas` | 785 | 9 个域的 Pydantic 契约 | 完整 |
| `app/services` | 2067 | 9 个域的业务逻辑 | 完整 |
| `app/api/v1` | 1475 | 10 个路由模块 + deps 依赖 | 完整 |
| `app/ai` | 624 | graph / llm / embedding / retriever / memory，8 个 prompt 模板 | 完整 |
| `app/ws` | 157 | TopicConnectionManager | 完整 |
| `app/scripts` | 565 | 6 个种子与运维脚本 | 完整 |
| `app/repositories` | 0 | 仓储层 | 空目录，service 直连 session |
| `app/tasks` | 0 | 后台与定时任务 | 空目录，未实现 |
| `app/api/v1/admin` | 0 | 管理端路由 | 空目录 |

分层图里画的仓储层和任务层实际是空的，这不算缺陷但会影响对外表述，讲架构时要说明「service 直接使用 AsyncSession，未引入 repository 抽象」。

横切能力：`trace_id` 中间件为每个请求生成或透传 X-Trace-Id 并回写响应头；四个异常处理器分别接管 BizException、参数校验、HTTPException 与兜底 Exception，统一输出 `{code, message, data, trace_id}` 信封。

---

## 三、模块划分（10 个业务域 + 4 项横切）

| 编号 | 模块 | 模型表 | 接口操作 | 核心业务流 | 数据范围落地 |
|---|---|---|---|---|---|
| M1 | 认证 auth | sys_user + Redis | 5 | 双 Token 登录、轮换、登出、踢全会话 | 全量用户可见自身 |
| M2 | 权限 rbac | sys_role / sys_permission / sys_user_role / sys_role_permission | 4 | RBAC 查询与授权、数据范围解析 | 产出 ScopeContext |
| M3 | 宿舍 dorm | dorm_building / dorm_room / dorm_bed / dorm_assignment | 9 | 楼栋与房间 CRUD、床位占用统计 | scope 4 按楼栋过滤 |
| M4 | 工单 ticket | ticket / ticket_flow / ticket_attachment | 11 | 申请、审批、派单、驳回、完工、取消状态机 | scope 1/2/3/4/5 全分支 |
| M5 | 水电 utility | util_meter / util_reading / util_bill / util_payment / util_price | 22 | 抄表录入、用量计算、账单生成、缴费核销 | scope 4/5 为主 |
| M6 | 消息 message | msg_thread / msg_reply / notice / notification | 22 | 留言会话、回复、公告发布与撤回、站内信 | scope 4/5 + 本人 |
| M7 | 组织 org | college / class_info / student_profile / teacher_profile | 20 | 院系班级学生教师档案 CRUD | scope 1/2/3/4/5 全分支 |
| M8 | 知识库 knowledge | kb_category / kb_document / kb_chunk | 16 | 文档 CRUD、本地切片、embedding 回填 | audience + building_scope |
| M9 | AI 问答 ai | ai_session / ai_message / ai_citation / ai_badcase / ai_hot_question | 7 | LangGraph 9 节点 RAG、SSE 流式 | 继承知识库可见性 |
| M10 | 实时 ws | — | 1（WS） | 用户级与工单级主题订阅、离线补推 | 令牌鉴权 |
| 横切 | core / db | sys_dict / sys_config / sys_log / file 等 6 表 | 2（/ 与 /health） | 配置、响应信封、探活 | — |

模块依赖关系是清晰的单向结构：M2 依赖 M1 的令牌解码，M3 到 M9 全部依赖 M2 的 `require_permissions` 与 `resolve_data_scope`，M8 被 M9 消费，M10 被 M6 与 M4 作为推送出口。

---

## 四、接口总览（118 个操作）

### M1 认证 5 个
| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/v1/auth/login` | 登录，返回 access_token + user + permissions，refresh 走 HttpOnly Cookie |
| POST | `/api/v1/auth/refresh` | 刷新（Cookie 取 refresh，轮换并整族校验） |
| POST | `/api/v1/auth/logout` | 当前会话登出，令牌进黑名单 |
| POST | `/api/v1/auth/logout-all` | 该用户全部会话作废 |
| GET | `/api/v1/auth/me` | 当前用户信息 |

### M2 权限 4 个
`GET /rbac/me/permissions`、`GET /rbac/roles`、`POST /rbac/roles/{role_id}/permissions`、`POST /rbac/users/{user_id}/roles`

### M3 宿舍 9 个
楼栋 `GET|POST /dorm/buildings`、`GET|PUT /dorm/buildings/{id}`；房间 `GET|POST /dorm/rooms`、`GET|PUT|DELETE /dorm/rooms/{id}`

### M4 工单 11 个
`GET|POST /tickets`、`GET|PUT|DELETE /tickets/{id}`、`GET /tickets/{id}/flows`、`POST /tickets/{id}/{approve|reject|dispatch|complete|cancel}`

### M5 水电 22 个
表计 5、抄表 4、账单 5、缴费 3、单价 5。业务动作集中在 `POST /utility/bills/generate`（按账期批量出账）。

### M6 消息 22 个
留言 8（会话 CRUD、close/process/resolve、回复增查）、公告 7（CRUD、publish、unpublish）、站内信 7（CRUD、read、read-all）

### M7 组织 20 个
colleges、classes、students、teachers 四组，每组 `GET|POST` 列表创建 + `GET|PUT|DELETE /{id}` 详情修改软删

### M8 知识库 16 个
分类 5、文档 5、切片 5（含 `GET|POST /documents/{id}/chunks`）、`POST /documents/{id}/reindex`

### M9 AI 7 个
| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/ai/chat` | 非流式问答，返回答案与引用 |
| POST | `/ai/chat/stream` | SSE 流式问答，边生成边推 delta |
| POST | `/ai/chat/sessions` | 新建会话（返回 thread_id） |
| GET | `/ai/chat/sessions/{id}/history` | 会话历史 |
| POST | `/ai/kb/{doc_id}/embed` | 单文档向量化 |
| POST | `/ai/kb/reindex-all` | 全量重建索引 |
| GET | `/ai/health` | AI 依赖探活（Qdrant / Ollama） |

### M10 实时 1 个
`WS /api/v1/ws?token=<access>&topic=user:{uid}|ticket:{id}`，连接时校验令牌与主题归属，断线重连补推最近 50 条。

### 系统 2 个
`GET /`、`GET /health`（探 MySQL 与 Redis，任一失败返回 503）

---

## 五、三个值得单独讲清的机制

### 5.1 认证与权限即时失效
Access Token 15 分钟，Refresh 7 天走 HttpOnly Cookie，路径限定 `/api/v1/auth/refresh`，浏览器 JS 拿不到。Redis 里按「登录家族」存 refresh 令牌集合，刷新时轮换并整族校验，一旦发现已被消费的 refresh 被复用即判定泄露，整族作废。Access Token 内嵌权限快照哈希 `ph`，`get_current_user` 每次比对库里的 `perms_hash`，管理员改角色权限后旧令牌立即失效，不必等 15 分钟过期。登录失败 5 次锁定 15 分钟。

### 5.2 数据范围（行级可见性）
`resolve_data_scope` 把角色 `data_scope` 转成 `ScopeContext`：1 本人、2 本班、3 本院、4 楼栋、5 全部。取用户所有角色中数值最大的范围，scope 4 通过住宿分配表加楼栋负责人字段双向求 building_ids，取不到时降级为本人范围并打 warning。

落地覆盖度实测不一致：ticket 与 org 五个分支齐全；dorm 只处理 scope 4；utility 与 knowledge、message 主要处理 4 和 5。scope 3（本院）在宿舍、水电、知识库三个域没有实际过滤路径，因为 `DormBuilding` 没有 `college_id` 外键。这是设计层面的缺口，不是实现遗漏。

### 5.3 AI 九节点 LangGraph
```
START → condense → classify_and_screen ─┬→ retrieve → rerank → generate → guard_and_grade ─┬→ END
        （改写指代）  （意图 + 输入护栏）   ├→ respond_direct（寒暄/直答）                    ├→ safe_response
                                        └→ safe_response（拦截）                          └→ human_handoff
```
九个节点函数全部带 try/except 优雅降级，任一 LLM 调用失败都不让整条链路崩。意图分类带 10 分钟进程内 TTL 缓存，命中时省一次 LLM 调用；`guard_and_grade` 内部用 `asyncio.gather` 真并行跑输出护栏与质量评分。检索前按 audience 与 building_scope 过滤 Qdrant payload，与知识库可见性保持一致。对话记忆用 `AsyncRedisSaver` 持久化，重启不丢、多实例共享，Redis 缺 RediSearch 模块时自动回退内存版。

---

## 六、需求评估：已覆盖与待补齐

### 已完成（可用）
认证与权限体系、九个业务域 CRUD 与业务流、统一响应与异常、AI RAG 全链路、WS 多实例通道、Docker 编排、约 30 个测试用例。

### 缺口与建议优先级

| 优先级 | 缺口 | 影响 | 预估 |
|---|---|---|---|
| P0 | 宿舍核心子域缺失：`DormBed` 与 `DormAssignment` 有模型、有统计引用，但没有入住、排床、调宿、退宿 API | 学生住宿这条主线业务在接口层走不通，宿舍域只能管楼栋房间 | 2-3 人日 |
| P0 | 迁移基线不可信：`0001_initial` 是空基线，`upgrade` 全 pass；仓库内没有单一可信 DDL 源 | 新环境无法从零建库，只能靠现有库导出 | 2 人日（导出 DDL 校对 38 表） |
| P1 | 水电阶梯计费是半成品：`util_price` 有 tier_no/tier_start 字段，计算逻辑只做免费额度加单一单价 | 多档电价场景算错钱 | 1 人日 |
| P1 | 账单生成并发竞态：无唯一约束兜底，同房间同账期并发生成会出重复账单 | 财务数据重复 | 0.5 人日（补唯一索引 + 冲突处理） |
| P1 | 编号生成用时间戳加随机数（ticket_no / bill_no / thread_no） | 高并发下有碰撞概率 | 0.5 人日（改雪花或 DB 序列） |
| P1 | 入住退宿不触发楼栋床位统计重算 | 床位余量漂移 | 0.5 人日 |
| P1 | 知识库重建索引不清理旧向量，`delete_chunk_point` 从未被调用 | Qdrant 累积孤儿向量污染检索结果 | 0.5 人日 |
| P1 | 权限查询每次请求实时多表 join，无缓存；`issue_token_pair` 重复查两次 | 每请求固定开销 | 1 人日（Redis 缓存权限码，写时失效） |
| P1 | `ws:online` 集合无 TTL，实例崩溃未走 stop 时残留，publish 误判在线导致消息丢失 | 消息可靠性 | 0.5 人日 |
| P2 | 消息与公告的写操作调了 `resolve_data_scope` 却丢弃结果 | 越权可写 | 0.5 人日 |
| P2 | refresh 轮换的 `sismember` 到 `srem` 非原子 | 并发下有双令牌窗口 | 0.5 人日（Lua 化） |
| P2 | `/health` 不探 Qdrant 与 Ollama | AI 依赖挂了仍报 200 | 0.2 人日 |
| P2 | 无 metrics、无结构化日志、无 CI | 生产可观测与质量门禁缺失 | 2 人日 |
| P3 | 仓储层与后台任务层是空目录 | 架构图与实际不符 | 视需要 |
| P3 | 前端 React 三端未开始（独立仓库） | 无 UI | 另立项 |

粗略结论：后端主干功能覆盖率约八成五，真正卡住业务闭环的是宿舍入住这条 P0 线；剩下多为数据正确性与可靠性的加固项。若目标是「能演示、能讲清」，补 P0 两项加三四个 P1 即可；若目标是上线，P1 与 P2 需全清。

---

## 七、文档盘点（14 份）

| 文档 | 定位 | 状态 |
|---|---|---|
| `README.md` | 项目门面：技术栈、目录、快速开始、配置项、数据模型、认证设计、路线图 | 较新，与代码基本一致；路线图勾选偏乐观（宿舍域标完成，实际床位子域缺接口） |
| `docs/ROADMAP.md` | 阶段划分 Phase 1-12 | 内容重复（两个「已完成」标题），Phase 10 仍写「实现完成待动态验收」，实际已跑通 |
| `docs/RUNBOOK.md` | 本地运行与部署步骤 | 可用；Redis 口令与实际 `.env` 不一致，WS 路径写法有误 |
| `docs/REMEDIATION-CODEX.md` | 修复清单（P0-P2），交付 Codex 执行 | 已标注「主 Agent 代为落地」，条目基本已实现；仍引用仓库内不存在的设计文档作基线 |
| `docs/backend-interview-prep.md` | 面试速查：架构、接口、AI 编排、踩坑 | 2026-10-20 实测口径，接口数已纠正，质量最高的一份 |
| `docs/phase2-auth-spec.md` | 双 Token 认证实现规格 | 历史规格，已实现 |
| `docs/phase3-rbac-spec.md` | RBAC 与数据范围规格 | 历史规格，已实现 |
| `docs/phase4-dorm-crud-spec.md` | 宿舍域样板规格（范式来源） | 历史规格，已实现 |
| `docs/phase5-repair-spec.md` | 工单域规格 | 历史规格，已实现 |
| `docs/phase6-utility-spec.md` | 水电域规格 | 历史规格，已实现 |
| `docs/phase7-message-spec.md` | 消息域规格 | 历史规格，已实现；其中「WS 仅进程内、不引入 Pub/Sub」已被后续实现推翻 |
| `docs/phase8-org-spec.md` | 组织域规格 | 仍写「待实现」，实际已完成 |
| `docs/phase9-knowledge-spec.md` | 知识库域规格 | 仍写「待实现」，实际已完成；其中「不调用 embedding」已被 Phase 10 推翻 |
| `docs/phase10-ai-spec.md` | AI 问答规格 | 仍写「待实现」，写的是 2 节点 6 路由，实际 9 节点 7 路由 |
| `docs/phase10.1-runbook.md` | AI 本机跑通步骤 | 可用，同样写 6 路由 |

文档整体是「一份规格一份实现」的阶段性产物，规格文档的头注状态没跟着代码更新，属于典型漂移。清理成本很低，统一把 phase 文档头改为「已实现（提交号）」，并把被后续推翻的约束加一句「已被 Phase N 覆盖」即可。

---

## 八、一句话总结

这是一个完成度较高的 FastAPI 后端：分层清晰、九个业务域都有真实实现而非空壳、认证与 AI 编排两处做了超出 CRUD 的工程设计；主要欠账集中在宿舍入住业务线、数据库迁移基线与若干数据正确性细节，文档则需要一轮状态同步。
