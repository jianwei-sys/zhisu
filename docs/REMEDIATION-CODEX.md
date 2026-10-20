# 智宿后端 修复任务清单（交付 Codex 执行）

> **实施状态（2026-10-20）**：本清单已由主 Agent 在本仓库直接落地完成（Codex 不可用时代劳）。
> 实际改动见提交/工作区差异；以下条目均已实现并通过 `tests/test_regressions.py`（9 项）与导入/OpenAPI 构建校验。
> 唯一仍需人工执行的步骤：**`alembic upgrade 0002_perms_hash`**（给 `sys_user` 加 `perms_hash` 列），见 `docs/RUNBOOK.md`。

> 用途：本文档是给「项目 Codex」的修复规格书。请按 P0→P1→P2 顺序执行，每条含「问题 / 目标 / 改动文件 / 关键实现 / 验收标准 / 踩坑点」。
> 现状基线（已核实）：代码广度已覆盖 auth/rbac/dorm/ticket/utility/message/org/knowledge/ai/ws 全部业务域（进度实际到 Phase 8–9 + AI 进行中），但**深度、安全加固、统一契约、可观测、部署、测试**相对设计基线（`docs/智宿-开发文档.md`、`docs/FastAPI项目搭建指南.md`）存在偏离。本文档只修偏离，不重构已有业务逻辑。
> 约定：保持现有分层（router / service / schema / model）。不引入新重型第三方依赖，除非条目明确说明。所有新增 Redis key 统一前缀 `auth:`。

---

## 执行顺序总览

1. **P0-1** 统一响应体 `R[T]` + 异常体系 + traceId（一切接口契约的地基，先做）
2. **P0-2** 认证三处加固（refresh Cookie / perms_hash 即时失效 / family 整族作废+踢全会话）
3. **P0-3** 登录契约对齐（返回 user + permissions）
4. **P1-1** docker-compose 补齐 MySQL/backend/Nginx + Qdrant/Ollama
5. **P1-2** 运行前提与 `.env` 文档化
6. **P2-1** 测试矩阵补强
7. **P2-2** 文档漂移消除（ROADMAP → README）
8. **P2-3** 遗留物清理 + 迁移基线核对

---

# P0 — 联调前必须（安全 + 契约）

## P0-1 统一响应体 R[T] + 异常体系 + traceId

**问题**：设计文档 6.1/6.2/6.3 要求全局 `code/message/data/traceId/timestamp` 信封 + `BizException` 体系 + 结构化日志。当前 `app/` 下**完全没有** `core/response.py`、`core/exceptions.py`、traceId 中间件、异常处理器。各端点直接返回 dict 或裸 `response_model`，前端按「统一 `data` 字段 + code 映射 + OpenAPI 生成类型」的对接方案落不了地。

**目标**：
- 所有成功响应被包进 `R[T]` 信封；所有错误（业务/校验/HTTP/未捕获）被统一成 `R[T]` 形状，并带 `trace_id`。
- 新增 `core/response.py`、`core/exceptions.py`，在 `main.py` 注册中间件与异常处理器。

**改动文件**：
- 新增 `app/core/response.py`
- 新增 `app/core/exceptions.py`
- 修改 `app/main.py`（加中间件 + 4 个异常处理器）
- 修改所有 `app/api/v1/*.py` 业务端点（返回 `ok(data)` 或 `fail(...)`，去掉 `response_model=` 或改为包一层）
- 修改 `tests/test_regressions.py`（断言改为读 `resp.json()["data"]`）

**关键实现**：

`app/core/response.py`：
```python
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")
TRACE_ID: ContextVar[str | None] = ContextVar("trace_id", default=None)


class R(BaseModel, Generic[T]):
    code: int = 0            # 0 成功；非 0 业务/系统错误码
    message: str = "ok"
    data: T | None = None
    trace_id: str | None = Field(default=None)
    timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    @classmethod
    def ok(cls, data=None, message: str = "ok") -> "R":
        return cls(code=0, message=message, data=data,
                   trace_id=TRACE_ID.get())

    @classmethod
    def fail(cls, code: int, message: str, data=None) -> "R":
        return cls(code=code, message=message, data=data,
                   trace_id=TRACE_ID.get())
```

`app/core/exceptions.py`：
```python
class BizException(Exception):
    def __init__(self, code: int, message: str, *,
                 http_status: int = 400, data=None):
        self.code = code
        self.message = message
        self.http_status = http_status
        self.data = data
        super().__init__(message)


class ErrCode:
    OK = 0
    BAD_REQUEST = 40000
    UNAUTHORIZED = 40100
    FORBIDDEN = 40300
    NOT_FOUND = 40400
    CONFLICT = 40900
    RATE_LIMITED = 42900
    SERVER_ERROR = 50000
```

`app/main.py` 顶部 import 区与异常注册（在 `app = FastAPI(...)` 之后、`include_router` 之前插入）：
```python
import uuid
import logging
from contextvars import ContextVar  # 已在 response 内；此处直接用 TRACE_ID
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.response import R, TRACE_ID
from app.core.exceptions import BizException, ErrCode

logger = logging.getLogger("zhisu")


@app.middleware("http")
async def trace_id_middleware(request: Request, call_next):
    tid = request.headers.get("X-Trace-Id") or uuid.uuid4().hex
    token = TRACE_ID.set(tid)
    request.state.trace_id = tid
    try:
        response = await call_next(request)
    except Exception:
        TRACE_ID.reset(token)
        raise
    response.headers["X-Trace-Id"] = tid
    TRACE_ID.reset(token)
    return response


@app.exception_handler(BizException)
async def _biz(request, exc: BizException):
    return JSONResponse(exc.http_status,
                        R.fail(exc.code, exc.message, exc.data).model_dump())


@app.exception_handler(RequestValidationError)
async def _validation(request, exc: RequestValidationError):
    return JSONResponse(422,
        R.fail(ErrCode.BAD_REQUEST, "参数校验失败",
               data=exc.errors()).model_dump())


@app.exception_handler(HTTPException)
async def _http(request, exc):
    code = exc.status_code * 100
    return JSONResponse(exc.status_code,
                        R.fail(code, str(exc.detail)).model_dump())


@app.exception_handler(Exception)
async def _unhandled(request, exc):
    tid = getattr(request.state, "trace_id", None)
    logger.exception("unhandled error trace_id=%s", tid)
    return JSONResponse(500,
        R.fail(ErrCode.SERVER_ERROR, "服务器内部错误").model_dump())
```

**端点改造范式**（以 `auth.py` 为例，其余 router 同法）：
- 去掉端点上的 `response_model=TokenRes` 等；返回值改为 `return R.ok(data=...)`.
- `/logout` 当前 `return {"msg": "已登出"}` → 改为 `return R.ok(message="已登出")`.
- `/me` 当前返回裸 dict → `return R.ok(data={...})`.
- 凡是用 `raise HTTPException(...)` 的业务错误，若需自定义 code，改为 `raise BizException(ErrCode.FORBIDDEN, "缺少所需权限")`（保留 http_status=403）。**不强制全量替换** HTTPException，异常处理器已统一包装；但建议新代码统一用 BizException。

**验收标准**：
- 任意成功接口返回形如 `{"code":0,"message":"ok","data":...,"trace_id":"...","timestamp":"..."}`.
- 触发 422/400/401/403/500 均返回 `code≠0` 的同形信封，且带同一个 `trace_id`（响应头 `X-Trace-Id` 与 body 一致）。
- OpenAPI `/docs` 仍可用；`tests/test_regressions.py` 跑通（断言改为读 `data`）。

**踩坑点**：
- `model_dump()` 在 pydantic v2 正确；不要再用 `dict()`。
- trace_id 必须在中间件里 **reset**，否则协程复用会串号。
- 生成环境不要再返回 `exc.errors()` 原始结构给前端（调试可用，生产建议脱敏）。
- `tests/test_regressions.py` 现断言裸响应，必须同步改成读 `resp.json()["data"]`，否则会假红。

---

## P0-2 认证三处加固（设计 7.1）

### P0-2a Refresh Token 改 HttpOnly Cookie

**问题**：`schemas/auth.py` 的 `TokenRes` 把 `refresh_token` 直接回 body（`auth.py` login/refresh 都 `response_model=TokenRes`）；`issue_token_pair` 也回 body。XSS 可一把抓走 refresh，双 Token 安全价值打折。设计明确要求 Set-Cookie。

**目标**：`/login`、`/refresh` 通过 `Response.set_cookie` 下发 HttpOnly Cookie `refresh_token`；`/refresh` 改为从 Cookie 读取（不再要 `RefreshReq` body）；`/logout` 清除 Cookie。

**改动文件**：`app/api/v1/auth.py`、`app/services/auth.py`、`app/schemas/auth.py`、`app/core/config.py`。

**关键实现**：
- `config.py` 增加：`COOKIE_SECURE: bool = False`（dev 关，prod 由 `APP_ENV=="prod"` 自动 True）、`REFRESH_COOKIE_NAME: str = "refresh_token"`、`REFRESH_COOKIE_PATH: str = "/api/v1/auth/refresh"`（缩小暴露面，仅刷新端点可带）。
- `auth.py` 的 `login` / `refresh` 增加 `response: Response` 参数；调用 `issue_token_pair` 后改为 `response.set_cookie(name=settings.REFRESH_COOKIE_NAME, value=refresh_token, httponly=True, secure=settings.COOKIE_SECURE, samesite="strict", path=settings.REFRESH_COOKIE_PATH, max_age=settings.JWT_REFRESH_TTL)`；返回体不再含 `refresh_token`（可保留 `access_token`+`expires_in` 或见 P0-3 的 `AuthRes`）。
- `refresh` 端点：`token = request.cookies.get(settings.REFRESH_COOKIE_NAME)`；为空 → `raise BizException(ErrCode.UNAUTHORIZED, "缺少刷新凭证", http_status=401)`；删掉 `RefreshReq` 入参。
- `logout`：`response.delete_cookie(settings.REFRESH_COOKIE_NAME, path=settings.REFRESH_COOKIE_PATH)`。

**验收**：浏览器调试面板看不到 `refresh_token`（HttpOnly）；`/refresh` 仅同源自动带 Cookie 才成功；跨域前端须 `fetch(..., {credentials:"include"})` 且 CORS 配 `allow_credentials=True`（已实现，但 `CORS_ORIGINS` 不能仍是 `*`）。

**踩坑**：`secure=True` 时本地 http 拿不到 Cookie，dev 必须 `COOKIE_SECURE=False`。前端若用不同子域/端口需配 `samesite` 与 `allow_origin`。

### P0-2b perms_hash 即时失效

**问题**：`deps.py` 的 `get_current_user` 只查黑名单 + 用户状态，**不比对权限快照**。管理员改权限后，旧 access token 直到过期（15 分钟）仍按旧权限放行 → 越权时间窗。设计强调改权限后即时失效。

**目标**：access token 内嵌 `perms_hash`；`get_current_user` 比对 token 内 hash 与 DB 当前 hash，不一致 → 401 强制重登。权限变更时重算 hash。

**改动文件**：`app/models/system.py`（加 `perms_hash` 列）、`migrations/versions/`（新 revision 加列，**见 P2-3 迁移警告**）、`app/services/auth.py`（issue 时写 hash）、`app/api/v1/deps.py`（比对）、`app/services/rbac.py`（授权/回收时重算 hash）、`app/core/config.py`（可加 `PERMS_HASH_TTL` 兜底）。

**关键实现**：
- `sys_user` 加 `perms_hash: Mapped[str|None]`。
- 新增 helper `compute_perms_hash(codes: set[str]) -> str`（`hashlib.sha256("|".join(sorted(codes)).encode()).hexdigest()`）。
- `issue_token_pair`：在 `create_access_token` 的 payload 加 `"ph": compute_perms_hash(await get_user_permission_codes(user.id, db))`。（注意：issue 时需传入 db，或把 perms 计算提到 service 层。）
- `get_current_user`：取 `payload.get("ph")` 与 `user.perms_hash`；若 `user.perms_hash` 非空且两者不等 → `raise BizException(ErrCode.UNAUTHORIZED, "权限已变更，请重新登录", http_status=401)`。
- `rbac.py` 的 `grant_role`/`revoke_role`/`assign_permissions` 等写权限的入口：变更后 `user.perms_hash = compute_perms_hash(await get_user_permission_codes(user.id, db))` 并提交。

**验收**：管理员收回某权限 → 持旧 token 访问该权限接口返回 401；重新登录后恢复正常。

**踩坑**：`perms_hash` 是新增列，**不要**用 `alembic revision --autogenerate` 直接盲跑（见 P2-3；基线 0001_initial 为空，autogenerate 可能产生错误 diff）。手写一个只 `ALTER TABLE sys_user ADD COLUMN perms_hash VARCHAR(64)` 的 revision。存量用户 `perms_hash` 为 NULL 时跳过比对（不阻断旧 token）。

### P0-2c family_id 整族作废 + 踢掉所有会话

**问题**：`rotate_refresh` 用 `redis.getdel` 单用即废（这个本身可用），但**没有**「同一 refresh 被复用 → 判定泄露 → 整族会话作废」逻辑，也**不支持**「踢掉某用户所有会话」（`auth:online:{uid}` 不存在）。设计 7.1 要求 family 机制。

**目标**：
- 登录时生成 `family_id`，把本次 access/refresh 的 jti 记入 `auth:family:{family_id}`（集合）；并把 `family_id` 记入 `auth:online:{uid}`（集合）。
- refresh 复用时：若 jti 不在家族集合（已被消费/泄露）→ 作废整个家族（所有 jti 进黑名单）+ 401「检测到凭证复用，已终止所有会话」。
- 新增 `POST /auth/logout-all`：遍历 `auth:online:{uid}`，黑名单化其下所有 jti 并删除集合。

**改动文件**：`app/services/auth.py`、`app/api/v1/auth.py`、`app/schemas/auth.py`（如需返回 family 可见性则不必）、`app/core/config.py`（可选 `FAMILY_TTL`）。

**关键实现（Redis 结构）**：
- `issue_token_pair(user, family_id=None, db)`：
  - `family_id = family_id or uuid4().hex`
  - 两个 token 的 payload 都加 `"fam": family_id`
  - `redis.sadd(f"auth:family:{family_id}", access_jti, refresh_jti)` + `expire` 设为 `JWT_REFRESH_TTL`
  - `redis.sadd(f"auth:online:{user.id}", family_id)`（不过期，或随家族 TTL 续）
- `rotate_refresh`：
  - 解析后取 `family_id = payload.get("fam")`
  - 若 `redis.sismember(f"auth:family:{family_id}", jti)` 为 False → 泄露判定：`for j in await redis.smembers(f"auth:family:{family_id}"): redis.set(f"auth:bl:{j}","1", ex=JWT_REFRESH_TTL)`；`redis.delete(f"auth:family:{family_id}")`；返回 401。
  - 否则 `redis.srem(f"auth:family:{family_id}", jti)`（消费旧 refresh），再 `issue_token_pair(user, family_id=family_id)`（新 jti 加入同族）。
- `logout`：从 `auth:family:{family_id}` 移除当前 access jti；若集合空则 `redis.srem(auth:online:{uid}, family_id)` + 删 family 键。
- 新增 `revoke_all_sessions(user_id, db)`：`for fam in await redis.smembers(f"auth:online:{user_id}"): for j in smembers(auth:family:{fam}): set bl; delete family`；`redis.delete(f"auth:online:{user_id}")`。暴露为 `POST /auth/logout-all`，`Depends(get_current_user)` 后调用。

**验收**：
- 同一 refresh 在 A 设备刷新成功后，在 B 处再次使用 → 两处会话全部 401。
- `POST /auth/logout-all` 后，该用户所有已发 access token 在 `get_current_user` 阶段被黑名单拦截（或 perms_hash 已足够，但家族黑名单更彻底）。

**踩坑**：`redis.smembers`/`srem` 在 aioredis 异步接口下返回 `list[str]`/`int`，注意类型。家族集合 TTL 必须 ≥ refresh TTL，否则正常续期时家族键过期导致误判泄露。

---

## P0-3 登录契约对齐（返回 user + permissions）

**问题**：设计登录返回 `{accessToken, user, permissions}`；当前 `auth.py` login 只返回 `TokenRes`（token）。前端需额外调 `/me` 和 `/me/permissions`，且这两接口确实存在但契约与文档不符。

**目标**：`/login` 返回 `AuthRes{ access_token, user: UserOut, permissions: list[str], expires_in }`，refresh 同样返回该结构（不含密码等敏感字段）。

**改动文件**：`app/schemas/auth.py`（新增 `UserOut`、`AuthRes`，可弃用 `TokenRes` 或保留别名）、`app/api/v1/auth.py`、`app/services/auth.py`。

**关键实现**：
- `UserOut`：`id, username, real_name, user_type, status, avatar?(可选), last_login_time?(可选)`。
- `AuthRes`：`access_token: str; user: UserOut; permissions: list[str]; expires_in: int`。（refresh_token 已走 Cookie，见 P0-2a，不放 body。）
- `issue_token_pair` 增加返回 `AuthRes`：组装 `user=UserOut(...)` 与 `permissions=await get_user_permission_codes(user.id, db)`。
- 端点 `login` / `refresh` 返回 `R.ok(data=AuthRes(...))`。

**验收**：`/login` 一次返回 user 与 permissions，前端无需二次请求即可渲染菜单与权限；`/refresh` 同结构，前端可静默续期。

**踩坑**：`get_user_permission_codes` 当前在 `services/rbac.py`，需 `await` 且要 `db`；注意在 service 层拼装而非 router 层，避免 N+1。

---

# P1 — 部署与可观测

## P1-1 docker-compose 补齐

**问题**：`docker/docker-compose.yml` 只有 `redis`。设计 18 章要求 mysql+redis+backend+nginx；且 AI 链路需要 Qdrant(6333) + Ollama(11434)，二者当前既不在 compose 也不在 README 快速开始，本机须另起。

**目标**：让 `docker compose up -d` 一键拉起依赖 + 后端 + 反向代理；AI 依赖以 service 或明确的本地启动说明补齐。

**改动文件**：`docker/docker-compose.yml`（重写）、新增 `docker/Dockerfile`（或 `Dockerfile` 根目录）、新增 `docker/nginx.conf`、新增 `docs/RUNBOOK.md`（启动步骤）。

**关键实现（compose 结构）**：
- `mysql`：`mysql:8.0`，环境变量 `MYSQL_DATABASE=zhisu`、`MYSQL_USER=zhisu`、`MYSQL_PASSWORD`（与 `config.REDIS/DB` 对齐，注意口令里 `@` 需 URL 编码，config 已用 `quote_plus` 处理），挂卷 `mysql-data`，`healthcheck` 用 `mysqladmin ping`。
- `redis`：保留现有（含密码）。
- `qdrant`：`qdrant/qdrant:latest`，端口 `6333:6333`，卷 `qdrant-data`。
- `ollama`：`ollama/ollama:latest`，端口 `11434:11434`，卷 `ollama-data`，启动后 `docker compose exec ollama ollama pull nomic-embed-text` 与 `ollama pull qwen2.5:7b`（或把 pull 写进 `entrypoint`/一个 `ollama-init` 服务 `depends_on`）。
- `backend`：`build: .`（用上面的 Dockerfile），`env_file: .env`，`depends_on` mysql/redis/qdrant/ollama 的 healthy，`command: uvicorn app.main:app --host 0.0.0.0 --port 8000`。
- `nginx`：`nginx:alpine`，`ports: 80:80`，挂 `docker/nginx.conf`，`depends_on: backend`。
- 用 `networks: zhisu-net` 串联；密码等敏感值走 `.env` + `${VAR}` 注入，**不要**硬编码进 compose（现有 redis 用 `${REDIS_PASSWORD:-...}` 可保留作兜底）。

`docker/nginx.conf` 要点：`/api/` 反代 `http://backend:8000`；`/ws/` 反代并开 `proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection "upgrade";`；静态/uploads 可直出。

**验收**：`docker compose up -d` 后 `curl localhost/health` 返回 `status:ok` 且 `checks.mysql/redis` 均 True；`/docs` 可访问；AI 问答接口可用（Qdrant 有集合、Ollama 已 pull 模型）。

**踩坑**：Windows 上 `command: >` 多行与 `${VAR}` 转义；mysql 首次启动初始化慢，backend `depends_on` 必须等 `healthcheck` 而非仅容器起。Ollama 镜像体积大，CI/本地首次 pull 慢，runbook 要写清楚。

## P1-2 运行前提与 .env 文档化

**问题**：AI 要 Qdrant + Ollama，但既不在 compose（修复前）也不在 README 快速开始；`.env` 的 `JWT_SECRET` 默认 `change-me-before-running` 仅在 prod 校验，dev 期是明文风险；`CORS_ORIGINS` 默认 `*`。

**目标**：README「快速开始」补 AI 依赖说明；提供 `.env.example` 并注释每个变量；明确 dev/prod 的 `JWT_SECRET`、`CORS_ORIGINS` 硬性要求。

**改动文件**：新增 `.env.example`、`README.md`（快速开始节）、`docs/RUNBOOK.md`。

**关键实现**：`.env.example` 列出 `APP_ENV, CORS_ORIGINS, MYSQL_*, REDIS_DSN, JWT_SECRET, JWT_*, LOGIN_*, QDRANT_URL, OLLAMA_BASE_URL, OLLAMA_MODEL, EMBED_MODEL, LLM_PROVIDER` 及占位/说明。README 注明：本地不跑 docker 时须自备 MySQL + Redis + Qdrant(6333) + Ollama(11434)。

**验收**：新人按 README + `.env.example` 能在 30 分钟内起服务并发起一次 AI 问答。

---

# P2 — 测试 / 文档 / 清理

## P2-1 测试矩阵补强

**问题**：仅 `tests/test_regressions.py`（7 个 mock 用例，覆盖 refresh 一次性消费）。设计 17 章要求 TC-AUTH/TC-RBAC/TC-TICKET 等接口/集成/E2E 矩阵。无真实 DB 的接口测试。

**目标**：补关键路径的接口集成测试（用 `httpx.AsyncClient` + `asgi`、`pytest-asyncio`，DB 用测试库或 `pytest` fixture 起临时 MySQL/sqlite 异步）。至少覆盖：登录失败锁定、refresh 复用一个即废（现有）、**refresh 复用泄露→整族作废**（P0-2c）、**改权限→旧 token 失效**（P0-2b）、RBAC 缺权限 403、工单创建+数据范围过滤。

**改动文件**：`tests/conftest.py`（fixtures：app、db、client、seed 用户/角色）、`tests/test_auth.py`、`tests/test_rbac.py`、`tests/test_ticket.py`、根 `pytest.ini`/`pyproject` 的 `[tool.pytest.ini_options]`。

**踩坑**：async fixture 需 `pytest-asyncio` + `@pytest.mark.asyncio` 或 `asyncio_mode=auto`。统一响应改造后断言一律读 `resp.json()["data"]`。避免测试污染生产库——用独立 `MYSQL_DB=zhisu_test` 或事务回滚 fixture。

## P2-2 文档漂移消除

**问题**：`README.md` 路线图仍写「仅宿舍域、AI 规划中」，与代码（Phase 8–9 + AI 进行中）严重脱节；仓库已有更贴近现状的 `docs/ROADMAP.md`（已修改）与未跟踪的 `docs/phase10-ai-spec.md`、`docs/phase10.1-runbook.md`，但 README 未引用。

**目标**：把 `docs/ROADMAP.md` 的现状/进度同步回 `README.md`；README 增加「已实现模块清单」「已知偏离（指向本文档）」「快速开始（指向 P1-2/RUNBOOK）」。

**改动文件**：`README.md`、`docs/ROADMAP.md`（如缺失则补）。

**踩坑**：不要删 `phase10-*.md` 这些未跟踪文件，先 `git add` 再引用，避免链接 404。

## P2-3 遗留物清理 + 迁移基线核对

**问题**：根目录 `_diag_chat.py` 是诊断脚本，建议清理或移入 `scripts/`。`migrations/versions/0001_initial.py` 是空基线（表已存在），README 已注明 ORM 与历史库有索引/外键/字段差异，必须人工对齐——**意味着 autogenerate 不能随意执行**，新环境重建 DB 有风险。

**目标**：
- 移动/删除 `_diag_chat.py`（或移 `scripts/_diag_chat.py` 并在 README 注明用途）。
- 做一次 `alembic` 人工核对：比对 `app/models/**` 与现网库 schema 的索引/外键/字段差异，补齐缺失的迁移（**手写 revision，不要 autogenerate 盲跑**）。
- P0-2b 的 `perms_hash` 新列：**手写**一个只做 `ALTER TABLE sys_user ADD COLUMN perms_hash VARCHAR(64) NULL` 的 revision（依赖上面的基线核对结论）。

**改动文件**：`migrations/versions/`（新增手写 revision）、`README.md`（迁移对齐说明）、根目录 `_diag_chat.py` 处置。

**踩坑**：autogenerate 在「空基线 + 现网已有表」场景下会误以为要建全部表或漏掉差异，务必人工 review diff。新增列用 `nullable=True` 起步，避免存量行报错。

---

# 风险与提示（给 Codex）

1. **P0-1 是全量改动**：涉及每个 router 端点返回值，必须一次性 PR 完成并跑通 `tests/test_regressions.py`（改断言后）。
2. **P0-2a Cookie 是破坏性契约变更**：需前端同步（`credentials:include` + CORS 非 `*`）。若本迭代前端来不及配合，至少先完成 P0-2b/P0-2c（不破坏契约），P0-2a 作为后续。
3. **迁移基线不可信**：任何 `alembic revision` 都先人工核对，禁止盲跑 autogenerate。
4. **不要碰业务域逻辑**：dorm/ticket/utility/message/org/knowledge 的实现保持不动，本文只修安全/契约/部署/测试层面的偏离。
5. **生产校验已在 config 内**：`JWT_SECRET` 长度、`CORS_ORIGINS` 非 `*` 在 `APP_ENV=prod` 会抛错，本地 dev 用 `APP_ENV=dev` 绕过但务必在交付前确认 prod 配置。
