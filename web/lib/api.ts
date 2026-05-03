import useSWR, { type Fetcher } from "swr";

/** Centralized fetcher: same-origin /api/wc/* is rewritten to the FastAPI backend
 *  by next.config.ts. Returns parsed JSON; throws on non-2xx. */
const json: Fetcher<unknown, string> = async (url) => {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) {
    throw new Error(`${r.status} ${r.statusText}: ${await r.text()}`);
  }
  return r.json();
};

export type SummaryResponse = {
  repo_label: string;
  baseline_events: number;
  wattclaw_events: number;
  cost_baseline: number;
  cost_wattclaw: number;
  input_tokens_baseline: number;
  input_tokens_wattclaw: number;
  output_tokens_baseline: number;
  output_tokens_wattclaw: number;
  cached_input_tokens_wattclaw: number;
  total_calls_baseline: number;
  total_calls_wattclaw: number;
  frontier_calls_baseline: number;
  frontier_calls_wattclaw: number;
  failed_cost_baseline: number;
  failed_cost_wattclaw: number;
  kwh_low_baseline: number;
  kwh_mid_baseline: number;
  kwh_high_baseline: number;
  kwh_low_wattclaw: number;
  kwh_mid_wattclaw: number;
  kwh_high_wattclaw: number;
  exposure_baseline_pct: number;
  exposure_wattclaw_pct: number;
  generated_at: string;
};

export type AuditResponse = {
  total_spend_usd: number;
  avoidable_spend_usd: number;
  recommended_monthly_usd: number;
  confidence: "low" | "medium" | "high";
  quality_risk: "low" | "medium" | "high";
  cost_by_model: Record<string, number>;
  waste_summary: Record<string, { count: number; cost: number; savings: number }>;
  top_recommendations: string[];
  monthly: {
    avg_savings_per_task_usd: number;
    monthly_savings_usd: number;
    annual_savings_usd: number;
    developers: number;
    tasks_per_dev_per_day: number;
    workdays_per_month: number;
  };
};

export type QualityTrend = {
  merges: number; ai_merges: number;
  reverts: number; ai_reverts: number;
  revert_rate: number; ai_revert_rate: number;
  defects: { low: number; medium: number; high: number };
  defect_escape_rate: number;
  coverage_first: number | null;
  coverage_latest: number | null;
  coverage_delta_pp: number | null;
};

export type CostGroup = {
  key: string;
  events: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  failed_cost_usd: number;
  accepted: boolean;
};

export type EvidenceItem = {
  arm: "baseline" | "wattclaw";
  event_id: string;
  packet_hash: string;
};

export function useSummary() {
  return useSWR<SummaryResponse>("/api/wc/summary", json, {
    refreshInterval: 10000,
  });
}
export function useAudit() {
  return useSWR<AuditResponse>("/api/wc/audit", json);
}
export function useQuality() {
  return useSWR<QualityTrend>("/api/wc/quality", json);
}
export function useCostPerPr() {
  return useSWR<CostGroup[]>("/api/wc/cost-per-pr", json);
}
export function useCostPerIssue() {
  return useSWR<CostGroup[]>("/api/wc/cost-per-issue", json);
}
export function useEvidence() {
  return useSWR<EvidenceItem[]>("/api/wc/evidence", json);
}
