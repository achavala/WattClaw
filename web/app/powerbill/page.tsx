"use client";
import Card from "@/components/Card";
import { ProofBadge } from "@/components/Kpi";
import PageHeader from "@/components/PageHeader";
import { useSummary } from "@/lib/api";
import { money, num, pctReduction } from "@/lib/format";

type Row = [string, number, number, "measured"|"calculated"|"estimated"];

export default function PowerBill() {
  const { data: s } = useSummary();
  if (!s) return <Card title="Loading…"><div /></Card>;

  const rows: Row[] = [
    ["Input tokens",                s.input_tokens_baseline,    s.input_tokens_wattclaw,    "measured"],
    ["Output tokens",               s.output_tokens_baseline,   s.output_tokens_wattclaw,   "measured"],
    ["Cached input tokens",         0,                          s.cached_input_tokens_wattclaw, "measured"],
    ["Total model calls",           s.total_calls_baseline,     s.total_calls_wattclaw,     "measured"],
    ["Frontier calls",              s.frontier_calls_baseline,  s.frontier_calls_wattclaw,  "measured"],
    ["Cost USD",                    s.cost_baseline,            s.cost_wattclaw,            "calculated"],
    ["Failed-attempt cost USD",     s.failed_cost_baseline,     s.failed_cost_wattclaw,     "calculated"],
    ["Estimated kWh (low)",         s.kwh_low_baseline,         s.kwh_low_wattclaw,         "estimated"],
    ["Estimated kWh (mid)",         s.kwh_mid_baseline,         s.kwh_mid_wattclaw,         "estimated"],
    ["Estimated kWh (high)",        s.kwh_high_baseline,        s.kwh_high_wattclaw,        "estimated"],
    ["Cloud repo exposure %",       s.exposure_baseline_pct,    s.exposure_wattclaw_pct,    "measured"],
  ];

  function fmt(v: number) {
    return Number.isInteger(v) ? num(v) : v.toFixed(4);
  }

  return (
    <>
      <PageHeader title="AI Coding Power Bill"
                   sub="Per-KPI baseline vs. WattClaw with proof labels"
                   meta={s.repo_label} />
      <Card title={`AI Coding Power Bill — ${s.repo_label}`}>
        <table className="tbl">
          <thead>
            <tr>
              <th>KPI</th>
              <th className="tbl-num">Baseline</th>
              <th className="tbl-num">WattClaw</th>
              <th className="tbl-num">Saved</th>
              <th>Proof</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([kpi, b, w, p]) => (
              <tr key={kpi}>
                <td>{kpi}</td>
                <td className="tbl-num text-red-700">{fmt(b)}</td>
                <td className="tbl-num text-emerald-700">{fmt(w)}</td>
                <td className="tbl-num font-semibold">{pctReduction(b, w)}</td>
                <td><ProofBadge kind={p} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </>
  );
}
