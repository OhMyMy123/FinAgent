# FinAgent — 金融智能客服全栈 Demo (V4.1.1)

Monorepo 全栈项目：**Python AI 后端 + React 前端 + Java Tool 服务**。

- **C 端**：信用卡账单 / 交易查询 + 多 Agent 工作流
- **B 端**：网点柜员知识助手（RAG）
- **V2.2**：**YAML 场景插件** — 新增场景只需加 `backend/scenes/*.yaml`
- **V2.4**：**Golden Eval + CI** — YAML 数据集、Eval 报告、GitHub Actions
- **V2.5**：**平台化 API** — 会话管理、批量对话、结构化响应、可选 API Key 鉴权
- **V3.1**：**Java Tool HTTP** — 账单 / 分期 / 规则 / 工单 Tool 可切换 Java 服务
- **V3.2**：**LangGraph Checkpoint** — 编排图状态按 `session_id` 持久化
- **V3.3–V3.5**：**多 Agent 工作流** — 3 条信用卡链路，YAML 插件化，每 Agent 一个 node
- **V3.6**：**LLM 工作流路由** — LLM 模式语义选路，失败回退关键词
- **V4.0**：**路由可观测** — `routing_method`、`routing_reason`
- **V4.1.0**：**柜员 RAG Chunk 化** — chunk 索引 + 模块化 RAG + keyword 检索
- **V4.1.1**：**向量 RAG** — OpenAI Embedding + 内存 JSON 索引 + cosine 检索（Chroma → V4.1.2）

> 未来规划见 [ROADMAP.md](ROADMAP.md)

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
| `GET /api/health` | 版本 4.1.1、workflow_count、rag_backend、rag_chunk_count、rag_vector_ready |
| `GET /api/scenes` | 列出 YAML 注册的场景 |
| `GET /api/workflows` | 列出多 Agent 工作流（V3.3） |
| `POST /api/chat` | 同步对话（含 request_id、tools_used、guard_violations） |
| `POST /api/chat/batch` | 批量对话（最多 10 条） |
| `POST /api/chat/stream` | SSE 流式（含 X-Request-Id） |
| `GET /api/sessions` | 列出会话摘要 |
| `GET /api/sessions/{id}` | 会话详情与历史消息 |
| `DELETE /api/sessions/{id}` | 删除会话（含 LangGraph checkpoint） |
| `GET /api/checkpoints/{id}` | 查询 LangGraph 线程 checkpoint（V3.2） |

鉴权（可选）：配置 `FINAGENT_API_KEY` 后，除 `/api/health` 外请求头需带 `Authorization: Bearer <key>`。

OpenAPI 文档：http://127.0.0.1:8000/docs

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
- **V4.1.2+**：Hybrid / Chroma 持久化…（规划中）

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

**Redis 说明**：`REDIS_URL` 开启后，Agent 对话历史走 Redis 字符串 KV；LangGraph Checkpoint 需 **Redis Stack**（RediSearch）。若 Stack 不可用，Checkpoint 自动回退 `memory`，不影响 Demo 运行。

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
| Eval 引擎 | `backend/eval/runner.py` | 加载 YAML、执行 sync/stream、生成报告 |
| Eval CLI | `python -m eval.run_eval` | 输出 JSON + Markdown 报告 |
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
