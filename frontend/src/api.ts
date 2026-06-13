import { authHeaders } from "./auth";
import type {
  ChatResponse,
  CheckpointDetail,
  HealthResponse,
  SceneMode,
  SceneSummary,
  StreamEvent,
  WorkflowSummary,
} from "./types";

async function parseError(res: Response, fallback: string): Promise<string> {
  const text = await res.text();
  try {
    const data = JSON.parse(text) as { message?: string; code?: string };
    if (data.code === "unauthorized" || data.code === "invalid_api_key") {
      return "鉴权失败：请在右侧配置 Bearer API Token";
    }
    return data.message || text || fallback;
  } catch {
    return text || fallback;
  }
}

export async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch("/api/health");
  if (!res.ok) throw new Error("后端不可用");
  return res.json();
}

export async function fetchScenes(): Promise<SceneSummary[]> {
  const res = await fetch("/api/scenes", { headers: authHeaders() });
  if (!res.ok) throw new Error(await parseError(res, "无法加载场景列表"));
  return res.json();
}

export async function fetchWorkflows(): Promise<WorkflowSummary[]> {
  const res = await fetch("/api/workflows", { headers: authHeaders() });
  if (!res.ok) throw new Error(await parseError(res, "无法加载工作流列表"));
  return res.json();
}

export async function fetchCheckpoint(sessionId: string): Promise<CheckpointDetail | null> {
  const res = await fetch(`/api/checkpoints/${encodeURIComponent(sessionId)}`, {
    headers: authHeaders(),
  });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(await parseError(res, "无法加载 Checkpoint"));
  return res.json();
}

export async function sendChat(
  message: string,
  sessionId: string | null,
  scene: SceneMode = "auto"
): Promise<ChatResponse> {
  const res = await fetch("/api/chat", {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({
      message,
      session_id: sessionId,
      scene,
    }),
  });
  if (!res.ok) throw new Error(await parseError(res, "请求失败"));
  return res.json();
}

export async function sendChatStream(
  message: string,
  sessionId: string | null,
  scene: SceneMode,
  onEvent: (event: StreamEvent) => void
): Promise<ChatResponse> {
  const res = await fetch("/api/chat/stream", {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({
      message,
      session_id: sessionId,
      scene,
    }),
  });
  if (!res.ok) throw new Error(await parseError(res, "流式请求失败"));

  const reader = res.body?.getReader();
  if (!reader) throw new Error("浏览器不支持流式响应");

  const decoder = new TextDecoder();
  let buffer = "";
  let finalResult: ChatResponse | null = null;

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split("\n\n");
    buffer = parts.pop() ?? "";

    for (const part of parts) {
      const line = part.trim();
      if (!line || line.startsWith(":")) continue;
      if (!line.startsWith("data: ")) continue;
      const payload = line.slice(6);
      if (payload === "[DONE]") continue;
      const event = JSON.parse(payload) as StreamEvent;
      onEvent(event);
      if (event.type === "done") {
        finalResult = {
          session_id: event.session_id ?? sessionId ?? "",
          reply: event.reply ?? "",
          tool_calls: event.tool_calls ?? [],
          mode: (event.mode as ChatResponse["mode"]) ?? "mock",
          guard_passed: event.guard_passed,
          guard_notes: event.guard_notes,
          scene: event.scene,
          citations: event.citations,
        };
      }
      if (event.type === "meta") {
        finalResult = {
          session_id: event.session_id ?? sessionId ?? "",
          reply: "",
          tool_calls: [],
          mode: (event.mode as ChatResponse["mode"]) ?? "mock",
          scene: event.scene,
        };
      }
    }
  }

  if (!finalResult) throw new Error("流式响应不完整");
  return finalResult;
}
