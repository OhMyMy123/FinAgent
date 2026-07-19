import { useEffect, useRef, useState } from "react";
import { confirmChat, fetchHealth, fetchScenes, sendChatStream, submitFeedback } from "./api";
import PlatformPanel from "./PlatformPanel";
import type {
  ChatMessage,
  CitationRecord,
  HealthResponse,
  PendingActionRecord,
  SceneMode,
  SceneSummary,
  ToolCallRecord,
} from "./types";

const CREDIT_SUGGESTIONS = [
  "我这月信用卡账单多少？",
  "这月账单有没有异常消费？",
  "京东那笔3999的消费想分6期",
  "还款日能改到15号吗？",
];

const TELLER_SUGGESTIONS = [
  "大额取款需要预约吗？",
  "反洗钱客户身份识别有哪些要求？",
  "人民币银行结算账户管理办法要点是什么？",
  "信用卡挂失后多久补卡？",
  "理财产品说明书里的风险提示怎么说？",
];

const WEALTH_SUGGESTIONS = [
  "我有10万闲钱怎么稳健理财？",
  "帮我对比余额宝和基金",
];

function uid() {
  return Math.random().toString(36).slice(2, 10);
}

export default function ChatPage() {
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: "welcome",
      role: "assistant",
      content:
        "您好，我是 FinAgent V4.5。支持 Guard 人工确认（HITL）+ 转人工工单 + JWT 鉴权 + 审计日志。高风险操作需您在对话中点击确认。",
    },
  ]);
  const [input, setInput] = useState("");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [scene, setScene] = useState<SceneMode>("auto");
  const [scenes, setScenes] = useState<SceneSummary[]>([]);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [agentMode, setAgentMode] = useState<string>("...");
  const [version, setVersion] = useState("...");
  const [checkpointBackend, setCheckpointBackend] = useState("memory");
  const [error, setError] = useState<string | null>(null);
  const [platformRefresh, setPlatformRefresh] = useState(0);
  const bottomRef = useRef<HTMLDivElement>(null);
  const messagesRef = useRef<HTMLDivElement>(null);

  const sceneLabels: Record<string, string> = {
    auto: "智能路由",
    ...Object.fromEntries(scenes.map((s) => [s.id, s.name])),
  };

  const suggestions =
    scene === "teller"
      ? TELLER_SUGGESTIONS
      : scene === "wealth"
        ? WEALTH_SUGGESTIONS
        : CREDIT_SUGGESTIONS;

  function loadInitialData() {
    fetchHealth()
      .then((h) => {
        setHealth(h);
        setAgentMode(h.agent_mode);
        setVersion(h.version ?? "2.2.0");
        setCheckpointBackend(h.checkpoint_backend ?? "memory");
      })
      .catch(() => setAgentMode("offline"));
    fetchScenes()
      .then(setScenes)
      .catch(() => setScenes([]));
    setPlatformRefresh((n) => n + 1);
  }

  /** 切换登录用户时必须换 session，否则会触发「无权访问该会话」 */
  function resetConversationForAuthChange() {
    setSessionId(null);
    setError(null);
    setMessages([
      {
        id: "welcome",
        role: "assistant",
        content:
          "已切换账号，已为您开启新会话。请继续提问（不同角色的会话互相隔离）。",
      },
    ]);
    loadInitialData();
  }

  function startNewSession() {
    setSessionId(null);
    setError(null);
    setMessages([
      {
        id: "welcome",
        role: "assistant",
        content: "已开启新会话。请继续提问。",
      },
    ]);
  }

  useEffect(() => {
    loadInitialData();
  }, []);

  useEffect(() => {
    const container = messagesRef.current;
    if (!container) return;
    container.scrollTo({ top: container.scrollHeight, behavior: "smooth" });
  }, [messages, loading]);

  async function handleSend(text: string) {
    const trimmed = text.trim();
    if (!trimmed || loading) return;

    setError(null);
    setInput("");
    setMessages((prev) => [...prev, { id: uid(), role: "user", content: trimmed }]);

    const assistantId = uid();
    setLoading(true);
    setMessages((prev) => [
      ...prev,
      {
        id: assistantId,
        role: "assistant",
        content: "",
        streaming: true,
        scene,
      },
    ]);

    let streamed = "";
    let toolCalls: ToolCallRecord[] = [];
    let citations: CitationRecord[] = [];
    let guardPassed = true;
    let guardNotes = "";
    let handoff = false;
    let resolvedScene = scene;
    let agentsUsed: string[] = [];
    let workflowName = "";
    let routingMethod = "";
    let routingReason = "";
    let awaitingConfirmation = false;
    let pendingAction: PendingActionRecord | null = null;
    let handoffTicketId = "";
    let requestId = "";
    let cacheHit = false;
    let cacheScore: number | null = null;

    try {
      const meta = await sendChatStream(trimmed, sessionId, scene, (event) => {
        if (event.type === "request" && event.request_id) {
          requestId = event.request_id;
        }
        if (event.type === "meta") {
          if (event.session_id) setSessionId(event.session_id);
          if (event.scene) resolvedScene = event.scene as SceneMode;
          if (event.mode) setAgentMode(event.mode);
          if (event.cache_hit) cacheHit = true;
          if (typeof event.cache_score === "number") cacheScore = event.cache_score;
        }
        if (event.type === "done" && event.request_id) {
          requestId = event.request_id;
        }
        if (event.type === "tool") {
          toolCalls = [
            ...toolCalls,
            {
              name: event.name ?? "",
              args: event.args ?? {},
              result_summary: event.result_summary ?? "",
              rag_meta: event.rag_meta,
              denied: event.denied,
            },
          ];
        }
        if (event.type === "token" && event.content) {
          streamed += event.content;
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId ? { ...m, content: streamed, tool_calls: toolCalls } : m
            )
          );
        }
        if (event.type === "replace" && event.content) {
          streamed = event.content;
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId
                ? { ...m, content: streamed, guard_passed: false }
                : m
            )
          );
        }
        if (event.type === "done") {
          guardPassed = event.guard_passed ?? true;
          guardNotes = event.guard_notes ?? "";
          handoff = event.handoff ?? false;
          citations = event.citations ?? [];
          agentsUsed = event.agents_used ?? [];
          workflowName = event.workflow_name ?? "";
          routingMethod = event.routing_method ?? "";
          routingReason = event.routing_reason ?? "";
          awaitingConfirmation = event.awaiting_confirmation ?? false;
          pendingAction = event.pending_action ?? null;
          handoffTicketId = event.handoff_ticket_id ?? "";
          if (event.cache_hit) cacheHit = true;
          if (typeof event.cache_score === "number") cacheScore = event.cache_score;
          if (event.tool_calls?.length) toolCalls = event.tool_calls;
          if (event.reply) streamed = event.reply;
        }
      });

      setSessionId(meta.session_id);
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId
            ? {
                ...m,
                content: streamed,
                tool_calls: toolCalls,
                mode: meta.mode,
                guard_passed: guardPassed,
                guard_notes: guardNotes,
                handoff,
                scene: resolvedScene,
                citations,
                agents_used: agentsUsed,
                workflow_name: workflowName,
                routing_method: routingMethod,
                routing_reason: routingReason,
                awaiting_confirmation: awaitingConfirmation,
                pending_action: pendingAction,
                handoff_ticket_id: handoffTicketId || undefined,
                request_id: requestId || meta.request_id,
                cache_hit: cacheHit,
                cache_score: cacheScore,
                streaming: false,
              }
            : m
        )
      );
      setPlatformRefresh((n) => n + 1);
    } catch (e) {
      setMessages((prev) => prev.filter((m) => m.id !== assistantId));
      setError(e instanceof Error ? e.message : "发送失败");
    } finally {
      setLoading(false);
    }
  }

  async function handleHitlConfirm(pending: PendingActionRecord, approved: boolean) {
    if (!sessionId || loading) return;
    setLoading(true);
    setError(null);
    try {
      const result = await confirmChat(sessionId, pending.confirmation_id, approved);
      setMessages((prev) => [
        ...prev,
        {
          id: uid(),
          role: "assistant",
          content: result.reply,
          tool_calls: result.tool_calls,
          guard_passed: result.guard_passed,
          guard_notes: result.guard_notes,
          scene: result.scene,
          mode: result.mode,
          awaiting_confirmation: false,
        },
      ]);
      setPlatformRefresh((n) => n + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : "确认失败");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-slate-50">
      <header className="shrink-0 border-b border-slate-200 bg-white px-4 py-4 shadow-sm">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold text-brand-900">FinAgent</h1>
            <p className="text-sm text-slate-500">
              V{version} · LangGraph · Checkpoint: {checkpointBackend}
              {health?.workflow_count != null ? ` · ${health.workflow_count} 工作流` : ""}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={scene}
              onChange={(e) => setScene(e.target.value as SceneMode)}
              disabled={loading}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              <option value="auto">{sceneLabels.auto ?? "智能路由"}</option>
              {scenes.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
            <span
              className={`rounded-full px-3 py-1 text-xs font-medium ${
                agentMode === "offline"
                  ? "bg-red-100 text-red-700"
                  : agentMode === "llm"
                    ? "bg-green-100 text-green-700"
                    : "bg-amber-100 text-amber-800"
              }`}
            >
              {agentMode === "offline"
                ? "后端离线"
                : agentMode === "llm"
                  ? "LLM 模式"
                  : "Mock 演示模式"}
            </span>
          </div>
        </div>
      </header>

      <div className="mx-auto flex w-full max-w-6xl flex-1 min-h-0 flex-col gap-4 overflow-y-auto px-4 py-4 lg:flex-row lg:overflow-hidden">
        <main className="flex min-h-0 min-w-0 flex-1 flex-col lg:min-h-0">
          <div className="mb-3 flex shrink-0 flex-wrap gap-2">
            {suggestions.map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => handleSend(s)}
                disabled={loading}
                className="rounded-full border border-brand-100 bg-white px-3 py-1.5 text-sm text-brand-700 hover:bg-brand-50 disabled:opacity-50"
              >
                {s}
              </button>
            ))}
          </div>

          <div
            ref={messagesRef}
            className="min-h-0 flex-1 space-y-4 overflow-y-auto rounded-xl border border-slate-200 bg-white p-4 shadow-inner"
          >
            {messages.map((msg) => (
              <div
                key={msg.id}
                className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
              >
                <div
                  className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed whitespace-pre-wrap ${
                    msg.role === "user"
                      ? "bg-brand-600 text-white"
                      : "bg-slate-100 text-slate-800"
                  }`}
                >
                  {msg.cache_hit && msg.role === "assistant" && !msg.streaming && (
                    <div className="mb-2 rounded-lg border border-amber-200 bg-amber-50 px-2 py-1 text-xs text-amber-900">
                      语义缓存命中
                      {typeof msg.cache_score === "number"
                        ? ` · 相似度 ${msg.cache_score.toFixed(3)}`
                        : ""}
                      {msg.guard_notes ? (
                        <div className="mt-0.5 text-amber-800/80">{msg.guard_notes}</div>
                      ) : null}
                    </div>
                  )}
                  {msg.workflow_name && msg.role === "assistant" && !msg.streaming && (
                    <div className="mb-2 rounded-lg border border-indigo-200 bg-indigo-50 px-2 py-1 text-xs text-indigo-800">
                      多 Agent 链路 · {msg.workflow_name}
                      {msg.agents_used && msg.agents_used.length > 0 && (
                        <span className="ml-1 text-indigo-600">
                          ({msg.agents_used.join(" → ")})
                        </span>
                      )}
                    </div>
                  )}
                  {msg.routing_reason && msg.role === "assistant" && !msg.streaming && (
                    <div className="mb-2 rounded-lg border border-violet-200 bg-violet-50 px-2 py-1 text-xs text-violet-900">
                      <span className="font-medium">
                        路由
                        {msg.routing_method ? ` · ${msg.routing_method}` : ""}
                      </span>
                      <div className="mt-0.5 text-violet-800">{msg.routing_reason}</div>
                    </div>
                  )}
                  {msg.scene && msg.role === "assistant" && msg.id !== "welcome" && (
                    <div className="mb-2 text-xs font-medium text-brand-600">
                      {sceneLabels[msg.scene ?? ""] ?? msg.scene}
                    </div>
                  )}
                  {msg.content || (msg.streaming ? "▍" : "")}
                  {msg.role === "assistant" && !msg.streaming && msg.id !== "welcome" && (
                    <div className="mt-2 flex items-center gap-2 text-xs text-slate-500">
                      <span>{"反馈"}</span>
                      <button
                        type="button"
                        className={`rounded border px-2 py-0.5 ${
                          msg.feedback === "up"
                            ? "border-emerald-400 bg-emerald-50 text-emerald-700"
                            : "border-slate-200 hover:bg-slate-50"
                        }`}
                        disabled={!!msg.feedback}
                        onClick={async () => {
                          try {
                            await submitFeedback({
                              rating: "up",
                              session_id: sessionId,
                              request_id: msg.request_id,
                              scene: msg.scene,
                              message_preview: msg.content.slice(0, 120),
                            });
                            setMessages((prev) =>
                              prev.map((m) =>
                                m.id === msg.id ? { ...m, feedback: "up" } : m
                              )
                            );
                          } catch (e) {
                            setError(e instanceof Error ? e.message : "反馈失败");
                          }
                        }}
                      >
                        有用
                      </button>
                      <button
                        type="button"
                        className={`rounded border px-2 py-0.5 ${
                          msg.feedback === "down"
                            ? "border-amber-400 bg-amber-50 text-amber-700"
                            : "border-slate-200 hover:bg-slate-50"
                        }`}
                        disabled={!!msg.feedback}
                        onClick={async () => {
                          try {
                            await submitFeedback({
                              rating: "down",
                              session_id: sessionId,
                              request_id: msg.request_id,
                              scene: msg.scene,
                              message_preview: msg.content.slice(0, 120),
                            });
                            setMessages((prev) =>
                              prev.map((m) =>
                                m.id === msg.id ? { ...m, feedback: "down" } : m
                              )
                            );
                          } catch (e) {
                            setError(e instanceof Error ? e.message : "反馈失败");
                          }
                        }}
                      >
                        不准
                      </button>
                    </div>
                  )}
                  {msg.citations && msg.citations.length > 0 && (
                    <div className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 p-2 text-xs text-emerald-800">
                      <div className="font-medium">RAG 引用</div>
                      <ul className="mt-1 space-y-2">
                        {msg.citations.map((c) => (
                          <li key={c.chunk_id || c.id} className="rounded bg-white/60 p-1.5">
                            <div>
                              <span className="font-medium">{c.title}</span>
                              {c.category ? ` · ${c.category}` : ""}
                            </div>
                            {(c.chunk_id || c.retrieval_method || c.score != null) && (
                              <div className="mt-0.5 font-mono text-[11px] text-emerald-700">
                                {c.chunk_id ? `chunk=${c.chunk_id}` : ""}
                                {c.doc_id ? ` · doc=${c.doc_id}` : ""}
                                {c.retrieval_method ? ` · ${c.retrieval_method}` : ""}
                                {c.score != null
                                  ? ` · score=${typeof c.score === "number" ? c.score.toFixed(2) : c.score}`
                                  : ""}
                              </div>
                            )}
                            {c.snippet && (
                              <div className="mt-0.5 text-emerald-700">{c.snippet}</div>
                            )}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {msg.tool_calls && msg.tool_calls.length > 0 && !msg.streaming && (
                    <details className="mt-3 rounded-lg border border-slate-200 bg-white p-2 text-xs text-slate-600">
                      <summary className="cursor-pointer font-medium text-brand-700">
                        Agent 调用了 {msg.tool_calls.length} 个工具
                        {msg.guard_passed === false && (
                          <span className="ml-2 text-amber-600">· Guard 已修正</span>
                        )}
                        {msg.handoff && (
                          <span className="ml-2 text-blue-600">
                            · 建议转人工
                            {msg.handoff_ticket_id ? `（工单 ${msg.handoff_ticket_id}）` : ""}
                          </span>
                        )}
                      </summary>
                      <ul className="mt-2 space-y-2">
                        {msg.tool_calls.map((tc, i) => (
                          <li key={i} className="rounded bg-slate-50 p-2">
                            <div className="font-mono text-brand-600">
                              {tc.name}
                              {tc.denied && (
                                <span className="ml-2 text-red-600">· Tool ACL 已拒绝</span>
                              )}
                              {tc.pending && (
                                <span className="ml-2 text-orange-600">· HITL 待确认</span>
                              )}
                            </div>
                            <div className="mt-1 text-slate-500">{JSON.stringify(tc.args)}</div>
                            <div className="mt-1">{tc.result_summary}</div>
                            {tc.rag_meta && (
                              <div className="mt-1 font-mono text-[11px] text-slate-500">
                                backend={tc.rag_meta.rag_backend || "?"}
                                {tc.rag_meta.retrieval_method
                                  ? ` · method=${tc.rag_meta.retrieval_method}`
                                  : ""}
                                {tc.rag_meta.rerank_applied ? " · rerank=on" : ""}
                                {tc.rag_meta.top_chunk_ids?.length
                                  ? ` · chunks=${tc.rag_meta.top_chunk_ids.join(", ")}`
                                  : ""}
                              </div>
                            )}
                          </li>
                        ))}
                      </ul>
                    </details>
                  )}
                  {msg.awaiting_confirmation && msg.pending_action && !msg.streaming && (
                    <div className="mt-3 rounded-lg border border-orange-200 bg-orange-50 p-3">
                      <div className="text-xs font-medium text-orange-900">V4.5 待确认操作</div>
                      <p className="mt-1 whitespace-pre-wrap text-sm text-orange-900">
                        {msg.pending_action.message || msg.pending_action.tool_name}
                      </p>
                      <p className="mt-1 font-mono text-[11px] text-orange-800">
                        {msg.pending_action.tool_name} ·{" "}
                        {JSON.stringify(msg.pending_action.args)}
                      </p>
                      <div className="mt-3 flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={loading}
                          onClick={() => handleHitlConfirm(msg.pending_action!, true)}
                          className="rounded-lg bg-brand-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-brand-700 disabled:opacity-50"
                        >
                          确认执行
                        </button>
                        <button
                          type="button"
                          disabled={loading}
                          onClick={() => handleHitlConfirm(msg.pending_action!, false)}
                          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                        >
                          取消
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            ))}
            {loading && (
              <div className="text-sm text-slate-400">Agent 编排中（SSE 流式）...</div>
            )}
            <div ref={bottomRef} />
          </div>

          {error && (
            <div className="mt-2 shrink-0 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</div>
          )}

          <form
            className="mt-4 flex shrink-0 gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              handleSend(input);
            }}
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={
                scene === "teller"
                  ? "输入柜员业务问题，如：大额取款预约流程"
                  : scene === "wealth"
                    ? "输入理财问题，如：10万闲钱怎么理财"
                    : "输入您的问题，例如：本月账单多少？"
              }
              disabled={loading}
              className="flex-1 rounded-xl border border-slate-300 px-4 py-3 text-sm outline-none focus:border-brand-500 focus:ring-2 focus:ring-brand-100 disabled:bg-slate-100"
            />
            <button
              type="submit"
              disabled={loading || !input.trim()}
              className="rounded-xl bg-brand-600 px-5 py-3 text-sm font-medium text-white hover:bg-brand-700 disabled:opacity-50"
            >
              发送
            </button>
          </form>

          <p className="mt-3 shrink-0 text-center text-xs text-slate-400 lg:hidden">
            工作流 / Checkpoint / Token 见下方面板
          </p>
        </main>

        <PlatformPanel
          sessionId={sessionId}
          health={health}
          refreshSeq={platformRefresh}
          loading={loading}
          onTryExample={handleSend}
          onTokenSaved={loadInitialData}
          onAuthUserChanged={resetConversationForAuthChange}
          onNewSession={startNewSession}
        />
      </div>
    </div>
  );
}
