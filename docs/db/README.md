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

## 更新 schema.sql

表结构有变动（新增迁移）后重新导出：

```powershell
mysqldump -u zhisu -p --no-data --skip-comments --set-gtid-purged=OFF `
  --default-character-set=utf8mb4 --databases zhisu > docs\db\schema.sql
```

注意 `.gitignore` 目前只忽略 `*.db` 和 `*.sqlite3`，**不忽略 `*.sql`**。也就是说这个目录下的 `.sql` 都能被提交——放表示意的结构快照没问题，但别把带数据的 dump 也丢进来。
