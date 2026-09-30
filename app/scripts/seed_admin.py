import asyncio
import os

from sqlalchemy import select

from app.db.session import SessionLocal, engine
from app.models.system import SysUser
from app.services.auth import pwd_context


async def seed_admin() -> None:
    password = os.getenv("SEED_ADMIN_PASSWORD", "admin123")
    async with SessionLocal() as db:
        stmt = select(SysUser).where(
            SysUser.username == "admin",
            SysUser.is_deleted.is_(False),
        )
        user = (await db.execute(stmt)).scalar_one_or_none()
        if user:
            user.password_hash = pwd_context.hash(password)
            user.fail_count = 0
            user.locked_until = None
            result = "已更新管理员账号 admin"
        else:
            db.add(
                SysUser(
                    username="admin",
                    password_hash=pwd_context.hash(password),
                    user_type=3,
                    status=1,
                    real_name="超级管理员",
                )
            )
            result = "已创建管理员账号 admin"
        await db.commit()
        print(result)


async def main() -> None:
    try:
        await seed_admin()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
