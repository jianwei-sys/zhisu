from app.core.envelope import EnvelopeRoute
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.v1.deps import require_permissions
from app.db.session import get_db
from app.models.system import SysUser
from app.models.org import College, ClassInfo, StudentProfile, TeacherProfile
from app.schemas.org import *
from app.services import org as svc
from app.services.rbac import resolve_data_scope
router = APIRouter(tags=["org"], route_class=EnvelopeRoute)
def _u(p): return Depends(require_permissions(p))
def _routes(path, model, create_schema, update_schema, out_schema, perm, filters=None):
    async def create(req: create_schema, user: SysUser = _u(perm+":write"), db: AsyncSession = Depends(get_db)):
        return await svc.create_item(db, model, req.model_dump(), await resolve_data_scope(user, db), user)
    async def listing(user: SysUser = _u(perm+":read"), db: AsyncSession = Depends(get_db), page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100), college_id: int|None = None, class_id: int|None = None, student_no: str|None = None, college_name: str|None = None, teacher_no: str|None = None):
        vals = {"college_id":college_id,"class_id":class_id,"student_no":student_no,"college_name":college_name,"teacher_no":teacher_no}
        f=[(c, vals[n], m) for c,n,m in (filters or [])]
        return await svc.list_items(db, model, await resolve_data_scope(user, db), page, size, f)
    async def detail(obj_id: int, user: SysUser = _u(perm+":read"), db: AsyncSession = Depends(get_db)): return await svc._get(db, model, obj_id, await resolve_data_scope(user, db))
    async def update(obj_id: int, req: update_schema, user: SysUser = _u(perm+":write"), db: AsyncSession = Depends(get_db)): return await svc.update_item(db, model, obj_id, req, await resolve_data_scope(user, db), user)
    async def delete(obj_id: int, user: SysUser = _u(perm+":write"), db: AsyncSession = Depends(get_db)): await svc.delete_item(db, model, obj_id, await resolve_data_scope(user, db)); return {"msg":"ok"}
    router.add_api_route(path, create, methods=["POST"], response_model=out_schema)
    router.add_api_route(path, listing, methods=["GET"], response_model=list[out_schema])
    router.add_api_route(path+"/{obj_id}", detail, methods=["GET"], response_model=out_schema)
    router.add_api_route(path+"/{obj_id}", update, methods=["PUT"], response_model=out_schema)
    router.add_api_route(path+"/{obj_id}", delete, methods=["DELETE"])
_routes("/colleges", College, CollegeCreate, CollegeUpdate, CollegeOut, "college", [(College.college_name,"college_name","like")])
_routes("/classes", ClassInfo, ClassCreate, ClassUpdate, ClassOut, "class", [(ClassInfo.college_id,"college_id",None)])
_routes("/students", StudentProfile, StudentCreate, StudentUpdate, StudentOut, "student", [(StudentProfile.college_id,"college_id",None),(StudentProfile.class_id,"class_id",None),(StudentProfile.student_no,"student_no","like")])
_routes("/teachers", TeacherProfile, TeacherCreate, TeacherUpdate, TeacherOut, "teacher", [(TeacherProfile.college_id,"college_id",None),(TeacherProfile.teacher_no,"teacher_no","like")])
