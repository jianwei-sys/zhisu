# 智宿后端 / Zhisu Server

智宿（Zhisu）是一套 **AI + 宿舍综合管理系统**，面向高校宿舍场景，覆盖学生、教师、管理员三类角色，提供住宿管理、报修工单、水电计量、消息通知、知识库与 AI 助手等能力。本仓库为后端服务（FastAPI）。

## 技术栈

- **语言 / 运行时**：Python >= 3.14（开发环境实测 3.14.2）
- **Web 框架**：FastAPI + Uvicorn（含 `[standard]` 扩展）
- **数据建模**：SQLAlchemy 2.0（异步 `asyncio`）+ aiomysql 驱动
- **关系数据库**：MySQL 9.7（本机运行，库名 `zhisu`）
- **缓存 / 会话**：Redis 7（Docker 容器运行）
- **认证**：JWT 双 Token（Access + Refresh），会话态存于 Redis
- **（规划中）AI**：LangChain / LangGraph、向量检索（M5 阶段接入）
- **（规划中）实时**：WebSocket 通道（`app/ws`）
- **前端**：React（独立仓库，未含于本后端）

## 目录结构

```
zhisu-client-core/
├── app/                      # 应用源码
│   ├── main.py               # 应用入口（ASGI app、lifespan）
│   ├── core/                 # 配置与基础设施（config、路径定位）
│   ├── db/                   # 数据库连接（SQLAlchemy session、Redis 连接池）
│   ├── models/               # ORM 模型（11 文件，38 张表，按业务域划分）
│   ├── schemas/              # Pydantic 请求/响应模型
│   ├── repositories/         # 数据访问层（封装 ORM 查询）
│   ├── services/             # 业务逻辑层
│   ├── api/                  # 路由层（APIRouter 挂载点）
│   ├── ws/                   # WebSocket 通道
│   ├── tasks/                # 后台任务 / 定时任务
│   └── ai/                   # AI 能力集成（规划中）
├── alembic/                  # 数据库迁移（versions/ 已建，迁移待生成）
├── docker/
│   └── docker-compose.yml    # Redis 服务定义
├── tests/                    # 测试（pytest）
├── data/                     # 本地数据 / 导出（运行时生成）
├── uploads/                  # 文件上传落盘目录
├── venv/                     # Python 虚拟环境（已被 .gitignore 忽略）
├── .env.example              # 环境变量模板
├── .gitignore
├── pyproject.toml            # 项目元数据与工具配置（ruff / black / pytest）
└── requirements.txt          # 依赖清单（分批分组）
```

## 环境要求

| 组件 | 版本 / 说明 | 运行方式 |
| --- | --- | --- |
| Python | >= 3.14（实测 3.14.2） | 本机 |
| MySQL | 9.7（库名 `zhisu`，已建 38 张表） | 本机 Windows 服务 |
| Redis | 7-alpine | Docker 容器 |
| Docker Desktop | 任意较新版本 | 本机，需手动启动守护进程 |

> ⚠️ 注意：MySQL 9.x 已移除 `mysql_native_password`，使用 `caching_sha2_password`。`aiomysql` 连接时如遇认证问题，需确认账号认证插件与连接参数（必要时配置 SSL / 公钥交换）。本项目的 `.env` 采用**组件式**填写 MySQL 账号，口令中的 `@ # /` 等特殊字符由框架自动 URL 编码，无需手动处理。

## 快速开始

### 1. 创建并激活虚拟环境

```bash
# 在项目根目录执行
python -m venv venv

# Git Bash 激活：
source venv/Scripts/activate
# 或 PowerShell 激活：
# .\venv\Scripts\Activate.ps1
```

> Windows 上若 `python` 指向错误版本，请使用 `py -3.14 -m venv venv` 显式指定解释器。

### 2. 安装依赖

```bash
pip install -r requirements.txt
```

依赖按 `requirements.txt` 分组（Web 底座 / 数据层 / 认证 / AI / 工程化），AI 相关包默认注释，待 M5 阶段再装。

### 3. 配置环境变量

```bash
cp .env.example .env
```

编辑 `.env`，**至少**完成三件事：

- 确认 `MYSQL_USER` / `MYSQL_PASSWORD`。本机 MySQL 9.7 实测**只有 `root` 账号**（不存在 `zhisu` 账号），因此默认填 `MYSQL_USER=root` + 你的 root 密码。
  若想用最小权限的专用账号，先用 root 执行：

  ```sql
  CREATE USER 'zhisu'@'localhost' IDENTIFIED BY '你的密码';
  GRANT ALL PRIVILEGES ON zhisu.* TO 'zhisu'@'localhost';
  FLUSH PRIVILEGES;
  ```

  再把 `.env` 的 `MYSQL_USER` 改回 `zhisu`。
- 将 `JWT_SECRET` 从占位值改为随机字符串（长度 >= 32）：

  ```bash
  python -c "import secrets; print(secrets.token_urlsafe(48))"
  ```

> **MySQL 9.x 必装 `cryptography`**：MySQL 9 默认 `caching_sha2_password`，PyMySQL/aiomysql 做完整认证时要用它做 RSA 公钥加密。缺了会抛
> `RuntimeError: 'cryptography' package is required for sha256_password or caching_sha2_password auth methods`。
> `requirements.txt` 数据层分组已包含，若单独排查可直接 `pip install cryptography`。

### 4. 启动 Redis（Docker）

```bash
# 方式一：直接运行（口令需与 .env 的 REDIS_DSN 保持一致，默认 123456）
docker run -d --name redis -p 6379:6379 redis:7-alpine redis-server --requirepass 123456

# 方式二：使用 compose（口令以 docker/docker-compose.yml 为准）
docker compose -f docker/docker-compose.yml up -d
```

> 本机未安装原生 Redis（Redis 官方无 Windows 版本），统一走 Docker。确保 Docker Desktop 已启动守护进程。

### 5. 启动后端服务

```bash
uvicorn app.main:app --reload --port 8000
```

启动后访问：

- **交互式 API 文档**：http://127.0.0.1:8000/docs
- **OpenAPI JSON**：http://127.0.0.1:8000/openapi.json

### 6. 验证

- Redis 连通：容器内执行 `redis-cli -a 123456 ping` 应返回 `PONG`；
- 应用启动日志应出现 `✅ Redis 已连接` / `✅ MySQL 已连接`（`echo=dev` 时还会打印 SQLAlchemy 的 SQL 日志，属正常）；
- `GET /health` 应返回 `{"status":"ok","app_env":"dev"}`。

> **重启电脑后 Redis 会掉线**：Docker Desktop 的守护进程不随系统自启，容器会变成 `Exited`，
> 表现是应用启动时打印 `❌ Redis 连接失败: Connection refused`。
> 排查与恢复：
>
> ```bash
> docker ps -a --filter name=redis      # 看 STATUS 是否 Exited
> docker start redis                    # 重新拉起已存在的容器（无需重新 run）
> ```

## 配置项说明（`.env`）

| 变量 | 说明 | 默认 / 示例 |
| --- | --- | --- |
| `APP_ENV` | 运行环境 | `dev` |
| `MYSQL_HOST` / `MYSQL_PORT` | MySQL 地址 | `127.0.0.1` / `3306` |
| `MYSQL_USER` / `MYSQL_PASSWORD` | 库账号 | `root` / 你的密码（本机实测只有 root；可另建 `zhisu` 专用账号） |
| `MYSQL_DB` | 数据库名 | `zhisu` |
| `REDIS_DSN` | Redis 连接串 | `redis://:123456@127.0.0.1:6379/0` |
| `JWT_SECRET` | JWT 签名密钥（>= 32 位随机串） | 占位，必须修改 |
| `JWT_ALG` | 签名算法 | `HS256` |
| `JWT_ACCESS_TTL` | Access Token 有效期（秒） | `900`（15 分钟） |
| `JWT_REFRESH_TTL` | Refresh Token 有效期（秒） | `604800`（7 天） |

> `.env` 已在 `.gitignore` 中，不会被提交。生产环境务必使用独立高强度密钥与独立 Redis 实例。

## 数据模型（38 张表）

ORM 模型位于 `app/models/`，按**业务域**划分为 9 个文件（外加 `base.py` 基类与 `__init__.py` 统一导出，共 11 个文件）：

| 文件 | 业务域 | 表数 |
| --- | --- | --- |
| `system.py` | 系统：用户 / 角色 / 权限 / RBAC / 字典 / 配置 / 日志 | 9 |
| `org.py` | 组织：学院 / 班级 / 学生档案 / 教师档案 | 4 |
| `dorm.py` | 宿舍：楼栋 / 房间 / 床位 / 住宿分配 | 4 |
| `ticket.py` | 工单：报修 / 流转 / 附件 | 3 |
| `utility.py` | 水电：计量表 / 读数 / 账单 / 缴费 / 单价 | 5 |
| `message.py` | 消息：私信会话 / 回复 / 公告 / 通知 | 4 |
| `knowledge.py` | 知识库：分类 / 文档 / 切片 | 3 |
| `ai.py` | AI：会话 / 消息 / 引用 / 坏案例 / 热门问题 | 5 |
| `common.py` | 通用：文件 | 1 |

所有表统一继承 `app/models/base.py` 的 `Base`，并混用审计 Mixin（`CreateMixin` / `UpdateMixin` / `TimestampMixin` / `SoftDeleteMixin`），即每张表默认带 `create_by` / `create_time` / `update_by` / `update_time` / `is_deleted` 等审计字段，并采用逻辑删除。

> **数据库初始化状态**：开发阶段 38 张表已在 `zhisu` 库建立（通过 MySQL 客户端执行建表脚本）。`alembic/` 目录已就位（`versions/` 当前为空），结构演进后续通过 `alembic revision --autogenerate` 管理。

## 认证设计

采用 **JWT 双 Token** 方案：

- **Access Token**：短期（默认 15 分钟），用于接口鉴权；
- **Refresh Token**：长期（默认 7 天），用于轮换 Access Token；
- 会话态、Token 轮换与重放检测存于 **Redis**；
- 权限模型为 **RBAC + 数据范围**（角色 → 权限，用户 → 角色）。

## 分层架构

请求处理自上而下分层，保持单向依赖：

```
api/  (路由) → services/ (业务) → repositories/ (数据访问) → models/ (ORM)
                   ↑
                db/ (session / redis)
                core/ (config)
```

- `schemas/`：跨层数据契约（Pydantic）；
- `ws/`：WebSocket 实时通道；
- `tasks/`：后台 / 定时任务；
- `ai/`：AI 能力集成（规划中）。

## 开发规范

- **代码风格**：`ruff`（行宽 100，目标 py314，规则 E/F/I）+ `black`（行宽 100）。

  ```bash
  ruff check app tests
  black app tests
  ```

- **测试**：`pytest`（异步模式 auto），用例置于 `tests/`。

  ```bash
  pytest
  ```

- **依赖管理**：新增依赖请同步写入 `requirements.txt` 对应分组，并确认 Python 3.14 wheel 可用性。

## 路线图

- [x] 项目脚手架与分层结构
- [x] 38 张表 ORM 模型
- [ ] 认证模块（双 Token：schemas / services / api）
- [ ] 各业务域 CRUD 接口（system / org / dorm / ticket / utility / message）
- [ ] Alembic 迁移初始化与首版 migration
- [ ] AI 模块（LangChain / LangGraph / 向量检索，M5 阶段）
- [ ] WebSocket 实时通道（ws/）
- [ ] 前端 React 对接（独立仓库）

## 常见问题

**Q：`pip install` 报 `bcrypt` 相关错误？**

A：`passlib` 与 `bcrypt>=4.1` 不兼容，已在 `requirements.txt` 中将 `bcrypt` 锁定为 `4.0.1`。

**Q：Windows 下没有 Redis？**

A：Redis 官方不提供 Windows 原生版本，本项目统一用 Docker 运行（见「快速开始」第 4 步）。

**Q：连 MySQL 报认证 / 编码错误？**

A：确认 `.env` 用组件式填写账号（不要手写整串 DSN，特殊字符会被自动编码）；MySQL 9.x 使用 `caching_sha2_password`，确保账号认证插件匹配。

**Q：Alembic 迁移怎么开始？**

A：当前 `alembic/versions/` 为空，需先补全 `alembic.ini` 与 `env.py` 指向 `app.models` 的 `Base.metadata`，再执行 `alembic revision --autogenerate -m "init"` 生成首版迁移。
