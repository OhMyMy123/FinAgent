# FinAgent 演进路线

当前版本：**V5.7.0**（高并发基线：压测 + LLM Semaphore + API 限流）

完整说明见 [README.md](README.md)。

---

## 已完成（V3.x → V5.0）

| 版本 | 主题 |
|------|------|
| V3.1–V3.6 | Java Tool / Checkpoint / 多 Agent 工作流 / LLM 路由 |
| V4.0 | 路由可观测 |
| V4.1.0–V4.1.7 | 柜员 RAG 全链路 |
| V4.2–V4.5 | JWT / Tool ACL / 审计 / HITL |
| V5.0 | 真实 PDF 语料 Ingest → manifest + scale KB/chunks/向量 |
| **V5.1** | **Prompt YAML 外置 + Spec/验收闭环** |
| **V5.2** | **Model Gateway（可换/钉版本/重试/降级/多模型路由）** |
| **V5.3** | **MCP Server MVP（stdio + invoke_tool）** |
| **V5.4** | **Langfuse Trace + Prompt + Score** |
| **V5.5** | **Agent Eval 2.0 + 安全红队 + 反馈门禁** |
| **V5.6** | **语义缓存 + Context Engineering + 轻量 Agentic RAG** |
| **V5.7** | **高并发基线（压测 + 限流）** |

---

## V5 — 求职主线（快餐化 MVP）

> 原则：简历能写、面试能讲、工程感够；难的后置。

| 版本 | 内容 | 状态 |
|------|------|------|
| **V5.0** | 语料 Ingest（监管/指南/理财 PDF） | ✅ |
| **V5.1** | Prompt 管理 + Spec/验收闭环 | ✅ |
| **V5.2** | Model Gateway（可换/钉版本/重试/降级/多模型路由） | ✅ |
| **V5.3** | MCP Server MVP | ✅ |
| **V5.4** | Langfuse（Trace+Prompt+Score）全链路可观测 | ✅ |
| **V5.5** | Agent 评测 2.0 + 安全红队 + 反馈门禁 | ✅ |
| **V5.6** | 语义缓存 + Context Engineering + 轻量 Agentic RAG | ✅ |
| **V5.7** | 高并发基线（压测+限流） | ✅ |
| **V5.8** | Harness Engineering 缩水演示版 | 🔲 选修 |
| **V5.9** | Embedding 微调对比 | 🔲 加分 |

### 建议实施顺序

1. **V5.1 → V5.2 → V5.3**（Prompt / 模型网关 / MCP）
2. **V5.4 → V5.5**（可观测 + 评测闭环）
3. **V5.6 → V5.7**（缓存/Context / 压测）
4. V5.8–V5.9 有余力再做

---

## 明确后置

| 项 | 说明 |
|----|------|
| DeepResearch 完整版 | V6+ |
| A2A | V7+ |
| Graph-RAG | V7+ |
| 本地 LLM 主备 | Gateway 预留，默认不上 |
| OCR / DOCX 全家桶 | 按需 |
| Docker / K8s | 有余力 |

---

## V6 — 多金融场景（按需）

| 版本 | 内容 |
|------|------|
| V6.0 | DeepResearch 轻量 |
| V6.1 | Admin 文档上传 API |
| V6.2 | 本地小模型 fallback |
| V6.3+ | 场景扩展 |

---

## V5.0 使用摘要

```powershell
cd backend
python scripts/ingest_corpus.py --include-demo --build-vectors --provider hash --store json
# 将 .env.scale.example 合并进 .env 后重启
```

核心模块：`app/rag/corpus_ingest.py` · CLI：`scripts/ingest_corpus.py`
