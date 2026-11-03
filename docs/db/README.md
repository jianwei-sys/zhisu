# 数据库基线（schema.sql）

`schema.sql` 是 `zhisu` 库的**仅结构**导出：38 张表，不含任何业务数据，41KB。

## 为什么不直接提交全量 dump

全量 dump 里有三类东西不适合进公开仓库：

1. `sys_user.password_hash`，bcrypt 哈希，能离线暴力破解；
2. 学生档案里的姓名、学号、手机号等个人信息；
3. 各种运行时数据（登录会话、账单、工单），对复现环境没价值。

另外这个项目的表结构本来就有两条可复现路径，不需要 dump 兜底：

- `migrations/` 下的 Alembic 迁移（`0001_initial` 是真实 DDL，不是空基线）；
- `app/scripts/seed_*.py` 负责灌默认角色、权限、楼栋、组织、知识库。

## 从零建库（推荐顺序）

```powershell
cd C:\Users\Administrator\Desktop\zhisu-client-core

# 1. 建库（编码必须 utf8mb4，否则中文和 emoji 会炸）
mysql -u zhisu -p -e "CREATE DATABASE zhisu CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"

# 2. 建表（二选一）
.\venv\Scripts\python.exe -m alembic upgrade head      # 走迁移，可继续演进
mysql -u zhisu -p zhisu < docs\db\schema.sql            # 走快照，一步到位但不含迁移历史

# 3. 灌基础数据
.\venv\Scripts\python.exe -m app.scripts.seed_rbac
.\venv\Scripts\python.exe -m app.scripts.seed_admin
.\venv\Scripts\python.exe -m app.scripts.seed_dorm
.\venv\Scripts\python.exe -m app.scripts.seed_org
.\venv\Scripts\python.exe -m app.scripts.seed_kb

# 4. 知识库文档 + 向量（这一步会重建 Qdrant 集合）
.\venv\Scripts\python.exe scripts\seed_knowledge.py
```

两条路径选一条即可，**不要混用**：用 `schema.sql` 建完库再跑 `alembic upgrade head` 会因为表已存在而报错；已经用 alembic 建过的库不需要再导 schema。

## 如果确实要带数据的 dump

只在两种场景用：给同事一份能直接跑的演示包，或私有仓库备份。

```powershell
# 全量（含数据）：能跑，但不要提交到公开仓库
mysqldump -u zhisu -p --databases zhisu --set-gtid-purged=OFF --default-character-set=utf8mb4 > zhisu-data-20261102.sql

# 只挑基础表带数据（角色、权限、楼栋、房间、床位、知识库文档）
mysqldump -u zhisu -p --no-create-info --complete-insert `
  --set-gtid-purged=OFF zhisu `
  sys_role sys_permission sys_role_permission sys_user_role `
  dorm_building dorm_room dorm_bed `
  kb_category kb_document kb_chunk `
  > seed-data.sql
```

要用的话先把 `password_hash` 统一替换成一个已知口令的哈希，姓名改成「学生001」这类占位值。

## 已脱敏演示数据（demo-data.sql，可提交）

`demo-data.sql` 是**唯一**允许提交进仓库的带数据文件，由 `zhisu-full-20261102-rich.sql` 经脱敏脚本生成（脚本见备份包 `zhisu-backup-20261103/01-db/sanitize_demo.py`，属一次性工具，不进仓库）。

脱敏规则：

- 仅保留 `INSERT` 数据（`schema.sql` 负责建表），不含任何 `CREATE TABLE`；
- `sys_user.password_hash` 全部替换为 `bcrypt('Zhisu@2026')` 的统一哈希，旧哈希无任何残留；
- 剔除 `sys_login_log`（含登录 IP，演示无意义）；
- 其余 25 张表的验收演示数据原样保留（姓名、学号、手机号均为占位假数据，非真实个人信息）。

加载方式（先 schema.sql 建表，再灌数据）：

```powershell
mysql -u zhisu -p zhisu < docs\db\schema.sql
mysql -u zhisu -p zhisu < docs\db\demo-data.sql
```

文件开头已 `SET FOREIGN_KEY_CHECKS=0`，结尾恢复为 1，因此表插入顺序不影响加载。

演示账号（密码 `Zhisu@2026`）：

- `it_admin` 管理员
- `it_tester` 测试员

注意：本文件是 data-only，必须与 `schema.sql` 配套使用；不要用它去覆盖已通过 Alembic 迁移建好的库（会主键冲突），仅用于从结构快照起步的演示环境。

## 更新 schema.sql

表结构有变动（新增迁移）后重新导出：

```powershell
mysqldump -u zhisu -p --no-data --skip-comments --set-gtid-purged=OFF `
  --default-character-set=utf8mb4 --databases zhisu > docs\db\schema.sql
```

注意 `.gitignore` 目前只忽略 `*.db` 和 `*.sqlite3`，**不忽略 `*.sql`**，所以这个目录下的 `.sql` 都会被提交——这正是 `schema.sql` 与 `demo-data.sql` 能随仓库走的原因。但**不要**把全量原始 dump（如 `zhisu-full-20261102-rich.sql` 这类含未脱敏密码哈希的）放进本目录或仓库，原始 dump 只留在桌面备份 zip 里。另外 `.env` 已被仓库根目录的 `.gitignore` 忽略，不会进仓库；回家请 `cp .env.example .env` 自建并改密码。
