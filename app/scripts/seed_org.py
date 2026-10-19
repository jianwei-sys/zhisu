import asyncio
from sqlalchemy import select
from app.db.session import SessionLocal, engine
from app.models.org import College, ClassInfo, StudentProfile, TeacherProfile
from app.models.system import SysUser, SysRole, SysUserRole
from app.services.auth import pwd_context

async def seed_org():
    async with SessionLocal() as db:
        def user_stmt(name): return select(SysUser).where(SysUser.username == name)
        users = {}
        for name, real, typ in (("student01","演示学生",1),("teacher01","演示教师",2),("manager01","演示宿管",2)):
            u = await db.scalar(user_stmt(name))
            if not u:
                u = SysUser(username=name, password_hash=pwd_context.hash("admin123"), real_name=real, user_type=typ, status=1)
                db.add(u); await db.flush()
            else: u.is_deleted=False; u.status=1
            users[name]=u
        colleges=[]
        for code,name in (("CS","计算机学院"),("FL","外国语学院")):
            c=await db.scalar(select(College).where(College.college_code==code))
            if not c: c=College(college_code=code,college_name=name,status=1); db.add(c); await db.flush()
            colleges.append(c)
        classes=[]
        for code,name,col in (("CS01","计算机一班",colleges[0]),("FL01","外语一班",colleges[1])):
            cl=await db.scalar(select(ClassInfo).where(ClassInfo.class_code==code))
            if not cl: cl=ClassInfo(college_id=col.id,class_code=code,class_name=name,status=1); db.add(cl); await db.flush()
            classes.append(cl)
        s=await db.scalar(select(StudentProfile).where(StudentProfile.user_id==users["student01"].id))
        if not s: db.add(StudentProfile(user_id=users["student01"].id,student_no="S2026001",college_id=colleges[0].id,class_id=classes[0].id,dorm_status=0,create_by=users["student01"].id,update_by=users["student01"].id))
        for name,no in (("teacher01","T2026001"),("manager01","T2026002")):
            t=await db.scalar(select(TeacherProfile).where(TeacherProfile.user_id==users[name].id))
            if not t: db.add(TeacherProfile(user_id=users[name].id,teacher_no=no,college_id=colleges[0].id,manage_buildings=[1]))
        roles={r.role_code:r for r in (await db.scalars(select(SysRole).where(SysRole.role_code.in_(["student","teacher","dorm_manager"])))).all()}
        for name, role in (("student01","student"),("teacher01","teacher"),("manager01","dorm_manager")):
            if role in roles and not await db.scalar(select(SysUserRole).where(SysUserRole.user_id==users[name].id, SysUserRole.role_id==roles[role].id)): db.add(SysUserRole(user_id=users[name].id,role_id=roles[role].id))
        await db.commit()
        print("组织示例数据初始化完成")
async def main():
    try: await seed_org()
    finally: await engine.dispose()
if __name__ == "__main__": asyncio.run(main())
