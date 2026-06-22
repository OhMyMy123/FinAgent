export interface ToolCallRecord {
  name: string;
  args: Record<string, unknown>;
  result_summary: string;
}

export interface CitationRecord {
  id: string;
  title: string;
  category?: string;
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
  workflow_count?: number;
  java_tool_backend?: string;
  rag_backend?: string;
  rag_chunk_count?: number;
  rag_vector_ready?: boolean;
}

export type SceneMode = "auto" | string;

export interface StreamEvent {
  type: "meta" | "tool" | "token" | "done" | "replace" | "agent";
  session_id?: string;
  scene?: string;
  mode?: string;
  name?: string;
  args?: Record<string, unknown>;
  result_summary?: string;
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
  agent?: string;
  agents?: string[];
}
