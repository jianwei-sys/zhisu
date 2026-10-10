# Phase 6 水电/费用域 规格（Utility）

> 状态：待 Codex 实现，主 agent 验收。
> 范式来源：`docs/phase4-dorm-crud-spec.md` + `docs/phase5-repair-spec.md`。
> 模板代码（实现时逐项对照）：`app/services/dorm.py`、`app/services/ticket.py`、`app/api/v1/dorm.py`、`app/api/v1/ticket.py`、`app/schemas/dorm.py`/`ticket.py`。
> 真实表结构：**必读** `app/models/utility.py`（5 张表，字段以该文件为准）。

---

## 1. 目标（一句话）
确立「水电/费用」业务域的 **CRUD + 抄表用量计算 + 账单生成 + 缴费对账**，把 Phase 3 的 `require_permissions` / `resolve_data_scope` 落到 `util_*` 表。这是第三个业务域，验证「样板可复制 + 跨表业务流」。

## 2. 范围（本阶段做这些，不做那些）
**做**：`util_meter`(水电表) / `util_reading`(抄表) / `util_bill`(账单) / `util_payment`(缴费) / `util_price`(单价) 的 CRUD + 三个业务流（抄表录入、账单生成、缴费）。
**不做**：退费、滞纳金自动计算、与第三方支付网关对接、批量导入、水电预警规则引擎。

## 3. 硬性约束（违反即打回）
1. **不改表 / 不新建迁移**：`app/models/utility.py` 直接复用，不增删列、不加唯一约束（账单去重用业务判断，见 §5.2）。
2. **复用现有能力**：`require_permissions`、`resolve_data_scope`、`ScopeContext`、dorm/ticket 的 `_scope_where` / `_get_*` 写法。不要重写权限/范围逻辑。
3. **数据范围必须落到 SQL**（同 ticket）：只有 **scope 4（宿管，按楼栋）与 scope 5（admin，全部）** 拥有水电权限；scope 1/2/3 在 helper 中返回「无行」过滤（见 §6）。
4. **PUT 用 `model_dump(exclude_unset=True)`**（非 `exclude_none`），NOT NULL 白名单拦截显式 null → 400（同 ticket §6.3）。
5. **`util_bill` 有 `create_by` 列**（与 ticket 不同！）→ 账单创建时 `create_by = 当前用户.id`；`util_reading`/`util_payment` 也显式置 `create_by = 当前用户.id`（不依赖 mixin 自动填充）。
6. **utility 表无 `version` 列**（与 ticket 不同）→ 不做乐观锁 409。

## 4. 权限码（新增，必须写进 seed_rbac）
本域权限码尚不存在，需在 `seed_rbac.py` 新增（这是合理的新增，不同于 Phase 5 的"复用"）：
- `DEFAULT_PERMISSIONS` 元组追加：
  ```python
  ("utility:read", "查看水电数据", "utility"),
  ("utility:manage", "管理水电表/抄表/账单/缴费/单价", "utility"),
  ```
- `DORM_MANAGER_PERMISSIONS` 集合追加：`"utility:read", "utility:manage"`。
> 路由权限：所有读接口用 `utility:read`，所有写/业务流接口用 `utility:manage`。admin 经 `{"*"}` 短路自动放行。

## 5. 接口清单 + 业务流要点

### 5.1 水电表 util_meter（前缀子路由 `/meters`）
| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| POST | `/utility/meters` | manage | 建表（room_id, meter_type 1水/2电, meter_no, init_reading, last_reading, status, install_time?）|
| GET | `/utility/meters` | read | 列表（分页 + 楼栋范围 + room_id 可选过滤）|
| GET | `/utility/meters/{id}` | read | 详情（范围校验）|
| PUT | `/utility/meters/{id}` | manage | 改字段（NOT NULL 白名单）|
| DELETE | `/utility/meters/{id}` | manage | 软删（范围校验）|

### 5.2 抄表 util_reading（子路由 `/readings`）
| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| POST | `/utility/readings` | manage | **抄表录入**：见下「流 A」|
| GET | `/utility/readings` | read | 列表（分页 + 楼栋范围 + meter_id/room_id/period 过滤）|
| GET | `/utility/readings/{id}` | read | 详情 |
| DELETE | `/utility/readings/{id}` | manage | 软删（范围校验；仅未计入账单的可删，简化：直接软删）|

**流 A — 抄表录入（create reading）：**
```
meter = _get_meter(reading.meter_id, scope)        # 存在+范围校验；坏 id→404，越权→403
usage = 0.0 if reading_value < meter.last_reading else round(reading_value - meter.last_reading, 2)
meter.last_reading = reading_value                 # 同事务回写表底
reading = UtilReading(meter_id, room_id=meter.room_id, meter_type=meter.meter_type,
                      period=reading.period, reading_value, usage_amount=usage,
                      reader_id=operator.id, remark=...)
commit
```
> `period` 必填，格式 `YYYY-MM`；`reading_value` 必填；`meter_type`/`room_id` 从 meter 带出，不收客户端值。

### 5.3 账单 util_bill（子路由 `/bills`，含生成）
| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| POST | `/utility/bills/generate` | manage | **账单生成**：见下「流 B」（body: room_id, period）|
| GET | `/utility/bills` | read | 列表（分页 + 楼栋范围 + room_id/building_id/period/pay_status 过滤）|
| GET | `/utility/bills/{id}` | read | 详情 |
| PUT | `/utility/bills/{id}` | manage | 仅允许改 `due_date`/`remark`/`late_fee`（NOT NULL 白名单，其余字段锁死）|
| DELETE | `/utility/bills/{id}` | manage | 软删（范围校验）|

**流 B — 账单生成（POST /bills/generate {room_id, period}）：**
```
if exists UtilBill(room_id, period, is_deleted=False): raise 409 "该账期账单已存在"
room = _get DormRoom(room_id)                       # 校验房间存在 → 取 building_id
water_usage   = Σ UtilReading.usage_amount WHERE room_id & meter_type=1 & period & not deleted
electric_usage = Σ ... meter_type=2 ...
wp = 生效中 price_type=1 (effective_date<=账期月末 & (expire_date 空 or >=账期月初) & status=1)，取 tier_no 最小一条
ep = 生效中 price_type=2 同上
free_water = min(wp.free_quota or 0, water_usage) if wp else 0
free_electric = min(ep.free_quota or 0, electric_usage) if ep else 0
water_fee   = round(max(0, water_usage   - (wp.free_quota or 0)) * (wp.unit_price or 0), 2) if wp else 0
electric_fee = round(max(0, electric_usage - (ep.free_quota or 0)) * (ep.unit_price or 0), 2) if ep else 0
total_fee = round(water_fee + electric_fee, 2)
late_fee = 0.0
payable_fee = total_fee
paid_fee = 0.0
pay_status = 0
bill_status = 1
due_date = 账期月末 + 15 天
bill_no = f"U{datetime.now():%Y%m%d%H%M%S}{randint(100,999)}"
bill = UtilBill(..., create_by=operator.id); commit
```

### 5.4 缴费 util_payment（子路由 `/payments`）
| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| POST | `/utility/payments` | manage | **缴费对账**：见下「流 C」（body: bill_id, pay_amount, pay_channel, pay_method?, trade_no?）|
| GET | `/utility/payments` | read | 列表（分页 + 楼栋范围 + bill_id 过滤）|
| GET | `/utility/payments/{id}` | read | 详情 |

**流 C — 缴费（create payment）：**
```
bill = _get_bill(payment.bill_id, scope)           # 存在+范围校验
if bill.pay_status in (2, 3): raise 400 "账单已结清/免缴"
if payment.pay_amount <= 0: raise 400 "缴费金额必须大于 0"
bill.paid_fee = round(bill.paid_fee + payment.pay_amount, 2)
if bill.paid_fee >= bill.payable_fee: bill.pay_status = 2; bill.pay_time = now
elif bill.paid_fee > 0: bill.pay_status = 1
pay = UtilPayment(bill_id, pay_amount, pay_channel, payer_id=operator.id,
                  operator_id=operator.id, pay_method, trade_no, remark); commit
```
> `pay_status` 语义：0未缴 / 1部分 / 2已清 / 3免（3 仅允许在 PUT 账单时手动置，缴费流不置 3）。

### 5.5 单价 util_price（子路由 `/prices`）
| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| POST | `/utility/prices` | manage | 建价目（price_type 1水/2电, tier_no, tier_start, unit_price, free_quota, effective_date, expire_date?）|
| GET | `/utility/prices` | read | 列表（分页 + price_type 过滤）|
| GET | `/utility/prices/{id}` | read | 详情 |
| PUT | `/utility/prices/{id}` | manage | 改字段（NOT NULL 白名单）|
| DELETE | `/utility/prices/{id}` | manage | 软删 |

## 6. 数据范围 helper（精确规则，抄 dorm/ticket 的 `_scope_where`）
定义 `app/services/utility.py` 内 `_util_scope_where(stmt, room_id_col, scope)`，所有 list/detail/写前校验都先调它：
- **scope 5** → 原样返回（无过滤）。
- **scope 4** → 按楼栋：
  - 表自带 `building_id`（util_bill）→ `stmt.where(building_id.in_(scope.building_ids or [-1]))`；
  - 表只有 `room_id`（meter/reading）→ `stmt.where(exists(select(DormRoom.id).where(DormRoom.id == room_id_col, DormRoom.building_id.in_(scope.building_ids or [-1]), DormRoom.is_deleted.is_(False))))`；
  - 表只有 `bill_id`（payment）→ `stmt.where(exists(select(UtilBill.id).where(UtilBill.id == UtilPayment.bill_id, UtilBill.building_id.in_(scope.building_ids or [-1]))))`。
- **scope ∈ {1,2,3}** → `stmt.where(false())`（非楼栋管理者，无行可见/可写）。

写操作（create reading/bill/payment、put、delete）额外走 `_get_<entity>(id, scope)`：scoped 查询无结果且 `scope<5` 且 unscoped 存在 → **403**；否则 → **404**（与 ticket `_get` 完全一致）。

## 7. NOT NULL 白名单（每实体一套，从 `utility.py` 的 `nullable=False` 列推导，减去 server_default 列 read_time/generate_time/pay_time 与自动列）
- `METER_NOT_NULL = {room_id, meter_type, meter_no, init_reading, last_reading, status}`
- `READING_NOT_NULL = {meter_id, room_id, meter_type, period, reading_value, usage_amount}`
- `BILL_NOT_NULL = {bill_no, room_id, building_id, period, water_usage, electric_usage, water_fee, electric_fee, free_water, free_electric, total_fee, late_fee, payable_fee, paid_fee, pay_status, bill_status}`
- `PAYMENT_NOT_NULL = {bill_id, pay_amount, pay_channel}`
- `PRICE_NOT_NULL = {price_type, tier_no, tier_start, unit_price, free_quota, effective_date, status}`
PUT 用 `model_dump(exclude_unset=True)`；任一 key 为 `None` 且 key∈对应白名单 → **400「字段 X 不能为空」**；落在可空列 → 正常清空/写入。

## 8. 验收清单（主 agent 静态+动态验收）
- [ ] 无 token → 401；无 `utility:*` 权限 → 403
- [ ] admin(scope5)：五实体全 CRUD + 三个业务流走通
- [ ] dorm_manager(scope4)：只能看/操作其楼栋（building_id）下的 meter/reading/bill/payment；越权 → 403
- [ ] 抄表录入自动算 `usage_amount` 并回写 `meter.last_reading`
- [ ] 账单生成：聚合读数→套价→算费正确；同 room+period 重复生成 → 409
- [ ] 缴费：paid_fee 累加、pay_status 按阈值变 1/2、付清置 pay_time；已清/免缴再缴 → 400；金额≤0 → 400
- [ ] PUT 显式 null 落 NOT NULL 列 → 400；落可空列 → 正常
- [ ] 坏 id / 坏 room_id / 坏 meter_id / 坏 bill_id → 404
- [ ] `/docs` 可见全部路由；`py_compile` 全过
- [ ] `seed_rbac.py` 已加 `utility:read`/`utility:manage` 到 DEFAULT_PERMISSIONS 与 DORM_MANAGER_PERMISSIONS

## 9. 交付文件
**新增**：`app/schemas/utility.py`、`app/services/utility.py`、`app/api/v1/utility.py`、`docs/phase6-utility-spec.md`
**修改**：`app/api/v1/__init__.py`（include utility_router）、`app/scripts/seed_rbac.py`（加 §4 两项权限）
**不改**：`app/models/*`

## 10. 提交
```bash
git add app/schemas/utility.py app/services/utility.py app/api/v1/utility.py app/api/v1/__init__.py app/scripts/seed_rbac.py docs/phase6-utility-spec.md
git commit -m "feat: Phase6 水电/费用域 CRUD 与抄表/账单/缴费业务流"
```
