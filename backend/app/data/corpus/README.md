# V5.0 柜员 RAG 语料库（原始文档）

把你从网上下载的**公开** PDF / HTML / TXT 放到 `raw/` 下对应子目录，**不要**直接改 `teller_kb.json`（那是 V4 demo 的 6 条结构化条目）。

## 放置路径

```
backend/app/data/corpus/
├── README.md                 ← 本说明
├── manifest.json             ← （V5.0 脚本生成）文档清单与 metadata
└── raw/                      ← 你把下载的文件放这里
    ├── regulatory/           ← 监管规章：人行办法、金规文件等
    ├── guide/                ← 对外业务指南：开户、结算账户、网点办事指南
    └── wealth_pdf/           ← 理财/产品说明书 PDF
```

**绝对路径示例（Windows）：**

`D:\AI_project\test2\backend\app\data\corpus\raw\regulatory\`

## 文件怎么放

| 类型 | 子目录 | 格式建议 | 命名示例 |
|------|--------|----------|----------|
| 央行/金规 | `regulatory/` | `.pdf` 或抽成 `.txt` | `pbc_结算账户管理办法.pdf` |
| 银行业务指南 | `guide/` | `.html` / `.pdf` / `.txt` | `icbc_单位结算账户.html` |
| 理财产品说明书 | `wealth_pdf/` | `.pdf` | `boc_AMSYLJ01_产品说明书.pdf` |

- 保持**原文件名**或加简短前缀即可，避免中文乱码时可改用拼音+日期。
- 同一主题多版本可以都保留（有利于测 recall / 去重）。
- **不要**放入来源不明的「内部培训手册」。

## 体量建议（V5.0 规模实验）

| 阶段 | 数量 | 用途 |
|------|------|------|
| 先跑通 | 10～20 篇 | 验证 chunk / 索引管道 |
| 规模实验 | 100～300 篇 | 索引耗时、检索 p95、Recall 对比 |

## Git 与体积

`raw/` 下的 PDF 默认**不提交**到 Git（见仓库根 `.gitignore`）。本地保留即可；需要备份请自行网盘。

## 下载完成后下一步（V5.0 开发中）

1. 运行语料 ingest 脚本（待实现）：PDF/HTML → 纯文本 + `manifest.json`
2. 合并/生成扩展版 `teller_kb.json` 或独立 scale chunks
3. 重建 Chroma：`RAG_CHROMA_PATH=app/data/chroma_teller_scale`（建议与 demo 索引分开）

当前 demo 仍使用：

- `backend/app/data/teller_kb.json`（6 条）
- `backend/app/data/teller_kb_chunks.json`
- `backend/app/data/chroma_teller/`

放满 `corpus/raw/` **不会**自动生效，需要等 V5.0 ingest + build 脚本跑一遍。

## 合规说明

仅使用**公开发布**的监管文件、产品说明书、官网业务指南；面试/文档中注明「非银行内部资料，仅 RAG 工程验证」。
