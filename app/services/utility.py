from calendar import monthrange
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP

from fastapi import HTTPException
from sqlalchemy import exists, false, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.numbering import make_serial_no
from app.models.dorm import DormRoom
from app.models.utility import UtilBill, UtilMeter, UtilPayment, UtilPrice, UtilReading
from app.services.rbac import ScopeContext

METER_NOT_NULL = {"room_id", "meter_type", "meter_no", "init_reading", "last_reading", "status"}
READING_NOT_NULL = {"meter_id", "room_id", "meter_type", "period", "reading_value", "usage_amount"}
BILL_NOT_NULL = {"bill_no", "room_id", "building_id", "period", "water_usage", "electric_usage", "water_fee", "electric_fee", "free_water", "free_electric", "total_fee", "late_fee", "payable_fee", "paid_fee", "pay_status", "bill_status"}
PAYMENT_NOT_NULL = {"bill_id", "pay_amount", "pay_channel"}
PRICE_NOT_NULL = {"price_type", "tier_no", "tier_start", "unit_price", "free_quota", "effective_date", "status"}
CENT = Decimal("0.01")


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def _util_scope_where(stmt, room_id_col, scope: ScopeContext):
    """按数据范围过滤水电域查询。

    已实现：scope 5 全校、4 楼栋、1 本人（限当前在住房间）。
    scope 2/3（本班 / 本院）在水电域没有房间级归属路径，保持恒假，
    也就是返回空列表而不是 403——前端应据此显示空态。

    注意 room_id_col 可能是不同表的列，必须按「表 + 列名」分派：
    UtilBill.building_id 与 UtilPayment.bill_id 都是「指向账单」的列，但
    UtilPayment.bill_id.class_ 是 UtilPayment 而不是 UtilBill，早先按 class_ 判断
    会把 bill_id 当成房间/楼栋集合去比，导致楼栋范围的缴费记录查成空。
    """
    col_key = getattr(room_id_col, "key", "") if room_id_col is not None else ""
    col_owner = getattr(room_id_col, "class_", None)

    if scope.scope == 5:
        return stmt

    if scope.scope == 1:
        if room_id_col is None:
            return stmt
        room_ids = scope.room_ids or []
        if not room_ids:
            return stmt.where(false())
        if col_owner is DormRoom:
            return stmt.where(room_id_col.in_(room_ids))
        if col_owner is UtilBill and col_key == "building_id":
            # 账单按房间归属，用 room_id 落到本人房间集合
            return stmt.where(UtilBill.room_id.in_(room_ids))
        if col_owner is UtilPayment and col_key == "bill_id":
            return stmt.where(exists(select(UtilBill.id).where(
                UtilBill.id == room_id_col,
                UtilBill.room_id.in_(room_ids),
                UtilBill.is_deleted.is_(False),
            )))
        return stmt.where(room_id_col.in_(room_ids))  # 表计 / 抄表的 room_id 列

    if scope.scope != 4:
        return stmt.where(false())

    building_ids = scope.building_ids or [-1]
    if room_id_col is None:
        return stmt
    if col_owner is DormRoom:
        return stmt.where(DormRoom.building_id.in_(building_ids))
    if col_owner is UtilBill and col_key == "building_id":
        return stmt.where(room_id_col.in_(building_ids))
    if col_owner is UtilPayment and col_key == "bill_id":
        return stmt.where(exists(select(UtilBill.id).where(
            UtilBill.id == room_id_col,
            UtilBill.building_id.in_(building_ids),
            UtilBill.is_deleted.is_(False),
        )))
    return stmt.where(exists(select(DormRoom.id).where(
        DormRoom.id == room_id_col,
        DormRoom.building_id.in_(building_ids),
        DormRoom.is_deleted.is_(False),
    )))


async def _get_scoped(db, model, entity_id, scope, scope_col, name):
    stmt = _util_scope_where(select(model), scope_col, scope).where(
        model.id == entity_id,
        model.is_deleted.is_(False),
    )
    entity = await db.scalar(stmt)
    if entity is None:
        if scope.scope < 5:
            existing = await db.scalar(select(model.id).where(
                model.id == entity_id,
                model.is_deleted.is_(False),
            ))
            if existing is not None:
                raise HTTPException(403, f"无权操作该{name}")
        raise HTTPException(404, f"{name}不存在")
    return entity


async def _get_room(db: AsyncSession, room_id: int, scope: ScopeContext) -> DormRoom:
    stmt = _util_scope_where(select(DormRoom), DormRoom.id, scope).where(
        DormRoom.id == room_id,
        DormRoom.is_deleted.is_(False),
    )
    room = await db.scalar(stmt)
    if room is None:
        if scope.scope < 5:
            existing = await db.scalar(select(DormRoom.id).where(
                DormRoom.id == room_id,
                DormRoom.is_deleted.is_(False),
            ))
            if existing is not None:
                raise HTTPException(403, "无权操作该房间")
        raise HTTPException(404, "房间不存在")
    return room


async def _get_meter(db, meter_id, scope):
    return await _get_scoped(db, UtilMeter, meter_id, scope, UtilMeter.room_id, "水电表")


async def _get_reading(db, reading_id, scope):
    return await _get_scoped(db, UtilReading, reading_id, scope, UtilReading.room_id, "抄表记录")


async def _get_bill(db, bill_id, scope):
    return await _get_scoped(db, UtilBill, bill_id, scope, UtilBill.building_id, "账单")


async def _get_payment(db, payment_id, scope):
    return await _get_scoped(db, UtilPayment, payment_id, scope, UtilPayment.bill_id, "缴费记录")


async def _get_price(db, price_id, scope):
    return await _get_scoped(db, UtilPrice, price_id, scope, None, "单价")


async def _ensure_price_access(db, scope):
    allowed = await db.scalar(_util_scope_where(select(literal(1)), None, scope))
    if allowed is None:
        raise HTTPException(403, "无权操作水电单价")


async def create_meter(db, req, scope):
    await _get_room(db, req.room_id, scope)
    meter = UtilMeter(**req.model_dump())
    db.add(meter)
    await db.commit()
    await db.refresh(meter)
    return meter


async def list_meters(db, scope, room_id=None, page=1, size=20):
    stmt = _util_scope_where(select(UtilMeter), UtilMeter.room_id, scope).where(UtilMeter.is_deleted.is_(False))
    if room_id is not None:
        stmt = stmt.where(UtilMeter.room_id == room_id)
    stmt = stmt.order_by(UtilMeter.id.desc()).limit(size).offset((page - 1) * size)
    return list((await db.scalars(stmt)).all())


async def get_meter(db, meter_id, scope):
    return await _get_meter(db, meter_id, scope)


async def update_meter(db, meter_id, req, scope):
    meter = await _get_meter(db, meter_id, scope)
    data = req.model_dump(exclude_unset=True)
    if "room_id" in data and data["room_id"] is not None:
        await _get_room(db, data["room_id"], scope)
    for key, value in data.items():
        if value is None and key in METER_NOT_NULL:
            raise HTTPException(400, f"字段 {key} 不能为空")
        setattr(meter, key, value)
    await db.commit()
    await db.refresh(meter)
    return meter


async def delete_meter(db, meter_id, scope):
    meter = await _get_meter(db, meter_id, scope)
    meter.is_deleted = True
    await db.commit()


async def create_reading(db, req, scope, user):
    meter = await _get_meter(db, req.meter_id, scope)
    reading_value = _money(req.reading_value)
    last_reading = _money(meter.last_reading)
    usage = Decimal("0.00") if reading_value < last_reading else _money(reading_value - last_reading)
    meter.last_reading = reading_value
    reading = UtilReading(
        meter_id=meter.id,
        room_id=meter.room_id,
        meter_type=meter.meter_type,
        period=req.period,
        reading_value=reading_value,
        usage_amount=usage,
        reader_id=user.id,
        remark=req.remark,
    )
    db.add(reading)
    await db.commit()
    await db.refresh(reading)
    return reading


async def list_readings(db, scope, meter_id=None, room_id=None, period=None, page=1, size=20):
    stmt = _util_scope_where(select(UtilReading), UtilReading.room_id, scope).where(UtilReading.is_deleted.is_(False))
    if meter_id is not None:
        stmt = stmt.where(UtilReading.meter_id == meter_id)
    if room_id is not None:
        stmt = stmt.where(UtilReading.room_id == room_id)
    if period is not None:
        stmt = stmt.where(UtilReading.period == period)
    stmt = stmt.order_by(UtilReading.id.desc()).limit(size).offset((page - 1) * size)
    return list((await db.scalars(stmt)).all())


async def get_reading(db, reading_id, scope):
    return await _get_reading(db, reading_id, scope)


async def delete_reading(db, reading_id, scope):
    reading = await _get_reading(db, reading_id, scope)
    reading.is_deleted = True
    await db.commit()


def _period_dates(period: str) -> tuple[date, date]:
    year, month = map(int, period.split("-"))
    first = date(year, month, 1)
    return first, date(year, month, monthrange(year, month)[1])


async def _active_prices(db, price_type: int, first: date, last: date) -> list[UtilPrice]:
    """取该类型在一个账期内生效的全部价目档位，按档序号升序。

    同一档位可能存在多条历史版本（生效日期不同），这里按 tier_no 只保留
    effective_date 最新的一条，避免重复计价。
    """
    rows = list((await db.scalars(
        select(UtilPrice).where(
            UtilPrice.price_type == price_type,
            UtilPrice.effective_date <= last,
            or_(UtilPrice.expire_date.is_(None), UtilPrice.expire_date >= first),
            UtilPrice.status == 1,
            UtilPrice.is_deleted.is_(False),
        ).order_by(UtilPrice.tier_no, UtilPrice.effective_date.desc(), UtilPrice.id.desc())
    )).all())
    picked: dict[int, UtilPrice] = {}
    for row in rows:
        picked.setdefault(int(row.tier_no or 1), row)
    return [picked[k] for k in sorted(picked)]


def _calc_tiered(amount: Decimal, prices: list[UtilPrice]) -> tuple[Decimal, Decimal]:
    """按阶梯累进计算（免费额度, 费用）。

    口径（与常见居民水电价一致）：
    - 免费额度取第一档的 free_quota，视为月度总免量，只扣一次；
    - 计费基数为「用量 - 免费额度」，再按各档 [tier_start, tier_end) 分段累加，
      tier_end 为空表示该档无上限（最后一档）；
    - 档位重叠不会重复计算（每段只用自身的区间宽度）；档位有缺口时缺口段视为不计费。
    未配置档位时退化为单一单价 = 第一档单价 × 用量 - 免费额度，与旧行为一致。
    """
    if not prices:
        return Decimal("0.00"), Decimal("0.00")

    quota = _money(prices[0].free_quota or 0)
    free = min(quota, amount)
    billable = max(Decimal("0.00"), amount - quota)

    fee = Decimal("0.00")
    for price in prices:
        start = Decimal(str(price.tier_start or 0))
        end = Decimal(str(price.tier_end)) if price.tier_end is not None else None
        if end is None:
            span = max(Decimal("0.00"), billable - start)
        else:
            span = max(Decimal("0.00"), min(billable, end) - start)
        if span:
            fee += span * Decimal(str(price.unit_price or 0))
    return free, _money(fee)


async def generate_bill(db, req, scope, user):
    room = await _get_room(db, req.room_id, scope)
    # 用房间行锁把「查重 + 插入」串行化：并发同房间出账时后到的事务会等待，
    # 等前者提交后再查重即可看到已存在的账单，返回 409 而不是插入重复账单。
    # 不依赖唯一索引，软删除的账单不会妨碍重新出账。
    await db.execute(
        select(DormRoom.id)
        .where(DormRoom.id == room.id, DormRoom.is_deleted.is_(False))
        .with_for_update()
    )
    duplicate_stmt = _util_scope_where(select(UtilBill.id), UtilBill.building_id, scope).where(
        UtilBill.room_id == room.id,
        UtilBill.period == req.period,
        UtilBill.is_deleted.is_(False),
    ).with_for_update()
    # 查重也走锁定读：MySQL 默认 REPEATABLE READ，普通 SELECT 读的是事务快照，
    # 拿不到「等锁期间别人刚提交的账单」，必须用加锁读才看得到最新已提交数据。
    if await db.scalar(duplicate_stmt) is not None:
        raise HTTPException(409, "该账期账单已存在")
    usage_rows = await db.execute(select(
        UtilReading.meter_type,
        func.coalesce(func.sum(UtilReading.usage_amount), 0),
    ).where(
        UtilReading.room_id == room.id,
        UtilReading.period == req.period,
        UtilReading.is_deleted.is_(False),
    ).group_by(UtilReading.meter_type))
    usage = {meter_type: _money(amount) for meter_type, amount in usage_rows}
    water_usage = usage.get(1, Decimal("0.00"))
    electric_usage = usage.get(2, Decimal("0.00"))
    first, last = _period_dates(req.period)
    water_prices = await _active_prices(db, 1, first, last)
    electric_prices = await _active_prices(db, 2, first, last)

    free_water, water_fee = _calc_tiered(water_usage, water_prices)
    free_electric, electric_fee = _calc_tiered(electric_usage, electric_prices)
    total_fee = _money(water_fee + electric_fee)
    bill = UtilBill(
        bill_no="",
        room_id=room.id,
        building_id=room.building_id,
        period=req.period,
        water_usage=water_usage,
        electric_usage=electric_usage,
        water_fee=water_fee,
        electric_fee=electric_fee,
        free_water=free_water,
        free_electric=free_electric,
        total_fee=total_fee,
        late_fee=Decimal("0.00"),
        payable_fee=total_fee,
        paid_fee=Decimal("0.00"),
        pay_status=0,
        bill_status=1,
        due_date=last + timedelta(days=15),
        create_by=user.id,
    )
    db.add(bill)
    await db.flush()
    # 账期形如 2026-10，编号用「U + 账期 + 主键」：账单号按账期归组，且不会撞号
    bill.bill_no = make_serial_no("U", bill.id, date_part=req.period.replace("-", ""))
    await db.commit()
    await db.refresh(bill)
    return bill


async def list_bills(db, scope, room_id=None, building_id=None, period=None, pay_status=None, page=1, size=20):
    stmt = _util_scope_where(select(UtilBill), UtilBill.building_id, scope).where(UtilBill.is_deleted.is_(False))
    if room_id is not None:
        stmt = stmt.where(UtilBill.room_id == room_id)
    if building_id is not None:
        stmt = stmt.where(UtilBill.building_id == building_id)
    if period is not None:
        stmt = stmt.where(UtilBill.period == period)
    if pay_status is not None:
        stmt = stmt.where(UtilBill.pay_status == pay_status)
    stmt = stmt.order_by(UtilBill.id.desc()).limit(size).offset((page - 1) * size)
    return list((await db.scalars(stmt)).all())


async def get_bill(db, bill_id, scope):
    return await _get_bill(db, bill_id, scope)


async def update_bill(db, bill_id, req, scope):
    bill = await _get_bill(db, bill_id, scope)
    data = req.model_dump(exclude_unset=True)
    for key, value in data.items():
        if value is None and key in BILL_NOT_NULL:
            raise HTTPException(400, f"字段 {key} 不能为空")
        setattr(bill, key, value)
    if "late_fee" in data and data["late_fee"] is not None:
        bill.payable_fee = _money(_money(bill.total_fee) + _money(bill.late_fee))
    await db.commit()
    await db.refresh(bill)
    return bill


async def delete_bill(db, bill_id, scope):
    bill = await _get_bill(db, bill_id, scope)
    bill.is_deleted = True
    await db.commit()


async def create_payment(db, req, scope, user):
    bill = await _get_bill(db, req.bill_id, scope)
    if bill.pay_status in (2, 3):
        raise HTTPException(400, "账单已结清/免缴")
    amount = _money(req.pay_amount)
    if amount <= 0:
        raise HTTPException(400, "缴费金额必须大于 0")
    bill.paid_fee = _money(_money(bill.paid_fee) + amount)
    if bill.paid_fee >= bill.payable_fee:
        bill.pay_status = 2
        bill.pay_time = datetime.now()
    else:
        bill.pay_status = 1
    payment = UtilPayment(
        bill_id=bill.id,
        pay_amount=amount,
        pay_channel=req.pay_channel,
        pay_method=req.pay_method,
        trade_no=req.trade_no,
        payer_id=user.id,
        operator_id=user.id,
        remark=req.remark,
    )
    db.add(payment)
    await db.commit()
    await db.refresh(payment)
    return payment


async def list_payments(db, scope, bill_id=None, page=1, size=20):
    stmt = _util_scope_where(select(UtilPayment), UtilPayment.bill_id, scope).where(UtilPayment.is_deleted.is_(False))
    if bill_id is not None:
        stmt = stmt.where(UtilPayment.bill_id == bill_id)
    stmt = stmt.order_by(UtilPayment.id.desc()).limit(size).offset((page - 1) * size)
    return list((await db.scalars(stmt)).all())


async def get_payment(db, payment_id, scope):
    return await _get_payment(db, payment_id, scope)


async def create_price(db, req, scope):
    await _ensure_price_access(db, scope)
    price = UtilPrice(**req.model_dump())
    db.add(price)
    await db.commit()
    await db.refresh(price)
    return price


async def list_prices(db, scope, price_type=None, page=1, size=20):
    stmt = _util_scope_where(select(UtilPrice), None, scope).where(UtilPrice.is_deleted.is_(False))
    if price_type is not None:
        stmt = stmt.where(UtilPrice.price_type == price_type)
    stmt = stmt.order_by(UtilPrice.id.desc()).limit(size).offset((page - 1) * size)
    return list((await db.scalars(stmt)).all())


async def get_price(db, price_id, scope):
    return await _get_price(db, price_id, scope)


async def update_price(db, price_id, req, scope):
    price = await _get_price(db, price_id, scope)
    data = req.model_dump(exclude_unset=True)
    for key, value in data.items():
        if value is None and key in PRICE_NOT_NULL:
            raise HTTPException(400, f"字段 {key} 不能为空")
        setattr(price, key, value)
    await db.commit()
    await db.refresh(price)
    return price


async def delete_price(db, price_id, scope):
    price = await _get_price(db, price_id, scope)
    price.is_deleted = True
    await db.commit()
