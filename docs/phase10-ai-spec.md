# 智宿 Phase 10 规格：AI 问答库（RAG + LangGraph）

> 状态：待实现。本规格是 Codex / 主 agent 实现的唯一依据。
> 决策已拍板（2026-10-19）：框架 **LangChain + LangGraph**；向量库 **Qdrant（Docker）**；
> LLM **本地模型为主（Ollama）+ 云端 key 兜底**；依赖已装；组件必须含 **memory / prompts / llm**；
> 范围采用**最小闭环先打通**（embedding 回填 + 基础 RAG 问答 + 对话记忆），自动化流/Agent 留 Phase 10.2。

## 1. 目标

把 Phase 9 已切好但未向量化的 `kb_chunk` 变成可被语义检索的知识，基于 LangGraph 编排一个 RAG 问答服务：
- 用户（学生/教师/宿管）用自然语言提问，系统从知识库检索相关切片，结合对话记忆生成回答。
- 回答受 `audience` / `building_scope` 数据范围约束（与 Phase 9 一致）。
- 复用 Phase 3 的 `require_permissions` + `resolve_data_scope`，不另造权限轮子。

## 2. 架构总览

```
HTTP /api/v1/ai/chat
        │
        ▼
┌─────────────────────────── LangGraph StateGraph ───────────────────────────┐
│  START → [retrieve] → [generate] → END                                      │
│            │              │                                                 │
│            │              └─ 用 prompts/qa + memory(对话历史) + context       │
│            ▼                                                                │
│      Qdrant retriever (payload filter: audience / building_scope)           │
└─────────────────────────────────────────────────────────────────────────────┘
        │                                  │
        ▼                                  ▼
  app/ai/llm (Ollama/云端)          Qdrant (Docker, collection=zhisu_kb)
  app/ai/prompts/*                  kb_chunk.vector_id 回填 = Qdrant point id
  app/ai/memory (checkpointer)
```

## 3. 组件设计

### 3.1 llm —— 模型抽象层 `app/ai/llm.py`
- 统一接口 `BaseChatModel`（langchain `BaseChatModel` 子类或封装函数 `chat(messages)->str`）。
- `LocalLLM`：`langchain_community.chat_models.ChatOllama`，`model=settings.OLLAMA_MODEL`、`base_url=settings.OLLAMA_BASE_URL`。本地模型**不需要 key**。
- `CloudLLM`：`langchain_openai.ChatOpenAI`（OpenAI 兼容），`api_key=settings.LLM_API_KEY`、`base_url=settings.LLM_BASE_URL`（兜底/真模型测试用，省着用）。
- 工厂 `get_llm()`：读 `settings.LLM_PROVIDER`（`"ollama"` 默认 / `"cloud"`），返回对应实例。
- **绝不硬编码 key**，全部走 `.env` / `app/core/config.py`。

### 3.2 prompts —— 提示词管理 `app/ai/prompts/`
- `system_prompt.jinja2`（或 `.txt`）：宿管助手人设 + 回答约束（只基于知识库、不编造、标注来源文档）。
- `qa_prompt.jinja2`：`context` + `chat_history` + `question` 三段式，渲染后喂 LLM。
- `condense_prompt.jinja2`（可选）：多轮时把历史压缩成独立问题。
- 用 langchain `PromptTemplate` / `ChatPromptTemplate` 加载，目录 `app/ai/prompts/` 已预留。

### 3.3 memory —— 对话记忆 `app/ai/memory.py`
- 用 `langgraph` 的 **checkpointer** 按 `session_id` 持久化对话状态（最小闭环先用 `MemorySaver` 内存版打通，预留 `RedisSaver` 扩展点，注释说明替换方式）。
- 状态含 `messages`（langchain `BaseMessage` 列表），实现多轮上下文。
- 历史查询接口：`GET /chat/sessions/{id}/history` 从 checkpointer / DB 读出。

### 3.4 retriever —— 向量检索 `app/ai/retriever.py`
- `QdrantVectorStore`（`langchain_community.vectorstores.Qdrant`），collection=`zhisu_kb`。
- embedding：`OllamaEmbeddings(model=settings.EMBED_MODEL, base_url=settings.OLLAMA_BASE_URL)`（本地，省 key）。默认 `nomic-embed-text`（768 维）。
- `similarity_search(query, k=4, filter=payload_filter)`：
  - `payload_filter` 由 `resolve_data_scope` 推导：`audience` 含用户角色（student/teacher）；`scope>=4` 且 `building_ids` 非空时叠加 `building_scope` 命中（Qdrant `match.any` / `has_id`）。
  - 匿名/低权限默认只看 `audience` 匹配项。

### 3.5 graph —— 编排 `app/ai/graph.py`
- `StateGraph` 状态：`{"messages": list, "question": str, "context": list, "session_id": str}`。
- Nodes：`retrieve`（调 retriever 取 top-k → `context`）、`generate`（用 `qa_prompt` + `memory` 调 `get_llm()` 生成）。
- Edges：`START→retrieve→generate→END`。checkpointer 绑定 `session_id`。
- 返回最终 answer + 引用的 `chunk_ids`（用于前端展示来源）。

## 4. 数据层与配置改动

### 4.1 升级 reindex（embedding 真正落地）
- `app/services/knowledge.py` 的 `reindex_document`：在 Phase 9 切块基础上，对每个 chunk 调 `OllamaEmbeddings` 生成向量，写入 Qdrant（`upsert`，point id = `f"{doc_id}:{chunk_index}"`，payload 含 `doc_id/chunk_index/audience/building_scope/section_title/category_id/content`）。
- 回填 `kb_chunk.vector_id = point_id`、`index_status=2`；失败 `index_status=3` + `index_error`。
- `seed_kb.py` 跑切片后自动触发 embedding（可开关，默认开）。

### 4.2 新增配置（`app/core/config.py`，对应 `.env`）
| 变量 | 默认 | 说明 |
|---|---|---|
| `QDRANT_URL` | `http://127.0.0.1:6333` | Qdrant 地址（Docker 映射 6333） |
| `QDRANT_API_KEY` | 空 | 本地可不设 |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Ollama 服务地址 |
| `OLLAMA_MODEL` | `qwen2.5:7b` | 本地对话模型（用户 `ollama pull`） |
| `EMBED_MODEL` | `nomic-embed-text` | 本地 embedding 模型 |
| `LLM_PROVIDER` | `ollama` | `ollama` / `cloud` |
| `LLM_API_KEY` | 空 | 云端兜底 key（用户填 `.env`，省着用） |
| `LLM_BASE_URL` | 空 | 云端 OpenAI 兼容 base_url |

> **密钥红线**：`LLM_API_KEY` 只从 `.env` 读取，代码不出现明文；`.env` 已在 `.gitignore`。

### 4.3 表结构
- **不改表**。`kb_chunk.vector_id` 已存在，Phase 10 仅回填，不新增列（向量存 Qdrant，不落 MySQL）。符合 ROADMAP「原则上不改表」。

## 5. API 路由 `app/api/v1/ai.py`（前缀 `/api/v1/ai`）

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| POST | `/chat` | `kb:read` | 体 `{session_id?, question, stream?}`；返回 answer + 引用 chunk_ids；多轮靠 session_id |
| POST | `/chat/sessions` | `kb:read` | 新建会话，返回 session_id |
| GET | `/chat/sessions/{id}/history` | `kb:read` | 读对话历史 |
| POST | `/kb/{doc_id}/embed` | `kb:manage` | 对单文档触发 embedding 入库（=升级版 reindex） |
| POST | `/kb/reindex-all` | `kb:manage` | 全量重嵌入（限频/限管理用） |
| GET | `/health/ai` | 公开 | 探活：Ollama / Qdrant 连通性 |

- 注册方式照 `app/api/v1/org.py` 的 `APIRouter` + `add_api_route` 闭包写法，在 `__init__.py` `include_router`。
- 路由数 = **6**。

## 6. 文件清单

**新增**
- `app/ai/__init__.py`（已有，补导出）
- `app/ai/llm.py`
- `app/ai/prompts/system_prompt.jinja2`、`qa_prompt.jinja2`、`condense_prompt.jinja2`
- `app/ai/memory.py`
- `app/ai/retriever.py`
- `app/ai/graph.py`
- `app/api/v1/ai.py`
- `docs/phase10-ai-spec.md`（本文件）

**修改**
- `app/api/v1/__init__.py`（挂 `ai_router`）
- `app/core/config.py`（§4.2 新变量）
- `app/services/knowledge.py`（`reindex_document` 升级 embedding）
- `requirements.txt`（第四批 AI 依赖从注释改为正式行：langchain / langchain-community / langgraph / langgraph-checkpoint / qdrant-client / ollama / tiktoken；移除 faiss-cpu 注释）
- `.env.example`（补 §4.2 变量，注明 `LLM_API_KEY` 可选）

## 7. 关键约束（违反即返工）

1. **禁改 `app/models/*`**、不新建 Alembic 迁移。`vector_id` 仅回填。
2. **key 红线**：`LLM_API_KEY` 只从 `.env` 读，绝不硬编码/提交。
3. **本地优先**：默认 `LLM_PROVIDER=ollama`，无 key 也能跑通（用 Qdrant 检索 + 本地模型生成）；云端 key 仅兜底/测试。
4. **数据范围**：检索 payload filter 必须复用 `resolve_data_scope` 推导的 audience / building_scope，不能越权返回他人文档切片。
5. **create_by 范式**：`kb_chunk.vector_id` 回填属系统行为，不涉及 create_by；`kb_document` 的 create_by 仅在原文档创建/更新时置（Phase 9 已正确）。
6. **软删**：被软删的文档/chunk 不应被检索（reindex 跳过 `is_deleted`，Qdrant upsert 时同步处理；查询 filter 加 `is_deleted=false` 等价条件或 reindex 时不纳入）。
7. **不调外部向量服务以外的事**：embedding 用本地 Ollama，不调用任何云端 embedding/LLM（除非 `LLM_PROVIDER=cloud` 且用户配了 key）。
8. **路由数 = 6**，前缀 `/api/v1/ai`，注册方式照 org.py。

## 8. 验收清单

**静态（主 agent 做）**
- [ ] `py_compile` 全部新文件通过
- [ ] import 冒烟：`app.ai.*` / `app.api.v1.ai` 无错；`ai_router` 路由数 = 6
- [ ] `requirements.txt` AI 依赖已从注释改为正式行；`faiss-cpu` 注释移除
- [ ] grep 确认 `LLM_API_KEY` 仅出现在 `config.py` 读取处，无明文
- [ ] Qdrant 集成走 `langchain_community.vectorstores.Qdrant`，collection=`zhisu_kb`
- [ ] `graph.py` 含 `retrieve`+`generate` 两节点 + checkpointer
- [ ] payload filter 复用 `resolve_data_scope` 结论

**动态（需本机起栈：Qdrant 容器 + Ollama 本地模型 + redis + uvicorn）**
- [ ] `docker run -d --name qdrant -p 6333:6333 -p 6334:6334 qdrant/qdrant` 后 `GET /health/ai` 显示 Qdrant 连通
- [ ] `ollama pull nomic-embed-text && ollama pull qwen2.5:7b` 后 Ollama 连通
- [ ] `POST /kb/{doc_id}/embed` 后 Qdrant 出现 points，`kb_chunk.vector_id` 被回填、非 NULL
- [ ] `POST /chat`：student01 提问只基于 audience 含 student 的文档切片作答；teacher01 同理
- [ ] manager01 提问可见 building_scope 命中的切片
- [ ] 多轮对话：第二轮能结合第一轮上下文（memory 生效）
- [ ] 坏 session_id / 未授权（无 `kb:read`）→ 403；越权 embed（无 `kb:manage`）→ 403

## 9. Docker / 依赖（已落地）

- 依赖已装：`langchain 1.4.6 / langchain-community 0.4.2 / langgraph 1.2.16 / langgraph-checkpoint 4.3.0 / qdrant-client 1.19.1 / ollama 0.6.3 / tiktoken 0.14.0`（Python 3.14.2 cp314 全部有 wheel，无 faiss 风险）。
- Qdrant 容器（用户执行，Docker 红线只引导）：`docker run -d --name qdrant -p 6333:6333 -p 6334:6334 qdrant/qdrant`
- Ollama 模型（用户执行）：`ollama pull nomic-embed-text`、`ollama pull qwen2.5:7b`
- 后续 Phase 10.2（自动化流 / Agent / 持久化 Redis checkpointer）本规格不覆盖，留待下阶段。
