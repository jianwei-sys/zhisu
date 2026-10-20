from app.core.envelope import EnvelopeRoute
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import require_permissions
from app.db.session import get_db
from app.models.system import SysUser
from app.schemas.utility import (
    BillGenerate, BillOut, BillUpdate, MeterCreate, MeterOut, MeterUpdate,
    PaymentCreate, PaymentOut, PriceCreate, PriceOut, PriceUpdate,
    ReadingCreate, ReadingOut,
)
from app.services import utility as utility_svc
from app.services.rbac import resolve_data_scope

router = APIRouter(prefix="/utility", tags=["utility"], route_class=EnvelopeRoute)


def _user(permission: str):
    return Depends(require_permissions(permission))


@router.post("/meters", response_model=MeterOut)
async def create_meter(req: MeterCreate, user: SysUser = _user("utility:manage"), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    return await utility_svc.create_meter(db, req, scope)


@router.get("/meters", response_model=list[MeterOut])
async def list_meters(user: SysUser = _user("utility:read"), db: AsyncSession = Depends(get_db), room_id: int | None = Query(None, gt=0), page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100)):
    scope = await resolve_data_scope(user, db)
    return await utility_svc.list_meters(db, scope, room_id, page, size)


@router.get("/meters/{meter_id}", response_model=MeterOut)
async def get_meter(meter_id: int, user: SysUser = _user("utility:read"), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    return await utility_svc.get_meter(db, meter_id, scope)


@router.put("/meters/{meter_id}", response_model=MeterOut)
async def update_meter(meter_id: int, req: MeterUpdate, user: SysUser = _user("utility:manage"), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    return await utility_svc.update_meter(db, meter_id, req, scope)


@router.delete("/meters/{meter_id}")
async def delete_meter(meter_id: int, user: SysUser = _user("utility:manage"), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    await utility_svc.delete_meter(db, meter_id, scope)
    return {"msg": "ok"}


@router.post("/readings", response_model=ReadingOut)
async def create_reading(req: ReadingCreate, user: SysUser = _user("utility:manage"), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    return await utility_svc.create_reading(db, req, scope, user)


@router.get("/readings", response_model=list[ReadingOut])
async def list_readings(user: SysUser = _user("utility:read"), db: AsyncSession = Depends(get_db), meter_id: int | None = Query(None, gt=0), room_id: int | None = Query(None, gt=0), period: str | None = Query(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"), page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100)):
    scope = await resolve_data_scope(user, db)
    return await utility_svc.list_readings(db, scope, meter_id, room_id, period, page, size)


@router.get("/readings/{reading_id}", response_model=ReadingOut)
async def get_reading(reading_id: int, user: SysUser = _user("utility:read"), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    return await utility_svc.get_reading(db, reading_id, scope)


@router.delete("/readings/{reading_id}")
async def delete_reading(reading_id: int, user: SysUser = _user("utility:manage"), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    await utility_svc.delete_reading(db, reading_id, scope)
    return {"msg": "ok"}


@router.post("/bills/generate", response_model=BillOut)
async def generate_bill(req: BillGenerate, user: SysUser = _user("utility:manage"), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    return await utility_svc.generate_bill(db, req, scope, user)


@router.get("/bills", response_model=list[BillOut])
async def list_bills(user: SysUser = _user("utility:read"), db: AsyncSession = Depends(get_db), room_id: int | None = Query(None, gt=0), building_id: int | None = Query(None, gt=0), period: str | None = Query(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"), pay_status: int | None = Query(None, ge=0, le=3), page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100)):
    scope = await resolve_data_scope(user, db)
    return await utility_svc.list_bills(db, scope, room_id, building_id, period, pay_status, page, size)


@router.get("/bills/{bill_id}", response_model=BillOut)
async def get_bill(bill_id: int, user: SysUser = _user("utility:read"), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    return await utility_svc.get_bill(db, bill_id, scope)


@router.put("/bills/{bill_id}", response_model=BillOut)
async def update_bill(bill_id: int, req: BillUpdate, user: SysUser = _user("utility:manage"), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    return await utility_svc.update_bill(db, bill_id, req, scope)


@router.delete("/bills/{bill_id}")
async def delete_bill(bill_id: int, user: SysUser = _user("utility:manage"), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    await utility_svc.delete_bill(db, bill_id, scope)
    return {"msg": "ok"}


@router.post("/payments", response_model=PaymentOut)
async def create_payment(req: PaymentCreate, user: SysUser = _user("utility:manage"), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    return await utility_svc.create_payment(db, req, scope, user)


@router.get("/payments", response_model=list[PaymentOut])
async def list_payments(user: SysUser = _user("utility:read"), db: AsyncSession = Depends(get_db), bill_id: int | None = Query(None, gt=0), page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100)):
    scope = await resolve_data_scope(user, db)
    return await utility_svc.list_payments(db, scope, bill_id, page, size)


@router.get("/payments/{payment_id}", response_model=PaymentOut)
async def get_payment(payment_id: int, user: SysUser = _user("utility:read"), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    return await utility_svc.get_payment(db, payment_id, scope)


@router.post("/prices", response_model=PriceOut)
async def create_price(req: PriceCreate, user: SysUser = _user("utility:manage"), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    return await utility_svc.create_price(db, req, scope)


@router.get("/prices", response_model=list[PriceOut])
async def list_prices(user: SysUser = _user("utility:read"), db: AsyncSession = Depends(get_db), price_type: int | None = Query(None, ge=1, le=2), page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100)):
    scope = await resolve_data_scope(user, db)
    return await utility_svc.list_prices(db, scope, price_type, page, size)


@router.get("/prices/{price_id}", response_model=PriceOut)
async def get_price(price_id: int, user: SysUser = _user("utility:read"), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    return await utility_svc.get_price(db, price_id, scope)


@router.put("/prices/{price_id}", response_model=PriceOut)
async def update_price(price_id: int, req: PriceUpdate, user: SysUser = _user("utility:manage"), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    return await utility_svc.update_price(db, price_id, req, scope)


@router.delete("/prices/{price_id}")
async def delete_price(price_id: int, user: SysUser = _user("utility:manage"), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    await utility_svc.delete_price(db, price_id, scope)
    return {"msg": "ok"}
