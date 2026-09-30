# 智宿后端 Phase 2 —— 双 Token 认证模块实现规格（供 Codex 执行）

> 这是一份**自包含**的实现规格。你（Codex）只需读本文件和项目现有代码，不需要任何外部对话上下文即可完成。请严格按下面的「现有接口」「文件清单」「逐文件要求」「踩坑清单」「验收标准」实现。

---

## 0. 项目现状（必读，别重复造轮子）

- **项目路径**：仓库根目录（含 `app/`、`venv/`、`requirements.txt`、`.env`）。
- **Python**：3.14.2，虚拟环境在 `venv/`。运行/安装命令（Git Bash 下）：
  - 装包：`./venv/Scripts/pip.exe install <pkg>`
  - 跑服务：`./venv/Scripts/python.exe -m uvicorn app.main:app --reload --port 8000`
  - 跑脚本：`./venv/Scripts/python.exe -m app.scripts.seed_admin`
- **Phase 1 已完成**（应用闭环跑通）：`main.py` 已接 config / Redis 单例 / DB engine，`/health` 正常。
- **38 张表已建好**（含 `sys_user` 等）。但**目前库里没有任何用户数据**，Phase 2 验收前必须先用种子脚本建一个管理员账号（见 4.7）。
- **认证依赖尚未安装进 venv**：`requirements.txt` 第三批列了 `python-jose[cryptography]` / `passlib` / `bcrypt==4.0.1`，但还没 `pip install`。先装。
- **不要修改** `app/core/config.py`、`app/db/redis.py`、`app/db/session.py`、`.env`。只允许按 4.5 / 4.6 / 4.7 改动 `main.py`、`api/v1/__init__.py`、`app/scripts/`。

---

## 1. 安装依赖（第一步）

在 venv 内执行：

```bash
./venv/Scripts/pip.exe install "python-jose[cryptography]" passlib "bcrypt==4.0.1"
```

⚠️ **`bcrypt` 必须 `==4.0.1`**（已在 requirements 钉死）。若装成更新版本，`passlib` 会抛 `module 'bcrypt' has no attribute '__about__'`。

⚠️ **python-jose 在 Python 3.14 可能 import 失败**（该库维护较少）。安装后立刻验证：

```bash
./venv/Scripts/python.exe -c "from jose import jwt; print('jose ok')"
```

- 若打印 `jose ok` → 用 `from jose import jwt`，下文 `jwt.encode/decode` 即来自它。
- 若报 `ImportError` / `AttributeError` → 改用 **PyJWT**：`./venv/Scripts/pip.exe install pyjwt`，代码里 `import jwt`（来自 `jwt` 包）。**两套 API 几乎完全一致**：
  - jose：`jwt.encode(payload, secret, algorithm="HS256")` / `jwt.decode(token, secret, algorithms=["HS256"])`
  - pyjwt：`jwt.encode(payload, secret, algorithm="HS256")` / `jwt.decode(token, secret, algorithms=["HS256"])`
  - 异常：jose 抛 `jose.exceptions.JWTError` / `ExpiredSignatureError`；pyjwt 抛 `jwt.exceptions.InvalidTokenError` / `ExpiredSignatureError`。**统一捕获基类异常即可**。

---

## 2. 现有可复用的接口（必须按这些名字用，别自创）

### 2.1 配置 `app/core/config.py` —— 单例 `settings`
```python
from app.core.config import settings
settings.JWT_SECRET        # str，来自 .env（用户已填真实随机串，勿硬编码）
settings.JWT_ALG          # "HS256"
settings.JWT_ACCESS_TTL   # 900（秒，15 分钟）
settings.JWT_REFRESH_TTL  # 604800（秒，7 天）
settings.LOGIN_MAX_FAIL   # 5
settings.LOGIN_LOCK_TTL   # 900（秒）
settings.APP_ENV          # "dev" / "prod"
```

### 2.2 Redis `app/db/redis.py` —— 模块级单例
```python
from app.db.redis import redis
# redis: redis.asyncio.Redis，decode_responses=True（取出的 value 是 str）
# 所有操作都是 async：
await redis.set(name, value, ex=ttl_seconds)   # ttl 为 int 秒
val = await redis.get(name)                    # 不存在返回 None（str 或 None）
await redis.delete(name)
exists = await redis.exists(name)              # 返回 int
await redis.ping()
```
**切勿每次请求 `Redis.from_url(...)` 新建**（Phase 1 已改成单例）。直接用上面的 `redis`。

### 2.3 DB 会话 `app/db/session.py`
```python
from app.db.session import get_db, SessionLocal, engine
# get_db 是 FastAPI 依赖，yield AsyncSession：
async def handler(db: AsyncSession = Depends(get_db)): ...
# 手动用：async with SessionLocal() as db: ...
```

### 2.4 用户模型 `app/models/system.py` —— `SysUser`
```python
from app.models.system import SysUser, SysLoginLog
# 关键字段（务必对照，别写错）：
#   id: int (pk, bigint unsigned)
#   username: str                       # 登录账号（学号/工号）
#   password_hash: str                  # ⚠️ 是 password_hash，不是 password！bcrypt 哈希
#   user_type: int                      # 1学生 2教师 3管理员
#   status: int                         # 1正常 0禁用
#   fail_count: int                     # 连续登录失败次数，默认 0
#   locked_until: datetime | None       # 锁定到期时间（naive datetime）
#   last_login_time: datetime | None
#   last_login_ip: str | None
#   is_deleted: bool                    # 来自 SoftDeleteMixin，逻辑删除标记
#   roles: list[SysRole]                # 关系，Phase 2 暂不强制加载
```
查询用户模板（**必须过滤 `is_deleted == False`**）：
```python
from sqlalchemy import select
stmt = select(SysUser).where(SysUser.username == username, SysUser.is_deleted == False)
user = (await db.execute(stmt)).scalar_one_or_none()
```
`SysLoginLog` 字段：`user_id, username, login_ip, login_location, browser, os, status(1成功0失败), fail_reason, login_time(服务端默认)`。

---

## 3. 要创建/修改的文件清单

| 动作 | 文件 | 说明 |
| --- | --- | --- |
| 新建 | `app/schemas/auth.py` | 请求/响应 Pydantic 模型 |
| 新建 | `app/services/auth.py` | 认证核心逻辑（密码校验、签发、轮换、黑名单、锁定） |
| 新建 | `app/api/v1/deps.py` | `get_current_user` 依赖 + `oauth2` 提取器 + `decode_token` |
| 新建 | `app/api/v1/auth.py` | 4 个路由：login / refresh / logout / me |
| 新建 | `app/scripts/__init__.py` + `app/scripts/seed_admin.py` | 种子管理员账号（验收必需） |
| 改写 | `app/api/v1/__init__.py` | 聚合 `api_router`，include auth 路由 |
| 微改 | `app/main.py` | 仅加导入 + `app.include_router(api_router, prefix="/api/v1")` 两行 |

`schemas/__init__.py`、`services/__init__.py` 已存在（空），不用动。

---

## 4. 逐文件实现要求

### 4.1 `app/schemas/auth.py`
```python
from pydantic import BaseModel

class LoginReq(BaseModel):
    username: str
    password: str

class TokenRes(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int          # = settings.JWT_ACCESS_TTL

class RefreshReq(BaseModel):
    refresh_token: str
```

### 4.2 `app/services/auth.py`（核心）

要点：
- `pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")`
- **Token payload 设计**：
  - access：`{"sub": str(user.id), "user_type": user.user_type, "jti": uuid4().hex, "type": "access", "exp": now + ACCESS_TTL}`
  - refresh：`{"sub": str(user.id), "jti": uuid4().hex, "type": "refresh", "exp": now + REFRESH_TTL}`
- **Redis key 约定**（全部带 TTL 自动过期）：
  - `auth:bl:{jti}` = `"1"`，TTL = access 剩余秒 → 登出/黑名单
  - `auth:refresh:{jti}` = `str(user.id)`，TTL = `JWT_REFRESH_TTL` → 当前有效 refresh（重放检测）
- **失败锁定**（直接用 `SysUser` 的 DB 列，不另建 redis key）：
  - 登录失败：`user.fail_count += 1`；若 `fail_count >= LOGIN_MAX_FAIL` → `user.locked_until = now() + LOGIN_LOCK_TTL`；`db.commit()`
  - 登录尝试前：若 `user.locked_until` 存在且 `> now()` → 抛 401/423「账号已锁定」
  - 登录成功：`fail_count=0`、`locked_until=None`、`last_login_time=now()`、`last_login_ip=请求IP`
- **异常**：统一抛 `fastapi.HTTPException`（401 凭证错/失效，423 锁定）。

建议导出的函数（命名自定，但要被 4.3/4.4 调用）：
```python
def create_access_token(user: SysUser) -> str
def create_refresh_token(user: SysUser) -> str
def decode_token(token: str) -> dict            # 无效/过期抛异常
async def authenticate(db, username, password, ip) -> SysUser   # 校验+锁定逻辑，返回用户
async def issue_token_pair(user: SysUser) -> TokenRes           # 建双 token 并把 refresh jti 写 redis
async def rotate_refresh(refresh_token: str, db) -> TokenRes    # 校验 refresh→删旧 jti→发新对
async def revoke_access(token: str) -> None                     # 把 access 的 jti 写黑名单
```
`rotate_refresh` 的**重放检测**：解码后若 `payload["type"] != "refresh"` → 401；`await redis.get(f"auth:refresh:{jti}")` 为 None → 401（已被用过）；通过后 `await redis.delete(old)` 再 `issue_token_pair` 写新 jti。

写 `SysLoginLog` 在 `authenticate` 成功/失败时各记一条（`status` 1/0、`fail_reason`）。

### 4.3 `app/api/v1/deps.py`
```python
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.session import get_db
from app.db.redis import redis
from app.core.config import settings
from app.models.system import SysUser
from app.services.auth import decode_token

oauth2 = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")  # 必须和登录路径一致，Swagger 才出 Authorize

async def get_current_user(token: str = Depends(oauth2), db: AsyncSession = Depends(get_db)) -> SysUser:
    try:
        payload = decode_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="无效或过期的凭证")
    jti = payload.get("jti")
    if jti and await redis.get(f"auth:bl:{jti}"):
        raise HTTPException(status_code=401, detail="凭证已登出")
    sub = payload.get("sub")
    if not sub:
        raise HTTPException(status_code=401, detail="凭证缺少主体")
    user = await db.get(SysUser, int(sub))
    if not user or user.is_deleted or user.status != 1:
        raise HTTPException(status_code=401, detail="用户不存在或已禁用")
    return user
```

### 4.4 `app/api/v1/auth.py`
```python
from fastapi import APIRouter, Depends, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession
from app.schemas.auth import LoginReq, TokenRes, RefreshReq
from app.services.auth import authenticate, issue_token_pair, rotate_refresh, revoke_access
from app.api.v1.deps import get_current_user, oauth2
from app.db.session import get_db
from app.models.system import SysUser

router = APIRouter(prefix="/auth", tags=["auth"])

@router.post("/login", response_model=TokenRes)
async def login(req: LoginReq, request: Request, db: AsyncSession = Depends(get_db)):
    ip = request.client.host if request.client else None
    user = await authenticate(db, req.username, req.password, ip)   # 失败抛 401/423
    return await issue_token_pair(user)

@router.post("/refresh", response_model=TokenRes)
async def refresh(req: RefreshReq, db: AsyncSession = Depends(get_db)):
    return await rotate_refresh(req.refresh_token, db)

@router.post("/logout")
async def logout(token: str = Depends(oauth2)):
    await revoke_access(token)
    return {"msg": "已登出"}

@router.get("/me")
async def me(user: SysUser = Depends(get_current_user)):
    return {"id": user.id, "username": user.username, "real_name": user.real_name,
            "user_type": user.user_type, "status": user.status}
```

### 4.5 `app/api/v1/__init__.py`
```python
from fastapi import APIRouter
from app.api.v1.auth import router as auth_router

api_router = APIRouter()
api_router.include_router(auth_router)
```

### 4.6 `app/main.py`（仅加两行，别改其它）
在文件末尾的注释处替换/追加：
```python
from app.api.v1 import api_router
app.include_router(api_router, prefix="/api/v1")
```
删掉原来那段「后续 Phase 2 挂载认证路由」的注释即可。

### 4.7 `app/scripts/seed_admin.py`（验收前必需）
新建 `app/scripts/__init__.py`（空文件）。`seed_admin.py` 内容：
- 用 `SessionLocal()` 开会话；
- 查 `username == "admin"`；不存在则 `SysUser(username="admin", password_hash=pwd_context.hash("admin123"), user_type=3, status=1, real_name="超级管理员")`；存在则更新 `password_hash`；
- `db.commit()`；
- 能从环境变量 `SEED_ADMIN_PASSWORD` 读密码（可选），默认 `admin123`；
- 打印创建/更新结果。
运行：`./venv/Scripts/python.exe -m app.scripts.seed_admin`

---

## 5. 关键设计决策（确认无误后照做）

- **双 Token 分工**：access（15 分钟，平时调接口用）；refresh（7 天，仅用于换新）。
- **刷新轮换 + 重放检测**：每次 refresh 都发新 refresh，同时删旧 jti；旧 refresh 再来即 `auth:refresh:{jti}` 已不存在 → 拒。
- **登出即时失效**：access 的 jti 写 `auth:bl:*` 黑名单，门卫校验时查到即拒。
- **失败锁定**：直接用 `SysUser.fail_count` / `locked_until`，不另建 redis 锁 key，简单且持久。
- **密码绝不存明文**：库里只有 `password_hash`，校验用 `pwd_context.verify(plain, user.password_hash)`。

---

## 6. ⚠️ 必须避开的坑（踩坑清单，逐条对照）

1. **python-jose 在 3.14 可能无法 import** → 先验证（见第 1 节），失败切 PyJWT，API 基本一致。
2. **bcrypt 必须 4.0.1**，否则 `passlib` 报错。
3. **密码字段是 `password_hash`，不是 `password`**；校验对象是 `password_hash`。
4. **Redis 是 async + `decode_responses=True`**：所有调用加 `await`；`redis.get` 返回 str/None，存值用字符串；TTL 用 `ex=秒`。
5. **所有 DB/Redis 操作都要 `await`**（项目是 async SQLAlchemy）。
6. **查询用户必须加 `SysUser.is_deleted == False`**（逻辑删除）。
7. **`get_current_user` 里用 `db.get(SysUser, int(sub))`** 取用户；`db.get` 返回 `SysUser | None`。
8. **`OAuth2PasswordBearer(tokenUrl=...)` 路径必须写 `/api/v1/auth/login`**（带前缀），Swagger 的 Authorize 才连得上。
9. **改完用户要 `await db.commit()`**，否则 DB 不落库（锁定/重置失败计数不生效）。
10. **token 的 `exp` 用 `time.time() + TTL` 的秒级时间戳**；decode 时库会自动校验过期并抛异常，捕获即可。
11. **不要在服务层 import 任何会触发循环依赖的模块**：`services/auth.py` 只依赖 `app.db.redis`、`app.core.config`、`app.models.system`、`passlib`、`jwt` 库；`deps.py` 依赖 `services.auth`，`auth.py` 依赖 `services.auth` + `deps` + `schemas`——保持这条单向依赖，别让 `services` 反向 import `api`。

---

## 7. 验收标准（实现完成后逐项核对）

启动：`docker start redis`（确保 Redis 在跑）→ `./venv/Scripts/python.exe -m uvicorn app.main:app --reload --port 8000`

1. **种子**：跑 `seed_admin` 后，`sys_user` 表出现 `admin` 且 `password_hash` 非空。
2. **登录拿到双 token**：
   ```bash
   curl -s -X POST http://127.0.0.1:8000/api/v1/auth/login \
     -H "Content-Type: application/json" \
     -d '{"username":"admin","password":"admin123"}'
   # 返回 {"access_token":...,"refresh_token":...,"token_type":"bearer","expires_in":900}
   ```
3. **`/auth/me` 带 access 返回 200**：`curl -H "Authorization: Bearer <access_token>" http://127.0.0.1:8000/api/v1/auth/me`
4. **refresh 换新成功**：用 `refresh_token` 调 `/auth/refresh` 拿到新双 token。
5. **旧 refresh 重放被拒**：用第 4 步换下来的旧 `refresh_token` 再调 `/auth/refresh` → 401。
6. **logout 后 access 失效**：`/auth/logout`（带原 access）→ 再带原 access 调 `/auth/me` → 401。
7. **错密码 5 次锁定**：连续 5 次错密码登录 → 第 6 次即便密码对也返回锁定错误；等 `LOGIN_LOCK_TTL` 秒后恢复（或 seed 重置）。
8. **`/docs` 出现 Authorize 按钮**，填入 access 后可联调以上接口。

---

## 8. 约束（不要做的事）

- 不要改 `config.py` / `redis.py` / `session.py` / `.env` / 除 4.5、4.6、4.7 之外的其它文件。
- 不要引入新的第三方库（除第 1 节允许的 PyJWT 兜底）。
- 不要把 `JWT_SECRET` 硬编码进代码，一律读 `settings.JWT_SECRET`。
- 不要跳过 `is_deleted` 过滤。
- RBAC / 数据范围（角色→权限）**不在本阶段**，Phase 3 再做；本阶段 `me` 只返回基础字段即可。

实现完成后，请自查：能过第 7 节 1~8 条；`import app.main` 无报错；`/docs` 能看到 `/api/v1/auth/*`。
