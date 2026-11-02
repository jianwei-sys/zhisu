# 学生端支持：三处后端修复（2026-11-02）

前端提出学生端有三处阻塞，已全部修复并验证。涉及 `utility`、`dorm`、`ticket` 三个域与 `seed_rbac` 脚本。

## 1. 账单 / 缴费：补 scope=1（本人）数据范围

**问题**：`_util_scope_where` 只实现了 scope 4（楼栋）与 5（全校），其余一律 `where(false())`，学生查 `/utility/bills` 永远返回空数组，也不报 403，前端无法区分「没账单」和「被过滤」。

**改动**：

- `ScopeContext` 新增 `room_ids` 字段；`resolve_data_scope` 在 scope=1 时查 `dorm_assignment`（`status=1`）填当前在住房间。
- `_util_scope_where` 新增 scope=1 分支：账单按 `UtilBill.room_id ∈ room_ids`、表计与抄表按 `room_id` 列、缴费按 `exists(bill.room_id ∈ room_ids)`；无在住记录时仍返回空。
- 顺手修掉一个隐藏 bug：原来按 `room_id_col.class_ is UtilBill` 分派，而 `UtilPayment.bill_id.class_` 同样是 `UtilBill`，导致楼栋范围的缴费查询拿 `bill_id` 去比 `building_id`，结果恒空。改为按列的 `key` 分派。
- scope 2/3（本班 / 本院）在水电域没有房间级归属路径，**保持返回空列表**，这是设计行为而非权限错误。

**验证**（临时库，学生 1 条在住记录 + 1 张 140 元账单）：

```
学生范围: scope=1 room_ids=[1]
学生账单列表: 1 条 -> ['U202610000001']
学生查单张账单: U202610000001 应付 140.00
学生缴费记录: 0 条
```

## 2. 宿舍：房间号可解析 + `/dorm/assignments/me` 直接带名称

**问题**：`list_rooms` 对 scope<5 直接返回 `[]`，`get_room` 又把 `building_ids` 当门槛，而 scope=1 的 `ScopeContext` 没有 `building_ids`，两个入口都拿不到房间，学生端只能显示「#1 房间」。

**改动**（前端给的 A、B 两案都做了，互相兼容）：

- 方案 A：`get_my_assignment` 回填 `building_name` / `room_no` / `bed_no`，`DormAssignmentOut` 增加这三个可选字段，一次请求即可显示「1号楼 101 1号床」。
- 方案 B：`list_rooms` 在 scope=1 时只返回 `room_ids` 里的房间；`get_room` 在 scope=1 时只放行自己在住的房间。**不会放开整栋楼**。

**验证**：

```
学生房间列表: 1 条 -> ['101']
学生查自己房间: 101 ok
学生查别人房间: 被拦截 -> 403 无权访问该房间
我的宿舍: 1号楼 101 1 | check_in: 2026-09-01
```

## 3. 学生权限与 `ticket:create`

**问题**：`STUDENT_PERMISSIONS` 只有 `student:read/write` 与 `kb:read`，学生端要用的接口全 403；而 `POST /tickets` 原本挂在 `ticket:manage` 上，等于让「能提交报修」的人同时具备审批、派单、删除的能力。

**改动**：

- 新增权限码 `ticket:create`（提交报修），`POST /tickets` 改用它。
- `POST /tickets/{id}/cancel` 也改用 `ticket:create`，并在 `transition()` 里补归属校验：没有 `ticket:manage` 的人只能撤销本人提交的工单，否则 403。
- `STUDENT_PERMISSIONS` 补齐 7 条：`ticket:create`、`ticket:read`、`msg:read`、`msg:send`、`utility:read`、`dorm:building:read`、`dorm:room:read`。
- `TEACHER_PERMISSIONS` 增加 `ticket:create/read`、`msg:read/send`；`DORM_MANAGER_PERMISSIONS` 增加 `ticket:create`。

**验证**（临时库连跑两次 `seed_rbac`）：

```
第 1 次：新增角色 4 个，新增权限 28 个，管理员权限 28 个
第 2 次：新增角色 0 个，新增权限 0 个   ← 幂等
student       10 条: dorm:building:read,dorm:room:read,kb:read,msg:read,msg:send,
                     student:read,student:write,ticket:create,ticket:read,utility:read
学生端必需权限缺失 = 无
```

## 上线步骤

代码改动需要一次种子重跑才能落到库里（脚本幂等，只增不删）：

```powershell
cd C:\Users\Administrator\Desktop\zhisu-client-core
.\venv\Scripts\python.exe -m app.scripts.seed_rbac
```

跑完学生需要**重新登录**（权限快照 `perms_hash` 会失效旧 token）。

## 影响到的外部契约

- `POST /tickets`、`POST /tickets/{id}/cancel` 的权限码由 `ticket:manage` 变为 `ticket:create`。若某个角色只给了 `ticket:manage` 而没给 `ticket:create`，它仍能审批/派单/完工，但不能再提交或撤销报修——这是有意收紧。
- `GET /dorm/assignments/me` 响应新增 `building_name` / `room_no` / `bed_no`，纯增量，不影响既有调用方。
- `GET /utility/bills`、`/utility/payments`、`/dorm/rooms` 在学生身份下从「恒空」变为「返回本人范围数据」。
