export default function Card({
  title, actions, children,
}: {
  title: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section className="card mb-4">
      <header className="flex items-baseline justify-between border-b pb-3 mb-4"
              style={{ borderColor: "var(--color-border)" }}>
        <h3 className="text-base font-semibold tracking-tight">{title}</h3>
        {actions && (
          <div className="text-xs" style={{ color: "var(--color-fg-muted)" }}>
            {actions}
          </div>
        )}
      </header>
      {children}
    </section>
  );
}
