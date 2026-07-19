import { authHeaders } from "./auth";
import type {
  AuditEventsResponse,
  AuthToolsResponse,
  ChatResponse,
  CheckpointDetail,
  HealthResponse,
  LoginResponse,
  SceneMode,
  SceneSummary,
  SettingsListResponse,
  StreamEvent,
  WorkflowSummary,
} from "./types";

async function parseError(res: Response, fallback: string): Promise<string> {
  const text = await res.text();
  try {
    const raw = JSON.parse(text) as {
      message?: string;
      code?: string;
      detail?: string | { message?: string; code?: string };
    };
    const data =
      typeof raw.detail === "object" && raw.detail
        ? { code: raw.detail.code ?? raw.code, message: raw.detail.message ?? raw.message }
        : { code: raw.code, message: typeof raw.detail === "string" ? raw.detail : raw.message };
    if (data.code === "unauthorized" || data.code === "invalid_api_key" || data.code === "invalid_token" || data.code === "token_expired") {
      return "鉴权失败：请登录或配置 Bearer Token";
    }
    if (data.code === "scene_forbidden") {
      return data.message || "当前角色无权访问该场景";
    }
    if (data.code === "session_forbidden") {
      return (
        data.message ||
        "无权访问该会话（会话属于其他用户）。请重新登录后系统会自动新开会话，或点「新会话」。"
      );
    }
    if (data.code === "tool_forbidden") {
      return data.message || "当前角色无权调用该 Tool";
    }
    if (data.code === "settings_forbidden") {
      return data.message || "仅 admin 可管理配置";
    }
    return data.message || text || fallback;
  } catch {
    return text || fallback;
  }
}

export async function submitFeedback(payload: {
  rating: "up" | "down";
  session_id?: string | null;
  request_id?: string | null;
  scene?: string | null;
  comment?: string;
  message_preview?: string;
}): Promise<void> {
  const res = await fetch("/api/feedback", {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseError(res, "反馈提交失败"));
}

export async function loginUser(username: string, password: string): Promise<LoginResponse> {
  const res = await fetch("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!res.ok) throw new Error(await parseError(res, "登录失败"));
  return res.json();
}

export async function confirmChat(
  sessionId: string,
  confirmationId: string,
  approved: boolean
): Promise<ChatResponse> {
  const res = await fetch("/api/chat/confirm", {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({
      session_id: sessionId,
      confirmation_id: confirmationId,
      approved,
    }),
  });
  if (!res.ok) throw new Error(await parseError(res, "确认操作失败"));
  return res.json();
}

export async function fetchAuditEvents(limit = 30): Promise<AuditEventsResponse | null> {
  const res = await fetch(`/api/audit/events?limit=${limit}`, { headers: authHeaders() });
  if (res.status === 401) return null;
  if (res.status === 403) throw new Error("仅 admin 可查看审计日志");
  if (!res.ok) throw new Error(await parseError(res, "无法加载审计日志"));
  return res.json();
}

export async function fetchAdminSettings(): Promise<SettingsListResponse> {
  const res = await fetch("/api/admin/settings", { headers: authHeaders() });
  if (!res.ok) throw new Error(await parseError(res, "无法加载环境配置"));
  return res.json();
}

export async function updateAdminSettings(
  updates: Record<string, string>
): Promise<SettingsListResponse> {
  const res = await fetch("/api/admin/settings", {
    method: "PUT",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ updates }),
  });
  if (!res.ok) throw new Error(await parseError(res, "保存环境配置失败"));
  return res.json();
}

export async function fetchAuthTools(): Promise<AuthToolsResponse | null> {
  const res = await fetch("/api/auth/tools", { headers: authHeaders() });
  if (res.status === 401) return null;
  if (!res.ok) throw new Error(await parseError(res, "无法加载 Tool 权限"));
  return res.json();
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
      if (event.type === "error") {
        throw new Error(("message" in event && event.message) || "流式处理失败");
      }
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
          request_id: event.request_id,
          cache_hit: event.cache_hit,
          cache_score: event.cache_score,
          workflow_id: event.workflow_id,
          workflow_name: event.workflow_name,
          agents_used: event.agents_used,
        };
      }
      if (event.type === "meta") {
        finalResult = {
          session_id: event.session_id ?? sessionId ?? "",
          reply: "",
          tool_calls: [],
          mode: (event.mode as ChatResponse["mode"]) ?? "mock",
          scene: event.scene,
          request_id: event.request_id,
          cache_hit: event.cache_hit,
          cache_score: event.cache_score,
        };
      }
    }
  }

  if (!finalResult) throw new Error("流式响应不完整");
  return finalResult;
}
