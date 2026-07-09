# FinAgent 演进路线



当前版本：**V4.5.0**（Guard HITL）



完整说明见 [README.md](README.md)。



---



## 已完成（V3.x → V4.1.0）



| 版本 | 主题 |

|------|------|

| V3.1 | Java Tool HTTP |

| V3.2 | LangGraph Checkpoint |

| V3.3 | 多 Agent 工作流（3 条信用卡链路） |

| V3.4 | 每 Agent 一个 LangGraph 节点 |

| V3.5 | 工作流 YAML 插件化 |

| V3.6 | LLM 语义工作流路由 |

| V4.0 | 路由可观测 `routing_method` / `routing_reason` |

| **V4.1.0** | **RAG 模块拆分 + chunk 索引 + keyword chunk 检索** |
| **V4.1.1** | **向量检索（OpenAI Embedding + JSON 索引 + cosine）** |



---



## V4.1.x — 柜员 RAG 丰富（已完成）



| 版本 | 内容 | 状态 |

|------|------|------|

| **V4.1.0** | Chunk + 模块骨架 + keyword | ✅ |

| **V4.1.1** | 向量检索（OpenAI Embedding + JSON 索引 + cosine） | ✅ |
| **V4.1.2** | Hybrid RRF + keyword fallback + **Chroma 持久化** | ✅ |
| **V4.1.3** | Chunk 级 citations（API + UI + Tool 摘要） | ✅ |
| **V4.1.4** | Eval 2.0（paraphrase recall + Agent E2E） | ✅ |
| **V4.1.5** | Rerank 精排（heuristic + Precision@1 / MRR@K） | ✅ |
| **V4.1.6** | Grounding Guard（回复锚定 chunk + 硬性表述校验） | ✅ |
| **V4.1.7** | Recall 基线 + 文档（V4.1.x 完成） | ✅ |



---



## V4.2+ — 安全合规



| 版本 | 内容 |

|------|------|

| V4.2 | 用户级鉴权（JWT/OAuth） | ✅ V4.2.0 |

| V4.3 | Tool 权限隔离 | ✅ V4.3.0 |

| V4.4 | 审计日志 | ✅ V4.4.0 |

| V4.5 | Guard & Human-in-the-loop | ✅ V4.5.0 |



---



## V5 — 生产化 & 可运维



| 版本 | 内容 |

|------|------|

| V5.0 | Docker / docker-compose |

| V5.1 | Kubernetes / Helm |

| V5.2 | 监控大盘（Prometheus/Grafana） |

| V5.3 | 限流熔断 |

| V5.4 | 性能压测基线 |

| V5.5 | Langfuse 覆盖 RAG + 工作流每步 |



---



## V6 — 多金融场景



| 版本 | 内容 |

|------|------|

| V6.0 | 场景模板脚手架 |

| V6.1 | 贷款预审 |

| V6.2 | 持仓分析 |

| V6.3 | 场景 LLM 路由 |

| V6.4 | Eval 2.0 全场景 |



---



## V7 — 平台化 & 体验



| 版本 | 内容 |

|------|------|

| V7.0 | 工作流可视化 |

| V7.1 | 前端 E2E（Playwright） |

| V7.2 | 多租户 |

| V7.3 | 插件热加载 |

| V7.4 | 插件市场（可选） |



---



## 建议实施顺序



1. V4.1.1–V4.1.7（RAG 核心 + Eval + Rerank + Grounding + Baseline）  

2. V4.2–V4.4（上内网前）  

3. V5.0–V5.3（上生产前）  

4. V6.x / V7.x 按业务优先级


