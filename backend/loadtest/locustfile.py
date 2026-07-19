"""
V5.7 Locust 压测脚本（建议 MOCK_AGENT=true）。

用法（后端先启动，例如 uvicorn app.main:app --port 8000）:

  pip install locust
  cd backend
  locust -f loadtest/locustfile.py --host http://127.0.0.1:8000

无界面: http://localhost:8089
无界面:

  locust -f loadtest/locustfile.py --host http://127.0.0.1:8000 \\
    --users 20 --spawn-rate 5 --run-time 60s --headless \\
    --csv loadtest/results/baseline

环境变量:
  FINAGENT_LOADTEST_USER / FINAGENT_LOADTEST_PASSWORD  — 默认 customer / customer123
  FINAGENT_LOADTEST_SCENE — credit_card | teller，默认 credit_card
"""

from __future__ import annotations

import os
import uuid

from locust import HttpUser, between, task


class FinAgentUser(HttpUser):
    wait_time = between(0.2, 0.8)

    def on_start(self) -> None:
        self.token = ""
        self.session_id = f"load-{uuid.uuid4().hex[:12]}"
        self.scene = os.getenv("FINAGENT_LOADTEST_SCENE", "credit_card")
        username = os.getenv("FINAGENT_LOADTEST_USER", "customer")
        password = os.getenv("FINAGENT_LOADTEST_PASSWORD", "customer123")
        with self.client.post(
            "/api/auth/login",
            json={"username": username, "password": password},
            name="login",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                self.token = (resp.json() or {}).get("access_token") or ""
                resp.success()
            else:
                # AUTH_MODE=none 时仍可压 chat
                resp.success()

    def _headers(self) -> dict:
        if self.token:
            return {"Authorization": f"Bearer {self.token}"}
        return {}

    @task(3)
    def health(self) -> None:
        self.client.get("/api/health", name="health")

    @task(10)
    def chat(self) -> None:
        payload = {
            "message": "查一下本月账单",
            "session_id": self.session_id,
            "scene": self.scene,
        }
        self.client.post(
            "/api/chat",
            json=payload,
            headers=self._headers(),
            name="chat",
        )
