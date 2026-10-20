# 智宿后端开发路线图（Roadmap）

> 状态：**初稿**，基于 2026-09-30 进度反推。具体划分与先后顺序由用户拍板，可随时调整。
> 约定：每个 Phase 走「写 `docs/phaseN-xxx-spec.md` 规格 → 用户喂 Codex 实现 → 主 agent 验收 → commit」流程。

## 总体分层

| 层 | 职责 |
|---|---|
| 基础设施层 | 脚手架 / 环境 / Alembic 迁移 / 可观测 |
| 安全层 | 认证（双 Token）/ 权限（RBAC）/ 数据范围 |
| 业务层 | 9 个业务域的 CRUD + 业务流（dorm/ticket/utility/message/knowledge/ai/org/common/system） |
| AI 层 | 知识库 / 对话 / Agent / Graph 自动化 |
| 接入层 | 前端 React 三端 / WebSocket 实时 |

## 已完成

- ✅ 基础设施：项目脚手架、Alembic 迁移基线（`alembic stamp head` → `0001_initial`）
- ✅ Phase 1：应用闭环（uvicorn 启动、Redis/MySQL 探活、/health、/docs）
- ✅ Phase 2：双 Token 认证（login / refresh / logout / me，Redis 存会话·轮换·黑名单）
- ✅ Phase 3：RBAC 权限体系 + 数据范围（4 角色 / 18 权限 / `require_permissions` / `resolve_data_scope`）
- ✅ Phase 4：宿舍域 CRUD 样板（`dorm_building` + `dorm_room`），把 `resolve_data_scope` 真正落到 SQL 过滤。规格：`docs/phase4-dorm-crud-spec.md`（2026-09-30 提交 `31648a1`）

## 已完成

- ✅ Phase 5：报修工单域（`ticket` / `ticket_flow`）CRUD + 审批/派单业务流。静态验收通过（11 路由）。规格：`docs/phase5-repair-spec.md`（2026-10-10 提交 `5a0a00c`）
- ✅ Phase 6：水电/费用域（`util_*`）CRUD + 抄表计算 + 账单生成 + 缴费对账。静态验收通过（22 路由 / create_by 空操作已修）。规格：`docs/phase6-utility-spec.md`（2026-10-10 提交 `5a0a00c`）
- ✅ Phase 7：消息/通知域（`msg_thread`/`msg_reply`/`notice`/`notification`）+ WebSocket 实时推送。静态验收通过（22 路由 + ws 1 / 草稿可见性已修 / 公告重发 3→2 已放开）。规格：`docs/phase7-message-spec.md`（2026-10-10 提交 `5a0a00c`）
- ✅ Phase 8：组织域（`college`/`class_info`/`student_profile`/`teacher_profile`）CRUD + 数据范围 + 种子脚本（新增 8 权限码：四实体细分）。实现完成，待提交。规格：`docs/phase8-org-spec.md`

## 已完成（2026-10-19 续）

- ✅ Phase 9：知识库域 CRUD + 文档本地切片索引（reindex）+ 角色/楼栋可见性过滤。静态验收通过（16 路由）。规格：`docs/phase9-knowledge-spec.md`（2026-10-19 提交 `0859c1d`）

## 规划中（建议顺序，待用户确认）

| Phase | 内容 | 说明 |
|---|---|---|
| 10.1 | AI 问答库（最小闭环） | LangChain+LangGraph+Qdrant+本地Ollama+memory/prompts/llm；reindex 升级 embedding 回填 vector_id；6 路由。实现完成待动态验收 |
| 10.2 | AI 自动化流/Agent | 在 10.1 基础上加工具调用/自动化流（扩 LangGraph 节点），预留 |
| 11 | 前端 React 三端 | 学生/教师/管理员三端（**另立项目**，后端完成后再做） |
| 12 | 生产化 | Dockerfile / 部署 / 配置管理 / 自动化测试 |

## 备注

- 9 个业务域模型已全部建好（38 张表），后续 Phase 原则上**不改表**，只在表上叠代码；确需改表时走 `alembic revision --autogenerate` + `upgrade head`。
- 每个业务域都复用 Phase 3 的 `require_permissions` + `resolve_data_scope`，不重复造权限轮子。
- Phase 4 是「范式确立」阶段，跑通后其余域照抄即可，复杂度下降明显。
