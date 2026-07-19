# FinAgent — 金融智能客服 Agent 平台 (V5.7.0)

面向银行零售与网点场景的 **Agent 中台落地实现**：**Python（FastAPI + LangGraph）智能编排后端 + React 业务前端 + 可选 Java Tool 微服务**。已打通信用卡智能客服、柜员知识助手、理财咨询等业务链路，并具备生产级所需的鉴权隔离、审计留痕、人机确认（HITL）、模型网关、可观测、评测门禁与并发保护能力。

**环境要求**：Python **3.10+**（推荐 Anaconda / conda **3.11–3.13**；当前已在 **3.13.9** 验证）。依赖 `typing` 新语法、Pydantic v2、LangGraph 等；**不要用 3.7/3.8**。

---

## 整体架构

```
浏览器 (React :8888)
        │  JWT / 会话
        ▼
FastAPI 平台层 (:8000)
  · 鉴权 ACL · 限流 · 审计 · HITL · 反馈
        │
        ▼
Orchestrator（LangGraph）
  · 场景路由（关键词 / LLM）
  · 多 Agent 工作流 / 语义缓存 / Context 裁剪
        │
   ┌────┼────────────────┐
   ▼    ▼                ▼
信用卡  柜员 RAG        插件场景
Agent   Hybrid+Chroma   (YAML)
   │      │
   ▼      ▼
Tools ←─ Model Gateway（重试/降级/Semaphore）
   │         │
   ▼         ▼
Java/本地   OpenAI 兼容 LLM
JSON Tool   (+ Langfuse Trace)
```

| 层级 | 技术 | 职责 |
|------|------|------|
| 前端 | React + Vite | 对话工作台、HITL 确认、审计/反馈面板、缓存命中提示 |
| API | FastAPI | 同步/SSE 对话、会话管理、登录、结构化平台响应 |
| 编排 | LangGraph | 场景路由、信用卡多 Agent 工作流、Checkpoint 持久化 |
| RAG | keyword / vector / hybrid RRF + Chroma | 柜员知识检索、rerank、Grounding、Agentic rewrite |
| 模型 | Model Gateway + `models.yaml` | 角色钉模型、重试、failover、并发槽位 |
| 工具 | 本地 JSON / Java HTTP / MCP | 账单、分期、工单、知识库等可插拔 Tool |
| 治理 | JWT · Tool ACL · 审计 SQLite · HITL | 角色隔离、操作留痕、高风险二次确认 |
| 质量与稳定性 | Golden / Security Eval · Gate CI · Locust | 变更可回归；并发保护与压测基线可复现 |

目录速览：`backend/app/` 业务与编排 · `backend/scenes/*.yaml` 场景插件 · `backend/prompts/` Prompt · `frontend/` UI · `java-tools/` Tool 服务 · `docs/specs/` 版本 Spec。

---

## 主要功能

| 面向 | 能力 |
|------|------|
| **C 端客户** | 账单/交易查询、异常分析工作流、分期与还款日调整（HITL 二次确认）、转人工工单 |
| **B 端柜员** | 监管/产品 PDF 语料 RAG、chunk 级引用、Grounding 约束，降低幻觉与越权表述 |
| **理财（admin）** | YAML 插件场景 + Tool 注册，支持新业务线低成本扩展 |
| **平台能力** | 多会话、批量对话、SSE 流式、Admin 配置热加载 Settings |
| **安全与合规** | JWT 登录、场景/Tool 白名单、审计日志、API 限流（429） |
| **工程闭环** | Prompt 外置与版本化、MCP Server、Langfuse 全链路可观测、Eval 门禁、压测基线 |

### 内置账号（`AUTH_MODE=jwt`）

| 用户名 | 密码 | 角色 | 典型场景 |
|--------|------|------|----------|
| customer | customer123 | customer | 信用卡、分期、还款日调整 |
| teller | teller123 | teller | 柜员 RAG |
| admin | admin123 | admin | 全场景 + 审计日志面板 |

### 推荐验证用例

| 场景 | 示例 |
|------|------|
| 信用卡账单 | 查 2026-05 账单 |
| 异常分析工作流 | 这月账单有没有异常消费？ |
| 分期 + HITL | 京东那笔消费分 6 期（需点确认） |
| 还款日 + HITL | 还款日能改到 15 号吗？ |
| 柜员 RAG | 大额取款需要预约吗？ |
| 转人工 | 我要转人工投诉 |
| 理财（admin） | 我有 10 万闲钱怎么稳健理财？ |

---

## 工程亮点

本项目不是「调一个 Chat API 包一层 UI」，而是按金融 Agent **可上线交付标准**搭齐编排、检索、治理与稳定性能力：

1. **编排可扩展**：场景 YAML 热插拔；信用卡 3 条多 Agent 工作流，LLM 语义路由失败自动回退关键词，保证链路可用性。
2. **RAG 生产级闭环**：真实金融 PDF Ingest → Hybrid RRF + Chroma 持久化 → rerank → Grounding Guard → Agentic rewrite；回答可追溯到 chunk 引用。
3. **模型层可控可降级**：Model Gateway 钉死模型版本，统一重试与 failover；LLM Semaphore 限制并发，避免打爆下游配额。
4. **金融场景治理到位**：JWT + 场景/Tool ACL + SQLite 审计 + 高风险 HITL，满足权限隔离与操作留痕诉求。
5. **质量门禁可落地**：Golden / 安全红队 Eval + CI Gate，变更可自动回归；用户反馈可回写，支撑持续优化。
6. **性能与过载保护**：语义缓存（按 user+scene 隔离）、Context 工程裁剪；API 滑动窗口限流；Locust 压测基线约 **37 QPS / chat p95 ~83ms**（20 并发），详见 [docs/loadtest/V5.7-baseline.md](docs/loadtest/V5.7-baseline.md)。
7. **可观测与生态对接**：Langfuse Trace / Prompt / Score 全链路；MCP Server 对外暴露 Tool，便于与外部 Agent 生态集成。

开关见 `backend/.env.example`：`SEMANTIC_CACHE_*` / `CONTEXT_*` / `AGENTIC_RAG_*` / `LLM_SEMAPHORE_*` / `RATE_LIMIT_*`。语料说明见 `backend/app/data/corpus/`。演进路线：[ROADMAP.md](ROADMAP.md)。

---

## 版本更迭

| 阶段 | 内容 |
|------|------|
| **V2.x** | YAML 场景插件、Golden Eval + CI、平台化 API |
| **V3.x** | Java Tool HTTP、LangGraph Checkpoint、多 Agent 工作流、LLM 路由 |
| **V4.0** | 路由可观测（`routing_method` / `routing_reason`） |
| **V4.1.x** | 柜员 RAG：chunk / hybrid+Chroma / 引用 / paraphrase Eval / rerank / Grounding / Recall 基线 |
| **V4.2–V4.5** | JWT、Tool ACL、审计日志、Guard HITL |
| **V5.0** | 真实金融 PDF 语料 Ingest → scale KB / chunks / 向量 |
| **V5.1** | Prompt YAML 外置 + Spec/验收闭环 |
| **V5.2** | Model Gateway（钉版本 / 重试 / 降级 / 多角色） |
| **V5.3** | MCP Server |
| **V5.4** | Langfuse Trace + Prompt + Score |
| **V5.5** | Agent Eval 2.0 + 安全红队 + 反馈门禁 |
| **V5.6** | 语义缓存 + Context Engineering + 轻量 Agentic RAG |
| **V5.7** | 高并发基线：Locust 压测 + LLM Semaphore + `/api/chat*` 限流（429） |

### 当前版本能力（V5.7）

| 能力 | 说明 |
|------|------|
| 场景 | 信用卡 / 柜员 RAG / 理财插件（YAML 注册） |
| 编排 | LangGraph + 3 条多 Agent 工作流 + LLM/关键词路由 |
| RAG | keyword / vector / **hybrid RRF** + Chroma + rerank + **Grounding** + **Agentic rewrite** |
| 性能 | **语义缓存** + **Context 裁剪** + **LLM Semaphore** + **API 限流** |
| 压测 | Locust 基线（见 [docs/loadtest/V5.7-baseline.md](docs/loadtest/V5.7-baseline.md)） |
| 安全 | JWT、场景 ACL、Tool ACL、SQLite 审计 |
| HITL | 高风险 Tool 二次确认、转人工自动工单 |
| Eval | Golden + Security + Gate（CI）；评测环境关缓存/限流保证确定性 |

> 后续规划（Harness / Embedding 微调等）见 [ROADMAP.md](ROADMAP.md)。

## V2.2 场景插件架构

```
backend/scenes/*.yaml     → scene_registry 加载注册
         ↓
orchestrator 路由（route_keywords + route_priority）
         ↓
handler: builtin:credit_card | builtin:teller | plugin
         ↓
plugin 场景 → agents/plugin.py + tools/registry.py
```

## 一键启动 / 停止（Windows）

```powershell
# 启动 Java Tool + Python 后端 + 前端
.\scripts\start.ps1

# 不启 Java（仅本地 JSON Tool）
.\scripts\start.ps1 -SkipJava

# 停止全部（按端口 8080 / 8000 / 8888）
.\scripts\stop.ps1
```

也可双击 `scripts\start.bat` / `scripts\stop.bat`。

日志目录：`scripts/run/logs/`（`java-tools.out.log`、`backend.err.log` 等）

## 快速启动（手动）

```powershell
cd backend
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

cd frontend
npm run dev
```

浏览器：http://localhost:8888

## 测试

```powershell
cd backend
pytest tests/ -v

# V2.4 Golden Eval 报告（JSON + Markdown）
python -m eval.run_eval --output eval-reports
```

报告输出：
- `backend/eval-reports/eval_report.json`
- `backend/eval-reports/eval_report.md`

## 示例问题

| 场景 | 示例 |
|------|------|
| 信用卡 | 查 2026-05 账单 |
| 柜员 | 大额取款需要预约吗？ |
| 理财（YAML 插件） | 我有10万闲钱怎么稳健理财？ |
| 智能路由 | 含「理财」→ wealth；含「双录」→ teller（优先级更高） |

## API

| 接口 | 说明 |
|------|------|
| `GET /api/health` | 版本 **4.5.0**、`agent_mode`、`mock_agent`、`openai_configured`、`rag_*`、`jwt_enabled`、`audit_enabled`、`hitl_enabled` 等 |
| `POST /api/auth/login` | 用户登录，返回 JWT |
| `GET /api/auth/me` | 当前用户信息 |
| `GET /api/auth/tools` | 当前角色可用 Tool 列表 |
| `GET /api/scenes` | YAML 注册场景 |
| `GET /api/workflows` | 多 Agent 工作流列表 |
| `POST /api/chat` | 同步对话（`request_id`、`tools_used`、`routing_method`、`citations`、`awaiting_confirmation`） |
| `POST /api/chat/stream` | SSE 流式 |
| `POST /api/chat/batch` | 批量对话（≤10） |
| `POST /api/chat/confirm` | V4.5 HITL 确认/取消 |
| `GET /api/sessions` | 会话列表 |
| `GET/DELETE /api/sessions/{id}` | 会话详情/删除 |
| `GET /api/checkpoints/{id}` | LangGraph checkpoint |
| `GET /api/audit/events` | 审计事件（admin） |

鉴权：

- **JWT**（推荐）：`JWT_SECRET` + `AUTH_MODE=jwt`，除 `/api/health` 外需 `Authorization: Bearer <token>`
- **服务 API Key**（可选）：`FINAGENT_API_KEY`，可与 JWT 并存

OpenAPI：http://127.0.0.1:8000/docs

## 如何新增 YAML 场景

1. 在 `backend/scenes/` 新建 `my_scene.yaml`（参考 `wealth.yaml`）
2. `handler: plugin` 时在 `app/tools/` 实现 Tool，并注册到 `tools/registry.py`
3. 重启后端，`GET /api/scenes` 应出现新场景

### wealth.yaml 关键字段

| 字段 | 说明 |
|------|------|
| `id` | 场景唯一标识，API `scene` 参数 |
| `handler` | `builtin:credit_card` / `builtin:teller` / `plugin` |
| `route_keywords` | 智能路由关键词 |
| `route_priority` | 多场景命中时取优先级最高 |
| `tools` | 插件场景 Tool 声明 |
| `mock_rules` | Mock 模式下意图 → Tool 映射 |

## 演进路线

详见 [ROADMAP.md](ROADMAP.md)。

- **V2.1**（并入 V5.0）：Docker 化
- **V2.2–V2.5**：场景插件 / Guard / Eval / 平台 API ✅
- **V3.1–V3.6**：Java Tool / Checkpoint / 工作流 / YAML 插件 / LLM 路由 ✅
- **V4.0**：路由可观测 ✅
- **V4.1.0**：柜员 RAG chunk 化 ✅
- **V4.1.1**：向量 RAG（JSON 索引 + cosine）✅
- **V4.1.2**：Hybrid RAG + Chroma 持久化 ✅
- **V4.1.3**：Chunk 级 citations（API + UI + Tool 摘要）✅
- **V4.1.4**：Eval 2.0 paraphrase（RAG Recall@K + Agent E2E）✅
- **V4.1.5**：Rerank 精排（heuristic + Precision@1）✅
- **V4.1.6**：Grounding Guard（回复锚定 chunk + 硬性表述校验）✅
- **V4.1.7**：Recall 基线 + V4.1.x 文档收口 ✅
- **V4.2.0**：用户级 JWT 鉴权 ✅
- **V4.3.0**：Tool 权限隔离 ✅
- **V4.4.0**：审计日志 ✅
- **V4.5.0**：Guard HITL ✅
- **V5.0a+**：语料 ingest + 规模实验 + embedding 微调（见 [ROADMAP.md](ROADMAP.md)）

## V4.5 Guard & Human-in-the-loop

```
invoke_tool(name, args)
    → requires_confirmation? → 存 pending + 返回 awaiting_confirmation
    → POST /api/chat/confirm { approved: true/false }
    → approved → invoke_tool(..., skip_hitl=True) → 执行 Tool

check_user_input handoff
    → enrich_handoff_response → create_service_ticket(skip_hitl) → handoff_ticket_id
```

| 配置 | 路径 |
|------|------|
| HITL 规则 | `backend/app/data/hitl_rules.yaml` |
| 拦截入口 | `backend/app/tools/registry.py` → `invoke_tool` |
| 确认 API | `POST /api/chat/confirm` |

## V4.4 审计日志

```
JWT 登录 / 对话 API
    → set_audit_context(request_id, user, session_id, scene)
    → assert_route_access → record_acl_scene_denied（403）
    → require_tool_access → record_tool_denied（拒绝）
    → Tool 成功 → record_tool_invoke
    → 对话结束 → record_chat_request + record_chat_response
    → SQLite append-only（backend/app/data/audit/events.db）
    → GET /api/audit/events（仅 admin）
```

| 环境变量 | 说明 |
|----------|------|
| `AUDIT_ENABLED` | 默认 `true`，设为 `false` 关闭写入 |
| `AUDIT_DB_PATH` | 可选，自定义 SQLite 路径 |

| 事件类型 | 触发点 |
|----------|--------|
| `auth.login` | 登录成功/失败 |
| `chat.request` / `chat.response` | 同步/流式/批量对话 |
| `acl.scene_denied` | 场景 ACL 403 |
| `acl.session_denied` | 会话 ACL 403 |
| `acl.tool_denied` | Tool ACL 拒绝 |
| `tool.invoke` | Tool 成功调用 |

## V4.3 Tool 权限隔离

```
POST /api/auth/login → JWT
        │
        ▼
require_auth() → _tool_acl_context(user)  [ContextVar]
        │
        ▼
invoke_tool / get_bill_summary / search_teller_knowledge …
        │
        ▼
require_tool_access(tool_name)  ← app/data/tool_acl.yaml
        │
        ├─ allow → 正常返回 Tool 数据
        └─ deny  → { code: tool_forbidden, denied: true }
```

| 组件 | 路径 |
|------|------|
| Tool 白名单 | `backend/app/data/tool_acl.yaml` |
| ACL 逻辑 | `backend/app/user_auth/tool_access.py` |
| 请求上下文 | `backend/app/user_auth/tool_context.py` |
| Tool 入口校验 | `backend/app/tools/access_gate.py` |
| 查询可用 Tool | `GET /api/auth/tools` |

| 角色 | 可调用 Tool（摘要） |
|------|---------------------|
| customer | 账单/交易/分期/规则/工单 |
| teller | 柜员知识库/规则/工单 |
| admin | 全部 |

## V4.2 用户级 JWT 鉴权

```
POST /api/auth/login { username, password }
        │
        ▼
jwt_tokens.create_access_token() → Bearer JWT
        │
        ▼
require_auth() 解析 user_id / role
        │
        ├─► assert_scene_access() — 角色 → 场景
        ├─► _ensure_session_access() — 会话归属校验
        └─► run_agent(..., user_id) → touch_session(user_id)
```

| 组件 | 路径 |
|------|------|
| 内置用户 | `backend/app/data/demo_users.yaml` |
| JWT | `backend/app/user_auth/jwt_tokens.py` |
| 鉴权 Depends | `backend/app/user_auth/deps.py` |
| 场景门禁 | `backend/app/user_auth/scene_access.py` |
| 会话隔离 | `backend/app/session_store.py` |

内置账号（启用 JWT 后）：

| 用户名 | 密码 | 角色 | 可访问场景 |
|--------|------|------|------------|
| customer | customer123 | customer | credit_card, auto |
| teller | teller123 | teller | teller, auto |
| admin | admin123 | admin | 全部 |

```env
JWT_SECRET=your-secret
AUTH_MODE=jwt
JWT_EXPIRE_MINUTES=480
# 可与 FINAGENT_API_KEY 并存（jwt+api_key 模式）
```

## V4.1 柜员 RAG 全链路（V4.1.0 → V4.1.7）

```
teller_kb.json
    │ build_teller_chunks.py
    ▼
teller_kb_chunks.json (+ embeddings / Chroma)
    │
    ▼
search_knowledge (keyword | vector | hybrid + rerank)
    │
    ▼
search_teller_knowledge Tool → citations + rag_meta
    │
    ▼
teller Agent 生成回复
    │
    ▼
validate_scene_reply (citation + Grounding Guard)
    │
    ▼
API / 前端展示 chunk 引用 + guard_notes
```

| 模块 | 路径 |
|------|------|
| Chunk / 索引 | `app/rag/chunker.py`, `scripts/build_teller_chunks.py` |
| 检索门面 | `app/rag/retriever.py` |
| Hybrid / Vector | `app/rag/hybrid_retriever.py`, `vector_retriever.py` |
| Rerank | `app/rag/reranker.py` |
| Citations | `app/rag/citations.py` |
| Grounding | `app/rag/grounding_guard.py` |
| Eval 2.0 | `eval/rag_eval.py`, `eval/rag_paraphrase_cases.yaml` |
| Recall 基线 | `eval/rag_baseline.py` |

### Eval 命令

```powershell
cd backend
# 仅 RAG paraphrase（不依赖 Java Tool）
.\venv\Scripts\python.exe -m eval.run_eval --suite rag -o eval-reports

# Recall 基线对比（4 种 backend 配置）
.\venv\Scripts\python.exe -m eval.run_eval --suite baseline -o eval-reports

# Golden + RAG 全量（Golden 信用卡用例需 Java Tool 或去掉 JAVA_TOOL_BASE_URL）
.\venv\Scripts\python.exe -m eval.run_eval --suite full -o eval-reports
```

## V4.1.7 Recall 基线

对 `rag_paraphrase_cases.yaml` 中 12 条 query，分别跑 4 种配置并输出对比表：

| Profile | RAG_BACKEND | RERANK |
|---------|-------------|--------|
| Keyword only | keyword | off |
| Keyword + Rerank | keyword | on |
| Hybrid | hybrid | off |
| Hybrid + Rerank（推荐） | hybrid | on |

指标：**Recall@K pass rate、Precision@1、MRR@K、平均延迟**。报告：`eval-reports/rag_baseline.json` / `rag_baseline.md`。

## V4.1.6 Grounding Guard

```
search_knowledge → citations + rag_meta.top_documents
        │
        ▼
teller Agent 生成回复
        │
        ▼
guard.py validate_scene_reply()
        │
        ▼
grounding_guard.validate_rag_grounding()
  · citation chunk 对齐
  · 回复/语料重叠率
  · 硬性数值/天数表述校验
        │
        ▼
不通过 → build_grounded_teller_reply() 安全回退
```

| 组件 | 路径 |
|------|------|
| Grounding 引擎 | `backend/app/rag/grounding_guard.py` |
| Guard 接入 | `backend/app/guard.py` → `validate_scene_reply()` |
| 规则 | `backend/app/guard_rules.yaml` → `require_grounding` |
| 配置 | `RAG_GROUNDING_ENABLED`, `RAG_GROUNDING_MIN_OVERLAP` |

```env
RAG_GROUNDING_ENABLED=true
RAG_GROUNDING_MIN_OVERLAP=0.08
```

## V4.1.5 Rerank 精排

```
召回 (keyword/vector/hybrid, candidate_k=6)
        │
        ▼
reranker.py (heuristic 规则精排)
        │
        ▼
Top-K + retrieval_method=*_rerank
```

| 组件 | 路径 |
|------|------|
| Rerank 引擎 | `backend/app/rag/reranker.py` |
| 检索接入 | `backend/app/rag/retriever.py` → `_finalize_search_result()` |
| 配置 | `RAG_RERANK_ENABLED`, `RAG_RERANK_PROVIDER`, `RAG_RERANK_CANDIDATE_K` |

```env
RAG_RERANK_ENABLED=true
RAG_RERANK_PROVIDER=heuristic
RAG_RERANK_CANDIDATE_K=6
```

## V4.1.4 Eval 2.0（Paraphrase）

```
rag_paraphrase_cases.yaml（意图组 × 多种问法）
        │
        ├── retrieval 层：search_teller_knowledge → Recall@K
        └── agent 层：run_agent(teller) → citations + reply 断言
        │
        v
eval/run_eval.py --suite full → JSON/Markdown 报告（含 RAG metrics）
```

| 组件 | 路径 |
|------|------|
| Paraphrase 数据集 | `backend/eval/rag_paraphrase_cases.yaml` |
| RAG Eval 引擎 | `backend/eval/rag_eval.py` |
| 合并套件 | `eval/runner.py` → `run_full_eval_suite()` |
| CLI | `python -m eval.run_eval --suite full` |

```powershell
cd backend
python -m eval.run_eval --suite rag -o eval-reports      # 仅 RAG paraphrase
python -m eval.run_eval --suite full -o eval-reports     # Golden + RAG（CI 默认）
pytest tests/test_rag_eval_paraphrase.py -v
```

## V4.1.3 Chunk 级引用

柜员 RAG 检索结果在 API 与前端完整暴露 chunk 维度信息：

| 字段 | 说明 |
|------|------|
| `chunk_id` | chunk 唯一 ID，如 `kb_001#0` |
| `doc_id` | 源文档 ID |
| `score` | 检索相关度 |
| `retrieval_method` | keyword / vector / hybrid / … |
| `snippet` | 引用内容摘要（约 120 字） |

Tool 面板 `result_summary` 与 `rag_meta` 同步展示 backend、method、top chunk IDs。

| 组件 | 路径 |
|------|------|
| 引用映射 | `backend/app/rag/citations.py` |
| Schema | `backend/app/schemas.py` → `CitationRecord` / `ToolCallRecord.rag_meta` |
| Agent | `backend/app/agents/teller.py` |

## V4.1.2 柜员 RAG（Hybrid + Chroma）

```
keyword 路 ──┐
             ├── RRF 融合 → SearchDocument (retrieval_method=hybrid)
vector 路 ──┘
   ↑
JSON 内存索引 或  Chroma 持久化 (RAG_VECTOR_STORE=json|chroma)
```

| 组件 | 路径 |
|------|------|
| Chroma 索引 | `backend/app/rag/chroma_store.py` |
| Hybrid RRF | `backend/app/rag/hybrid_retriever.py` |
| 向量门面 | `backend/app/rag/vector_index.py` |
| 检索门面 | `backend/app/rag/retriever.py` |

推荐 `.env`（Hybrid + Chroma）：

```env
RAG_BACKEND=hybrid
RAG_VECTOR_STORE=chroma
RAG_CHROMA_PATH=app/data/chroma_teller
RAG_CHROMA_COLLECTION=teller_kb
RAG_EMBEDDING_MODEL=text-embedding-v3
RAG_HYBRID_RRF_K=60
RAG_VECTOR_MIN_SCORE=0.15
```

建索引（JSON + Chroma 一次生成）：

```powershell
cd backend
python scripts/build_teller_embeddings.py --provider hash --store both
# 生产：--provider openai --store both
```

## V4.1.1 柜员 RAG（Vector）

```
teller_kb_chunks.json → build_teller_embeddings.py → teller_kb_embeddings.json
                              ↓
                    vector_store (内存 cosine)
                              ↓
                    embedder (OpenAI 或离线 hash)
                              ↓
                    retriever 门面 (RAG_BACKEND=vector，失败回退 keyword)
```

| 组件 | 路径 |
|------|------|
| Embedding | `backend/app/rag/embedder.py` |
| 向量索引 | `backend/app/rag/vector_store.py` |
| 向量检索 | `backend/app/rag/vector_retriever.py` |
| 向量数据 | `backend/app/data/teller_kb_embeddings.json` |
| 建向量脚本 | `backend/scripts/build_teller_embeddings.py` |

启用向量检索（`.env`）：

```env
RAG_BACKEND=vector
RAG_EMBEDDINGS_PATH=app/data/teller_kb_embeddings.json
RAG_EMBEDDING_MODEL=text-embedding-3-small
# 有 OPENAI_API_KEY 时 query 走 OpenAI；建索引可 --provider openai
```

重建向量索引（离线 CI 用 hash；生产用 OpenAI）：

```powershell
cd backend
python scripts/build_teller_embeddings.py --provider hash
# 或：python scripts/build_teller_embeddings.py --provider openai
```

## V4.1.0 柜员 RAG（Chunk + Keyword）

```
teller_kb.json → chunker → teller_kb_chunks.json
                              ↓
                    keyword_retriever (chunk 级打分)
                              ↓
                    retriever 门面 (RAG_BACKEND=keyword)
                              ↓
                    search_teller_knowledge Tool
```

| 组件 | 路径 |
|------|------|
| 数据模型 | `backend/app/rag/models.py` |
| 切块 | `backend/app/rag/chunker.py` |
| 关键词检索 | `backend/app/rag/keyword_retriever.py` |
| 门面 | `backend/app/rag/retriever.py` |
| Chunk 数据 | `backend/app/data/teller_kb_chunks.json` |
| 建索引脚本 | `backend/scripts/build_teller_chunks.py` |

重建 chunk 索引：

```powershell
cd backend
python scripts/build_teller_chunks.py
```

Tool 返回 `documents[]` 新增 `chunk_id`、`doc_id`；`id` 与 `chunk_id` 一致（兼容 citations）。

## V4.0 工作流路由可观测

`/api/chat` 与 `/api/chat/stream` 响应新增：

| 字段 | 说明 |
|------|------|
| `routing_method` | `none` \| `keyword` \| `llm` \| `keyword_fallback` |
| `routing_reason` | 中文理由（LLM 路由返回模型 reason；关键词路由说明命中词） |

前端聊天气泡与右侧 Checkpoint 面板会展示路由信息。

## V3.3 多 Agent 协作链路

信用卡场景下，命中工作流关键词时自动走 **多 Agent 串行协作**，而非单 Agent。

| 工作流 ID | 示例问题 | Agent 链路 |
|-----------|----------|------------|
| `anomaly_detection` | 这月账单有没有异常消费？ | bill_fetcher → anomaly_analyzer → report_writer |
| `installment_plan` | 京东那笔想分6期 | transaction_finder → installment_calculator → recommendation_advisor |
| `due_date_change` | 还款日能改到15号吗？ | rules_lookup → permission_checker → ticket_creator |

**LLM 模式**：配置 `OPENAI_API_KEY` 且未设 `MOCK_AGENT=true` 时，Tool 仍确定性执行，每个 Agent 步骤使用独立 System Prompt 由 LLM 生成回复；Mock 模式使用模板回复。

**Java Tool 对齐**（`JAVA_TOOL_BASE_URL`）：分期 / 规则 / 工单 API 与 Python 本地 Mock 一致：

| Java API | Python Tool |
|----------|-------------|
| `GET /api/installments/calculate` | `calculate_installment` |
| `GET /api/card-rules/{ruleType}` | `query_card_rules` |
| `POST /api/tickets` | `create_service_ticket` |

```
用户消息 → orchestrator 路由 credit_card
              ↓ 命中 workflows/*.yaml
         LangGraph workflow 执行
              ↓
    响应含 workflow_id / agents_used / tools_used
```

| 组件 | 路径 |
|------|------|
| 工作流定义 | `backend/workflows/credit_card.yaml` |
| 注册与匹配 | `backend/app/workflows/registry.py` |
| 链路实现 | `backend/app/workflows/credit_card_chains.py` |
| 新 Tool | `installment.py` / `card_rules.py` / `ticket.py` |

### 测试 V3.3

```powershell
cd backend
pytest tests/test_workflows_v33.py -v

# 联调
$body = @{ message = "这月账单有没有异常消费？"; session_id = "demo-wf"; scene = "auto" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/chat -ContentType "application/json" -Body $body
Invoke-RestMethod http://127.0.0.1:8000/api/workflows
```

编排器图（`route → run_scene`）编译时挂载 LangGraph Checkpointer，`thread_id` = API 的 `session_id`。

```
POST /api/chat ──► orchestrator.invoke(config.thread_id=session_id)
                         │
                         ▼
              InMemorySaver（默认）或 RedisSaver（REDIS_URL + Redis Stack）
                         │
                         ▼
              GET /api/checkpoints/{session_id}
```

| 组件 | 路径 |
|------|------|
| Checkpointer 工厂 | `backend/app/checkpoint.py` |
| 图编译 + thread 配置 | `backend/app/orchestrator.py` |
| Checkpoint API | `GET /api/checkpoints/{session_id}` |

| Health 字段 | 说明 |
|-------------|------|
| `checkpoint_backend` | LangGraph：`memory` \| `redis` |
| `message_store_backend` | Agent 多轮消息：`memory` \| `redis`（简单 KV） |

**Redis 说明**：`REDIS_URL` 开启后，Agent 对话历史走 Redis 字符串 KV；LangGraph Checkpoint 需 **Redis Stack**（RediSearch）。若 Stack 不可用，Checkpoint 自动回退 `memory`，不影响主链路运行。

### 测试 V3.2

```powershell
cd backend
pytest tests/test_checkpoint_v32.py -v

# 联调：对话后查 checkpoint
Invoke-RestMethod http://127.0.0.1:8000/api/health
$body = @{ message = "查2026-05账单"; session_id = "demo-ckpt"; scene = "auto" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/chat -ContentType "application/json" -Body $body
Invoke-RestMethod http://127.0.0.1:8000/api/checkpoints/demo-ckpt
```

## V3.1 Java Tool HTTP

架构：**Python AI 层** 通过 HTTP 调用 **Java 业务 Tool 层**（未配置时仍走本地 JSON）。

```
Python Agent → tools/bill.py → bill_client.py → HTTP → java-tools:8080
```

| 组件 | 路径 |
|------|------|
| Java 服务 | `java-tools/`（Spring Boot 3.2） |
| Python 客户端 | `backend/app/tools/bill_client.py` |
| 开关 | 环境变量 `JAVA_TOOL_BASE_URL` |

### 联调步骤

```powershell
# 终端 1：Java Tool
cd java-tools
mvn spring-boot:run

# 终端 2：Python 后端（backend/.env 加 JAVA_TOOL_BASE_URL=http://127.0.0.1:8080）
cd backend
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# 终端 3：前端
cd frontend
npm run dev
```

验证：

```powershell
curl http://127.0.0.1:8080/api/bills/2026-05/summary
curl http://127.0.0.1:8000/api/health
# java_tool_backend 应为 "http"
```

测试：

```powershell
cd backend
pytest tests/test_java_tools.py -v
```

## V2.5 平台化 API

| 能力 | 说明 |
|------|------|
| 结构化响应 | `request_id`、`tools_used`、`guard_violations` |
| 会话管理 | `GET/DELETE /api/sessions/{id}`、`GET /api/sessions` |
| 批量对话 | `POST /api/chat/batch`，单次最多 10 条 |
| 可选鉴权 | 环境变量 `FINAGENT_API_KEY`，Bearer Token |
| OpenAPI | `/docs` 含错误码说明 |

### 测试 V2.5

```powershell
cd backend
pytest tests/test_platform_api.py -v
```

## V2.4 Eval / CI

| 组件 | 路径 | 说明 |
|------|------|------|
| Golden 数据集 | `backend/eval/golden_cases.yaml` | 信用卡/柜员/理财/Guard/流式/多轮用例 |
| **RAG Paraphrase（V4.1.4）** | `backend/eval/rag_paraphrase_cases.yaml` | 柜员 RAG 换说法 Recall@K + Agent E2E |
| Eval 引擎 | `backend/eval/runner.py` | 加载 YAML、执行 sync/stream、生成报告 |
| RAG Eval | `backend/eval/rag_eval.py` | paraphrase 检索层 + Agent 层评估 |
| Eval CLI | `python -m eval.run_eval --suite full` | Golden + RAG；`--suite rag` 仅 paraphrase |
| Pytest 数据集 | `tests/test_eval_dataset.py` | 参数化跑全部 golden cases |
| API 集成 | `tests/test_api_integration.py` | `/api/chat` + `/api/chat/stream` |
| CI | `.github/workflows/ci.yml` | push/PR 自动 pytest + eval 报告 + 前端 build |

### 新增 eval 用例

编辑 `backend/eval/golden_cases.yaml`，字段说明：

| 字段 | 说明 |
|------|------|
| `id` | 用例唯一标识 |
| `category` | 分类（credit_card / guard / stream 等） |
| `message` | 用户输入 |
| `scene` | `auto` 或场景 id |
| `path` | `sync`（默认）或 `stream` |
| `setup` | 可选多轮前置对话 |
| `expect` | 断言：`tools`、`reply_contains_any`、`handoff`、`guard_passed` 等 |

## V2.3 合规 Guard

配置：`backend/app/guard_rules.yaml`

| 能力 | 说明 |
|------|------|
| 输入拒答 | 敏感词（密码/CVV/验证码）、违规意图（洗钱/套现） |
| 转人工 | 命中「转人工/投诉」→ `handoff: true` + 热线引导 |
| 输出禁语 | 各场景 forbidden_reply_phrases（如「保证收益」） |
| 免责声明 | 按场景强制补全 required_disclaimer |
| 柜员 RAG | 必须有 Tool + 【来源：】引用或 citations |
| 插件场景 | 必须调用 YAML 声明的 Tool |

测试：`pytest tests/test_guard_compliance.py -v`
