# 智宿后端 zhisu-client-core —— 项目长期记忆

## 现状（2026-10-27 实测口径）
- FastAPI 后端，app 层 6977 行；38 张表 / 9 域模型；OpenAPI 70 路径 118 操作 + 1 WS 端点；测试 7 文件 ~30 用例。
- git 最新提交 `0317533`，工作区 11 改 + 6 未跟踪（AI 流式/WS 推送/Docker/.dockerignore 修复**均未提交**；红线：不得擅自 commit/push）。
- 主流程已通：auth(5) / rbac(4) / dorm(9) / ticket(11) / utility(22) / message(22) / org(20) / knowledge(16) / ai(7) / ws(1)。
- 全景梳理报告：`docs/project-survey-20261027.md`（2026-10-27 生成，含接口清单、模块划分、需求缺口优先级、文档盘点）。

## 已落地的加固（2026-10-20 代劳完成）
- 统一响应 `R[T]` + BizException + traceId：`core/response.py`、`core/exceptions.py`、`core/envelope.py`（EnvelopeRoute 按 media_type 判断包信封），`main.py` 注册 trace_id 中间件 + 4 异常处理器。
- 认证：refresh 走 HttpOnly Cookie（`key=` 非 `name=`）；family 整族作废 + `/auth/logout-all`；`perms_hash` 即时失效（迁移 `0002_perms_hash`，用户已 upgrade）。
- AI：`app/ai/graph.py` 9 节点（condense→classify_and_screen→retrieve→rerank→generate→guard_and_grade→respond_direct/safe/human_handoff）；全节点 try/except 降级；意图分类 10min 进程内 TTL 缓存；**只有 guard_and_grade 是真 gather 并行**，classify_and_screen 内串行。
- AI 记忆：`app/ai/memory.py` 用 `AsyncRedisSaver`（必需 redis-stack，普通 redis 无 RediSearch → 自动回退 MemorySaver）。**必须用 AsyncRedisSaver**：本机 redis-py 8.1.0 同步客户端 AUTH 握手失败，异步客户端同 DSN 正常。
- WS：`app/ws/manager.py` TopicConnectionManager（Pub/Sub + 离线补推 50 + 心跳）；message 用 `manager.publish(f"user:{uid}")`，ticket 用 `ticket:{id}`；nginx `location = /api/v1/ws` 精确匹配。

## 环境事实
- `.env` 的 `REDIS_DSN` 真实密码是 `123456`（compose 默认 `Zhisu@Redis2026` 是误导值）；校验脚本一律用 `settings.REDIS_DSN`。
- 跑 AI 需本机 Qdrant(:6333) + Ollama(:11434)；Redis 必需。测试库 `zhisu_test` 与主库物理隔离。
- 测试：`./venv/Scripts/python.exe -m pytest tests -q`（test_sse_smoke 需真实 Ollama，单独跑）。

## 已知缺口（2026-10-27 复核）
P0 已全部修复（2026-10-27，快照 `.workbuddy/backups/2026-10-27-p0/`）：
- ✅ AI 会话越权：`ai.py:_thread_config` 把 thread_id 改为 `user:{uid}:{sess}`，history 校验归属。
- ✅ 宿舍住宿主线：新增 `app/services/dorm_assignment.py` + 5 路由（beds / assignments / me / transfer / checkout）；房间改床位数时 `_sync_beds` 自动物化 `dorm_bed`，入住用 `SELECT ... FOR UPDATE` 防抢床。
- ✅ 迁移基线：`0001_initial` 改为真实 DDL（38 表导出，剔 `perms_hash` 交 0002）。**线上库无 `alembic_version`，必须先 `alembic stamp head` 再 upgrade**。
P1：阶梯计费伪实现（`_active_price` 只取首档）；`generate_bill` 并发无唯一约束兜底；编号用时间戳+randint 易碰；入住不触发床位统计重算；`reindex` 不清理旧 Qdrant 向量（`delete_chunk_point` 从未调用）；权限码查询每次多表 join 无缓存；`ws:online` 无 TTL（实例崩溃残留→消息丢）。
P2：message 公告/通知写操作丢弃 `resolve_data_scope`；`rotate_refresh` sismember→srem 非原子；`/health` 不探 Qdrant/Ollama；无 metrics/结构化日志/CI；`repositories/`、`tasks/`、`api/v1/admin/` 是空目录（分层图有、实现无）。
- 数据范围覆盖不均：ticket/org 五分支齐全；dorm 仅 scope 4；utility/knowledge/message 主要 4/5。scope 3（本院）在 dorm/utility/kb 无路径（DormBuilding 无 college_id）。

## 文档漂移（低成本可清）
`phase8/9/10-ai-spec.md` 头注仍写「待实现」，实际已完成；phase10 写 2 节点 6 路由，实际 9 节点 7 路由；phase7「WS 不引入 Pub/Sub」已被推翻；`ROADMAP.md` 有重复标题；README 路线图宿舍域标完成不实。

## 协作偏好
- 先给清单/任务+验收标准，由用户拍板再动手；分析类请求只基于给定材料，不擅自跑命令或改文件。
- 改代码前留文件级 `cp` 快照；微调不大改；PowerShell 语法给命令（`$env:X="v"`，不用 `&&`）。
