export type Check = { name: string; passed: boolean; detail: string };

export type Source = { id: string; document: string; section: string; text: string };

export type LedgerFact = {
  account: string;
  name: string;
  basis: "prior" | "budget";
  current_period_amount: string;
  comparison_amount: string;
  variance_amount: string;
  variance_pct: string;
  material: boolean;
  escalate_to_cfo: boolean;
  deciding_rule: string;
  driver: string;
  cite_as: string[];
};

export type AskResponse = {
  question: string;
  answer: string;
  mode: string;
  status: "verified" | "held";
  checks: Check[];
  sources: Source[];
  ledger: LedgerFact[];
  tool_calls: { tool: string; input: Record<string, unknown> }[];
  latency_ms: number;
  guard: {
    action: "pass" | "flag" | "block";
    injection_score: number;
    injection_rules: { rule: string; match: string; weight: number }[];
    pii_redacted: string[];
    question_sent_to_model: string;
    pii_redacted_in_answer: string[];
  };
  trace_id: string;
  cached?: boolean;
};

export type TraceSpan = { index: number; parent: number | null; name: string; start_ms: number; duration_ms: number; status: string; attributes: Record<string, unknown> };
export type Trace = { trace_id: string; name: string; duration_ms: number; attributes: Record<string, unknown>; spans: TraceSpan[] };

export type ReviewRow = LedgerFact & {
  commentary?: string;
  verification?: { status: "verified" | "held"; checks: Check[] };
};

export type Review = {
  period: string;
  mode: string;
  rows: ReviewRow[];
  summary: {
    lines_tested: number;
    must_explain: number;
    escalate_to_cfo: number;
    awaiting_explanation: number;
    held_by_verifier: number;
  };
};

export type Health = { ok: boolean; version: string; mode: string; retriever: string; period: string };

const BASE = (import.meta.env.VITE_API_BASE as string | undefined)?.replace(/\/$/, "") ?? "";

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, { headers: { "Content-Type": "application/json" }, ...init });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => call<Health>("/api/health"),
  ask: (question: string, tamper = false) => call<AskResponse>("/api/ask", { method: "POST", body: JSON.stringify({ question, tamper }) }),
  review: () => call<Review>("/api/variance-review"),
  policies: () => call<Source[]>("/api/policies"),
  trace: (id: string) => call<Trace>(`/api/traces/${encodeURIComponent(id)}`),
};
