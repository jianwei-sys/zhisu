# Phase 5 报修工单域 规格（Repair Ticket）

> 状态：待 Codex 实现，主 agent 验收。
> 范式来源：完全照抄 `docs/phase4-dorm-crud-spec.md` 的结构与约束，吸收 Phase 4 三轮审查的全部教训。
> 模板代码（实现时逐项对照）：`app/services/dorm.py`、`app/api/v1/dorm.py`、`app/schemas/dorm.py`。

---

## 1. 目标

确立「报修工单」业务域的 **CRUD + 审批/派单业务流**，把 Phase 3 的 `require_permissions` 与 `resolve_data_scope` 真正落到 `ticket` 表的查询与写操作中。这是 Phase 4 之后第二个业务域，目标是验证「样板可复制」——实现路径与 Phase 4 高度一致，仅业务字段与状态机不同。

本阶段只做 **报修（type=4）** 子集，不做住宿/调宿/退宿/其他类型。

---

## 2. 约束（硬性，违反即打回）

1. **不改表**：不新增/修改任何列、索引、唯一约束；不新建 Alembic 迁移。`ticket` / `ticket_flow` / `ticket_attachment` 表已存在（38 表之一）。
2. **复用现有能力**：`require_permissions(*codes)`、`resolve_data_scope()`、`ScopeContext`。不要重写权限/范围逻辑。
3. **权限码复用**：`seed_rbac.py` 的 `DEFAULT_PERMISSIONS` 已包含 `ticket:read` / `ticket:approve` / `ticket:manage`（第 31–33 行），**不要重复添加**。
4. **模型不改**：`app/models/ticket.py` 直接复用，不增删字段。
5. **不引入 create_by**：`Ticket` 模型**没有** `create_by` 列（Phase 4 的同款坑）。提交人用 `applicant_id` 表达（= 当前用户 id），不要把 `create_by` 写进任何 ORM 构造。

---

## 3. 数据模型（基于现有，勿新增字段）

**`ticket` 表（关键列）**
| 列 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | BIGUINT | PK | |
| ticket_no | String(32) | **NOT NULL** | 工单号，服务生成，模型**无唯一约束**（同 Phase 4 的 room_no） |
| type | SmallInteger | **NOT NULL** | 1住宿 2调宿 3退宿 **4报修** 5其他；本阶段固定 4 |
| title | String(200) | **NOT NULL** | |
| content | Text | **NOT NULL** | |
| applicant_id | BIGUINT(FK sys_user) | **NOT NULL** | 申请人 = 创建时的当前用户 |
| applicant_name | String(64) | 可空 | |
| current_handler_id | BIGUINT | 可空 | 当前处理人，派单时填 |
| status | SmallInteger | **NOT NULL**, 默认 1 | 1待审 2通过 3驳回 4完成 5取消 |
| priority | SmallInteger | **NOT NULL**, 默认 2 | |
| expect_date | Date | 可空 | |
| target_building_id / target_room_id / target_bed_id / source_room_id | BIGUINT | 可空 | 报修位置 |
| repair_location | String(128) | 可空 | |
| repair_category | String(64) | 可空 | 报修类别（水电/家具/网络…） |
| submit_time | DT3 | **NOT NULL**, server_default now | 无需手动填 |
| finish_time / due_time | DT3 | 可空 | |
| version | int | 默认 0 | **乐观锁版本号**（Phase 4 无此列，本阶段必须处理） |

**`ticket_flow` 表**（审计/流转日志，**无** SoftDeleteMixin，只增不删）
| 列 | 类型 | 说明 |
|---|---|---|
| ticket_id | BIGUINT FK | |
| action | String(32) | submit/approve/reject/dispatch/complete/cancel |
| from_status / to_status | SmallInteger | 流转前后状态 |
| operator_id / operator_name | BIGUINT / String | 操作人 |
| opinion | String(1000) | 审批/处理意见 |
| attachments | JSON | |
| operate_time | DT3 | server_default now |

**`ticket_attachment` 表**：本阶段**不实现**其 CRUD（留待后续），仅当主流程需要时再补。

---

## 4. 状态机（status）

```
         approve           dispatch                complete
  1待审 ─────────▶ 2通过 ─────────▶ (current_handler_id 设置) ─────────▶ 4完成
    │  reject
    ▼
  3驳回

  任意非终态 ──cancel──▶ 5取消

  终态集合 = {3驳回, 4完成, 5取消}：终态不可再流转（除 admin 软删）。
```

**每次流转必须向 `ticket_flow` 写一条记录**（action / from_status / to_status / operator_id / operator_name / opinion）。

---

## 5. 接口清单

| 方法 | 路径 | 说明 | 权限 |
|---|---|---|---|
| POST | `/api/v1/tickets` | 创建（applicant=当前用户, type=4, status=1） | `ticket:manage` |
| GET | `/api/v1/tickets` | 列表（分页 + 数据范围 + type=4 过滤） | `ticket:read` |
| GET | `/api/v1/tickets/{id}` | 详情（数据范围校验） | `ticket:read` |
| PUT | `/api/v1/tickets/{id}` | 改字段（乐观锁 + NOT NULL 白名单 + 数据范围） | `ticket:manage` |
| DELETE | `/api/v1/tickets/{id}` | 软删（仅终态或 scope=5；数据范围校验） | `ticket:manage` |
| POST | `/api/v1/tickets/{id}/approve` | 审批通过 1→2（写 flow） | `ticket:approve` |
| POST | `/api/v1/tickets/{id}/reject` | 审批驳回 1→3（写 flow，需 opinion） | `ticket:approve` |
| POST | `/api/v1/tickets/{id}/dispatch` | 派单（设 current_handler_id，保持 2 态，写 flow） | `ticket:manage` |
| POST | `/api/v1/tickets/{id}/complete` | 完成 2→4（写 flow，设 finish_time） | `ticket:manage` |
| POST | `/api/v1/tickets/{id}/cancel` | 取消 →5（写 flow） | `ticket:manage` |
| GET | `/api/v1/tickets/{id}/flows` | 流转记录列表（ticket_flow） | `ticket:read` |

路由前缀 `/tickets`，挂到 `app/api/v1/__init__.py` 的 `include_router`。

---

## 6. 关键实现点（吸收 Phase 4 三轮审查教训，逐条对齐）

### 6.1 数据范围必须落到 SQL（核心，最易遗漏）
`list/detail/update/delete/所有流转` 都先 `scope = await resolve_data_scope(user, db)`，按 scope 组装 WHERE：
- **scope 5（admin）**：无额外过滤；
- **scope 1（本人）**：`Ticket.applicant_id == user.id`；
- **scope 2（本班）**：JOIN `SysUser` → `StudentProfile`（`user_id == SysUser.id`）WHERE `StudentProfile.class_id == scope.class_id`；
- **scope 3（本院）**：同上 JOIN WHERE `StudentProfile.college_id == scope.college_id`；
- **scope 4（楼栋）**：`Ticket.target_building_id.in_(scope.building_ids)`。

写操作（update/delete/流转）再**额外**校验目标 ticket 命中范围：`scope.scope < 5` 且 ticket 不在范围内 → **403**。
> ⚠️ Phase 4 第一轮坑：`get_*` 不能只拦 `scope==4`，必须 `scope<5` 一律校验，否则 scope 1/2/3 会被越权读到。

### 6.2 乐观锁 version（本阶段新增，必须处理）
`PUT` 与**所有流转接口**：先 `load` 行，比对入参 `version` 与 `ticket.version`；不一致 → **409「工单已被他人修改，请刷新后重试」**；一致则 `ticket.version += 1` 后再写入。
> 禁止无 version 校验的盲写。`Ticket` 模型未声明 `version_id_col`，故由 service 手动处理（不要去改模型加 `version_id_col`，那会改全局行为）。

### 6.3 NOT NULL 白名单（同 Phase 4 第二轮坑）
```
TICKET_NOT_NULL = {"ticket_no","type","title","content","applicant_id","status","priority","submit_time"}
```
`PUT` 用 `req.model_dump(exclude_unset=True)`（**不要用 `exclude_none`**，否则可空列无法清空）。
- 显式 `null` 落到 `TICKET_NOT_NULL` → **400「字段 X 不能为空」**；
- 落到可空列（applicant_name / current_handler_id / target_* / repair_* / expect_date / due_time / opinion）→ 正常清空/写入。

### 6.4 创建（create）
- `applicant_id = 当前用户.id`（operator），**不要写 create_by**；
- `type = 4`，`status = 1`，`submit_time` 走 server_default（不手填）；
- `ticket_no` 由服务生成（建议 `f"R{datetime.now():%Y%m%d%H%M%S}{randint(100,999)}"` 或雪花），保证唯一；
- 创建后**写一条 action="submit" 的 ticket_flow**（from_status=null, to_status=1, operator=当前用户）。

### 6.5 流转（approve/reject/dispatch/complete/cancel）
- 流转前先 `get_ticket(id, scope)`（已含存在性 + 范围校验，坏 id → 404，越权 → 403）；
- 校验状态机合法（如 approve 仅允许 from=1；complete 仅允许 from=2；终态不可再流转 → 400/409）；
- reject **必须**带 `opinion`；其余可空；
- 更新 `ticket.status`（及 dispatch 填 `current_handler_id`、complete 填 `finish_time`）；
- 新增一条 `ticket_flow`（action / from_status / to_status / operator_id / operator_name / opinion）；
- 处理 version 乐观锁（见 6.2）。

### 6.6 软删（delete）
- `Ticket` 是 `SoftDeleteMixin` → 置 `is_deleted=True`；`ticket_flow` 永不删；
- 仅允许 **终态（3/4/5）或 scope=5(admin)** 软删，否则 400「仅终态工单可删除」；
- 同样先过 `get_ticket(id, scope)` 范围校验。

### 6.7 坏 ID / 不存在 → 404
`get_ticket` 不存在抛 404；流转/改/删前都先走 `get_ticket`，因此坏 ticket id、坏 building id（若接口接收）一律 404/403，不会 500。

---

## 7. 权限与角色绑定（seed_rbac 改动）

- **复用** `DEFAULT_PERMISSIONS` 已有三项，**不要新增**条目。
- 在 `seed_rbac.py` 的 `DORM_MANAGER_PERMISSIONS` 集合补充：
  ```python
  "ticket:read", "ticket:approve", "ticket:manage",
  ```
  使宿舍管理员能处理其管辖楼栋（scope 4 → `target_building_id.in_(building_ids)`）的报修单。
- （建议，待用户确认）若学生需**自助提交**报修，给 `student` 角色绑 `ticket:read` + `ticket:manage`；因 scope=1 已限其只能看/改自己的单，不会越权。本阶段可先不绑，待前端联调再定。

---

## 8. 验收清单（主 agent 据此静态+动态验收）

- [ ] 无 token → 401；无对应权限 → 403
- [ ] admin(scope5)：建/查/改/删 + 全部流转通过；列表返回所有 type=4 工单
- [ ] student(scope1)：只能看/改 `applicant_id==自己` 的单；别人单详情 403/404，列表不出现
- [ ] dorm_manager(scope4)：只能看/处理 `target_building_id` 在自己 building_ids 的单；越权 403
- [ ] 创建自动填 `applicant_id=自己`、`type=4`、`status=1`、`ticket_no` 唯一、写 submit flow
- [ ] 每步流转都在 `ticket_flow` 产生一条（GET `/flows` 可见 from/to/operator/opinion）
- [ ] 状态机约束：终态再流转 → 400/409；reject 无 opinion → 400
- [ ] 并发/版本：用旧 `version` PUT 或流转 → 409
- [ ] PUT 显式 `null` 到 NOT NULL 列 → 400；到可空列 → 正常
- [ ] 坏 ticket id / building id → 404
- [ ] `/docs` 可见全部路由
- [ ] 新增/修改文件 `py_compile` 全过

---

## 9. 交付文件

**新增**
- `app/schemas/ticket.py`（TicketCreate / TicketUpdate / TicketOut / TransitionIn / TicketFlowOut）
- `app/services/ticket.py`（create / get / list / update / delete / approve / reject / dispatch / complete / cancel / list_flows，含 `_check_scope` / `_recalc_version` 等辅助）
- `app/api/v1/ticket.py`（上述 11 个路由）

**修改**
- `app/api/v1/__init__.py`（include ticket_router）
- `app/scripts/seed_rbac.py`（DORM_MANAGER_PERMISSIONS 补 ticket 三项）

**不改**：`app/models/*`（复用现有）

---

## 10. 提交

```bash
git add app/schemas/ticket.py app/services/ticket.py app/api/v1/ticket.py app/api/v1/__init__.py app/scripts/seed_rbac.py
git commit -m "feat: Phase5 报修工单域 CRUD 与审批/派单业务流"
```
