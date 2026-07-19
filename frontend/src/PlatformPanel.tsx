import { useCallback, useEffect, useMemo, useState } from "react";
import {
  fetchAdminSettings,
  fetchAuditEvents,
  fetchAuthTools,
  fetchCheckpoint,
  fetchWorkflows,
  loginUser,
  updateAdminSettings,
} from "./api";
import {
  clearAuth,
  getApiToken,
  getStoredUser,
  setApiToken,
  setStoredUser,
} from "./auth";
import type {
  AuditEventItem,
  CheckpointDetail,
  HealthResponse,
  SettingsFieldItem,
  UserProfile,
  WorkflowSummary,
} from "./types";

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
  /** 登录/退出后清空会话，避免跨用户复用 session_id */
  onAuthUserChanged?: () => void;
  onNewSession?: () => void;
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
  onAuthUserChanged,
  onNewSession,
}: PlatformPanelProps) {
  const [tokenInput, setTokenInput] = useState(getApiToken);
  const [tokenSaved, setTokenSaved] = useState(!!getApiToken());
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [loginError, setLoginError] = useState<string | null>(null);
  const [loginLoading, setLoginLoading] = useState(false);
  const [currentUser, setCurrentUser] = useState<UserProfile | null>(getStoredUser);
  const [workflows, setWorkflows] = useState<WorkflowSummary[]>([]);
  const [wfError, setWfError] = useState<string | null>(null);
  const [checkpoint, setCheckpoint] = useState<CheckpointDetail | null>(null);
  const [ckptError, setCkptError] = useState<string | null>(null);
  const [ckptLoading, setCkptLoading] = useState(false);
  const [allowedTools, setAllowedTools] = useState<string[]>([]);
  const [toolsAclEnabled, setToolsAclEnabled] = useState(false);
  const [auditEvents, setAuditEvents] = useState<AuditEventItem[]>([]);
  const [auditError, setAuditError] = useState<string | null>(null);
  const [auditLoading, setAuditLoading] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsItems, setSettingsItems] = useState<SettingsFieldItem[]>([]);
  const [settingsDraft, setSettingsDraft] = useState<Record<string, string>>({});
  const [settingsPath, setSettingsPath] = useState("");
  const [settingsNote, setSettingsNote] = useState("");
  const [settingsError, setSettingsError] = useState<string | null>(null);
  const [settingsMsg, setSettingsMsg] = useState<string | null>(null);
  const [settingsLoading, setSettingsLoading] = useState(false);
  const [settingsSaving, setSettingsSaving] = useState(false);

  const loadWorkflows = useCallback(() => {
    fetchWorkflows()
      .then(setWorkflows)
      .catch((e) => setWfError(e instanceof Error ? e.message : "加载失败"));
  }, []);

  const loadAllowedTools = useCallback(() => {
    if (!getApiToken()) {
      setAllowedTools([]);
      setToolsAclEnabled(false);
      return;
    }
    fetchAuthTools()
      .then((data) => {
        if (!data) {
          setAllowedTools([]);
          setToolsAclEnabled(false);
          return;
        }
        setToolsAclEnabled(data.tool_acl_enabled);
        setAllowedTools(data.allowed_tools ?? []);
      })
      .catch(() => {
        setAllowedTools([]);
        setToolsAclEnabled(false);
      });
  }, []);

  const loadAuditEvents = useCallback(() => {
    if (!getApiToken() || getStoredUser()?.role !== "admin" || !health?.audit_enabled) {
      setAuditEvents([]);
      setAuditError(null);
      return;
    }
    setAuditLoading(true);
    setAuditError(null);
    fetchAuditEvents(30)
      .then((data) => {
        setAuditEvents(data?.events ?? []);
      })
      .catch((e) => {
        setAuditEvents([]);
        setAuditError(e instanceof Error ? e.message : "加载失败");
      })
      .finally(() => setAuditLoading(false));
  }, [health?.audit_enabled]);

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

  const loadSettings = useCallback(() => {
    if (!getApiToken() || getStoredUser()?.role !== "admin") {
      setSettingsItems([]);
      return;
    }
    setSettingsLoading(true);
    setSettingsError(null);
    fetchAdminSettings()
      .then((data) => {
        setSettingsItems(data.items);
        setSettingsPath(data.env_path);
        setSettingsNote(data.note || "");
        const draft: Record<string, string> = {};
        for (const item of data.items) draft[item.key] = item.value ?? "";
        setSettingsDraft(draft);
      })
      .catch((e) => {
        setSettingsError(e instanceof Error ? e.message : "加载失败");
      })
      .finally(() => setSettingsLoading(false));
  }, []);

  useEffect(() => {
    loadWorkflows();
    loadAllowedTools();
    loadAuditEvents();
  }, [loadWorkflows, loadAllowedTools, loadAuditEvents, refreshSeq]);

  useEffect(() => {
    if (settingsOpen) loadSettings();
  }, [settingsOpen, loadSettings, refreshSeq]);

  useEffect(() => {
    loadCheckpoint();
  }, [loadCheckpoint, refreshSeq]);

  function handleSaveToken() {
    setApiToken(tokenInput);
    setTokenSaved(!!tokenInput.trim());
    onTokenSaved();
    loadWorkflows();
  }

  async function handleLogin() {
    setLoginError(null);
    setLoginLoading(true);
    try {
      const resp = await loginUser(username, password);
      setApiToken(resp.access_token);
      setStoredUser(resp.user);
      setCurrentUser(resp.user);
      setTokenSaved(true);
      onAuthUserChanged?.();
      loadWorkflows();
      loadAllowedTools();
      loadAuditEvents();
      if (resp.user.role === "admin") loadSettings();
    } catch (e) {
      setLoginError(e instanceof Error ? e.message : "登录失败");
    } finally {
      setLoginLoading(false);
    }
  }

  function handleLogout() {
    clearAuth();
    setTokenInput("");
    setCurrentUser(null);
    setTokenSaved(false);
    onAuthUserChanged?.();
    setAllowedTools([]);
    setToolsAclEnabled(false);
    setAuditEvents([]);
    setAuditError(null);
    setSettingsOpen(false);
    setSettingsItems([]);
    setSettingsDraft({});
    setSettingsMsg(null);
    setSettingsError(null);
  }

  async function handleSaveSettings() {
    setSettingsSaving(true);
    setSettingsError(null);
    setSettingsMsg(null);
    try {
      const data = await updateAdminSettings(settingsDraft);
      setSettingsItems(data.items);
      setSettingsPath(data.env_path);
      setSettingsNote(data.note || "");
      const draft: Record<string, string> = {};
      for (const item of data.items) draft[item.key] = item.value ?? "";
      setSettingsDraft(draft);
      setSettingsMsg("已保存到 .env 并热加载");
    } catch (e) {
      setSettingsError(e instanceof Error ? e.message : "保存失败");
    } finally {
      setSettingsSaving(false);
    }
  }

  const settingsGroups = useMemo(() => {
    const groups: { name: string; items: SettingsFieldItem[] }[] = [];
    const index = new Map<string, number>();
    for (const item of settingsItems) {
      let i = index.get(item.group);
      if (i === undefined) {
        i = groups.length;
        index.set(item.group, i);
        groups.push({ name: item.group, items: [] });
      }
      groups[i].items.push(item);
    }
    return groups;
  }, [settingsItems]);

  const isAdmin = currentUser?.role === "admin";

  const apiKeyRequired = health?.api_key_required ?? false;
  const jwtEnabled = health?.jwt_enabled ?? false;
  const hasToken = !!getApiToken();
  const values = checkpoint ? checkpointValues(checkpoint) : {};
  const workflowId = values.workflow_id as string | undefined;
  const agentsCompleted = values.agents_completed as string[] | undefined;
  const currentAgent = values.current_agent as string | undefined;
  const routingMethod = values.routing_method as string | undefined;
  const routingReason = values.routing_reason as string | undefined;
  const showAuditPanel = isAdmin && (health?.audit_enabled ?? true);

  function auditOutcomeClass(outcome: string): string {
    if (outcome === "success") return "bg-green-100 text-green-800";
    if (outcome === "denied") return "bg-red-100 text-red-800";
    return "bg-amber-100 text-amber-800";
  }

  return (
    <aside className="flex w-full shrink-0 flex-col gap-4 lg:sticky lg:top-0 lg:max-h-full lg:w-80 lg:self-start lg:overflow-y-auto">
      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <h2 className="text-sm font-semibold text-slate-800">鉴权</h2>
        {jwtEnabled ? (
          <>
            <p className="mt-1 text-xs text-slate-500">
              V4.2 JWT 已启用。Demo 账号：customer / teller / admin（密码见 README）
            </p>
            {currentUser ? (
              <div className="mt-2 rounded-lg bg-green-50 p-2 text-xs text-green-900">
                已登录：{currentUser.display_name || currentUser.username}（{currentUser.role}）
              </div>
            ) : (
              <>
                <input
                  type="text"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="用户名"
                  className="mt-2 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-brand-500"
                />
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="密码"
                  className="mt-2 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-brand-500"
                />
                {loginError && <p className="mt-2 text-xs text-red-600">{loginError}</p>}
                <button
                  type="button"
                  onClick={handleLogin}
                  disabled={loginLoading || !username || !password}
                  className="mt-2 rounded-lg bg-brand-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-brand-700 disabled:opacity-50"
                >
                  {loginLoading ? "登录中…" : "登录获取 JWT"}
                </button>
              </>
            )}
            {currentUser && (
              <div className="mt-2 flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  onClick={handleLogout}
                  className="text-xs text-slate-600 underline hover:text-slate-900"
                >
                  退出登录
                </button>
                {onNewSession && (
                  <button
                    type="button"
                    onClick={onNewSession}
                    className="text-xs text-brand-700 underline hover:text-brand-900"
                  >
                    新会话
                  </button>
                )}
              </div>
            )}
            {currentUser && toolsAclEnabled && (
              <div className="mt-3 rounded-lg border border-violet-100 bg-violet-50/60 p-2">
                <div className="text-xs font-medium text-violet-900">
                  V4.3 Tool ACL（{currentUser.role}）
                </div>
                <p className="mt-1 text-[11px] text-violet-800">
                  可调用 {allowedTools.length} 个 Tool
                </p>
                <ul className="mt-1 max-h-24 space-y-0.5 overflow-y-auto font-mono text-[11px] text-violet-700">
                  {allowedTools.map((t) => (
                    <li key={t}>{t}</li>
                  ))}
                </ul>
              </div>
            )}
            {showAuditPanel && (
              <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50/80 p-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="text-xs font-medium text-slate-900">V4.4 审计日志</div>
                  <button
                    type="button"
                    onClick={loadAuditEvents}
                    disabled={auditLoading}
                    className="text-[11px] text-brand-700 hover:underline disabled:opacity-50"
                  >
                    刷新
                  </button>
                </div>
                <p className="mt-1 text-[11px] text-slate-600">最近 {auditEvents.length} 条（admin 可见）</p>
                {auditLoading && <p className="mt-1 text-[11px] text-slate-400">加载中…</p>}
                {auditError && <p className="mt-1 text-[11px] text-red-600">{auditError}</p>}
                <ul className="mt-2 max-h-48 space-y-2 overflow-y-auto">
                  {auditEvents.map((ev) => (
                    <li key={ev.event_id} className="rounded border border-slate-200 bg-white p-2 text-[11px]">
                      <div className="flex flex-wrap items-center gap-1">
                        <span className="font-mono text-slate-800">{ev.event_type}</span>
                        <span className={`rounded px-1 py-0.5 ${auditOutcomeClass(ev.outcome)}`}>
                          {ev.outcome}
                        </span>
                      </div>
                      <div className="mt-1 text-slate-500">
                        {ev.username || ev.user_id || "—"} · {ev.timestamp.slice(0, 19)}
                      </div>
                      {ev.tool_name && (
                        <div className="mt-0.5 font-mono text-violet-700">{ev.tool_name}</div>
                      )}
                      {ev.message_preview && (
                        <div className="mt-0.5 line-clamp-2 text-slate-700">{ev.message_preview}</div>
                      )}
                    </li>
                  ))}
                </ul>
                {!auditLoading && !auditError && auditEvents.length === 0 && (
                  <p className="mt-2 text-[11px] text-slate-400">暂无审计事件，请先登录或发起对话</p>
                )}
              </div>
            )}
            {isAdmin && (
              <div className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50/70 p-2">
                <div className="text-xs font-medium text-emerald-900">环境配置 (.env)</div>
                <p className="mt-1 text-[11px] text-emerald-800">
                  查看/修改 backend/.env 各项（含备注与下拉选项）
                </p>
                <button
                  type="button"
                  onClick={() => setSettingsOpen(true)}
                  className="mt-2 rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-800"
                >
                  打开配置面板
                </button>
              </div>
            )}
          </>
        ) : (
          <>
            <p className="mt-1 text-xs text-slate-500">
              {apiKeyRequired
                ? "后端已开启 FINAGENT_API_KEY，除 health 外需 Bearer Token"
                : "Demo 模式：未配置鉴权时可留空"}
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
          </>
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
          <div className="mt-2 flex items-start justify-between gap-2">
            <p className="break-all font-mono text-xs text-slate-600">session: {sessionId}</p>
            {onNewSession && (
              <button
                type="button"
                onClick={onNewSession}
                className="shrink-0 text-xs text-brand-700 hover:underline"
              >
                新会话
              </button>
            )}
          </div>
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

      {settingsOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4">
          <div className="flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xl">
            <div className="flex items-start justify-between gap-3 border-b border-slate-200 px-4 py-3">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">环境配置</h2>
                <p className="mt-0.5 break-all font-mono text-[11px] text-slate-500">{settingsPath || "—"}</p>
                {settingsNote && <p className="mt-1 text-[11px] text-amber-700">{settingsNote}</p>}
              </div>
              <button
                type="button"
                onClick={() => setSettingsOpen(false)}
                className="rounded px-2 py-1 text-xs text-slate-600 hover:bg-slate-100"
              >
                关闭
              </button>
            </div>
            <div className="flex-1 space-y-4 overflow-y-auto px-4 py-3">
              {settingsLoading && <p className="text-xs text-slate-400">加载中…</p>}
              {settingsError && <p className="text-xs text-red-600">{settingsError}</p>}
              {settingsMsg && <p className="text-xs text-green-700">{settingsMsg}</p>}
              {settingsGroups.map((group) => (
                <section key={group.name}>
                  <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
                    {group.name}
                  </h3>
                  <div className="space-y-3">
                    {group.items.map((item) => {
                      const isSelect =
                        item.kind === "bool" ||
                        item.kind === "choice" ||
                        (item.choices && item.choices.length > 0);
                      const options = [
                        ...(item.choices.length ? item.choices : ["true", "false"]),
                      ];
                      const current = settingsDraft[item.key] ?? "";
                      if (current && !options.includes(current)) options.unshift(current);
                      return (
                        <label key={item.key} className="block rounded-lg border border-slate-100 bg-slate-50/80 p-3">
                          <div className="flex flex-wrap items-baseline justify-between gap-2">
                            <span className="text-sm font-medium text-slate-800">{item.label}</span>
                            <span className="font-mono text-[11px] text-slate-400">{item.key}</span>
                          </div>
                          <p className="mt-0.5 text-[11px] text-slate-500">{item.description}</p>
                          {isSelect ? (
                            <select
                              value={current}
                              onChange={(e) =>
                                setSettingsDraft((prev) => ({ ...prev, [item.key]: e.target.value }))
                              }
                              className="mt-2 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm outline-none focus:border-brand-500"
                            >
                              {options.map((opt) => (
                                <option key={opt} value={opt}>
                                  {opt}
                                </option>
                              ))}
                            </select>
                          ) : (
                            <input
                              type={item.kind === "number" ? "number" : "text"}
                              value={settingsDraft[item.key] ?? ""}
                              onChange={(e) =>
                                setSettingsDraft((prev) => ({ ...prev, [item.key]: e.target.value }))
                              }
                              className="mt-2 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 font-mono text-sm outline-none focus:border-brand-500"
                              autoComplete="off"
                              spellCheck={false}
                            />
                          )}
                        </label>
                      );
                    })}
                  </div>
                </section>
              ))}
            </div>
            <div className="flex items-center justify-end gap-2 border-t border-slate-200 px-4 py-3">
              <button
                type="button"
                onClick={loadSettings}
                disabled={settingsLoading || settingsSaving}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                重新加载
              </button>
              <button
                type="button"
                onClick={handleSaveSettings}
                disabled={settingsLoading || settingsSaving || settingsItems.length === 0}
                className="rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-800 disabled:opacity-50"
              >
                {settingsSaving ? "保存中…" : "保存配置"}
              </button>
            </div>
          </div>
        </div>
      )}
    </aside>
  );
}
