"""演示用宿舍数据：创建一号楼(id=1)并绑定 manager01 为宿管负责人。

根因修复：rbac.resolve_data_scope 对 dorm_manager(scope=4) 用户，
若查不到任何楼栋(manager_id 指向他，或他有住宿分配)会退化成 scope=1，
导致 kb:manage 的 reindex 被 knowledge._ensure_manage_scope 拒掉(403)。
本脚本补一条绑定数据，使 resolve_data_scope 返回 scope=4，reindex 放行。

注：楼栋 id 固定为 1，是为了对齐 seed_kb 中“一号楼教师值班指引”
文档的 building_scope=[1]，保证宿管检索时能命中该文档。
"""
import asyncio

from sqlalchemy import select

from app.db.session import SessionLocal, engine
from app.models.dorm import DormBuilding
from app.models.system import SysUser


async def seed_dorm() -> None:
    async with SessionLocal() as db:
        manager = await db.scalar(
            select(SysUser).where(
                SysUser.username == "manager01", SysUser.is_deleted.is_(False)
            )
        )
        if manager is None:
            print("警告：manager01 不存在，请先运行 seed_org")
            return

        b = await db.scalar(select(DormBuilding).where(DormBuilding.id == 1))
        if b is None:
            b = DormBuilding(
                id=1,
                building_code="B1",
                building_name="一号楼",
                gender_type=0,
                floor_count=6,
                status=1,
                manager_id=manager.id,
                create_by=manager.id,
                update_by=manager.id,
            )
            db.add(b)
            print("已创建一号楼(id=1)")
        else:
            b.manager_id = manager.id
            b.is_deleted = False
            b.status = 1
            print(f"已更新一号楼(id={b.id}) 的宿管负责人")

        await db.commit()
        print(
            f"宿舍演示数据就绪：manager01(user_id={manager.id}) 现为一号楼宿管负责人"
        )


async def main() -> None:
    try:
        await seed_dorm()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
