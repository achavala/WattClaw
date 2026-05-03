"use client";
import Card from "@/components/Card";
import PageHeader from "@/components/PageHeader";
import { useEvidence } from "@/lib/api";

export default function Evidence() {
  const { data } = useEvidence();
  if (!data) return <Card title="Loading…"><div /></Card>;

  const baseline = data.filter((e) => e.arm === "baseline");
  const wattclaw = data.filter((e) => e.arm === "wattclaw");

  return (
    <>
      <PageHeader title="Evidence packets"
                   sub="SHA-256-hashed canonical-JSON proofs per event" />

      {[
        { name: "Baseline arm", items: baseline },
        { name: "WattClaw arm", items: wattclaw },
      ].filter(s => s.items.length > 0).map((s) => (
        <Card key={s.name} title={`${s.name}`}
              actions={`${s.items.length} packets · SHA-256-hashed`}>
          <div className="flex flex-wrap gap-1.5">
            {s.items.map((e) => (
              <a key={e.event_id}
                 href={`/api/wc/evidence/${e.event_id}.html`}
                 target="_blank" rel="noreferrer"
                 className="inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-xs hover:opacity-80"
                 style={{
                   background: "var(--color-panel-soft)",
                   borderColor: "var(--color-border)",
                   color: "var(--color-fg)",
                   fontFamily: "SF Mono, Menlo, monospace",
                 }}
                 title={e.packet_hash}>
                ⛨ {e.event_id}
              </a>
            ))}
          </div>
        </Card>
      ))}

      <p className="text-xs mt-2" style={{ color: "var(--color-fg-muted)" }}>
        Each linked HTML is the canonical evidence packet — tampering breaks the hash.
        JSON twins are available at <code>/api/wc/evidence/&lt;id&gt;.json</code>.
      </p>
    </>
  );
}
