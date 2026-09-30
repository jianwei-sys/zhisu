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

## 进行中

- 🔄 Phase 4：宿舍域 CRUD 样板（`dorm_building` + `dorm_room`），把 `resolve_data_scope` 真正落到 SQL 过滤。规格：`docs/phase4-dorm-crud-spec.md`

## 规划中（建议顺序，待用户确认）

| Phase | 内容 | 说明 |
|---|---|---|
| 5 | 报修域 ticket | 照抄 Phase 4 样板，含派单/审批业务流，消费数据范围 |
| 6 | 水电/费用域 utility | 用量录入、账单、缴费状态 |
| 7 | 消息域 message + WebSocket | 站内信、实时通知推送 |
| 8 | 组织域 org 补全 | 院系/班级/学生档案/教师档案的写入与三方关联 |
| 9 | 知识库域 knowledge | 为 AI 准备结构化知识（文档/FAQ/向量） |
| 10 | AI 模块 | LangChain/Graph 对话、智能问答、自动化流，接 knowledge |
| 11 | 前端 React 三端 | 学生/教师/管理员三端对接已完成后端接口 |
| 12 | 生产化 | Dockerfile / 部署 / 配置管理 / 自动化测试 |

## 备注

- 9 个业务域模型已全部建好（38 张表），后续 Phase 原则上**不改表**，只在表上叠代码；确需改表时走 `alembic revision --autogenerate` + `upgrade head`。
- 每个业务域都复用 Phase 3 的 `require_permissions` + `resolve_data_scope`，不重复造权限轮子。
- Phase 4 是「范式确立」阶段，跑通后其余域照抄即可，复杂度下降明显。
