# FinAgent 演进路线

当前版本：**V4.5.0**（Guard HITL）

完整说明见 [README.md](README.md)。

---

## 已完成（V3.x → V4.5）

| 版本 | 主题 |
|------|------|
| V3.1 | Java Tool HTTP |
| V3.2 | LangGraph Checkpoint |
| V3.3 | 多 Agent 工作流（3 条信用卡链路） |
| V3.4 | 每 Agent 一个 LangGraph 节点 |
| V3.5 | 工作流 YAML 插件化 |
| V3.6 | LLM 语义工作流路由 |
| V4.0 | 路由可观测 `routing_method` / `routing_reason` |
| V4.1.0–V4.1.7 | 柜员 RAG：chunk / vector / hybrid / Chroma / citations / eval / rerank / grounding / baseline |
| V4.2.0 | 用户级 JWT 鉴权 |
| V4.3.0 | Tool 权限隔离 |
| V4.4.0 | 审计日志 |
| V4.5.0 | Guard HITL |

---

## V5 — 工程证据层（求职主线）

> 原则：RAG + Agent + Eval 为主；**V5.0d** 为唯一微调加分项（embedding）；Docker/压测/可观测按序推进。

| 版本 | 内容 | 状态 |
|------|------|------|
| **V5.0a** | 语料 Ingest MVP（PDF/HTML/TXT → manifest → scale KB） | 🔲 语料目录已建 |
| **V5.0b** | RAG 规模实验（索引耗时、Recall、检索 p95、scale 报告） | 🔲 |
| **V5.0c** | 解析增强 DOCX/OCR（可选） | 延期 |
| **V5.0d** | **Embedding 微调 + baseline 对比**（4070 Ti，bge-small 等） | 🔲 |
| **V5.1** | Agent 编排边界 & 故障注入测试 | 🔲 |
| **V5.2** | 性能压测基线（Locust/k6） | 🔲 |
| **V5.3** | 全链路可观测（Langfuse/OTel + request_id） | 🔲 |
| **V5.4** | 限流熔断 & RAG/Tool 降级 | 🔲 |
| **V5.5** | Docker Compose 一键复现 | 🔲 |
| V5.6 | Admin 文档上传 API（后置） | 规划 |
| V5.7 | 文档元数据 & 版本过滤（后置） | 规划 |
| V5.8+ | 小 LLM QLoRA / 路由分类器微调（后置） | 规划 |

### 建议实施顺序

1. **V5.0a → V5.0b → V5.0d**（ingest + 规模 + embedding 微调）
2. **V5.1 → V5.2**（边界 case + 压测）
3. **V5.3 → V5.5**（可观测 + 降级 + Docker，有余力再做）

---

## V6 — 多金融场景（按需）

| 版本 | 内容 |
|------|------|
| V6.0 | 场景模板脚手架 |
| V6.1 | 贷款预审 |
| V6.2 | 持仓分析 |
| V6.3 | 场景 LLM 路由增强 |
| V6.4 | Eval 全场景回归 |

---

## V7 — 平台化 & 体验（长期）

| 版本 | 内容 |
|------|------|
| V7.0 | 工作流可视化 |
| V7.1 | 前端 E2E（Playwright） |
| V7.2 | 多租户 |
| V7.3 | 插件热加载 |

---

## 明确不在近期主线

- 知识图谱 / GraphRAG
- 多模态 RAG（图片/音视频）
- Kubernetes / Helm
- 任意格式用户上传（V5.6 后再评估）
