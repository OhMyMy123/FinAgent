# 验证 Mock Agent + Guard + 多轮记忆
# 用法: python scripts/smoke_test.py

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

# 冒烟测试强制 Mock 模式（不受 .env 中 API Key 影响）
os.environ["MOCK_AGENT"] = "true"
os.environ["OPENAI_API_KEY"] = ""

import app.config as config_mod  # noqa: E402
import app.agent as agent_mod  # noqa: E402

config_mod.settings = config_mod.Settings()
agent_mod.settings = config_mod.settings
import app.agents.credit_card as cc_mod  # noqa: E402
import app.agents.teller as teller_mod  # noqa: E402

cc_mod.settings = config_mod.settings
teller_mod.settings = config_mod.settings

from app.agent import run_agent  # noqa: E402
from app.session_store import clear_session  # noqa: E402
from app.tools.bill import get_bill_summary, list_transactions  # noqa: E402


def main():
    bill = get_bill_summary("2026-05")
    assert bill["total_amount"] == 8520.35, bill
    txs = list_transactions("2026-05", min_amount=1000)
    assert txs["count"] >= 1, txs

    sid = "smoke-test"
    clear_session(sid)

    r1 = run_agent("我这月信用卡账单多少？", sid)
    assert r1["mode"] == "mock"
    assert "8520" in r1["reply"]
    assert r1["guard_passed"] is True

    r2 = run_agent("里面最大的几笔消费是什么？", sid)
    assert "list_transactions" in [t.name for t in r2["tool_calls"]]
    assert "3999" in r2["reply"] or "京东" in r2["reply"]

    r3 = run_agent("大额取款需要预约吗？", session_id="smoke-teller", scene="teller")
    assert r3["scene"] == "teller"
    assert "search_teller_knowledge" in [t.name for t in r3["tool_calls"]]

    print("OK: V1 smoke test passed (orchestrator + RAG + memory)")


if __name__ == "__main__":
    main()
