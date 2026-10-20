import json

from fastapi import HTTPException
from sqlalchemy import cast, func, JSON, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.org import College, ClassInfo, StudentProfile, TeacherProfile
from app.services.rbac import ScopeContext

NOT_NULL = {
    College: {"college_code", "college_name", "status"},
    ClassInfo: {"college_id", "class_code", "class_name", "status"},
    StudentProfile: {"user_id", "student_no", "dorm_status"},
    TeacherProfile: {"user_id", "teacher_no"},
}

def _scope_where(stmt, model, scope):
    if scope.scope == 5: return stmt
    if model is College:
        return stmt.where(or_(College.id == scope.college_id, College.leader_id == scope.user_id)) if scope.scope == 3 and scope.college_id else stmt.where(False)
    if model is ClassInfo:
        if scope.scope == 3: return stmt.where(ClassInfo.college_id == scope.college_id)
        if scope.scope == 2: return stmt.where(or_(ClassInfo.college_id == scope.college_id, ClassInfo.advisor_id == scope.user_id))
        return stmt.where(False)
    if model is StudentProfile:
        if scope.scope in (3, 4): return stmt.where(StudentProfile.college_id == scope.college_id)
        if scope.scope == 2: return stmt.where(StudentProfile.class_id == scope.class_id)
        if scope.scope == 1: return stmt.where(StudentProfile.user_id == scope.user_id)
        return stmt.where(False)
    if model is TeacherProfile:
        if scope.scope == 3: return stmt.where(TeacherProfile.college_id == scope.college_id)
        if scope.scope == 1: return stmt.where(TeacherProfile.user_id == scope.user_id)
        if scope.scope == 4:
            ids = scope.building_ids or [-1]
            return stmt.where(or_(TeacherProfile.college_id == scope.college_id, func.json_overlaps(TeacherProfile.manage_buildings, cast(literal(json.dumps(ids)), JSON))))
        return stmt.where(False)
    return stmt

async def _get(db, model, obj_id, scope):
    stmt = _scope_where(select(model), model, scope).where(model.id == obj_id, model.is_deleted.is_(False))
    obj = await db.scalar(stmt)
    if obj is None:
        any_obj = await db.scalar(select(model.id).where(model.id == obj_id, model.is_deleted.is_(False)))
        if any_obj is not None and scope.scope < 5: raise HTTPException(403, "无权操作该记录")
        raise HTTPException(404, "记录不存在")
    return obj

async def list_items(db, model, scope, page=1, size=20, filters=None):
    stmt = _scope_where(select(model), model, scope).where(model.is_deleted.is_(False))
    for col, val, mode in (filters or []):
        if val is not None: stmt = stmt.where(col.ilike(f"%{val}%") if mode == "like" else col == val)
    return list((await db.scalars(stmt.order_by(model.id.desc()).limit(size).offset((page-1)*size))).all())

async def create_item(db, model, data, scope, user):
    if scope.scope < 5:
        if model is College and scope.scope != 3: raise HTTPException(403, "无权创建院系")
        if model is ClassInfo:
            if scope.scope not in (2, 3): raise HTTPException(403, "无权创建班级")
            ok = await db.scalar(_scope_where(select(College), College, scope).where(College.id == data.get("college_id")).limit(1))
            if ok is None: raise HTTPException(403, "无权操作该院系")
        if model in (StudentProfile, TeacherProfile):
            if model is StudentProfile and scope.scope == 1 and data.get("user_id") != scope.user_id: raise HTTPException(403, "无权创建学生档案")
            if scope.scope not in (1,2,3,4): raise HTTPException(403, "无权创建档案")
            if data.get("college_id") is not None:
                ok = await db.scalar(_scope_where(select(College), College, scope).where(College.id == data["college_id"]).limit(1))
                if ok is None and scope.scope != 1: raise HTTPException(403, "无权操作该院系")
    obj = model(**data)
    if model is StudentProfile: obj.create_by = user.id; obj.update_by = user.id
    db.add(obj); await db.commit(); await db.refresh(obj); return obj
async def update_item(db, model, obj_id, req, scope, user):
    obj = await _get(db, model, obj_id, scope); data = req.model_dump(exclude_unset=True)
    for k,v in data.items():
        if v is None and k in NOT_NULL[model]: raise HTTPException(400, f"字段 {k} 不能为空")
        setattr(obj, k, v)
    if model is StudentProfile: obj.update_by = user.id
    await db.commit(); await db.refresh(obj); return obj
async def delete_item(db, model, obj_id, scope):
    obj = await _get(db, model, obj_id, scope); obj.is_deleted = True; await db.commit()

def get_college(db,id,scope): return _get(db,College,id,scope)
def get_class(db,id,scope): return _get(db,ClassInfo,id,scope)
def get_student(db,id,scope): return _get(db,StudentProfile,id,scope)
def get_teacher(db,id,scope): return _get(db,TeacherProfile,id,scope)
