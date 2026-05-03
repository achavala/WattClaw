import clsx from "clsx";

export type KpiAccent = "accent" | "warn" | "danger" | "info" | "neutral";

const BORDERS: Record<KpiAccent, string> = {
  accent:  "border-l-[3px] border-l-emerald-500",
  warn:    "border-l-[3px] border-l-amber-500",
  danger:  "border-l-[3px] border-l-red-500",
  info:    "border-l-[3px] border-l-blue-700",
  neutral: "",
};

export default function Kpi({
  label, value, delta, deltaDirection, accent = "neutral", proof,
}: {
  label: string;
  value: React.ReactNode;
  delta?: React.ReactNode;
  deltaDirection?: "up" | "down";
  accent?: KpiAccent;
  proof?: "measured" | "calculated" | "estimated";
}) {
  return (
    <div className={clsx("card", BORDERS[accent])}>
      <div className="kpi-label">{label}</div>
      <div className="kpi-value">{value}</div>
      {delta && (
        <div className={clsx("kpi-delta",
                              deltaDirection === "up" && "up",
                              deltaDirection === "down" && "down")}>
          {delta}
        </div>
      )}
      {proof && (
        <div className="mt-2">
          <ProofBadge kind={proof} />
        </div>
      )}
    </div>
  );
}

export function ProofBadge({
  kind,
}: { kind: "measured" | "calculated" | "estimated" }) {
  const cls = {
    measured:   "badge badge-measured",
    calculated: "badge badge-calc",
    estimated:  "badge badge-estimate",
  }[kind];
  const label = {
    measured:   "measured",
    calculated: "calculated_from_provider_pricing",
    estimated:  "estimated_with_confidence_band",
  }[kind];
  return <span className={cls}>{label}</span>;
}

export function StatusBadge({
  ok, label,
}: { ok: boolean; label?: string }) {
  return (
    <span className={"badge " + (ok ? "badge-ok" : "badge-warn")}>
      {label ?? (ok ? "ok" : "no")}
    </span>
  );
}
