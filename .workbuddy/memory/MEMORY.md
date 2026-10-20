# 智宿后端 zhisu-client-core —— 项目长期记忆

## 项目现状（2026-10-20 体检结论 + 当日修复后）
- 实际进度：git 历史已提交到 Phase 8–9（组织域/知识库域），AI 在 Phase 10 进行中（多文件未提交）。**README 路线图与《智宿后端落地清单.md》严重滞后**，真实状态以 `docs/ROADMAP.md`（已改）和未跟踪的 `docs/phase10-ai-spec.md`、`docs/phase10.1-runbook.md` 为准。
- 广度到位：auth/rbac/dorm/ticket/utility/message/org/knowledge/ai/ws 路由 + service + schema 均有真实实现（非空壳）。
- **设计偏离已全部修复（2026-10-20 当日）**：
  1. 统一响应 R[T] + BizException + traceId：已用 `EnvelopeRoute` 响应层自动包信封落地（见 `core/response.py`/`exceptions.py`/`envelope.py`）。
  2. 认证加固：refresh 改 HttpOnly Cookie；family 整族作废 + logout-all；perms_hash 即时失效；登录返回 user+permissions。`sys_user.perms_hash` 列 + 迁移 0002（用户已执行 `alembic upgrade`）。
  3. AI：**9 节点编排 + SSE 流式**已落地（`app/ai/graph.py` 意图路由→护栏→检索→重排→生成→评分→降级，优雅降级；`/ai/chat` 非流式 + `/ai/chat/stream` SSE）。
  4. WS：**Redis Pub/Sub 多实例互通 + 离线补推 + 心跳 + 工单房间**已落地（`app/ws/manager.py` TopicConnectionManager；端点 `/api/v1/ws?token=&topic=user:{uid}|ticket:{id}`）。
  5. docker-compose.yml 已重写（mysql/redis/backend/nginx + qdrant/ollama）+ Dockerfile + nginx.conf + RUNBOOK.md + .env.example。
- **仅剩未做（后续排期）**：AI 多节点编排已做但 LLM 调用次数较多（单次问答 ~5-6 次 Ollama 调用，耗时偏长，可优化为并行/缓存）；WS 的 AI 记忆 checkpointer 仍是内存 MemorySaver（多实例对话记忆不共享，可换 langgraph RedisSaver）；迁移基线 0001 仍不可信（禁止盲跑 autogenerate）。
- 测试：共 **21 项全绿**（test_regressions 9 + test_integration_auth 8 + test_integration_ws 3 + test_sse_smoke 1）。
- 运行前提：AI 需本机 Qdrant(:6333) + Ollama(:11434)（环境均已可达）；Redis 必需。
- 红线：本会话所有改动**均未 git 提交/推送**（遵守用户红线）；测试库 `zhisu_test`/`zhisu_sse_test` 与主库 `zhisu` 物理隔离。

## 协作偏好（本项目）
- 用户要"先给清单/任务+验收标准、由他拍板是否动手"，不要直接大改。
- 分析类请求只基于提供内容分析，不擅自跑命令/改文件。
- 2026-10-20 例外：用户明确"codex不可用，你代劳吧"，本次直接落地了下列修复（见下方）。

## 已落地的修复（2026-10-20，Codex 不可用后代劳实现）
- 新增 `app/core/response.py`(R[T] 信封) / `core/exceptions.py`(BizException+ErrCode) / `core/envelope.py`(EnvelopeRoute 响应层自动包信封，免逐个改端点)。`main.py` 注册 trace_id 中间件 + 4 个异常处理器；全部业务 APIRouter 加 `route_class=EnvelopeRoute`。
- 认证加固：refresh 改 **HttpOnly Cookie**（`config.REFRESH_COOKIE_*`）；family 整族作废 + `POST /auth/logout-all` + 泄露判定；**perms_hash 即时失效**（登录把权限快照哈希嵌 access token，deps 比对，rbac 改角色/权限时重算）。`sys_user` 模型加 `perms_hash` 列 + 手写迁移 `migrations/versions/0002_perms_hash.py`（**需用户本地执行 `alembic upgrade 0002_perms_hash`**）。
- 登录契约对齐：返回 `AuthRes`(access_token + user + permissions)。
- 部署：重写 `docker/docker-compose.yml`（mysql/redis/backend/nginx + qdrant/ollama）、新增 `docker/Dockerfile`、`docker/nginx.conf`、`docs/RUNBOOK.md`、`.env.example`。
- 文档：`README.md` 路线/认证/目录已同步现状；`docs/REMEDIATION-CODEX.md` 记为已实施；根目录 `_diag_chat.py` 移至 `scripts/`。
- 测试：`tests/test_regressions.py` 适配信封与 family 逻辑，9 项全过。
- 校验：项目 venv 的 `import app.main` 通过；OpenAPI 69 路径构建通过；EnvelopeRoute 包装 model/dict/list 验证通过。
- 注意：未执行任何 git 提交/推送（遵守红线）；迁移未对线上库执行（仅提供文件+文档步骤）。

## 2026-10-20 续：集成测试 + 修复期发现的真实 bug
- 用户本地已执行 `alembic upgrade 0002_perms_hash`（确认 `sys_user` 已含 `perms_hash` 列，ALEMBIC_VERSION=0002）。
- **perms_hash 登录落库加固**：`services/auth.py` 的 `issue_token_pair` 增加 `user.perms_hash = ph; commit`，使 deps 的 `ph != user.perms_hash` 即时失效判定从首次登录即可生效（否则库里 perms_hash 为 NULL，失效只能靠 RBAC 变更后 recompute 才写值，逻辑脆弱）。
- 新增 `tests/test_integration_auth.py`：单事件循环 + httpx.ASGITransport + 内存 FakeRedis，建独立测试库 `zhisu_test`（drop/create+create_all，与主库物理隔离）。覆盖 TC-AUTH-01..05（登录契约/信封/Cookie、refresh 复用整族作废、perms_hash 失效、logout-all）、TC-RBAC-01（数据范围/权限枚举）、TC-TICKET-01/02（工单权限门禁 200/403）。**8 项全过**，叠加回归 9 项共 17 项绿。
- **测试期发现并修复的 3 个生产级 bug（P0-1/P0-2 实现缺陷）**：
  1. `core/envelope.py` 的 EnvelopeRoute 原用 `isinstance(response, JSONResponse)` 判断——但 FastAPI 对带 `response_model` 的端点返回的是 starlette 基础 `Response(media_type=application/json)`，**导致全部业务接口（rbac/ticket/dorm…）未被包信封，对外返回裸 model**。改为按 `media_type` 判断后修复。
  2. `main.py` 4 个异常处理器的 `JSONResponse` 参数顺序反了（`JSONResponse(status_code, content)`），任何异常都会让处理器自身再抛 TypeError，把所有错误掩盖成 500 且丢失真实异常。改为 `JSONResponse(content, status_code=...)`。
  3. `api/v1/auth.py` 的 `_set_refresh_cookie` 用了 `set_cookie(name=...)`——Starlette 的正确参数名是 `key=`，导致 **refresh Cookie 从未真正下发**，登录的 HttpOnly Cookie 加固形同虚设。改为 `key=`。
- 教训：统一响应/异常体系这类"全局响应层"改造必须配集成测试，否则响应_model 路径与异常分支极易漏测。
