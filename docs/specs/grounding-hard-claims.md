# Spec — Grounding 硬性表述抽取（TDD 示范）

**模块**：`app.rag.grounding_guard.extract_hard_claims`  
**用途**：演示「先写验收（测试）→ 再实现 / 保持实现」的轻量 Spec 闭环。

## 需求

柜员回复中的硬性数量/期限表述（如「3 天」「5 万元」）必须可被规则抽取，供 Grounding Guard 与检索 chunk 对齐校验。

## 验收用例（对应测试）

| 输入片段 | 必须抽到 |
|----------|----------|
| `需提前 3 天预约，单笔超过 5 万元` | 含 `3 天`；含带「万」的金额表述 |

对应测试：`tests/test_rag_grounding.py::test_extract_hard_claims_finds_amount_and_days`

## 流程

1. 本 Spec 定义预期  
2. 测试先失败或持续守护  
3. 实现位于 `extract_hard_claims`（勿把规则只写进 Prompt）  
4. CI 跑 `test_rag_grounding` 作为门禁  

> Guard 策略用代码/规则文件，Prompt 只描述「要检索、要引用」，二者分离。
