export default function PageHeader({
  title, sub, meta,
}: { title: string; sub?: string; meta?: string }) {
  return (
    <header className="mb-6 flex items-end justify-between gap-4">
      <div>
        <h2 className="text-2xl font-bold tracking-tight">{title}</h2>
        {sub && <p className="mt-1 text-sm" style={{ color: "var(--color-fg-muted)" }}>{sub}</p>}
      </div>
      {meta && (
        <div className="text-right text-xs" style={{ color: "var(--color-fg-muted)" }}>
          {meta.split("\n").map((l, i) => <div key={i}>{l}</div>)}
        </div>
      )}
    </header>
  );
}
