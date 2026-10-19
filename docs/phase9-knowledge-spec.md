# Phase 9 规格：知识库域（分类 / 文档 / 切片）

> 状态：**待实现**。本文档为 Codex 实现的唯一依据，严格照此落地。
> 流程：用户喂 Codex 实现 → 主 agent 静态+动态验收 → 提交。
> 范式来源：Phase 4(dorm) 确立、Phase 5/6/7/8 沿用。本阶段**复用已有 `kb:read` / `kb:manage` 权限码（不新增）**，但数据范围改用知识库特有的 `audience`/`building_scope` 过滤（与 dorm/org 的 class/college 过滤不同），并新增「文档索引（本地切片）」动作，为 Phase 10 的 AI 检索/对话准备好结构化切片数据。

## 1. 目标与范围

为系统补齐「AI 知识库」这一基础域，使 Phase 10 的 AI 对话/检索有真实可消费的结构化数据（文档 → 切片 → 向量占位）。

- 实现 3 张表的 CRUD：`kb_category` / `kb_document` / `kb_chunk`（全部位于 `app/models/knowledge.py`）。
- **复用 2 个已有权限码**：`kb:read` / `kb:manage`（已存在于 `seed_rbac.py` 的 `DEFAULT_PERMISSIONS`，管理员/超管已拥有），**本阶段不新增权限码**。
- **新增「文档索引（reindex）」动作**：把 `kb_document.content` 本地切片写入 `kb_chunk`（纯本地文本处理，**不调用任何外部 embedding/向量服务**，向量由 Phase 10 回填 `vector_id`）。
- 所有删除走**软删**（`is_deleted=1`，来自 `SoftDeleteMixin`）。
- 可选新增 `app/scripts/seed_kb.py`，插入样例分类/文档并跑一次本地切片，便于动态验收。

## 2. 真实表结构（来自 `app/models/knowledge.py`，**禁止改**）

| 表 | 关键列 | NOT NULL 白名单（PUT 显式 null → 400） | 备注 |
|---|---|---|---|
| `kb_category` | id, parent_id(default=0), name, code, sort(default=0), status(default=1) | {parent_id, name, code, status} | 有 `documents` relationship。**无 create_by 列** |
| `kb_document` | id, category_id(FK default=0), title, source_type(default=1), file_type(可空), file_url(可空), file_size(可空), content(可空), version(default="1.0"), effective_date(可空), audience(default="student,teacher"), building_scope(JSON 可空), index_status(default=0, 0未1中2已3失败), chunk_count(default=0), last_index_time(可空), index_error(可空), status(default=1), uploader_id(可空), **create_by(可空), update_by(可空)** | {category_id, title, source_type, version, audience, index_status, status} | ⚠️ **有 create_by/update_by 列，CREATE/PUT 必须置值**；`version` 是业务版本号字符串（默认 "1.0"），**不是乐观锁**，PUT 当普通字段处理，**不做 409** |
| `kb_chunk` | id, doc_id(FK 非空), chunk_index(非空), content(非空), token_count(可空), char_count(可空), vector_id(可空), section_title(可空), page_no(可空), audience(可空), status(default=1) | {doc_id, chunk_index, content, status} | **无 create_by 列，禁止写 create_by=** |

> 陷阱对照：本阶段 `kb_document` **有** `create_by`（与 Phase 8 的 `student_profile` 同款），`kb_category` / `kb_chunk` **无** `create_by`（与 Phase 8 的 `teacher_profile` 同款）。实现前先读 `app/models/knowledge.py` 与 `app/models/base.py`。

## 3. 硬约束（Codex 必须遵守）

1. **不改表 / 不建迁移**：3 张表已存在，仅在其上叠代码。
2. **数据范围落 SQL（知识库特化）**：见 §5，category 读者可见全部；document/chunk 按 `audience` + `building_scope` 过滤；写操作先 `_get_*` 做 403/404。
3. **PUT 用 `model_dump(exclude_unset=True)`** + NOT NULL 白名单（§2 每表列）；白名单内显式 null → 400，可空列正常清空。
4. **`create_by`/`update_by` 仅对 `kb_document` 置值**：CREATE `create_by=user.id, update_by=user.id`；PUT `update_by=user.id`；`kb_category` / `kb_chunk` **不写 `create_by`**。
5. **软删**：DELETE 置 `is_deleted=1`，列表默认过滤 `is_deleted=False`；不允许物理删除。
6. **`version` 不做乐观锁**：列存在但不是锁，PUT 更新为普通字符串字段，不校验版本、不返回 409。
7. **范式照抄**：scope 校验、`_get_*` 的 403/404、`add_api_route` 闭包（见 `app/api/v1/org.py` 的 `_routes` 写法）、NOT NULL 白名单，`app/services/{ticket,utility}.py` + `app/api/v1/{ticket,utility,org}.py`。
8. **不调用外部 embedding/向量服务**：reindex 只做本地文本切片 + 写 `kb_chunk`，`vector_id` 保持 `NULL`（留待 Phase 10）。

## 4. 权限（复用已有，仅改角色绑定）

`kb:read` / `kb:manage` 已在 `DEFAULT_PERMISSIONS`，**不要重复添加**。只需在 `app/scripts/seed_rbac.py` 调整角色绑定：

- `DORM_MANAGER_PERMISSIONS` 追加：`"kb:read"`, `"kb:manage"`（宿管可维护本楼栋 FAQ）
- `STUDENT_PERMISSIONS` 追加：`"kb:read"`
- `TEACHER_PERMISSIONS` 追加：`"kb:read"`

> 路由用码：`kb:read` 用于 list/detail/chunk 列表；`kb:manage` 用于 create/update/delete/reindex。不要复用 `msg:*` / `org:*` / `utility:*` 等。

## 5. 数据范围规则（核心，写进 service 层）

`ScopeContext(scope, user_id, class_id, college_id, building_ids)`。知识库按「读者角色 + 楼栋」过滤，而非 class/college。

**角色 token 推导**（用于 `audience` 匹配）：`scope==1`→`"student"`，`scope==3`→`"teacher"`（系统中 scope=1 多为学生、scope=3 多为教师；此为 Phase 9 简化近似，Phase 10 可细化）。

**文档/切片可见性（`_kb_doc_scope_where`）**：
- `scope>=4`（admin=5 / dorm_manager=4）：可见**全部**文档（管理者）。
- `scope==1`（学生）：`audience LIKE CONCAT('%','student','%')`，**忽略 `building_scope`**（学生无 building_ids 上下文）。
- `scope==3`（教师）：`audience LIKE CONCAT('%','teacher','%')`，**忽略 `building_scope`**。
- 仅当 `scope==4` 且 `building_ids` 非空时，额外叠加：`building_scope IS NULL OR JSON_OVERLAPS(building_scope, :building_ids)`（MySQL 9 支持 `JSON_OVERLAPS`；用 `func.json_overlaps`）。
- 切片随父文档可见性：列出某文档切片前，先按上规则确认父文档对当前用户可见，否则 403/404。

**分类可见性**：分类是纯目录、敏感度低，**所有 `kb:read` 持有者可见全部**分类（不做 audience 过滤）。

**写操作（kb:manage）**：当前仅 `scope>=4`（admin/dorm_manager）持有 `kb:manage`，写权限本身已限定范围。`_get_document(id, scope)` 仍做防御：`scope>=4` 可取任意文档，否则 404/403。

## 6. 接口（16 个）

前缀：`/api/v1/knowledge`（router 挂载见 §7）。`require_permissions` 用 `_u("kb:read")` / `_u("kb:manage")`。

| 实体 | 路由 | 方法 | 权限 |
|---|---|---|---|
| category | `/categories` 创建 / `/categories` 列表 / `/categories/{id}` 详情 / `/categories/{id}` 更新 / `/categories/{id}` 删除 | POST/GET/GET/PUT/DELETE | manage / read / read / manage / manage |
| document | `/documents` 创建 / `/documents` 列表 / `/documents/{id}` 详情 / `/documents/{id}` 更新 / `/documents/{id}` 删除 | POST/GET/GET/PUT/DELETE | manage / read / read / manage / manage |
| document | `/documents/{id}/reindex` 本地切片索引 | POST | manage |
| chunk | `/documents/{doc_id}/chunks` 创建 / `/documents/{doc_id}/chunks` 列表 / `/chunks/{id}` 详情 / `/chunks/{id}` 更新 / `/chunks/{id}` 删除 | POST/GET/GET/PUT/DELETE | manage / read / read / manage / manage |

- 列表支持分页（`page`/`page_size`）+ 过滤：
  - category：`?name=`（模糊）、`?code=`。
  - document：`?category_id=`、`?keyword=`（title/content 模糊）、`?audience=`、`?index_status=`。
  - chunk（列表）：按父文档可见性过滤后返回该文档全部切片。
- document CREATE：`KbDocument(**req.model_dump(), uploader_id=user.id, create_by=user.id, update_by=user.id)`（注意 `create_by` 是真实列）。
- document PUT：`obj.sqlalchemy_update(... exclude_unset ...)` 后 `obj.update_by = user.id`；白名单列显式 null → 400。
- category / chunk CREATE/PUT：**不写 `create_by`**（无该列）。
- 所有写操作返回更新后的 ORM（已 refresh）以保证 `create_by`/`update_by` 可读。

## 7. 交付文件

- 新增：`app/schemas/knowledge.py`、`app/services/knowledge.py`、`app/api/v1/knowledge.py`、`app/scripts/seed_kb.py`（可选但建议）。
- 修改：`app/api/v1/__init__.py`（import `knowledge_router` 并 `include_router`）、`app/scripts/seed_rbac.py`（§4 角色绑定）。
- **禁止改** `app/models/*`、不新建迁移。

## 8. 文档索引动作（reindex，纯本地切片）

`POST /documents/{id}/reindex`（要求 `kb:manage`，先 `_get_document(id, scope)` → 404/403）：

1. 若 `content` 为空/None → `400 "文档无正文内容，无法索引"`。
2. 切片算法（确定性、可单测）：
   - 按 `\n\n` 切段落，`paragraphs = [p for p in content.split("\n\n") if p.strip()]`。
   - `MAX=1000`。对每个段落：若 `len<=MAX` 直接成 1 片；否则先按 `\n` 再按长度滑动窗口（窗口 800、重叠 100）继续切，直到每段 ≤ MAX。
   - **章节标题启发式**：若某段落/行匹配标题（如以 `#`、数字+`章|节|、`、或纯大写短行开头），将其记为 `section_title`，此后切片沿用，直到出现新标题。
   - 全局 `chunk_index` 从 0 递增。
   - 每片：`chunk_index`、`content`、`char_count=len(text)`、`token_count=max(1, len(text)//2)`（**启发式**，Phase 10 用真实分词器替换）、`audience=doc.audience`、`section_title`（可空）、`status=1`、`vector_id=None`。
   - 防御：切片总数上限 500，超出截断（避免超长文本滥用）。
3. 事务内：软删该文档旧切片（`is_deleted=1`）→ 插入新切片 → 更新 `doc.index_status=2`（已索引）、`chunk_count=len(new_chunks)`、`last_index_time=now`、`index_error=None`。
4. 返回刷新后的文档（含新 `chunk_count`）。`vector_id` 保持 `NULL`（Phase 10 回填）。
5. `index_status` 取值约定：0 未 / 1 索引中（预留给未来异步）/ 2 已 / 3 失败；本阶段同步执行，直接置 0→2。

## 9. 种子脚本 `app/scripts/seed_kb.py`（可选，便于动态验收）

目标：写入样例知识，使动态验收能验证 audience/building 过滤与 reindex。

- 复用 `seed_admin.py` 的建用户/密码哈希逻辑。
- 写入（幂等 `get_or_create`）：
  - 分类：常见问题（code=`faq`）、宿舍须知（code=`dorm_guide`，building_scope=[1]）
  - 文档 2~3 篇：至少 1 篇 `audience="student,teacher"` 含多段落正文；1 篇 `audience="student"`；1 篇 `audience="teacher"` 且 `building_scope=[1]`。
  - 对每篇调一次本地切片（直接复用 §8 的切片函数，写入 `kb_chunk`，`index_status=2`，`chunk_count=N`）。
- 运行方式：`python -m app.scripts.seed_kb`。

## 10. 验收清单（主 agent 据此外部验收）

**静态**
- [ ] `py_compile` 4 文件全过
- [ ] import 冒烟：`app.api.v1.knowledge` / `app.services.knowledge` / `app.schemas.knowledge` / `app.scripts.seed_kb` 无错；`knowledge_router` 路由数 = 16
- [ ] grep `app/services/knowledge.py`：`kb_document` 写入 `create_by=user.id`；`kb_category` 与 `kb_chunk` **无** `create_by=`
- [ ] grep `seed_rbac.py`：`kb:read`/`kb:manage` 进 `DORM_MANAGER_PERMISSIONS`、`kb:read` 进 `STUDENT_PERMISSIONS`/`TEACHER_PERMISSIONS`，无重复添加进 `DEFAULT_PERMISSIONS`
- [ ] reindex 设置 `chunk_count>0` 且 `index_status=2`，`vector_id` 保持 `NULL`
- [ ] 删除走 `is_deleted=1`（无物理删）；`version` 列未用于 409

**动态**（需 `docker start redis` + `uvicorn` + 重跑 `seed_rbac` + 可选 `seed_kb`）
- [ ] 建分类/文档/切片成功；document 记录 `create_by` 为操作人 id
- [ ] `student01` 登录：GET `/documents` 仅见 `audience` 含 `student` 的；`teacher01` 仅见含 `teacher` 的
- [ ] `manager01` 登录：可见全部；`building_scope=[1]` 的文档在其 building_ids 命中时可见
- [ ] reindex：`content` 多段落 → 切片数 >0、`chunk_count` 同步、`index_status=2`
- [ ] PUT document 显式 `title=null` → 400；`content=null`（可空）→ 成功
- [ ] DELETE 后 `is_deleted=1`，列表不再出现
- [ ] 坏 id → 404；越权（student 改他人文档）→ 403

## 11. 参考文件
- `app/models/knowledge.py`（真实结构，不改）
- `app/models/base.py`（`SoftDeleteMixin.is_deleted`、`TimestampMixin`）
- `app/api/v1/org.py`（`_routes` + `add_api_route` 闭包范式）、`app/services/{ticket,utility}.py`（`_get_*` 403/404、`exclude_unset` + NOT NULL 白名单、scope 过滤）
- `app/services/rbac.py`（`resolve_data_scope` / `ScopeContext`）、`app/api/v1/deps.py`（`require_permissions` / `get_current_user`）
- `app/scripts/seed_rbac.py`（§4 角色绑定）、`app/scripts/seed_admin.py`（建用户/密码哈希）、`app/scripts/seed_org.py`（幂等写法参考）
