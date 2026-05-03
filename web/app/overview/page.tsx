"use client";
import Card from "@/components/Card";
import Kpi from "@/components/Kpi";
import PageHeader from "@/components/PageHeader";
import { useAudit, useQuality, useSummary } from "@/lib/api";
import { isReduction, money, pctReduction } from "@/lib/format";

export default function Overview() {
  const { data: s, error: se } = useSummary();
  const { data: a } = useAudit();
  const { data: q } = useQuality();

  if (se) return <ErrorBox err={String(se)} />;
  if (!s)  return <SkeletonOverview />;

  const costSaved = Math.max(0, s.cost_baseline - s.cost_wattclaw);
  const tokensSaved = Math.max(0, s.input_tokens_baseline - s.input_tokens_wattclaw);

  return (
    <>
      <PageHeader
        title="Overview"
        sub="Headline KPIs and CFO extrapolation"
        meta={`${s.repo_label}\ngenerated ${s.generated_at}`}
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 mb-6">
        <Kpi accent="accent"
             label="AI spend saved"
             value={money(costSaved)}
             delta={`${pctReduction(s.cost_baseline, s.cost_wattclaw)} of baseline`}
             deltaDirection={isReduction(s.cost_baseline, s.cost_wattclaw) ? "up" : "down"}
             proof="calculated" />
        <Kpi accent="info"
             label="Tokens not sent"
             value={tokensSaved.toLocaleString()}
             delta={`${pctReduction(s.input_tokens_baseline, s.input_tokens_wattclaw)} reduction`}
             proof="measured" />
        <Kpi accent="warn"
             label="Avoidable spend (audit)"
             value={a ? money(a.avoidable_spend_usd) : "—"}
             delta={a ? `of ${money(a.total_spend_usd)} · confidence ${a.confidence}` : ""} />
        <Kpi accent="danger"
             label="Cloud repo exposure"
             value={`${s.exposure_baseline_pct.toFixed(0)}% → ${s.exposure_wattclaw_pct.toFixed(2)}%`}
             delta={`−${(s.exposure_baseline_pct - s.exposure_wattclaw_pct).toFixed(1)} pts`}
             deltaDirection="up"
             proof="measured" />
      </div>

      {a && (
        <section className="card mb-5"
                 style={{
                   background: "linear-gradient(135deg, var(--color-accent-soft), transparent)",
                   borderColor: "var(--color-accent)",
                 }}>
          <h3 className="text-base font-semibold mb-1"
              style={{ color: "var(--color-accent)" }}>
            Monthly extrapolation (CFO view)
          </h3>
          <p className="text-sm" style={{ color: "var(--color-fg-muted)" }}>
            Avg savings/task <strong>${a.monthly.avg_savings_per_task_usd.toFixed(2)}</strong>{" "}
            × {a.monthly.tasks_per_dev_per_day} tasks/dev/day
            × {a.monthly.developers} developers
            × {a.monthly.workdays_per_month} workdays
          </p>
          <div className="mt-2 text-2xl font-bold tracking-tight">
            ${a.monthly.monthly_savings_usd.toLocaleString("en-US", {
              minimumFractionDigits: 2, maximumFractionDigits: 2,
            })}/month{"  ·  "}
            ${a.monthly.annual_savings_usd.toLocaleString("en-US", {
              minimumFractionDigits: 2, maximumFractionDigits: 2,
            })}/year
          </div>
        </section>
      )}

      {q && (
        <Card title="Quality trend (post-merge)" actions="measured">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <Kpi label="Merges" value={q.merges}
                  delta={`${q.ai_merges} AI-assisted`} />
            <Kpi label="Revert rate (overall)"
                  value={`${(q.revert_rate * 100).toFixed(1)}%`}
                  delta={`${(q.ai_revert_rate * 100).toFixed(1)}% on AI-assisted`}
                  accent={q.revert_rate > 0.2 ? "danger" : q.revert_rate > 0.05 ? "warn" : "accent"} />
            <Kpi label="Defect escape rate"
                  value={`${(q.defect_escape_rate * 100).toFixed(1)}%`}
                  delta={`${q.defects.low}/${q.defects.medium}/${q.defects.high} (low/med/high)`}
                  accent={q.defect_escape_rate > 0.2 ? "danger"
                          : q.defect_escape_rate > 0.05 ? "warn" : "accent"} />
            <Kpi label="Coverage delta"
                  value={q.coverage_delta_pp == null ? "—"
                          : `${q.coverage_delta_pp >= 0 ? "+" : ""}${q.coverage_delta_pp.toFixed(1)} pp`}
                  delta={q.coverage_delta_pp == null ? "no measurement"
                          : `${(q.coverage_first ?? 0).toFixed(1)}% → ${(q.coverage_latest ?? 0).toFixed(1)}%`} />
          </div>
        </Card>
      )}
    </>
  );
}

function SkeletonOverview() {
  return (
    <>
      <PageHeader title="Overview" sub="Loading…" />
      <div className="grid grid-cols-4 gap-3 mb-6">
        {[1,2,3,4].map(i =>
          <div key={i} className="card animate-pulse"
               style={{ height: 110, opacity: 0.4 }} />)}
      </div>
    </>
  );
}

function ErrorBox({ err }: { err: string }) {
  return (
    <Card title="Backend not reachable">
      <p className="text-sm" style={{ color: "var(--color-fg-muted)" }}>
        Run the WattClaw API: <code>wattclaw web-api --repo /path/to/your/repo</code>
        {" "}then refresh. Detail: <code>{err}</code>
      </p>
    </Card>
  );
}
