# 智宿项目 · 接手说明书

给「明天要继续做的你 + 帮你写代码的 AI」看。目标：不用翻历史、不用重新摸索，读完这份就能上手改。

最后更新：2026-11-03

---

## 0. 怎么用这份文档

- 只想知道怎么跑起来 → 看第 2 节。
- 要让 AI 改某个功能 → 把第 4 节目录地图、第 5 节契约、第 12 节禁止事项一起丢给它。
- 不知道下一步做什么 → 看第 9 节，按顺序挑。
- 改完发现「接口返回空、403、AI 答不出」→ 先看第 10 节陷阱清单，八成在里面。

---

## 1. 现状（含一个必须知道的坑）

代码是完整的：后端 128 个接口全部实现、57 个测试全绿；前端 28 个页面全部写完、`npm run build` 通过；AI 问答链路实跑可用。

**但数据库里的业务数据已经被清空了。** 截至 2026-11-03，`zhisu` 库只剩这些：

| 表 | 行数 | 说明 |
|---|---|---|
| sys_permission | 28 | RBAC 种子，说明 `seed_rbac` 跑过 |
| sys_role / sys_role_permission | 5 / 69 | 角色与授权 |
| sys_user / sys_user_role | 2 / 2 | `it_admin`、`it_tester` |
| ticket | 1 | 一张测试工单 |
| dorm_*、util_*、kb_*、org_* | 0 | 全空 |

所以现在起服务登录进去，**楼栋页、房间页、账单页、知识库页都是空的**，这不是 bug。要看到有内容的界面，先导 `桌面/zhisu-backup-20261103.zip` 里的 `01-db/zhisu-full-20261102-rich.sql`（26 张表有数据）。

---

## 2. 五分钟跑起来

依赖服务（MySQL 3306、Redis Stack 6379、Qdrant 6333、Ollama 11434）：

```powershell
docker start redis qdrant     # 容器名就叫 redis 和 qdrant
# MySQL 与 Ollama 是本地安装的服务，不是容器
```

后端：

```powershell
cd C:\Users\Administrator\Desktop\zhisu-client-core
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

前端：

```powershell
cd C:\Users\Administrator\Desktop\zhisu-front
npm run dev                    # http://localhost:5173，node_modules 已装好
```

验证三条：

```powershell
curl.exe "http://127.0.0.1:8000/health?deep=1"     # 四项依赖都 true
curl.exe http://127.0.0.1:8000/api/v1/rbac/permissions -H "Authorization: Bearer <token>"
npm run build                                       # 前端类型 + 打包
```

后端启动日志里应该有一行 `✅ AI 对话记忆已切换为 AsyncRedisSaver`。如果是 ⚠️ 或 ❌，说明 Redis 不是 stack 版或口令不对，AI 多轮对话会退化成内存版。

账号：`it_admin`（密码见后端 `.env` 的 `SEED_ADMIN_PASSWORD`）、`it_tester`。学生账号需要自己建（组织域页面可以建）。

⚠️ 回家在一台新机器上重建，必看这四条：

- **`.env` 不进仓库**（被 gitignore）。新机器上 `cp .env.example .env`，把 `MYSQL_PASSWORD`、`REDIS_DSN` 里的密码、`JWT_SECRET` 改成自己的，地址按本机改。`.env.example` 里 `OLLAMA_MODEL` 默认 `qwen2.5:7b`、`EMBED_MODEL` 默认 `nomic-embed-text`，模型名就照这个拉。
- **Ollama 本地装（非容器）**，首次必须拉模型：`ollama pull qwen2.5:7b` 和 `ollama pull nomic-embed-text`，否则 AI 问答与向量入库会直接报错。
- **数据库**：新建 `zhisu` 库后，先 `mysql ... < docs/db/schema.sql` 建表，再 `mysql ... < docs/db/demo-data.sql` 灌演示数据；或走 `alembic upgrade head`（二选一，别混）。`demo-data.sql` 是已脱敏的 data-only 文件，密码统一为 `bcrypt('Zhisu@2026')`，演示账号 `it_admin` / `it_tester`。
- **Redis 必须是 `redis/redis-stack` 镜像**（含 RediSearch），普通 redis 会让 AI 记忆静默退化成内存版——启动日志出现 `✅ AI 对话记忆已切换为 AsyncRedisSaver` 才算正常。

---

## 3. 仓库与版本

| 仓库 | 地址 | 当前提交 | 规模 |
|---|---|---|---|
| 后端 | https://github.com/jianwei-sys/zhisu | `a93e138` | 75 py / 8074 行；测试 7 文件 / 57 用例；3 迁移 / 930 行 |
| 前端 | https://github.com/jianwei-sys/zhisu-front | `fdf61af` | 85 ts/tsx / 11630 行；28 页面；14 api 模块 |

接口总数 77 条路径 / 128 个操作 / 72 个 schema；数据库 38 张表。

---

## 4. 目录地图

### 后端 `zhisu-client-core/`

```
app/
├── main.py                应用装配：中间件、异常处理器、lifespan、路由挂载
├── core/
│   ├── config.py          所有配置项（.env 映射），改端口/模型/密钥看这里
│   ├── envelope.py        EnvelopeRoute：把返回值自动包成 R[T]
│   ├── response.py        R[T] 定义与 trace_id contextvar
│   ├── exceptions.py      BizException 与错误码
│   └── numbering.py       单号生成（日期 + 自增 id 回填）
├── api/v1/
│   ├── deps.py            get_current_user / require_permissions（权限校验入口）
│   ├── auth.py  rbac.py  dorm.py  ticket.py  utility.py
│   ├── message.py  org.py  knowledge.py  ai.py
│   └── __init__.py        统一挂载，加新路由要在这里注册
├── services/              业务逻辑都在这层，路由只做参数与权限
│   ├── rbac.py            ★ resolve_data_scope：五级数据范围的唯一实现
│   ├── dorm.py            楼栋/房间/床位的范围校验与统计重算
│   ├── dorm_assignment.py 入住/调宿/退宿/我的宿舍
│   ├── ticket.py          工单状态机与流转记录
│   ├── utility.py         ★ 表计/抄表/阶梯计费/出账/缴费
│   ├── message.py  org.py  knowledge.py
├── models/                9 个域共 38 张表的 ORM 定义
├── schemas/               请求/响应模型，与前端 types.ts 一一对应
├── ai/
│   ├── graph.py           ★ LangGraph 9 节点编排（改写→分类→检索→重排→生成→护栏）
│   ├── memory.py          ★ AsyncRedisSaver 与内存兜底
│   └── embedding.py       Qdrant 入库与按文档删除
├── ws/manager.py          ★ TopicConnectionManager：Pub/Sub + 离线补推 + 心跳
└── scripts/               seed_rbac / seed_admin / seed_dorm / seed_org / seed_kb / sync_schema
migrations/versions/       Alembic（0001_initial 是真实 DDL，38 表）
tests/                     7 个文件 57 用例
scripts/seed_knowledge.py  知识库文档 + 向量重建（注意：在仓库根目录，不在 app 包内）
docs/                      18 份设计/稽核/交接文档
```

### 前端 `zhisu-front/`

```
src/
├── api/
│   ├── http.ts            ★ axios 实例：信封解包、401 静默刷新重放、统一报错
│   ├── types.ts           与后端 schema 对齐的类型与枚举中文标签
│   ├── auth.ts dorm.ts utility.ts ticket.ts messages.ts org.ts
│   └── knowledge.ts rbac.ts ai.ts system.ts ws.ts
├── store/auth.tsx         登录态、permissions、can(权限码)
├── layouts/AdminLayout    侧边菜单（按权限码过滤）+ 顶栏
├── pages/                 28 个页面，一域一文件（清单见第 7 节）
├── components/ utils/     表格包装、格式化、useWsTopic
└── App.tsx                路由表与 RequireAuth 守卫
scripts/gen-api.py         ★ 重新生成 docs/API.md 与 openapi.json
docs/FRONTEND-SPEC.md      模块需求、状态机、交互规范（改界面前先读）
docs/DEV-PLAN.md           模块进度表与变更日志（新增业务必须更新）
docs/API.md + openapi.json 自动生成，勿手改
```

---

## 5. 核心契约（改代码前必读）

**响应信封**：`/api/v1/*` 一律返回 `{code, message, data, trace_id, timestamp}`，`code=0` 为成功。由 `EnvelopeRoute` 自动包装，业务层直接 `return` 数据对象即可。`/health` 例外，返回裸 JSON。

**鉴权**：`Authorization: Bearer <access_token>`，access 15 分钟。refresh token 在 HttpOnly Cookie，路径限定 `/api/v1/auth/refresh`，请求需 `withCredentials`。刷新会轮换 token，同一 token 二次使用判定为凭证复用 → 整个家族作废。前端 `http.ts` 已用单例 Promise 保证并发只刷一次，**不要在别处再写一套刷新逻辑**。

**权限码**：形如 `域:资源:动作`，管理员为 `["*"]`。路由用 `Depends(require_permissions("dorm:room:write"))`，前端用 `useAuth().can(...)`。`require_permissions` 传多个码是「全部满足」，不是「任一满足」。

**数据范围**：`resolve_data_scope(user, db)` → `ScopeContext{scope, user_id, class_id, college_id, building_ids, room_ids}`。1 本人、2 本班、3 本院、4 楼栋、5 全校。**水电域与宿舍房间域只实现了 1、4、5，2/3 返回空列表**——这是设计选择，别当 bug 反复修。

**分页**：`page`（从 1）+ `size`（默认 20，上限 100），返回纯数组，**没有 total**。前端只能靠「本页是否满页」判断有没有下一页。

**工单状态机**（按钮显隐必须严格按此）：1 待审 →通过→ 2；1 待审 →驳回（必填意见）→ 3；2 →派单（必填处理人）→ 仍 2；2 →完工→ 4；非终态 →取消→ 5。终态 4、5 不再有任何流转按钮。

**权限码与动作的对应**：`POST /tickets` 与 `POST /tickets/{id}/cancel` 用 `ticket:create`；审批/驳回用 `ticket:approve`；派单/完工/删除/修改用 `ticket:manage`。撤消退票在服务层校验「无 `ticket:manage` 者只能撤自己的」。

**阶梯计费口径**：累进分段。免费额度取第一档 `free_quota` 作为月度总免只扣一次；基数 = 用量 − 免费额度；按各档 `[tier_start, tier_end)` 分段乘单价；最后一档 `tier_end` 为空表示无上限。前端只展示、不复算。

---

## 6. 数据库要点

38 张表按域分：认证与权限（sys_*）、宿舍（dorm_*）、工单（ticket*）、水电（util_*）、消息（msg_*, notice, notification）、组织（college, class_info, student_profile, teacher_profile）、知识库（kb_*）、AI 会话（ai_*）。

几个容易弄错的关系：

- 床位不是独立维护的。改房间的 `bed_total` 会触发 `_sync_beds` 自动补齐或回收 `dorm_bed` 记录，缩减时若有人占用会 400。
- 调宿不修改原记录，而是「原记录置退宿（status=2）+ 新建一条 `assign_type=2`」，同一学生会有多条历史。
- 账单挂在房间上（`util_bill.room_id`），不挂学生。学生能看账单是因为 `resolve_data_scope` 把他的在住房间填进 `room_ids`。
- 所有删除都是软删除（`is_deleted`），列表默认过滤。**`sys_user_role` 与 `sys_role_permission` 是纯关联表，没有 `is_deleted` 列**，别在这两张表上写软删过滤（踩过，500）。
- 建表两种方式，二选一不要混：`alembic upgrade head` 或导入 `docs/db/schema.sql`。已有库加迁移前若 `alembic_version` 缺失，先 `alembic stamp head`。
- 仓库里只提交脱敏数据：`docs/db/schema.sql`（建表）+ `docs/db/demo-data.sql`（脱敏演示数据，密码已统一替换为 `bcrypt('Zhisu@2026')`）。全量原始 dump（含未脱敏密码哈希，如 `zhisu-full-20261102-rich.sql`）只放在桌面备份 zip 里，**不要**提交进仓库。

---

## 7. 功能矩阵：哪些能跑、哪些会空

| 域 | 后端 | 前端页面 | 现在能不能跑 |
|---|---|---|---|
| 认证 | 5 个接口 | LoginPage | 能 |
| RBAC | 8 个接口 | PermissionsPage | 能（权限数据在） |
| 宿舍 | 楼栋/房间/床位/入住/调宿/退宿/我的宿舍 | BuildingsPage、RoomsPage、AssignmentsPage、StudentDormPage | 接口能，列表空（无数据） |
| 工单 | CRUD + 5 种流转 + 流转记录 | TicketsPage、TicketDetailPage、StudentRepairPage | 能（有 1 张工单） |
| 水电 | 表计/抄表/单价/出账/缴费 22 个接口 | UtilityMetersPage、UtilityBillsPage、UtilityPricesPage、StudentBillsPage | 接口能，列表空 |
| 消息 | 公告/站内信/留言板 | NoticesPage、NotificationsPage、ThreadsPage、StudentMessagesPage、StudentNoticesPage | 能（无历史数据） |
| 组织 | 学院/班级/学生/教师 | CollegesPage、ClassesPage、StudentsPage、TeachersPage | 能（无历史数据） |
| 知识库 | 分类/文档/切片/重建索引 | KnowledgeCategoriesPage、KnowledgeDocumentsPage | 能（无文档，需先 seed） |
| AI | 问答、SSE、会话历史、健康 | AiChatPage | 需先跑 `seed_knowledge.py` 才有内容可答 |
| 实时 | WebSocket | utils/useWsTopic、api/ws.ts | 能 |

---

## 8. 最近三次改动（新代码，风险集中在这）

**10-27 缺陷清算**：19 条 bug，含 P0 三条（AI 会话越权、宿舍住宿主线缺失、迁移基线是空壳）、阶梯计费、账单单账期并发、编号碰撞、reindex 旧向量残留、权限缓存熔断、WS 在线集合 TTL。修法记录在 `docs/bug-audit-20261027.md`。

**10-28 RBAC 补接口**：新增 `GET /rbac/permissions`、`GET /rbac/roles/{id}/permissions`、`GET /rbac/users/{uid}/roles`、`GET /rbac/users?keyword=`；`/rbac/me/permissions` 增加 `is_superuser`；修掉 `assign_perm_to_role` 里对 `sys_user_role` 误用 `is_deleted` 的 500。

**11-02 学生端三处修复**（详见 `docs/student-scope-20261102.md`）：
1. 水电域补 scope=1：`ScopeContext` 新增 `room_ids`，账单/缴费/表计按在住房间过滤。同时修掉 `UtilPayment.bill_id` 被当成楼栋 id 比较的 bug（楼栋范围缴费一直为空）。
2. 宿舍：`list_rooms` / `get_room` 对 scope=1 只放行本人在住房；`/dorm/assignments/me` 直接返回 `building_name`、`room_no`、`bed_no`。
3. 权限：新增 `ticket:create`，`POST /tickets` 与撤销改用它；学生角色补齐 7 条权限。

**这三块是最新的代码，也是最可能有问题的地方。** 尤其第 1 条只做过服务层验证（临时库），没经过 HTTP 层；第 2、3 条没在真实登录态下点过。

---

## 9. 下一步待办（按顺序，每条带验收）

**P0-1 把界面真跑一遍（最该先做）**

代码能编译不等于能用。28 个页面还没有人逐个点过。重点四处：

- AI 问答：首字延迟、点「停止生成」、刷新后能否恢复会话、`needs_human` 提示是否正确
- 水电：抄表 → 出账 → 缴费全链路，金额对不对，重复出账是否 409
- 工单：每个状态下按钮是否只出现该出现的，驳回不填意见是否被拦
- 学生端：登录后我的宿舍显示「1号楼 101 1」而不是 `#1`，我的账单能看到自己房间的账单

验收：以上四处逐条操作一遍，记下对不上的地方再改。

**P0-2 三个契约缺口**

- 列表加 total（或前端改无限滚动，二选一）
- `GET /tickets` 加 `status` 参数（现在前端下拉是摆设）
- 加统计接口（`GET /stats/overview` 之类），替换概览页「拉列表取长度」的做法

改完必须重跑 `scripts/gen-api.py` 刷新前端 `docs/API.md`。

**P1-1 工程化**

加 CI（`pytest tests -q` + `ruff check app tests` + 前端 `npm run build`），装 ruff/black（`pyproject.toml` 里配好了规则但 venv 没装），补 `.pre-commit-config.yaml`。

**P1-2 部署**

后端 Dockerfile（非 root + uvicorn）、前端构建产物交 nginx，注意 `location = /api/v1/ws` 要单独配 WebSocket 升级。上线前把所有密钥换掉。

**P2 功能延展**

调宿界面（后端 `transfer` 已就绪，前端只做了入住退宿）、教师端页面、移动端 H5、报表导出、按姓名搜用户的通用接口（现在只有 `/rbac/users?keyword=`，住宿分配与派单还在手填 `user_id`）。

---

## 10. 陷阱清单

**改代码容易被误改的**

1. `_util_scope_where` 必须按「表 + 列名」分派，不能只按 `class_`：`UtilPayment.bill_id.class_` 是 `UtilPayment` 而不是 `UtilBill`，按 class_ 判断会把 bill_id 当房间集合比。
2. `sys_user_role` / `sys_role_permission` 没有 `is_deleted`，别加软删条件。
3. SSE 只有 `data: {json}`，事件类型在 JSON 的 `type` 里；前端不能用 `EventSource`（带不了 Authorization 头）。
4. AI 记忆必须 `AsyncRedisSaver`：同步客户端在这台 Redis 上 AUTH 握手会失败；Redis 必须是 `redis/redis-stack` 镜像，否则静默退化成内存版。
5. 刷新令牌并发：必须共享同一次刷新，否则自己把自己判成凭证复用、整族作废。
6. 出账并发靠行锁（`SELECT ... FOR UPDATE`），不要改成唯一索引——`util_bill` 是软删表，索引会把已删记录算进约束。
7. `require_permissions` 多个参数是「全部满足」，想做「任一满足」得自己写依赖。

**环境坑**

8. 端口 8000 报 `WinError 10013` 不是权限问题，是上一次 uvicorn 没关干净。先 `netstat -ano | findstr :8000`。
9. `docker exec` 紧跟 `docker run` 会撞上 Redis Stack 的模块加载窗口，报连接被拒。等日志出现 `Ready to accept connections tcp` 再连。
10. Docker 拉镜像走不通时，Docker Desktop 要单独配代理（本机 HTTP 代理在 127.0.0.1:7891），git 能通不代表 docker 能通。
11. 两个 pytest 同时跑会抢同一个 `zhisu_test` 库，锁等待能把 26 秒拖成 7 分钟。跑测试前确认只有一个在跑。
12. 前端 `.env` 没有，接口地址写死在 `vite.config.ts` 的代理里（`127.0.0.1:8000`）。后端换端口要同步改这里。
13. 知识库文档清空后，Qdrant 里的向量就是孤儿数据，AI 会引用不存在的文档。跑 `scripts/seed_knowledge.py` 重建。

---

## 11. 改代码的固定流程

1. 改动前留快照：把要改的文件 `cp` 到 `.workbuddy/backups/<日期>-<主题>/`，改坏能一键回退。
2. 后端改完跑 `.\venv\Scripts\python.exe -m pytest tests -q -p no:logging`，保持全绿（`test_sse_smoke` 需真实 Ollama，单独跑）。
3. 前端改完跑 `npm run build`，`tsc -b` 必须过。
4. 接口有增减或权限码变化 → 跑 `zhisu-front/scripts/gen-api.py` 重新生成 `API.md` 与 `openapi.json`。
5. 新增业务 → 更新前端 `docs/DEV-PLAN.md` 的模块进度表与变更日志。
6. 涉及数据范围 → 至少用临时库验证一遍学生/宿管/管理员三种身份，别只测管理员。
7. 提交信息写清「为什么」，不要只写「修改」。

---

## 12. 禁止事项

- 不要为了赶进度在前端造假数据或 mock 接口。接口没通就显示空态。
- 不要绕过 `resolve_data_scope` 自己写权限判断，数据范围一旦分散实现必然漏。
- 不要手改 `docs/API.md` 与 `openapi.json`，它们是生成物。
- 不要把 `.env`、`env.backend.txt`、以及未脱敏的全量数据库 dump 提交到仓库。已脱敏的 `docs/db/demo-data.sql` 除外。
- 不要用 `git push -f` 覆盖远程历史。
- 不要在生产配置里保留演示账号与默认口令。

---

## 13. 文档索引

| 想看什么 | 去哪 |
|---|---|
| 新机器怎么装起来 | 备份包 `05-docs/RESTORE.md` |
| 各类 bug 怎么修的 | `docs/bug-audit-20261027.md` |
| 学生端范围与权限 | `docs/student-scope-20261102.md` |
| 建库与导数据 | `docs/db/README.md` + `docs/db/schema.sql` |
| 各阶段设计规格 | `docs/phase2~10*-spec.md` |
| 项目全景盘点 | `docs/project-survey-20261027.md` |
| 前端模块需求与交互 | 前端 `docs/FRONTEND-SPEC.md` |
| 进度与变更日志 | 前端 `docs/DEV-PLAN.md` |
| 128 个接口与权限码 | 前端 `docs/API.md` |
| 系统怎么运维 | `docs/RUNBOOK.md` |
