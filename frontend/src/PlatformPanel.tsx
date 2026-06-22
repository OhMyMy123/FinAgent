import { useCallback, useEffect, useState } from "react";
import { fetchCheckpoint, fetchWorkflows } from "./api";
import { getApiToken, setApiToken } from "./auth";
import type { CheckpointDetail, HealthResponse, WorkflowSummary } from "./types";

const WORKFLOW_EXAMPLES: Record<string, string> = {
  anomaly_detection: "这月账单有没有异常消费？",
  installment_plan: "京东那笔3999的消费想分6期",
  due_date_change: "还款日能改到15号吗？",
};

interface PlatformPanelProps {
  sessionId: string | null;
  health: HealthResponse | null;
  refreshSeq: number;
  loading: boolean;
  onTryExample: (text: string) => void;
  onTokenSaved: () => void;
}

function checkpointValues(ckpt: CheckpointDetail): Record<string, unknown> {
  return ckpt.values ?? {};
}

export default function PlatformPanel({
  sessionId,
  health,
  refreshSeq,
  loading,
  onTryExample,
  onTokenSaved,
}: PlatformPanelProps) {
  const [tokenInput, setTokenInput] = useState(getApiToken);
  const [tokenSaved, setTokenSaved] = useState(!!getApiToken());
  const [workflows, setWorkflows] = useState<WorkflowSummary[]>([]);
  const [wfError, setWfError] = useState<string | null>(null);
  const [checkpoint, setCheckpoint] = useState<CheckpointDetail | null>(null);
  const [ckptError, setCkptError] = useState<string | null>(null);
  const [ckptLoading, setCkptLoading] = useState(false);

  const loadWorkflows = useCallback(() => {
    fetchWorkflows()
      .then(setWorkflows)
      .catch((e) => setWfError(e instanceof Error ? e.message : "加载失败"));
  }, []);

  const loadCheckpoint = useCallback(() => {
    if (!sessionId) {
      setCheckpoint(null);
      setCkptError(null);
      return;
    }
    setCkptLoading(true);
    setCkptError(null);
    fetchCheckpoint(sessionId)
      .then(setCheckpoint)
      .catch((e) => {
        setCheckpoint(null);
        setCkptError(e instanceof Error ? e.message : "加载失败");
      })
      .finally(() => setCkptLoading(false));
  }, [sessionId]);

  useEffect(() => {
    loadWorkflows();
  }, [loadWorkflows, refreshSeq]);

  useEffect(() => {
    loadCheckpoint();
  }, [loadCheckpoint, refreshSeq]);

  function handleSaveToken() {
    setApiToken(tokenInput);
    setTokenSaved(!!tokenInput.trim());
    onTokenSaved();
    loadWorkflows();
  }

  const apiKeyRequired = health?.api_key_required ?? false;
  const hasToken = !!getApiToken();
  const values = checkpoint ? checkpointValues(checkpoint) : {};
  const workflowId = values.workflow_id as string | undefined;
  const agentsCompleted = values.agents_completed as string[] | undefined;
  const currentAgent = values.current_agent as string | undefined;
  const routingMethod = values.routing_method as string | undefined;
  const routingReason = values.routing_reason as string | undefined;

  return (
    <aside className="flex w-full shrink-0 flex-col gap-4 lg:sticky lg:top-0 lg:max-h-full lg:w-80 lg:self-start lg:overflow-y-auto">
      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <h2 className="text-sm font-semibold text-slate-800">鉴权 Token</h2>
        <p className="mt-1 text-xs text-slate-500">
          {apiKeyRequired
            ? "后端已开启 FINAGENT_API_KEY，除 health 外需 Bearer Token"
            : "Demo 模式：未配置后端 Key 时可留空"}
        </p>
        <input
          type="password"
          value={tokenInput}
          onChange={(e) => setTokenInput(e.target.value)}
          placeholder="Bearer API Key"
          className="mt-2 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-brand-500"
        />
        <div className="mt-2 flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={handleSaveToken}
            className="rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-900"
          >
            保存 Token
          </button>
          <span
            className={`rounded-full px-2 py-0.5 text-xs ${
              apiKeyRequired && !hasToken
                ? "bg-amber-100 text-amber-800"
                : hasToken
                  ? "bg-green-100 text-green-700"
                  : "bg-slate-100 text-slate-600"
            }`}
          >
            {apiKeyRequired && !hasToken
              ? "待配置"
              : hasToken
                ? "已配置"
                : "无需鉴权"}
          </span>
        </div>
        {tokenSaved && hasToken && (
          <p className="mt-2 text-xs text-green-700">Token 已保存到 localStorage</p>
        )}
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-800">
            工作流 ({health?.workflow_count ?? workflows.length})
          </h2>
        </div>
        {wfError && <p className="mt-2 text-xs text-red-600">{wfError}</p>}
        <ul className="mt-3 max-h-64 space-y-3 overflow-y-auto">
          {workflows.map((wf) => (
            <li key={wf.id} className="rounded-lg border border-indigo-100 bg-indigo-50/50 p-3">
              <div className="text-sm font-medium text-indigo-900">{wf.name}</div>
              <div className="mt-0.5 font-mono text-xs text-indigo-600">{wf.id}</div>
              <p className="mt-1 text-xs text-slate-600">{wf.description}</p>
              {wf.agents.length > 0 && (
                <p className="mt-1 text-xs text-indigo-700">{wf.agents.join(" → ")}</p>
              )}
              {WORKFLOW_EXAMPLES[wf.id] && (
                <button
                  type="button"
                  disabled={loading}
                  onClick={() => onTryExample(WORKFLOW_EXAMPLES[wf.id])}
                  className="mt-2 text-xs text-brand-700 underline hover:text-brand-900 disabled:opacity-50"
                >
                  试一下示例问题
                </button>
              )}
            </li>
          ))}
        </ul>
        {!wfError && workflows.length === 0 && (
          <p className="mt-2 text-xs text-slate-400">暂无工作流</p>
        )}
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-800">Checkpoint 状态</h2>
          <button
            type="button"
            onClick={loadCheckpoint}
            disabled={!sessionId || ckptLoading}
            className="text-xs text-brand-700 hover:underline disabled:opacity-50"
          >
            刷新
          </button>
        </div>
        <p className="mt-1 text-xs text-slate-500">
          后端: {health?.checkpoint_backend ?? "—"} · 消息: {health?.message_store_backend ?? "—"}
        </p>
        {!sessionId && (
          <p className="mt-3 text-xs text-slate-400">发送第一条消息后显示 session checkpoint</p>
        )}
        {sessionId && (
          <p className="mt-2 break-all font-mono text-xs text-slate-600">session: {sessionId}</p>
        )}
        {ckptLoading && <p className="mt-2 text-xs text-slate-400">加载中…</p>}
        {ckptError && <p className="mt-2 text-xs text-red-600">{ckptError}</p>}
        {checkpoint && (
          <dl className="mt-3 space-y-1.5 text-xs">
            <div className="flex justify-between gap-2">
              <dt className="text-slate-500">checkpoint_id</dt>
              <dd className="truncate font-mono text-slate-700">
                {checkpoint.checkpoint_id ?? "—"}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-500">scene</dt>
              <dd className="text-slate-700">{checkpoint.scene ?? "—"}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-500">workflow</dt>
              <dd className="font-mono text-slate-700">{workflowId ?? "—"}</dd>
            </div>
            {routingMethod && (
              <div>
                <dt className="text-slate-500">routing</dt>
                <dd className="mt-0.5 text-violet-800">
                  <span className="font-mono">{routingMethod}</span>
                  {routingReason ? ` · ${routingReason}` : ""}
                </dd>
              </div>
            )}
            <div className="flex justify-between gap-2">
              <dt className="text-slate-500">current_agent</dt>
              <dd className="font-mono text-slate-700">{currentAgent ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-slate-500">agents_completed</dt>
              <dd className="mt-0.5 text-indigo-700">
                {agentsCompleted?.length ? agentsCompleted.join(" → ") : "—"}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-500">mode</dt>
              <dd className="text-slate-700">{checkpoint.mode ?? "—"}</dd>
            </div>
            {checkpoint.last_reply && (
              <div>
                <dt className="text-slate-500">last_reply</dt>
                <dd className="mt-0.5 line-clamp-3 text-slate-700">{checkpoint.last_reply}</dd>
              </div>
            )}
          </dl>
        )}
        {sessionId && !ckptLoading && !ckptError && !checkpoint && (
          <p className="mt-3 text-xs text-amber-700">暂无 checkpoint（可能尚未持久化）</p>
        )}
      </section>
    </aside>
  );
}
