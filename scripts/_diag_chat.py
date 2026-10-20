import asyncio, traceback
from sqlalchemy import select
from app.db.session import SessionLocal
from app.models.system import SysUser
from app.services.rbac import resolve_data_scope
from app.ai.graph import build_graph

async def main():
    async with SessionLocal() as db:
        user = await db.scalar(select(SysUser).where(SysUser.username == "student01"))
        scope = await resolve_data_scope(user, db)
        print("scope:", scope)
    try:
        graph = build_graph()
        result = await graph.ainvoke(
            {"question": "宿舍里可以使用大功率电器吗？", "scope": scope,
             "session_id": "diag-1", "messages": [], "context": []},
            {"configurable": {"thread_id": "diag-1"}},
        )
        print("=== OK ===")
        print("answer:", result["messages"][-1].content[:300])
        print("chunk_ids:", [str(c.metadata.get("chunk_id")) for c in result.get("context", [])])
    except Exception:
        traceback.print_exc()

asyncio.run(main())
