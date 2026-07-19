# V5.0 柜员 RAG 语料库（原始文档）

把你从网上下载的**公开** PDF / HTML / TXT 放到 `raw/` 下对应子目录，**不要**直接改 `teller_kb.json`（那是 V4 demo 的 6 条结构化条目）。

## 放置路径

```
backend/app/data/corpus/
├── README.md                 ← 本说明
├── manifest.json             ← ingest 生成：文档清单与 metadata
├── extracted/                ← ingest 生成：纯文本抽查（gitignore）
└── raw/                      ← 你把下载的文件放这里
    ├── regulatory/           ← 监管规章
    ├── guide/                ← 对外业务指南
    └── wealth_pdf/           ← 理财/产品说明书 PDF
```

## 一键 Ingest（V5.0 已实现）

在 `backend/` 下（建议 Python 3.10+）：

```powershell
# 解析 PDF → scale KB → chunks → hash 向量（离线可跑）
python scripts/ingest_corpus.py --include-demo --build-vectors --provider hash --store json

# 若有 OpenAI/百炼 Embedding Key，质量更好：
# python scripts/ingest_corpus.py --include-demo --build-vectors --provider openai --store json
```

产物：

| 文件 | 说明 |
|------|------|
| `corpus/manifest.json` | 成功/失败、类别统计、字符数 |
| `data/teller_kb_scale.json` | 扩展知识库（可含 demo 6 条） |
| `data/teller_kb_scale_chunks.json` | chunk 索引 |
| `data/teller_kb_scale_embeddings.json` | 向量（json store） |

## 启用 scale 索引

复制 `backend/.env.scale.example` 中的变量到 `backend/.env`，重启后端。  
`GET /api/health` 应看到 `corpus_ingest_ready=true`、`rag_chunk_count` 明显增大（约数百）。

切回 demo：去掉 scale 路径配置或注释掉即可。

## Git 与体积

`raw/` 下 PDF、`extracted/`、`manifest.json`、`chroma_teller_scale/` 默认不提交。  
本地保留 PDF；需要备份请自行网盘。

## 合规说明

仅使用**公开发布**的监管文件、产品说明书、官网业务指南；面试/文档中注明「非银行内部资料，仅 RAG 工程验证」。
