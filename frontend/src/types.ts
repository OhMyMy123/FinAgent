export interface ToolCallRecord {
  name: string;
  args: Record<string, unknown>;
  result_summary: string;
  rag_meta?: RagToolMeta;
  denied?: boolean;
  pending?: boolean;
}

export interface PendingActionRecord {
  confirmation_id: string;
  tool_name: string;
  args: Record<string, unknown>;
  message?: string;
  scene?: string;
}

export interface RagToolMeta {
  rag_backend?: string;
  retrieval_method?: string;
  count?: number;
  top_chunk_ids?: string[];
  top_doc_ids?: string[];
  rerank_applied?: boolean;
}
export interface CitationRecord {
  id: string;
  title: string;
  category?: string;
  doc_id?: string;
  chunk_id?: string;
  score?: number | null;
  retrieval_method?: string;
  snippet?: string;
}

export interface ChatResponse {
  session_id: string;
  reply: string;
  tool_calls: ToolCallRecord[];
  mode: "llm" | "mock";
  guard_passed?: boolean;
  guard_notes?: string;
  handoff?: boolean;
  scene?: string;
  citations?: CitationRecord[];
  workflow_id?: string;
  workflow_name?: string;
  agents_used?: string[];
  routing_method?: string;
  routing_reason?: string;
  request_id?: string;
  tools_used?: string[];
  guard_violations?: string[];
  awaiting_confirmation?: boolean;
  pending_action?: PendingActionRecord | null;
  handoff_ticket_id?: string | null;
  cache_hit?: boolean;
  cache_score?: number | null;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  tool_calls?: ToolCallRecord[];
  mode?: string;
  guard_passed?: boolean;
  guard_notes?: string;
  handoff?: boolean;
  scene?: string;
  citations?: CitationRecord[];
  agents_used?: string[];
  workflow_name?: string;
  workflow_id?: string;
  routing_method?: string;
  routing_reason?: string;
  streaming?: boolean;
  awaiting_confirmation?: boolean;
  pending_action?: PendingActionRecord | null;
  handoff_ticket_id?: string | null;
  request_id?: string;
  feedback?: "up" | "down" | null;
  cache_hit?: boolean;
  cache_score?: number | null;
}

export interface SceneSummary {
  id: string;
  name: string;
  description: string;
  handler: string;
}

export interface WorkflowSummary {
  id: string;
  name: string;
  scene: string;
  description: string;
  agents: string[];
  route_priority?: number;
}

export interface CheckpointDetail {
  thread_id: string;
  checkpoint_id?: string | null;
  scene?: string | null;
  last_reply?: string | null;
  guard_passed?: boolean | null;
  handoff?: boolean;
  mode?: string | null;
  updated_at?: string | null;
  values?: Record<string, unknown>;
}

export interface HealthResponse {
  status: string;
  agent_mode: string;
  version?: string;
  checkpoint_backend?: string;
  message_store_backend?: string;
  langfuse_enabled?: boolean;
  scene_count?: number;
  api_key_required?: boolean;
  auth_mode?: string;
  jwt_enabled?: boolean;
  tool_acl_enabled?: boolean;
  audit_enabled?: boolean;
  hitl_enabled?: boolean;
  workflow_count?: number;
  java_tool_backend?: string;
  rag_backend?: string;
  rag_chunk_count?: number;
  rag_vector_ready?: boolean;
  rag_vector_store?: string;
  rag_chroma_ready?: boolean;
  prompt_catalog_count?: number;
  model_gateway_enabled?: boolean;
  model_roles?: Record<string, string>;
  model_failover_count?: number;
  mcp_server_ready?: boolean;
  mcp_tool_count?: number;
}

export interface UserProfile {
  user_id: string;
  username: string;
  role: string;
  display_name?: string;
  auth_method?: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: UserProfile;
}

export interface AuditEventItem {
  event_id: string;
  timestamp: string;
  event_type: string;
  outcome: string;
  request_id?: string | null;
  user_id?: string | null;
  username?: string | null;
  role?: string | null;
  session_id?: string | null;
  scene?: string | null;
  resolved_scene?: string | null;
  tool_name?: string | null;
  message_preview?: string | null;
  detail?: Record<string, unknown>;
}

export interface AuditEventsResponse {
  audit_enabled: boolean;
  count: number;
  events: AuditEventItem[];
}

export interface AuthToolsResponse {
  role: string;
  tool_acl_enabled: boolean;
  allowed_tools: string[];
}

export interface SettingsFieldItem {
  key: string;
  label: string;
  group: string;
  description: string;
  kind: "text" | "secret" | "bool" | "choice" | "number" | string;
  choices: string[];
  default: string;
  value: string;
}

export interface SettingsListResponse {
  env_path: string;
  note: string;
  items: SettingsFieldItem[];
}

export type SceneMode = "auto" | string;

export interface StreamEvent {
  type: "meta" | "tool" | "token" | "done" | "replace" | "agent" | "error" | "request";
  session_id?: string;
  scene?: string;
  mode?: string;
  message?: string;
  name?: string;
  args?: Record<string, unknown>;
  result_summary?: string;
  rag_meta?: RagToolMeta;
  denied?: boolean;
  content?: string;
  guard_passed?: boolean;
  guard_notes?: string;
  handoff?: boolean;
  citations?: CitationRecord[];
  tool_calls?: ToolCallRecord[];
  workflow_id?: string;
  workflow_name?: string;
  agents_used?: string[];
  routing_method?: string;
  routing_reason?: string;
  awaiting_confirmation?: boolean;
  pending_action?: PendingActionRecord;
  handoff_ticket_id?: string;
  agent?: string;
  agents?: string[];
  request_id?: string;
  reply?: string;
  cache_hit?: boolean;
  cache_score?: number | null;
}
