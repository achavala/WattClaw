"use client";
import Card from "@/components/Card";
import Kpi, { ProofBadge } from "@/components/Kpi";
import PageHeader from "@/components/PageHeader";
import { useQuality } from "@/lib/api";

export default function Quality() {
  const { data: q } = useQuality();
  if (!q) return <Card title="Loading…"><div /></Card>;

  const acc = (rate: number) => rate > 0.2 ? "danger" : rate > 0.05 ? "warn" : "accent";

  return (
    <>
      <PageHeader title="Quality trend (post-merge)"
                   sub="Revert rate · defect escape rate · coverage delta" />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 mb-5">
        <Kpi accent="info"  label="Total merges"
              value={q.merges} delta={`${q.ai_merges} AI-assisted`} />
        <Kpi accent={acc(q.revert_rate)} label="Revert rate"
              value={`${(q.revert_rate * 100).toFixed(1)}%`} delta="overall" />
        <Kpi accent={acc(q.ai_revert_rate)} label="AI-assisted revert rate"
              value={`${(q.ai_revert_rate * 100).toFixed(1)}%`}
              delta={`${q.ai_reverts} of ${q.ai_merges} AI merges`} />
        <Kpi accent={acc(q.defect_escape_rate)} label="Defect escape rate"
              value={`${(q.defect_escape_rate * 100).toFixed(1)}%`}
              delta={`${q.defects.low}/${q.defects.medium}/${q.defects.high} (low/med/high)`} />
      </div>

      <Card title="Coverage trend" actions={<ProofBadge kind="measured" />}>
        {q.coverage_delta_pp == null ? (
          <p className="text-sm" style={{ color: "var(--color-fg-muted)" }}>
            No coverage measurements yet. Use <code>wattclaw track-coverage 78.5</code>.
          </p>
        ) : (
          <p>
            Coverage moved from{" "}
            <strong>{(q.coverage_first ?? 0).toFixed(1)}%</strong> to{" "}
            <strong>{(q.coverage_latest ?? 0).toFixed(1)}%</strong>{" "}
            <span className={"badge " + (q.coverage_delta_pp >= 0 ? "badge-ok" : "badge-warn")}>
              {q.coverage_delta_pp >= 0 ? "+" : ""}{q.coverage_delta_pp.toFixed(2)} pp
            </span>
          </p>
        )}
      </Card>
    </>
  );
}
