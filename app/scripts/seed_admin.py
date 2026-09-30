import asyncio

from sqlalchemy import select

from app.core.config import settings
from app.db.session import SessionLocal, engine
from app.models.system import SysUser
from app.services.auth import pwd_context


async def seed_admin() -> None:
    password = settings.SEED_ADMIN_PASSWORD
    reactivate = settings.SEED_ADMIN_REACTIVATE
    if password and (len(password) < 12 or len(password.encode("utf-8")) > 72):
        raise RuntimeError("SEED_ADMIN_PASSWORD 长度必须为 12 至 72 字节")
    async with SessionLocal() as db:
        stmt = select(SysUser).where(SysUser.username == "admin")
        user = (await db.execute(stmt)).scalar_one_or_none()
        if user:
            if (user.is_deleted or user.status != 1) and not reactivate:
                raise RuntimeError(
                    "admin 账号已删除或停用；确认恢复时请设置 SEED_ADMIN_REACTIVATE=1"
                )
            if reactivate:
                user.is_deleted = False
                user.status = 1
            if password:
                user.password_hash = pwd_context.hash(password)
                user.fail_count = 0
                user.locked_until = None
                result = "已更新管理员账号 admin 的密码"
            else:
                result = "管理员账号 admin 已存在，密码保持不变"
        else:
            if not password:
                raise RuntimeError("首次创建 admin 必须设置 SEED_ADMIN_PASSWORD")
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
