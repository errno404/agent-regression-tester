export type Summary = {
  trials: number; passed: number; failed: number; execution_error: number; invalid: number;
  cancelled: number; success_rate: number | null; tool_calls: number;
  latency_median_ms: number | null; latency_p95_ms: number | null;
  prompt_tokens: number | null; completion_tokens: number | null;
};
export type Manifest = { agent_version: string; dataset_id: string; model_id: string; trials: number };
export type Run = {
  run_id: string; state: string; kind: "live_model" | "scripted"; manifest: Manifest;
  total_trials: number; completed_trials: number; created_at: string; error: string | null;
  summary: Summary; temporary: boolean;
};
export type TrialRow = { trial_id: string; case_id: string; trial_index: number; status: string; reasons: string[] };
export type RunDetail = Run & { trials: TrialRow[] };
export type Check = { type: string; status: string; required: boolean; expected: string; observed: string; reason: string };
export type ToolCall = { call_id: string; index: number; name: string; arguments: Record<string, unknown> | null;
  raw_arguments: string; status: string; result: unknown; error: string | null; elapsed_ms: number };
export type TrialView = {
  trial: { trial_id: string; case_id: string; trial_index: number; status: string; checks: Check[];
    result: { final_output: Record<string, unknown> | null; tool_calls: ToolCall[] | null; error: string | null;
      metadata: { final_text?: string } } };
  case: { instruction: string; category: string; expected: Record<string, unknown> } | null;
};
export type Comparison = {
  compatible: boolean; verdict: string; reasons: string[]; limitations: string[];
  baseline: Summary; candidate: Summary; difference: number | null; ci_low: number | null;
  ci_high: number | null; margin: number;
  cases: { case_id: string; baseline_rate: number; candidate_rate: number; change: string }[];
};
export type Agents = { access: "open" | "token" | "read_only" | "public"; live_configured: boolean; max_trials: number;
  agents: { id: string; kind: string; model_id: string; description: string }[] };

export type DatasetInfo = { id: string; version: string; split: string; cases: number };

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const token = sessionStorage.getItem("art-token");
  const response = await fetch(`/api/v1${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
  });
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = typeof body?.detail === "string" ? body.detail : `Request failed (${response.status}).`;
    throw new Error(detail);
  }
  return body as T;
}
