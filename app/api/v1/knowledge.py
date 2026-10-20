from app.core.envelope import EnvelopeRoute
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import require_permissions
from app.db.session import get_db
from app.models.system import SysUser
from app.schemas.knowledge import (
    CategoryCreate,
    CategoryOut,
    CategoryUpdate,
    ChunkCreate,
    ChunkOut,
    ChunkUpdate,
    DocumentCreate,
    DocumentOut,
    DocumentUpdate,
)
from app.services import knowledge as knowledge_svc
from app.services.rbac import resolve_data_scope

router = APIRouter(tags=["knowledge"], route_class=EnvelopeRoute)


def _u(permission: str):
    return Depends(require_permissions(permission))


def _register_category_routes() -> None:
    async def create(req: CategoryCreate, user: SysUser = _u("kb:manage"), db: AsyncSession = Depends(get_db)):
        return await knowledge_svc.create_category(db, req, await resolve_data_scope(user, db))

    async def listing(user: SysUser = _u("kb:read"), db: AsyncSession = Depends(get_db), name: str | None = None, code: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
        return await knowledge_svc.list_categories(db, name, code, page, page_size)

    async def detail(category_id: int, user: SysUser = _u("kb:read"), db: AsyncSession = Depends(get_db)):
        return await knowledge_svc.get_category(db, category_id)

    async def update(category_id: int, req: CategoryUpdate, user: SysUser = _u("kb:manage"), db: AsyncSession = Depends(get_db)):
        return await knowledge_svc.update_category(db, category_id, req, await resolve_data_scope(user, db))

    async def delete(category_id: int, user: SysUser = _u("kb:manage"), db: AsyncSession = Depends(get_db)):
        await knowledge_svc.delete_category(db, category_id, await resolve_data_scope(user, db))
        return {"msg": "ok"}

    path = "/knowledge/categories"
    router.add_api_route(path, create, methods=["POST"], response_model=CategoryOut)
    router.add_api_route(path, listing, methods=["GET"], response_model=list[CategoryOut])
    router.add_api_route(path + "/{category_id}", detail, methods=["GET"], response_model=CategoryOut)
    router.add_api_route(path + "/{category_id}", update, methods=["PUT"], response_model=CategoryOut)
    router.add_api_route(path + "/{category_id}", delete, methods=["DELETE"])


def _register_document_routes() -> None:
    async def create(req: DocumentCreate, user: SysUser = _u("kb:manage"), db: AsyncSession = Depends(get_db)):
        return await knowledge_svc.create_document(db, req, await resolve_data_scope(user, db), user)

    async def listing(user: SysUser = _u("kb:read"), db: AsyncSession = Depends(get_db), category_id: int | None = Query(None, ge=0), keyword: str | None = None, audience: str | None = None, index_status: int | None = Query(None, ge=0, le=3), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
        return await knowledge_svc.list_documents(db, await resolve_data_scope(user, db), category_id, keyword, audience, index_status, page, page_size)

    async def detail(document_id: int, user: SysUser = _u("kb:read"), db: AsyncSession = Depends(get_db)):
        return await knowledge_svc.get_document(db, document_id, await resolve_data_scope(user, db))

    async def update(document_id: int, req: DocumentUpdate, user: SysUser = _u("kb:manage"), db: AsyncSession = Depends(get_db)):
        return await knowledge_svc.update_document(db, document_id, req, await resolve_data_scope(user, db), user)

    async def delete(document_id: int, user: SysUser = _u("kb:manage"), db: AsyncSession = Depends(get_db)):
        await knowledge_svc.delete_document(db, document_id, await resolve_data_scope(user, db))
        return {"msg": "ok"}

    async def reindex(document_id: int, user: SysUser = _u("kb:manage"), db: AsyncSession = Depends(get_db)):
        return await knowledge_svc.reindex_document(db, document_id, await resolve_data_scope(user, db), user)

    path = "/knowledge/documents"
    router.add_api_route(path, create, methods=["POST"], response_model=DocumentOut)
    router.add_api_route(path, listing, methods=["GET"], response_model=list[DocumentOut])
    router.add_api_route(path + "/{document_id}", detail, methods=["GET"], response_model=DocumentOut)
    router.add_api_route(path + "/{document_id}", update, methods=["PUT"], response_model=DocumentOut)
    router.add_api_route(path + "/{document_id}", delete, methods=["DELETE"])
    router.add_api_route(path + "/{document_id}/reindex", reindex, methods=["POST"], response_model=DocumentOut)


def _register_chunk_routes() -> None:
    async def create(document_id: int, req: ChunkCreate, user: SysUser = _u("kb:manage"), db: AsyncSession = Depends(get_db)):
        return await knowledge_svc.create_chunk(db, document_id, req, await resolve_data_scope(user, db))

    async def listing(document_id: int, user: SysUser = _u("kb:read"), db: AsyncSession = Depends(get_db), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
        return await knowledge_svc.list_chunks(db, document_id, await resolve_data_scope(user, db), page, page_size)

    async def detail(chunk_id: int, user: SysUser = _u("kb:read"), db: AsyncSession = Depends(get_db)):
        return await knowledge_svc.get_chunk(db, chunk_id, await resolve_data_scope(user, db))

    async def update(chunk_id: int, req: ChunkUpdate, user: SysUser = _u("kb:manage"), db: AsyncSession = Depends(get_db)):
        return await knowledge_svc.update_chunk(db, chunk_id, req, await resolve_data_scope(user, db))

    async def delete(chunk_id: int, user: SysUser = _u("kb:manage"), db: AsyncSession = Depends(get_db)):
        await knowledge_svc.delete_chunk(db, chunk_id, await resolve_data_scope(user, db))
        return {"msg": "ok"}

    document_path = "/knowledge/documents/{document_id}/chunks"
    chunk_path = "/knowledge/chunks/{chunk_id}"
    router.add_api_route(document_path, create, methods=["POST"], response_model=ChunkOut)
    router.add_api_route(document_path, listing, methods=["GET"], response_model=list[ChunkOut])
    router.add_api_route(chunk_path, detail, methods=["GET"], response_model=ChunkOut)
    router.add_api_route(chunk_path, update, methods=["PUT"], response_model=ChunkOut)
    router.add_api_route(chunk_path, delete, methods=["DELETE"])


_register_category_routes()
_register_document_routes()
_register_chunk_routes()
