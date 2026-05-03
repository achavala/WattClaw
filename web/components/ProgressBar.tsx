import clsx from "clsx";

export default function ProgressBar({
  value, max, intent = "ok", width = 160,
}: {
  value: number; max: number;
  intent?: "ok" | "warn" | "danger";
  width?: number;
}) {
  const pct = max > 0 ? Math.max(0, Math.min(100, (value / max) * 100)) : 0;
  const fill = {
    ok: "bg-emerald-500", warn: "bg-amber-500", danger: "bg-red-500",
  }[intent];
  return (
    <div className="inline-block overflow-hidden rounded-full"
         style={{ width, height: 6, background: "var(--color-border)",
                   verticalAlign: "middle" }}>
      <div className={clsx("h-full rounded-full", fill)}
           style={{ width: `${pct}%` }} />
    </div>
  );
}
