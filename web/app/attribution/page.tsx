"use client";
import Card from "@/components/Card";
import { ProofBadge, StatusBadge } from "@/components/Kpi";
import PageHeader from "@/components/PageHeader";
import { useCostPerIssue, useCostPerPr } from "@/lib/api";
import { money, num } from "@/lib/format";

export default function Attribution() {
  const { data: prs } = useCostPerPr();
  const { data: issues } = useCostPerIssue();

  const acceptedPrs = (prs ?? []).filter((g) => g.accepted);
  const acceptedTotal = acceptedPrs.reduce((s, g) => s + g.cost_usd, 0);
  const costPerAccepted = acceptedPrs.length > 0
    ? acceptedTotal / acceptedPrs.length : 0;

  return (
    <>
      <PageHeader title="Cost attribution"
                   sub="Cost per PR · cost per issue · cost per accepted PR" />

      <Card title="Cost per PR" actions={<ProofBadge kind="measured" />}>
        {acceptedPrs.length > 0 ? (
          <p className="text-sm mb-3" style={{ color: "var(--color-fg-muted)" }}>
            <strong style={{ color: "var(--color-fg)" }}>
              Cost per accepted PR: {money(costPerAccepted)}
            </strong>
            {" "}({acceptedPrs.length} accepted, {money(acceptedTotal)} total)
          </p>
        ) : (
          <p className="text-sm mb-3" style={{ color: "var(--color-fg-muted)" }}>
            No PRs marked accepted yet. Use{" "}
            <code>wattclaw track-merge &lt;sha&gt; --event-id &lt;id&gt;</code>.
          </p>
        )}

        <table className="tbl">
          <thead>
            <tr>
              <th>PR</th>
              <th className="tbl-num">Events</th>
              <th className="tbl-num">Input tok</th>
              <th className="tbl-num">Cost USD</th>
              <th>Accepted</th>
            </tr>
          </thead>
          <tbody>
            {(prs ?? []).slice(0, 30).map((g) => (
              <tr key={g.key}>
                <td><code>{g.key}</code></td>
                <td className="tbl-num">{g.events}</td>
                <td className="tbl-num">{num(g.input_tokens)}</td>
                <td className="tbl-num">{money(g.cost_usd)}</td>
                <td><StatusBadge ok={g.accepted} /></td>
              </tr>
            ))}
            {(prs?.length ?? 0) === 0 && (
              <tr><td colSpan={5} className="text-sm py-3"
                       style={{ color: "var(--color-fg-muted)" }}>
                No PR-tagged events. Use <code>wattclaw link-pr</code>.
              </td></tr>
            )}
          </tbody>
        </table>
      </Card>

      <Card title="Cost per issue" actions={<ProofBadge kind="measured" />}>
        <table className="tbl">
          <thead>
            <tr>
              <th>Issue</th>
              <th className="tbl-num">Events</th>
              <th className="tbl-num">Cost USD</th>
              <th>Accepted</th>
            </tr>
          </thead>
          <tbody>
            {(issues ?? []).slice(0, 30).map((g) => (
              <tr key={g.key}>
                <td><code>{g.key}</code></td>
                <td className="tbl-num">{g.events}</td>
                <td className="tbl-num">{money(g.cost_usd)}</td>
                <td><StatusBadge ok={g.accepted} /></td>
              </tr>
            ))}
            {(issues?.length ?? 0) === 0 && (
              <tr><td colSpan={4} className="text-sm py-3"
                       style={{ color: "var(--color-fg-muted)" }}>
                No issue-tagged events. Use <code>wattclaw link-issue</code>.
              </td></tr>
            )}
          </tbody>
        </table>
      </Card>
    </>
  );
}
