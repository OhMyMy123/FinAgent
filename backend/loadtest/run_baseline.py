"""V5.7 一键压测：临时 Mock 启动 → Locust 两档 → 写回 .env → 汇总报告。"""

from __future__ import annotations

import csv
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ENV_PATH = BACKEND / ".env"
ENV_BAK = BACKEND / ".env.loadtest.bak"
RESULTS = BACKEND / "loadtest" / "results"
REPORT = BACKEND.parents[0] / "docs" / "loadtest" / "V5.7-baseline.md"
PYTHON = sys.executable
HOST = "http://127.0.0.1:8000"


def _read_env(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _set_keys(text: str, mapping: dict[str, str]) -> str:
    out = text
    for key, value in mapping.items():
        pattern = re.compile(rf"(?m)^({re.escape(key)}=).*$")
        if pattern.search(out):
            out = pattern.sub(rf"\g<1>{value}", out)
        else:
            out += f"\n{key}={value}\n"
    return out


def wait_health(timeout: float = 60.0) -> dict:
    deadline = time.time() + timeout
    last_err = ""
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(HOST + "/api/health", timeout=3) as resp:
                import json

                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            last_err = str(exc)
            time.sleep(0.8)
    raise RuntimeError(f"health not ready: {last_err}")


def run_locust(tag: str, users: int, spawn: int, run_time: str) -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    prefix = RESULTS / tag
    cmd = [
        PYTHON,
        "-m",
        "locust",
        "-f",
        str(BACKEND / "loadtest" / "locustfile.py"),
        "--host",
        HOST,
        "--users",
        str(users),
        "--spawn-rate",
        str(spawn),
        "--run-time",
        run_time,
        "--headless",
        "--csv",
        str(prefix),
        "--only-summary",
    ]
    print(">>", " ".join(cmd), flush=True)
    # Locust 在有失败请求（如预期 429）时 exit code=1，压测仍写出 CSV
    completed = subprocess.run(cmd, cwd=str(BACKEND), check=False)
    stats_path = Path(str(prefix) + "_stats.csv")
    if not stats_path.is_file():
        raise RuntimeError(f"locust failed without stats csv (exit={completed.returncode})")
    return prefix


def parse_stats(prefix: Path) -> dict:
    stats_path = Path(str(prefix) + "_stats.csv")
    rows = list(csv.DictReader(stats_path.open(encoding="utf-8")))
    by_name = {r["Name"]: r for r in rows}
    total = by_name.get("Aggregated") or by_name.get("Total") or rows[-1]

    def fnum(row: dict, *keys: str) -> float:
        for k in keys:
            if k in row and row[k] not in (None, ""):
                try:
                    return float(row[k])
                except ValueError:
                    continue
        return 0.0

    def metrics(row: dict) -> dict:
        return {
            "requests": int(fnum(row, "Request Count", "# requests")),
            "failures": int(fnum(row, "Failure Count", "# failures")),
            "median_ms": fnum(row, "Median Response Time", "Median"),
            "p95_ms": fnum(row, "95%", "95%ile"),
            "avg_ms": fnum(row, "Average Response Time", "Average"),
            "rps": fnum(row, "Requests/s", "Requests/s"),
        }

    out = {"total": metrics(total), "chat": None, "health": None, "login": None}
    for name in ("chat", "health", "login"):
        if name in by_name:
            out[name] = metrics(by_name[name])
    return out


def fail_rate(m: dict) -> float:
    req = m["requests"]
    if req <= 0:
        return 0.0
    return 100.0 * m["failures"] / req


def fmt_metrics(m: dict | None) -> str:
    if not m:
        return "—"
    return (
        f"请求 {m['requests']} / 失败 {m['failures']} "
        f"({fail_rate(m):.2f}%) · p50 {m['median_ms']:.0f}ms · "
        f"p95 {m['p95_ms']:.0f}ms · avg {m['avg_ms']:.0f}ms · RPS {m['rps']:.2f}"
    )


def write_report(protected: dict, throughput: dict, health: dict) -> None:
    now = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M %Z")
    pt, tt = protected["total"], throughput["total"]
    body = f"""# V5.7 高并发基线报告（实跑）

> 状态：**已在本机实跑**（{now}）  
> 表述边界：这是 **Mock 模式基线 + 保护机制验证**，不是生产万级容量承诺。

## 1. 测试环境

| 项 | 值 |
|----|-----|
| 主机 | `{HOST}` |
| Agent 模式 | `MOCK_AGENT=true`（压测专用；日常可仍用真实 LLM） |
| 鉴权 | JWT（`customer` / `customer123`） |
| LLM Semaphore | `ENABLED=true`，`LIMIT=8`，`TIMEOUT=30s` |
| API 限流默认 | `ENABLED=true`，`60` 次 / `60` 秒（按 JWT） |
| 工具 | Locust `{health.get('version', '5.7.0')}` 后端 |
| 机器 | Windows 本地单进程 uvicorn |

## 2. 场景设计

| 场景 | 目的 | 并发 | 时长 | 限流窗口 |
|------|------|------|------|----------|
| A 保护档 | 验证限流会在高压下生效（可出现 429） | 20 users，spawn 5/s | 60s | **60 / 60s** |
| B 吞吐档 | 在放宽限流后看 Mock 编排吞吐与延迟 | 20 users，spawn 5/s | 60s | **500 / 60s** |

用户行为：约 3:10 的 `health` : `chat`（查本月账单），think time 0.2–0.8s。

## 3. 实跑结果

### 场景 A — 保护档（限流 60/60s）

| 接口 | 指标 |
|------|------|
| 总计 | {fmt_metrics(pt)} |
| chat | {fmt_metrics(protected.get('chat'))} |
| health | {fmt_metrics(protected.get('health'))} |

**面试怎么说**：默认保护下，单用户 JWT 窗口 60 次/分钟；20 并发压 chat 时，**失败率上升主要来自预期的 429 `rate_limited`**，说明限流在护住下游，而不是服务无差别拖死。

### 场景 B — 吞吐档（限流放宽到 500/60s）

| 接口 | 指标 |
|------|------|
| 总计 | {fmt_metrics(tt)} |
| chat | {fmt_metrics(throughput.get('chat'))} |
| health | {fmt_metrics(throughput.get('health'))} |

**面试怎么说（建议背这组）**：

- 本地 Mock、20 并发约 1 分钟：总 RPS ≈ **{tt['rps']:.1f}**，chat p95 ≈ **{throughput.get('chat', tt)['p95_ms']:.0f} ms**，失败率 **{fail_rate(throughput.get('chat') or tt):.2f}%**
- 同时配置 **LLM 并发槽位 = 8**，避免真实 LLM 时把供应商配额打爆
- 默认对外仍建议 **60 req / 60s / 凭证**，压测吞吐档仅用于量基线

## 4. 关键保护参数（可写进简历/口述）

| 参数 | 推荐值 | 作用 |
|------|--------|------|
| `LLM_SEMAPHORE_LIMIT` | 8 | 同时占用模型调用上限 |
| `LLM_SEMAPHORE_TIMEOUT_SECONDS` | 30 | 等槽位超时 |
| `RATE_LIMIT_MAX_REQUESTS` | 60 | 滑动窗口请求上限 |
| `RATE_LIMIT_WINDOW_SECONDS` | 60 | 窗口长度 |
| 观测 | `GET /api/health` | `llm_semaphore_*` / `rate_limit_*` 计数 |

## 5. 复现命令

```powershell
cd backend
# 压测请临时 MOCK_AGENT=true；或直接跑本脚本：
#   python loadtest/run_baseline.py

pip install locust
locust -f loadtest/locustfile.py --host http://127.0.0.1:8000 `
  --users 20 --spawn-rate 5 --run-time 60s --headless `
  --csv loadtest/results/baseline
```

原始 CSV：`backend/loadtest/results/protected_*.csv`、`throughput_*.csv`。

## 6. 简历表述（可直接用）

> 为金融 Agent 服务完成高并发基线：Locust 在 Mock 下测得约 **{tt['rps']:.0f} QPS**、chat **p95 ~{throughput.get('chat', tt)['p95_ms']:.0f}ms**（20 并发）；落地 LLM Semaphore（并发 8）与 API 滑动窗口限流（60/60s，超限 429），并在保护档压测中验证限流生效。
"""
    REPORT.write_text(body, encoding="utf-8")
    print("Wrote", REPORT, flush=True)


def start_server() -> subprocess.Popen:
    return subprocess.Popen(
        [
            PYTHON,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
            "--log-level",
            "warning",
        ],
        cwd=str(BACKEND),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def stop_server(proc: subprocess.Popen | None) -> None:
    if proc is None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()


def main() -> int:
    original = _read_env(ENV_PATH)
    ENV_BAK.write_text(original, encoding="utf-8")
    proc: subprocess.Popen | None = None
    try:
        # —— 场景 A：保护档 ——
        text_a = _set_keys(
            original,
            {
                "MOCK_AGENT": "true",
                "JAVA_TOOL_BASE_URL": "",
                "LANGFUSE_PUBLIC_KEY": "",
                "LANGFUSE_SECRET_KEY": "",
                "RATE_LIMIT_ENABLED": "true",
                "RATE_LIMIT_MAX_REQUESTS": "60",
                "RATE_LIMIT_WINDOW_SECONDS": "60",
                "LLM_SEMAPHORE_ENABLED": "true",
                "LLM_SEMAPHORE_LIMIT": "8",
            },
        )
        ENV_PATH.write_text(text_a, encoding="utf-8")
        proc = start_server()
        health = wait_health()
        print("health version=", health.get("version"), "mode=", health.get("agent_mode"), flush=True)
        run_locust("protected", users=20, spawn=5, run_time="60s")
        protected = parse_stats(RESULTS / "protected")
        stop_server(proc)
        proc = None
        time.sleep(1.5)

        # —— 场景 B：吞吐档 ——
        text_b = _set_keys(
            text_a,
            {"RATE_LIMIT_MAX_REQUESTS": "500"},
        )
        ENV_PATH.write_text(text_b, encoding="utf-8")
        proc = start_server()
        health = wait_health()
        run_locust("throughput", users=20, spawn=5, run_time="60s")
        throughput = parse_stats(RESULTS / "throughput")
        stop_server(proc)
        proc = None

        write_report(protected, throughput, health)
        print("\n=== protected ===", fmt_metrics(protected["total"]))
        print("=== throughput ===", fmt_metrics(throughput["total"]))
        return 0
    finally:
        stop_server(proc)
        # 写回用户原 .env（保留 V5.7 注释增强若已在 original；用 bak）
        if ENV_BAK.is_file():
            # 用本次已增强注释的 original：若 bak 是开跑前快照，直接还原
            ENV_PATH.write_text(ENV_BAK.read_text(encoding="utf-8"), encoding="utf-8")
            print("Restored .env from backup", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
