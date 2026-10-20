# Phase 10.1 本机跑通 Runbook（RAG 最小闭环）

> 目标：Ollama 本地模型 + Qdrant 向量库 + FastAPI，跑通「知识库 → embedding → 问答」。
> 代码已实现并通过静态验收（`app/ai/*` + `app/api/v1/ai.py`，ai 路由 6 个），本 runbook 只管**运行态**。
> 所有命令在**你自己的 Windows 机器**执行；项目根 `C:\Users\Administrator\Desktop\zhisu-client-core`。

## 步骤分支（勾选式推进）

### A. 安装 Ollama
- [ ] A1 下载 `OllamaSetup.exe`（官方中国镜像 https://ollama.ac.cn ，选 Windows）
- [ ] A2 安装 → **新开终端**验证：`ollama --version`
- [ ] A3 拉嵌入模型：`ollama pull nomic-embed-text`（约 274MB，768 维）
- [ ] A4 拉对话模型：`ollama pull qwen2.5:7b`（约 4.7GB，内存需 ≥8GB；不够改用 `qwen2.5:3b` 并同步改 `.env`）
- [ ] A5 验证服务：浏览器/curl `http://127.0.0.1:11434` 返回 `Ollama is running`

### B. 起 Qdrant（Docker）
- [ ] B1 启动 Docker Desktop（**不随系统自启，每次重启电脑都要手动开**）
- [ ] B2 `docker run -d --name qdrant -p 6333:6333 -p 6334:6334 qdrant/qdrant`
- [ ] B3 验证：`curl http://127.0.0.1:6333/collections` 返回 JSON（含 result.collections）
- [ ] B4 重启电脑后恢复：`docker start qdrant`

### C. 配 `.env`（可选：代码默认值与下列完全一致，不改端口可跳过）
- [ ] C1 在项目根 `.env` 末尾追加（已存在 24 行，追加勿覆盖）：
```
QDRANT_URL=http://127.0.0.1:6333
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen2.5:7b
EMBED_MODEL=nomic-embed-text
LLM_PROVIDER=ollama
LLM_API_KEY=
```

### D. 起后端 + 造数据
- [ ] D1 终端 1（**保持不关**）：
```bash
cd /c/Users/Administrator/Desktop/zhisu-client-core
source venv/Scripts/activate
uvicorn app.main:app --reload
```
- [ ] D2 终端 2（项目根、venv 已激活）：
```bash
python -m app.scripts.seed_rbac   # 确保 kb:read / kb:manage 已绑到角色
python -m app.scripts.seed_kb     # 造 2 分类 + 3 文档（幂等）
```

### E. 验证链
- [ ] E1 `GET http://127.0.0.1:8000/api/v1/ai/health` → `{"qdrant":"ok","ollama":"ok"}`
- [ ] E2 登录宿管拿 token（`POST /api/v1/auth/login`，body `{"username":"manager01","password":"admin123"}`）
- [ ] E3 `POST /api/v1/ai/kb/{doc_id}/embed`（Bearer = manager token）→ `index_status=2`、`chunk_count>0`
      `doc_id` 从 `GET /api/v1/knowledge/documents` 取（seed_kb 造的 3 篇）
- [ ] E4 登录学生（student01/admin123）→ `POST /api/v1/ai/chat` body `{"question":"宿舍安全要注意什么？"}`
      → 返回 `answer` + `chunk_ids`；不应命中「教师值班指引」
- [ ] E5 交叉验证：teacher01 提问 → 能命中「教师值班指引」，不命中「学生宿舍安全须知」
- [ ] E6 `GET /api/v1/ai/chat/sessions/{session_id}/history` → 能看到历史消息

### F. 提交（用户执行，AI 不碰 git）
- [ ] F1
```bash
git add app/ai/ app/api/v1/ai.py app/core/config.py app/services/knowledge.py app/api/v1/__init__.py requirements.txt docs/phase10-ai-spec.md docs/phase10.1-runbook.md docs/ROADMAP.md
git commit -m "feat: Phase10.1 AI 问答库 RAG + LangGraph + Qdrant"
git push
```

## 排障速查
| 现象 | 原因 / 处理 |
|---|---|
| `ollama` 命令找不到 | PATH 未刷新 → 关掉终端重开；或未安装成功 |
| `11434` connection refused | Ollama 服务未起 → 托盘图标右键 / `ollama serve` |
| Qdrant 连不上 / health 报 error | Docker Desktop 没开 → 开 Desktop 后 `docker start qdrant` |
| embed 报 connection refused | Ollama 没跑，或 `EMBED_MODEL` 模型没拉 |
| 维度报错 `expected dim 768` | 用了非 768 维模型 → 必须是 `nomic-embed-text` |
| embed 403 | 用的不是 `kb:manage` 持有者 → 用 manager01/admin |
| chat 403 | 角色没绑 `kb:read` → 重跑 `seed_rbac`，**重新登录**拿新 token |
| chat 答案空/无引用 | 文档未 embed 或 audience 不匹配 → 先跑 E3 |

## 已知实现事实
- Qdrant collection 固定 `zhisu_kb`，维度 768（COSINE）
- point id = `"{doc_id}:{chunk_index}"`，即 `kb_chunk.vector_id` 回填值
- 语义过滤：payload `audience`（列表）+ `building_scope`，复用 P9 数据范围
- `reindex_document` 会先软删旧 chunk、重建、再逐块 embedding 并回填 `vector_id`
- `/ai/health` 无需认证；`/ai/chat*` 需 `kb:read`；`/ai/kb/*` 需 `kb:manage`
