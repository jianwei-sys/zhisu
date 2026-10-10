# Phase 7 消息/通知域规格（含 WebSocket 实时推送）

> 范式阶段已过（Phase 4 确立，5/6 照抄成功）。本规格只给**确定性约束 + 业务公式 + 精确范围规则 + 参考文件**，由 Codex 在框内实现，主 agent 负责验收。
> 业务表：`msg_thread` / `msg_reply`（沟通留言）、`notice`（公告）、`notification`（站内信）。附加：`/ws/notifications` 实时推送。

## 1. 关键事实（先读，避免返工）

- 4 张表**均无 `create_by` 列**（混用 `TimestampMixin` / `CreateMixin` / `SoftDeleteMixin`，见 `app/models/base.py`）。身份用各自字段：
  - `MsgThread` → `publisher_id` / `publisher_name`
  - `MsgReply` → `replier_id` / `replier_name` / `replier_role`
  - `Notice` → `publisher_id` / `publisher_name`
  - `Notification` → `user_id`（**收件人**；模型**无发件人字段**，不要发明 sender 列）
- 权限码 `msg:read` / `msg:send` **已存在于 `app/scripts/seed_rbac.py`（第 36–37 行）**，`DEFAULT_PERMISSIONS` 中**不得再添加** msg 项。仅需在 `DORM_MANAGER_PERMISSIONS` 集合**补充** `{"msg:read","msg:send"}`（当前未含，不会重复）。
- 鉴权：`decode_token(token)` 在 `app/services/auth.py:42`（返回 dict，`sub`=用户 id 字符串，`type`=="access"）；`get_current_user` 在 `app/api/v1/deps.py:16`；`require_permissions(*codes)` 同文件。
- 数据范围：`resolve_data_scope(user, db)` 在 `app/services/rbac.py:86`，返回 `ScopeContext(scope, user_id, class_id, college_id, building_ids)`；scope：1 本人 / 2 本班 / 3 本院 / 4 楼栋 / 5 全部。

## 2. 硬性约束（不可违反）

1. **不改表、不建迁移**：不动 `app/models/*`，不新建 alembic 版本。
2. **复用权限**：读接口用 `msg:read`；写/发/发布公告/回复/流转用 `msg:send`。仅改 `DORM_MANAGER_PERMISSIONS` 集合，不动 `DEFAULT_PERMISSIONS`。
3. **绝不写 `create_by`**：4 张表都没有该列。身份用 `publisher_*` / `replier_*` / `user_id`；无可填 sender 处就不填。
4. **数据范围落 SQL**：所有 list/detail 先套范围；写操作先 `_get_*`（scope<5 且越权 → 403，否则 404）。
5. **NOT NULL 白名单**：PUT 用 `model_dump(exclude_unset=True)`；对白名单内字段，**显式值为 `None` → 400**（可空列正常清空）。机制同 Phase 6 的 `BUILDING_NOT_NULL`/`ROOM_NOT_NULL` 字典做法。
6. **无 version 列**：消息表无乐观锁，不做 409（与 Phase 6 一致）。
7. **WebSocket 仅进程内**：`app/ws/manager.py` 用内存 `dict[user_id, set[WebSocket]]`，**不引入 Redis pub/sub**（dev 单 worker 假设）。仅通过 `?token=` 鉴权（§6）。

## 3. 各子域接口与业务流

### 3.1 Notification 站内信
列：id, user_id, event_type, title, content, biz_type, biz_id, channel, is_read(默认 False), read_time, create_time(CreateMixin)
- `POST /notifications`（msg:send）：body 含 `user_id`(收件人,必填)、event_type、title、content、biz_type、biz_id、channel。创建后调 `await manager.send_to_user(user_id, {...})` 推 WS（§6）。
- `GET /notifications`（msg:read）：scope<5 → 强制 `user_id == current_user.id`（只看自己）；scope5 → 全量。支持 `is_read`/`event_type` 过滤 + 分页。
- `GET /notifications/{id}`（msg:read）：scope<5 且 `notif.user_id != current_user.id` → 403；缺失 → 404。
- `POST /notifications/{id}/read`（msg:read）：仅 owner 或 scope5 可标；置 `is_read=True, read_time=now`。
- `POST /notifications/read-all`（msg:read）：把 `user_id=current_user.id`（scope<5）或全量（scope5）未读置已读。
- `DELETE /notifications/{id}`（msg:send）：scope<5 只能删自己的（否则 403）。
- `NOTIF_NOT_NULL = {user_id, event_type, title}`

### 3.2 Notice 公告
列：id, title, content, notice_type(1通知2公告3警示), target_role, target_building(JSON list), is_top, publish_status(1草稿2发布3下架), publisher_id, publisher_name, publish_time, expire_time, read_count, create_time, update_time, is_deleted
- `POST /notices`（msg:send）：publisher_id/name=current_user；publish_status 默认 1。
- `GET /notices`（msg:read）：默认只列 `publish_status=2`；scope4 → 额外过滤（见 §4）；scope5 → 可见全部含草稿。
- `GET /notices/{id}`（msg:read）：命中且 `publish_status==2` 时 `read_count += 1`（并发可容忍，不加锁）。
- `PUT /notices/{id}`（msg:send）。
- `POST /notices/{id}/publish`（msg:send）：1→2 置 `publish_time`；3→2 重新发布；非 1/3 → 400。
- `POST /notices/{id}/unpublish`（msg:send）：2→3；非 2 → 400。
- `DELETE /notices/{id}`（msg:send）。
- `NOTICE_NOT_NULL = {title, content, notice_type, publish_status}`

### 3.3 MsgThread 沟通留言 + MsgReply
Thread 列：id, thread_no, title, content, category, publisher_id, publisher_name, handler_id, status(1待处理2处理中3办结4关闭), is_urgent, is_public, last_reply_time, reply_count, close_time, create_time, update_time, is_deleted
Reply 列：id, thread_id, parent_id, content, replier_id, replier_name, replier_role, is_official, attachments(JSON), create_time, is_deleted
- `POST /threads`（msg:send）：publisher_id/name=current_user；`thread_no=f"T{int(time.time()*1000)}{randint(100,999)}"`；status=1。
- `GET /threads`（msg:read）：scope1(学生) → `publisher_id==current_user.id OR is_public==True`；scope3/4/5 → 全量（可按 category/status 过滤）。
- `GET /threads/{id}`（msg:read）：含 replies（软删过滤）。scope1 且非本人且非公开 → 403。
- `POST /threads/{id}/replies`（msg:read 即可，登录用户可回）：replier_id/name=current_user，replier_role=主角色；`thread.reply_count += 1, last_reply_time=now`；当 replier 角色 ∈ {admin,teacher,dorm_manager} 时 `is_official=True`。
- `POST /threads/{id}/process`（msg:send）：1→2 置 `handler_id=current_user.id`；非 1 → 400。
- `POST /threads/{id}/resolve`（msg:send）：2→3；非 2 → 400。
- `POST /threads/{id}/close`（msg:send）：非终态(3/4) → 4 置 `close_time`；终态 → 400。
- `DELETE /threads/{id}`（msg:send）：scope1 仅本人。
- `GET /threads/{id}/replies`（msg:read）。
- `THREAD_NOT_NULL = {thread_no, title, content, category, publisher_id, status}`；`REPLY_NOT_NULL = {thread_id, content, replier_id}`

## 4. 数据范围精确规则

- **Notification**：scope<5 强制 `user_id=current_user.id`（list/detail/mark-read/delete 全部套）；scope5 不附加。
- **Notice（scope4 楼栋管理员）**：已发布且（`target_building IS NULL` 或 `JSON_CONTAINS(target_building, CAST(:bid AS JSON))` 命中任一本人楼栋）。精确写法：
  ```python
  from sqlalchemy import or_, func, cast, JSON
  scope4_cond = or_(
      Notice.target_building.is_(None),
      *[func.json_contains(Notice.target_building, cast(str(bid), JSON)) for bid in scope.building_ids],
  )
  ```
  scope3（教师）→ 全量已发布（无楼栋维度）；scope1/2 → 仅已发布。
- **MsgThread**：scope1 → `publisher_id==current_user.id OR is_public==True`；scope≥3 → 全量。
- 写操作统一 `_get_thread/notification/notice(...)`：查无记录 → 404；scope<5 且记录归属越权 → 403（顺序：先查得再判归属）。

## 5. WebSocket 实时推送（硬约束）

- `app/ws/manager.py`：`class ConnectionManager`，方法 `connect(user_id, ws)` / `disconnect(user_id, ws)` / `send_to_user(user_id, payload: dict)`（json 序列化后 `await ws.send_text(...)`）。模块底部 `manager = ConnectionManager()` 单例。
- `app/api/v1/ws.py`：`@router.websocket("/ws/notifications")`：
  - 从 `websocket.query_params.get("token")` 取 token；`decode_token(token)`，校验 `payload.get("type")=="access"`，并用 `db.get(SysUser, int(payload["sub"]))` 确认用户存在（缺失/失效 → `await websocket.close(code=4401)`）。
  - `manager.connect(user_id, websocket)`；`try: while True: await websocket.receive_text()` 保活；`finally: manager.disconnect(user_id, websocket)`。
- `app/api/v1/__init__.py`：`from app.api.v1.ws import router as ws_router; api_router.include_router(ws_router)`（保持 `/api/v1` 前缀 → 路径 `/api/v1/ws/notifications`）。
- 推送时机：在 `create_notification`（§3.1）commit 后 `await manager.send_to_user(notif.user_id, {"type":"notification","id":notif.id,"title":notif.title,"content":notif.content})`。
- **范围限定**：本阶段仅单进程内存管理器，多 worker 需 Redis 补，不在本期。实现不得 import redis。

## 6. 参考文件（Codex 必读，先读完再写）

- `app/services/ticket.py` + `app/api/v1/ticket.py` + `app/schemas/ticket.py` —— 范式模板（scope 校验、`_get_*` 的 403/404、`add_api_route` 闭包、状态流转、`model_dump(exclude_unset=True)` + NOT NULL 白名单）。
- `app/services/utility.py` + `app/api/v1/utility.py` —— `_scope_where` 用 `scope.building_ids` 过滤、`exclude_unset`、无 version 不 409。
- `app/api/v1/deps.py`（`get_current_user` / `require_permissions`）、`app/services/rbac.py`（`resolve_data_scope` / `ScopeContext`）、`app/services/auth.py`（`decode_token`）。
- `app/models/message.py` —— 真实结构，**不改**。

## 7. 交付文件清单

新增：`app/schemas/message.py`、`app/services/message.py`、`app/api/v1/message.py`、`app/ws/manager.py`、`app/api/v1/ws.py`、`docs/phase7-message-spec.md`
修改：`app/api/v1/__init__.py`（include message_router + ws_router）、`app/scripts/seed_rbac.py`（DORM_MANAGER_PERMISSIONS 补 `msg:read`/`msg:send`）
禁止：改 `app/models/*`、新建迁移、向 `DEFAULT_PERMISSIONS` 加 msg 项。

## 8. 验收清单（主 agent 用）

**静态**：`py_compile` 5 个 .py 全过；导入冒烟 `import app.api.v1.message, app.api.v1.ws, app.services.message, app.schemas.message, app.ws.manager` 无错；grep 确认 4 张表服务层**无 `create_by=` 赋值**；seed 的 `DORM_MANAGER_PERMISSIONS` 已含 `msg:read`/`msg:send` 且不重复；路由数 = 通知(6) + 公告(7) + 留言(9) + WS(1)。
**动态**（起栈后）：建通知 → WS 收到推送；标记已读/全部已读；公告发布/下架 + `read_count` 自增；thread 发起→回复→处理→办结→关闭状态正确；scope 越权 403 / 缺失 404；NOT NULL 显式 null → 400（可空列清空 OK）；坏 id → 404；JSON_CONTAINS 楼栋过滤生效。
