"use client";
import Card from "@/components/Card";
import PageHeader from "@/components/PageHeader";
import ProgressBar from "@/components/ProgressBar";
import { useAudit } from "@/lib/api";
import { money } from "@/lib/format";

export default function Waste() {
  const { data: a } = useAudit();
  if (!a) return <Card title="Loading…"><div /></Card>;

  const entries = Object.entries(a.waste_summary)
    .sort(([, x], [, y]) => y.savings - x.savings);
  const maxSavings = Math.max(1, ...entries.map(([, v]) => v.savings));

  return (
    <>
      <PageHeader title="Waste classification"
                   sub="Avoidable spend by waste type, ranked by $ impact" />

      <Card title="By waste type" actions="deduped per call">
        {entries.length === 0 ? (
          <p className="text-sm" style={{ color: "var(--color-fg-muted)" }}>
            No waste detected — or no events imported yet. Use{" "}
            <code>wattclaw import-billing</code> to ingest a Cursor/Claude bill.
          </p>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th>Type</th>
                <th className="tbl-num">Count</th>
                <th className="tbl-num">Cost</th>
                <th className="tbl-num">Savings if fixed</th>
                <th>Share of avoidable</th>
              </tr>
            </thead>
            <tbody>
              {entries.map(([t, d]) => {
                const ratio = d.savings / maxSavings;
                const intent = ratio > 0.6 ? "danger" : ratio > 0.3 ? "warn" : "ok";
                return (
                  <tr key={t}>
                    <td><strong>{t}</strong></td>
                    <td className="tbl-num">{d.count}</td>
                    <td className="tbl-num">{money(d.cost)}</td>
                    <td className="tbl-num">{money(d.savings)}</td>
                    <td>
                      <ProgressBar value={d.savings} max={maxSavings} intent={intent} />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </Card>

      {a.top_recommendations.length > 0 && (
        <Card title="Top recommendations" actions="ranked by $ impact">
          <ol className="list-decimal pl-5 space-y-2">
            {a.top_recommendations.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ol>
        </Card>
      )}
    </>
  );
}
