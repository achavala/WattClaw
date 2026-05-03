"""Render an evidence packet as Markdown or HTML.

Both renderers are pure functions of the canonical packet body — same input
yields same output, so the rendered file does not break the packet hash.
"""
from __future__ import annotations

import html
import json


def _summary_kpis(body: dict) -> list[tuple[str, str, str]]:
    """Return [(label, value, proof_label)] for the headline summary block."""
    tokens = body.get("tokens") or {}
    cost = body.get("cost") or {}
    ctx = body.get("context_exposure") or {}
    energy = body.get("energy_estimate") or {}
    proof = body["proof_levels"]
    out: list[tuple[str, str, str]] = []
    out.append(("Total cost", f"${cost.get('total_usd', 0):.4f}", proof["cost_usd"]))
    out.append(("Failed-attempt cost", f"${cost.get('failed_usd', 0):.4f}", proof["cost_usd"]))
    out.append(("Input tokens", f"{tokens.get('input_tokens', 0):,}", proof["tokens"]))
    out.append(("Output tokens", f"{tokens.get('output_tokens', 0):,}", proof["tokens"]))
    if ctx:
        out.append(("Cloud repo exposure",
                    f"{ctx.get('cloud_exposure_pct', 0):.2f}%", proof["exposure"]))
    if energy:
        low = energy.get("actual_kwh_low", 0)
        mid = energy.get("actual_kwh_mid", 0)
        high = energy.get("actual_kwh_high", 0)
        out.append(("Estimated energy (kWh)",
                    f"{low:.5f} – {mid:.5f} – {high:.5f}",
                    proof["remote_energy"]))
    return out


def render_markdown(packet: dict) -> str:
    body = packet["body"]
    ev = body["event"]
    cost = body["cost"]
    tokens = body["tokens"]
    ctx = body.get("context_exposure") or {}
    energy = body.get("energy_estimate") or {}
    quality = body.get("quality") or {}
    versions = body["versions"]
    summary = _summary_kpis(body)

    lines = [
        f"# WattClaw evidence packet",
        f"",
        f"**Event** `{ev['event_id']}`  •  **Arm** `{ev.get('arm')}`  •  "
        f"**Status** `{ev.get('status')}`",
        f"",
        f"## Headline KPIs",
        f"",
        f"| KPI | Value | Proof |",
        f"| --- | ---: | --- |",
    ]
    for label, value, proof in summary:
        lines.append(f"| {label} | {value} | `{proof}` |")
    lines += [
        f"",
        f"---",
        f"",
        f"- **Commit:** `{ev.get('commit_sha')}`",
        f"- **Pricing version:** `{versions['pricing']}`",
        f"- **Energy version:** `{versions['energy']}`",
        f"- **Packet hash:** `{packet['packet_hash']}`",
        f"",
        f"## Tokens (measured)",
        f"- Input: {tokens['input_tokens']:,}",
        f"- Cached input: {tokens['cached_input_tokens']:,}",
        f"- Output: {tokens['output_tokens']:,}",
        f"",
        f"## Cost (calculated_from_provider_pricing)",
        f"- Total: ${cost['total_usd']:.4f}",
        f"- Successful: ${cost['successful_usd']:.4f}",
        f"- Failed-attempt: ${cost['failed_usd']:.4f}",
        f"",
        f"By tier:",
    ]
    for tier, amt in (cost.get("by_tier") or {}).items():
        lines.append(f"  - {tier}: ${amt:.4f}")
    lines.append("")
    lines.append("By model:")
    for model, amt in (cost.get("by_model") or {}).items():
        lines.append(f"  - {model}: ${amt:.4f}")
    lines.append("")

    if ctx:
        lines += [
            f"## Repo exposure (measured)",
            f"- Total files in repo: {ctx.get('repo_total_files', 0):,}",
            f"- Files sent to cloud: {ctx.get('files_sent_to_cloud', 0):,}",
            f"- Cloud exposure: {ctx.get('cloud_exposure_pct', 0.0):.2f}%",
            f"- Sensitive files blocked: {ctx.get('sensitive_files_blocked', 0)}",
            f"- Secrets redacted: {ctx.get('secrets_redacted', 0)}",
            f"",
        ]

    if energy:
        lines += [
            f"## Estimated remote energy (estimated_with_confidence_band)",
            f"- WattClaw kWh band: low {energy.get('actual_kwh_low', 0):.6f}"
            f" / mid {energy.get('actual_kwh_mid', 0):.6f}"
            f" / high {energy.get('actual_kwh_high', 0):.6f}",
            f"- Baseline kWh band: low {energy.get('baseline_kwh_low', 0):.6f}"
            f" / mid {energy.get('baseline_kwh_mid', 0):.6f}"
            f" / high {energy.get('baseline_kwh_high', 0):.6f}",
            f"- PUE assumption: {energy.get('pue_assumption')}",
            f"- Joules / input token: {energy.get('joules_per_input_token')}",
            f"- Joules / output token: {energy.get('joules_per_output_token')}",
            f"- Confidence: {energy.get('confidence')}",
            f"",
        ]

    if quality:
        lines += [
            f"## Quality (measured)",
            f"- First-pass tests passed: {quality.get('first_pass_tests_passed')}",
            f"- Final tests passed: {quality.get('final_tests_passed')}",
            f"- Human accepted: {quality.get('human_accepted')}",
            f"- Files changed: {quality.get('files_changed', 0)}",
            f"- Blast radius: {quality.get('blast_radius', 0)}",
            f"",
        ]

    lines += [f"## Proof legend"]
    for k, v in body["proof_levels"].items():
        lines.append(f"- **{k}**: {v}")
    return "\n".join(lines) + "\n"


_HTML_TEMPLATE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>WattClaw evidence — {event_id}</title>
<style>
:root {{
  --fg: #1a1f2c; --muted: #5b6478; --bg: #f7f8fb; --card: #ffffff;
  --border: #e3e7ee; --accent: #0a7d4f; --warn: #b13b1c;
  --measured: #105d3a; --measured-bg: #e6f4ec;
  --estimate: #8a4a00; --estimate-bg: #fff1d9;
  --calc: #1a52a8; --calc-bg: #e6efff;
}}
body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif;
       color: var(--fg); background: var(--bg); margin: 0;
       padding: 2rem 1rem; }}
.wrap {{ max-width: 980px; margin: 0 auto; }}
header {{ margin-bottom: 1.5rem; }}
h1 {{ margin: 0 0 .25rem; font-size: 1.6rem; }}
.sub {{ color: var(--muted); font-size: .95rem; }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
         gap: .75rem; margin: 1rem 0 1.5rem; }}
.card {{ background: var(--card); border: 1px solid var(--border);
         border-radius: 10px; padding: .9rem 1rem; box-shadow: 0 1px 0 rgba(0,0,0,.02); }}
.card .label {{ color: var(--muted); font-size: .8rem; letter-spacing: .03em;
                text-transform: uppercase; }}
.card .value {{ font-size: 1.25rem; font-weight: 600; margin: .25rem 0 .35rem; }}
section {{ background: var(--card); border: 1px solid var(--border);
           border-radius: 10px; padding: 1rem 1.25rem; margin: 1rem 0; }}
section h2 {{ margin-top: 0; font-size: 1.1rem; border-bottom: 1px solid var(--border);
              padding-bottom: .35rem; }}
table {{ border-collapse: collapse; width: 100%; }}
th, td {{ border-bottom: 1px solid var(--border); padding: .35rem .5rem;
          text-align: left; font-size: .92rem; }}
th {{ background: #fafbfd; }}
code {{ background: #eef1f6; padding: 0 .3rem; border-radius: 4px;
        font-size: .9em; }}
.badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px;
          font-size: .75em; font-weight: 600; letter-spacing: .02em; }}
.badge.measured {{ color: var(--measured); background: var(--measured-bg); }}
.badge.estimated {{ color: var(--estimate); background: var(--estimate-bg); }}
.badge.calculated {{ color: var(--calc); background: var(--calc-bg); }}
.badge.other {{ color: var(--muted); background: #eef1f6; }}
footer {{ margin-top: 2rem; color: var(--muted); font-size: .82rem;
          border-top: 1px solid var(--border); padding-top: 1rem; }}
</style></head><body><div class="wrap">
{content}
</div></body></html>
"""


def _badge(label: str) -> str:
    cls = "other"
    if "measured" in label:
        cls = "measured"
    elif "estimat" in label:
        cls = "estimated"
    elif "calculated" in label:
        cls = "calculated"
    return f'<span class="badge {cls}">{html.escape(label)}</span>'


def render_html(packet: dict) -> str:
    body = packet["body"]
    ev = body["event"]
    cost = body["cost"]
    tokens = body["tokens"]
    ctx = body.get("context_exposure") or {}
    energy = body.get("energy_estimate") or {}
    quality = body.get("quality") or {}
    proof = body["proof_levels"]
    versions = body["versions"]

    parts: list[str] = []
    parts.append("<header>")
    parts.append("<h1>WattClaw evidence packet</h1>")
    parts.append(
        f'<div class="sub">Event <code>{html.escape(ev["event_id"])}</code> · '
        f'Arm <strong>{html.escape(str(ev.get("arm")))}</strong> · '
        f'Status <strong>{html.escape(str(ev.get("status")))}</strong></div>'
    )
    parts.append("</header>")

    # Headline KPI cards
    parts.append('<div class="grid">')
    for label, value, p in _summary_kpis(body):
        parts.append(
            f'<div class="card"><div class="label">{html.escape(label)}</div>'
            f'<div class="value">{html.escape(value)}</div>{_badge(p)}</div>'
        )
    parts.append("</div>")

    parts.append("<section><h2>Cost {0}</h2>".format(_badge(proof["cost_usd"])))
    rows = "".join(
        f"<tr><td><code>{html.escape(k)}</code></td><td>${v:.4f}</td></tr>"
        for k, v in (cost.get('by_model') or {}).items()
    )
    parts.append(
        "<table><thead><tr><th>Model</th><th>USD</th></tr></thead>"
        "<tbody>" + rows + "</tbody></table>"
        f"<p>Total <strong>${cost['total_usd']:.4f}</strong> · "
        f"failed <strong>${cost['failed_usd']:.4f}</strong></p></section>"
    )

    if ctx:
        parts.append("<section><h2>Repo exposure {0}</h2>".format(_badge(proof["exposure"])))
        parts.append(
            "<table><tbody>"
            f"<tr><th>Files sent / total</th><td>"
            f"{ctx.get('files_sent_to_cloud',0)} / {ctx.get('repo_total_files',0)}</td></tr>"
            f"<tr><th>Cloud exposure</th><td>{ctx.get('cloud_exposure_pct',0):.2f}%</td></tr>"
            f"<tr><th>Sensitive files blocked</th><td>{ctx.get('sensitive_files_blocked',0)}</td></tr>"
            f"<tr><th>Secrets redacted inline</th><td>{ctx.get('secrets_redacted',0)}</td></tr>"
            "</tbody></table></section>"
        )

    if energy:
        parts.append("<section><h2>Estimated remote energy {0}</h2>".format(
            _badge(proof["remote_energy"])))
        parts.append(
            "<table><thead><tr><th></th><th>low</th><th>mid</th><th>high</th></tr></thead>"
            "<tbody>"
            f"<tr><th>WattClaw kWh</th><td>{energy.get('actual_kwh_low',0):.6f}</td>"
            f"<td>{energy.get('actual_kwh_mid',0):.6f}</td>"
            f"<td>{energy.get('actual_kwh_high',0):.6f}</td></tr>"
            f"<tr><th>Baseline kWh</th><td>{energy.get('baseline_kwh_low',0):.6f}</td>"
            f"<td>{energy.get('baseline_kwh_mid',0):.6f}</td>"
            f"<td>{energy.get('baseline_kwh_high',0):.6f}</td></tr>"
            "</tbody></table>"
            f'<p class="sub">PUE {energy.get("pue_assumption")} · '
            f'J/in {energy.get("joules_per_input_token")} · '
            f'J/out {energy.get("joules_per_output_token")} · '
            f'confidence {energy.get("confidence")}</p></section>'
        )

    if quality:
        parts.append("<section><h2>Quality {0}</h2>".format(_badge(proof["tests"])))
        parts.append(
            "<pre style='background:#fafbfd;border:1px solid var(--border);padding:.5rem;border-radius:6px;'>"
            + html.escape(json.dumps(quality, indent=2)) + "</pre></section>"
        )

    parts.append("<section><h2>Proof legend</h2><table><tbody>")
    for k, v in proof.items():
        parts.append(f"<tr><th><code>{html.escape(k)}</code></th><td>{_badge(v)}</td></tr>")
    parts.append("</tbody></table></section>")

    parts.append(
        '<footer>'
        f'Pricing version <code>{html.escape(versions["pricing"])}</code> · '
        f'Energy version <code>{html.escape(versions["energy"])}</code><br>'
        f'Packet hash <code>{html.escape(packet["packet_hash"])}</code>'
        '</footer>'
    )

    return _HTML_TEMPLATE.format(
        event_id=html.escape(ev['event_id']),
        content="\n".join(parts),
    )
