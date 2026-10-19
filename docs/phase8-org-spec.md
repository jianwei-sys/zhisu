# Phase 8 规格：组织域（院系 / 班级 / 学生 / 教师档案）

> 状态：**待实现**。本文档为 Codex 实现的唯一依据，严格照此落地。
> 流程：用户喂 Codex 实现 → 主 agent 静态+动态验收 → 提交。
> 范式来源：Phase 4(dorm) 确立、Phase 5(ticket)/6(utility)/7(message) 沿用；本阶段**新增权限码 + 新增种子脚本**，与之前「复用权限」的 Phase 不同。

## 1. 目标与范围

为系统补齐「组织与人员档案」这一**基础域**，使数据范围（Phase 3 的 `resolve_data_scope` 产出的 `class_id`/`college_id`/`building_ids`）在运行态有真实数据可过滤，并为前端（另立项目、后置）提供档案接口。

- 实现 4 张表的 CRUD：`college` / `class_info` / `student_profile` / `teacher_profile`（全部位于 `app/models/org.py`）。
- **新增 8 个权限码**（四实体细分）：`college:read` `college:write` `class:read` `class:write` `student:read` `student:write` `teacher:read` `teacher:write`。
- **新增 `app/scripts/seed_org.py`** 写入样例院系/班级/学生/教师，使数据范围可被动态验证。
- 所有删除走**软删**（`is_deleted=1`，来自 `SoftDeleteMixin`）。

## 2. 真实表结构（来自 `app/models/org.py`，**禁止改**）

| 表 | 关键列 | NOT NULL 白名单（PUT 显式 null → 400） | 备注 |
|---|---|---|---|
| `college` | id, college_code, college_name, leader_id(可空), status(default=1) | {college_code, college_name, status} | 有 `classes`/`students` relationship |
| `class_info` | id, college_id(FK 非空), class_code, class_name, grade(可空), advisor_id(可空), status | {college_id, class_code, class_name, status} | |
| `student_profile` | id, user_id(FK 非空), student_no, id_card_no(可空), college_id(可空), class_id(可空), grade, major, enroll_date, birthday, political_status, native_place, address, emergency_contact, emergency_mobile, dorm_status(default=0), remark, **create_by(可空), update_by(可空)** | {user_id, student_no, dorm_status} | ⚠️ **有 create_by/update_by 列，CREATE 必须置值** |
| `teacher_profile` | id, user_id(FK 非空), teacher_no, college_id(可空), title, department, office_phone, manage_buildings(JSON 可空), manage_classes(JSON 可空) | {user_id, teacher_no} | ⚠️ **无 create_by 列，禁止写 create_by=** |

> 陷阱对照：本阶段 `student_profile` **有** `create_by`（与 ticket/utility-reading 的「无 create_by」相反），`teacher_profile` **无** `create_by`。实现前先读 `app/models/org.py` 与 `app/models/base.py`。

## 3. 硬约束（Codex 必须遵守）

1. **不改表 / 不建迁移**：4 张表已存在，仅在其上叠代码。
2. **数据范围落 SQL**：所有 list/detail/写操作先套 §5 的 `_org_scope_where` / `_xxx_scope`；写操作先 `_get_*` 做 403/404（防 Phase 4 第一轮越权坑）。
3. **PUT 用 `model_dump(exclude_unset=True)`** + NOT NULL 白名单（§2 每表列）；白名单内显式 null → 400，可空列正常清空。
4. **`create_by` 仅对 `student_profile` 置值**：CREATE `create_by=user.id`、`update_by=user.id`；`teacher_profile` 不写 `create_by`（无该列）。
5. **软删**：DELETE 置 `is_deleted=1`（来自 `SoftDeleteMixin`），列表默认过滤 `is_deleted=False`；不允许物理删除。
6. **无 `version` 列**：不做乐观锁 409（同 Phase 6/7）。
7. **范式照抄**：scope 校验、`_get_*` 的 403/404、`add_api_route` 闭包、NOT NULL 白名单写法，照 `app/services/{ticket,utility}.py` + `app/api/v1/{ticket,utility}.py`。

## 4. 权限码（新增 8 个，注册到 `seed_rbac.py`）

在 `DEFAULT_PERMISSIONS` 元组追加（管理员/超管拥有全量）：
```
"college:read", "college:write", "class:read", "class:write",
"student:read", "student:write", "teacher:read", "teacher:write",
```
在 `DORM_MANAGER_PERMISSIONS` 集合追加（宿管在范围内可读写学生、读教师/班级/院系，但不改院系/班级）：
```
"student:read", "student:write", "teacher:read", "class:read", "college:read",
```
> 路由用码：`college`/`class` 接口用 `college:*`/`class:*`；`student`/`teacher` 接口用 `student:*`/`teacher:*`。不要复用 `msg:*`/`ticket:*`/`utility:*`。

## 5. 数据范围规则（核心，写进 service 层）

`ScopeContext(scope, user_id, class_id, college_id, building_ids)`。各实体过滤：

- **college**：scope==5 → 全量；scope==3 → `id==college_id OR leader_id==user_id`；scope∈{1,2,4} → 无行。
- **class_info**：scope==5 → 全量；scope==3 → `college_id==college_id`；scope==2 → `college_id==college_id OR advisor_id==user_id`；scope∈{1,4} → 无行。
- **student_profile**：scope==5 → 全量；scope==3 → `college_id==college_id`；scope==2 → `class_id==class_id`；scope==1 → `user_id==user_id`；scope==4 → `college_id==college_id`（楼栋管理员看本院学生）。
- **teacher_profile**：scope==5 → 全量；scope==3 → `college_id==college_id`；scope==1 → `user_id==user_id`；scope==4 → `college_id==college_id OR json_overlaps(manage_buildings, building_ids)`（用 `func.json_overlaps` 或逐 `json_contains`，MySQL 9 支持）；scope==2 → 无行。

> 写操作 403/404 判定：先按上面过滤查得 → 未查得且 scope<5 且库中存在（unscoped）该记录 → 403；库中也无 → 404。

## 6. 接口（每实体 5 个，共 20 个）

| 实体 | 路由（前缀见 §7） | 方法 |
|---|---|---|
| college | `/colleges` 创建 / `/colleges` 列表 / `/colleges/{id}` 详情 / `/colleges/{id}` 更新 / `/colleges/{id}` 删除 | POST/GET/GET/PUT/DELETE |
| class_info | `/classes` … | 同上 |
| student_profile | `/students` … | 同上 |
| teacher_profile | `/teachers` … | 同上 |

- 列表接口支持分页（page/page_size）+ 按关键字段过滤（如 college 按 college_name 模糊、student 按 college_id/class_id/student_no）。
- 详情/更新/删除：先 `_get_*(id, scope)`，按 §5 过滤，未命中按 403/404 处理。
- student CREATE：`StudentProfile(**req.model_dump(), create_by=user.id, update_by=user.id)`（注意 `create_by` 是真实列）。
- student PUT：`obj.sqlalchemy_update(... exclude_unset ...)` 后 `obj.update_by = user.id`；若白名单列显式 null → 400。
- teacher CREATE/PUT：**不写 `create_by`**。
- 所有写操作返回更新后的 ORM（已 refresh）以保证 `create_by`/`update_by` 可读。

## 7. 交付文件

- 新增：`app/schemas/org.py`、`app/services/org.py`、`app/api/v1/org.py`、`app/scripts/seed_org.py`
- 修改：`app/api/v1/__init__.py`（include `org_router`）、`app/scripts/seed_rbac.py`（§4 权限码）
- **禁止改** `app/models/*`、不新建迁移、不向 `DEFAULT_PERMISSIONS` 之外随意加码。

## 8. 种子脚本 `app/scripts/seed_org.py`（使数据范围可验）

目标：写入样例数据 + 若干**带不同角色/范围**的演示用户，使动态验收能登录 scope<5 账号验证过滤。

- 复用 `seed_admin.py` 的建用户/密码哈希逻辑（import 或复制 `pwd_context.hash("admin123")`）。
- 写入：
  - 2 个院系：计算机学院(college_id=1)、外国语学院(college_id=2)
  - 2 个班级：cl1(计算机学院)、cl2(外国语学院)
  - 演示用户 + 档案：
    - `student01`（角色 student）：`StudentProfile(college_id=1, class_id=cl1, user_id=该用户)`
    - `teacher01`（角色 teacher）：`TeacherProfile(college_id=1, manage_buildings=[1])`
    - `manager01`（角色 DORM_MANAGER）：`TeacherProfile(college_id=1, manage_buildings=[1])`
  - 已存在则跳过（幂等：`get_or_create` 思路，以 code/no 判重）。
- 运行方式：`python -m app.scripts.seed_org`（与 seed_rbac 同风格）。

## 9. 验收清单（主 agent 据此外部验收）

**静态**
- [ ] `py_compile` 4 文件全过
- [ ] import 冒烟：`app.api.v1.org` / `app.services.org` / `app.schemas.org` / `app.scripts.seed_org` 无错；`org_router` 路由数 = 20
- [ ] grep `app/services/org.py` 确认：`student_profile` 写入 `create_by=user.id`；`teacher_profile` **无** `create_by=`
- [ ] grep `seed_rbac.py` 确认 §4 的 8 个码进 `DEFAULT_PERMISSIONS`、5 个进 `DORM_MANAGER_PERMISSIONS`，无重复
- [ ] `_org_scope_where` 等函数实现与 §5 规则逐条对应
- [ ] 删除走 `is_deleted=1`（无物理删）

**动态**（需 `docker start redis` + `uvicorn` + 重跑 `seed_rbac` + `seed_org`）
- [ ] 建院系/班级/学生/教师成功；student 记录 `create_by` 为操作人 id
- [ ] 以 `student01` 登录：GET `/students` 仅见自己（scope=1）；GET 他人 id → 403/404
- [ ] 以 `manager01` 登录：GET `/students` 见本院(college_id=1)学生；见不到 college_id=2 的
- [ ] PUT student 显式 `student_no=null` → 400；`major=null`（可空）→ 成功
- [ ] DELETE 后 `is_deleted=1`，列表不再出现
- [ ] 坏 id → 404；越权访问他人 → 403

## 10. 参考文件
- `app/models/org.py`（真实结构，不改）
- `app/models/base.py`（`SoftDeleteMixin.is_deleted`、`TimestampMixin`）
- `app/services/ticket.py` + `app/api/v1/ticket.py`（scope 校验、`_get_*` 403/404、`exclude_unset` + NOT NULL 白名单范式）
- `app/services/utility.py`（无 version 不 409、`_scope_where` 用 `scope.building_ids` 过滤）
- `app/scripts/seed_rbac.py`（§4 权限注册位置）、`app/scripts/seed_admin.py`（建用户/密码哈希参考）
- `app/services/rbac.py`（`resolve_data_scope` / `ScopeContext`）、`app/api/v1/deps.py`（`require_permissions` / `get_current_user`）
