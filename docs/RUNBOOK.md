# 智宿后端 本地运行与部署 Runbook

> 配套 `docker/docker-compose.yml`（mysql + redis + backend + nginx + qdrant + ollama）。

## 一、本地最小依赖（不用 Docker 时）

AI 问答（Phase 10）**必须**本机具备：

- MySQL 8.0
- Redis 7（口令见 `.env` 的 `REDIS_DSN`）
- Qdrant（默认 `http://127.0.0.1:6333`）
- Ollama（默认 `http://127.0.0.1:11434`），并拉取模型：
  ```bash
  ollama pull nomic-embed-text   # 向量化
  ollama pull qwen2.5:7b         # 本地推理（或改用云端 LLM）
  ```

## 二、配置

```bash
cp .env.example .env
# 编辑 .env：至少设置 MYSQL_PASSWORD / REDIS_DSN / JWT_SECRET（prod 需 >=32 位随机串）
```

## 三、数据库迁移（重要）

`0001_initial` 已从空基线改为**真实 DDL 基线**：内含 38 张表的 `CREATE TABLE`，可以直接把空库建起来。
它刻意不含 `sys_user.perms_hash`，该列由 `0002_perms_hash` 追加，保证全新库按 0001 → 0002 升级后与线上结构一致。

**全新空库**

```bash
alembic upgrade head        # 0001 建表 + 0002 加列
```

**已有历史库（表已存在，必须走 stamp）**

```bash
alembic stamp head          # 只写版本号，不执行任何 DDL
```

> 本机 `zhisu` 库当前**没有 `alembic_version` 表**（历史上被 `sync_schema` 重建过），
> 请先执行 `alembic stamp head` 标记到 `0002_perms_hash`，之后才能安全用 `alembic upgrade head`；
> 否则新基线会因表已存在而报错。

**新增表/列**：手写迁移并人工 review，**禁止盲跑 `alembic revision --autogenerate`**。

> 存量用户 `perms_hash` 为 NULL，登录/鉴权比对时会跳过，不影响旧 token；首次登录后自动写入。

## 四、启动后端（虚拟环境）

```bash
python -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

健康检查：`GET /health` → `{"status":"ok","checks":{"mysql":true,"redis":true}}`

API 文档：`GET /docs`

## 五、一键 Docker 编排

```bash
docker compose -f docker/docker-compose.yml up -d --build
# 首次拉取模型（compose 不自动执行）：
docker compose -f docker/docker-compose.yml exec ollama ollama pull nomic-embed-text
docker compose -f docker/docker-compose.yml exec ollama ollama pull qwen2.5:7b
```

- 后端：`http://localhost:8000`（nginx 反代 `:80` → backend）
- WebSocket：`ws://localhost/api/v1/ws/notifications?token=<access_token>`
- 前端跨域调用 API 走 `:80/api/`，注意携带 Cookie 时需 `credentials: include`

## 六、统一响应约定（前端对接）

所有接口成功返回：

```json
{ "code": 0, "message": "ok", "data": <业务数据>, "trace_id": "...", "timestamp": "..." }
```

错误返回同形信封，`code` 为业务错误码（`40100` 未授权、`40300` 无权限等），
HTTP 状态码仍保留语义（401/403/422/500）。登录/刷新把 `refresh_token` 种在
HttpOnly Cookie（`/api/v1/auth/refresh` 路径），前端无需读取，静默续期即可。
