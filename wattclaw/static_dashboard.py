"""Server-free static GUI for WattClaw.

Generates one self-contained HTML file with all charts and tables baked in.
Open it directly in any browser — no Streamlit, no port, no server.

Used by:  `wattclaw gui --repo <path>`
"""
from __future__ import annotations

import html
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .index.sqlite_store import IndexStore
from .proof_pack import (
    SavingsAssumptions,
    aggregate_repo,
    monthly_savings,
)
from .telemetry.evidence_packet import build_packet as build_evidence
from .telemetry.renderer import render_html as render_evidence_html


_HEAD = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>WattClaw — GUI ({repo_label})</title>
<style>
:root {{
  --fg:#1a1f2c; --muted:#5b6478; --bg:#f7f8fb; --card:#fff;
  --border:#e3e7ee; --accent:#0a7d4f; --warn:#b13b1c;
  --measured:#105d3a; --measured-bg:#e6f4ec;
  --estimate:#8a4a00; --estimate-bg:#fff1d9;
  --calc:#1a52a8; --calc-bg:#e6efff;
}}
* {{ box-sizing: border-box; }}
body {{ font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif;
  color:var(--fg); background:var(--bg); margin:0; }}
header.top {{ background:#0a3a4a; color:#fff; padding:1.2rem 2rem;
              display:flex; justify-content:space-between; align-items:baseline; }}
header.top h1 {{ margin:0; font-size:1.4rem; font-weight:600; }}
header.top .meta {{ font-size:.85rem; opacity:.85; }}
nav {{ background:#fff; border-bottom:1px solid var(--border);
       padding:0 2rem; display:flex; gap:1rem; }}
nav a {{ display:inline-block; padding:.85rem .25rem;
         text-decoration:none; color:var(--muted); font-size:.92rem;
         border-bottom:2px solid transparent; }}
nav a.active, nav a:hover {{ color:#0a3a4a; border-bottom-color:#0a3a4a; }}
.wrap {{ max-width:1200px; margin:0 auto; padding:1.5rem 2rem; }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(220px,1fr));
        gap:.75rem; margin:1rem 0 1.5rem; }}
.card {{ background:var(--card); border:1px solid var(--border);
         border-radius:10px; padding:.9rem 1rem; }}
.card .label {{ color:var(--muted); font-size:.78rem; text-transform:uppercase;
                letter-spacing:.04em; }}
.card .value {{ font-size:1.5rem; font-weight:600; margin:.25rem 0 .35rem;
                color:#0a3a4a; }}
section {{ background:var(--card); border:1px solid var(--border);
            border-radius:10px; padding:1rem 1.25rem; margin:1rem 0; }}
section h2 {{ margin:0 0 .75rem; font-size:1.1rem;
              border-bottom:1px solid var(--border); padding-bottom:.4rem; }}
table {{ border-collapse:collapse; width:100%; font-size:.93rem; }}
th, td {{ border-bottom:1px solid var(--border); padding:.5rem .6rem;
          text-align:left; vertical-align:top; }}
th {{ background:#fafbfd; font-weight:600; }}
tr.power-bill td:nth-child(2) {{ color:var(--warn); font-variant-numeric:tabular-nums; }}
tr.power-bill td:nth-child(3) {{ color:var(--accent); font-variant-numeric:tabular-nums; }}
tr.power-bill td:nth-child(4) {{ font-weight:600; font-variant-numeric:tabular-nums; }}
.badge {{ display:inline-block; padding:2px 8px; border-radius:999px;
          font-size:.72em; font-weight:600; letter-spacing:.02em; }}
.badge.measured {{ color:var(--measured); background:var(--measured-bg); }}
.badge.estimated {{ color:var(--estimate); background:var(--estimate-bg); }}
.badge.calculated {{ color:var(--calc); background:var(--calc-bg); }}
.callout {{ background:#fff7e6; border:1px solid #f0c97a;
            border-radius:10px; padding:1rem 1.25rem; margin:1rem 0; }}
.callout h2 {{ margin-top:0; border:none; }}
code {{ background:#eef1f6; padding:0 .3rem; border-radius:4px; font-size:.9em; }}
details {{ background:#fafbfd; border:1px solid var(--border);
           border-radius:6px; padding:.6rem .8rem; margin:.4rem 0; }}
details summary {{ cursor:pointer; font-weight:500; }}
.event-link {{ display:inline-block; margin:.2rem .4rem .2rem 0;
                padding:.25rem .55rem; background:#eef1f6; border-radius:6px;
                text-decoration:none; color:#1f2c44; font-size:.85em; }}
.event-link:hover {{ background:#dde3ec; }}
footer {{ color:var(--muted); font-size:.82rem;
          padding:1rem 2rem; border-top:1px solid var(--border);
          margin-top:2rem; text-align:center; }}
.hide {{ display:none; }}
</style>
<script>
function showTab(name) {{
  document.querySelectorAll('.tab').forEach(el => el.classList.add('hide'));
  document.querySelectorAll('nav a').forEach(el => el.classList.remove('active'));
  const tab = document.getElementById('tab-' + name);
  if (tab) tab.classList.remove('hide');
  const link = document.getElementById('nav-' + name);
  if (link) link.classList.add('active');
  history.replaceState(null, '', '#' + name);
}}
window.addEventListener('DOMContentLoaded', () => {{
  const initial = (location.hash || '#bill').slice(1);
  showTab(['bill','program','exposure','evidence'].includes(initial) ? initial : 'bill');
}});
</script>
</head><body>
<header class="top">
  <h1>WattClaw — AI Coding Power Bill</h1>
  <div class="meta">{repo_label} · generated {generated_at}</div>
</header>
<nav>
  <a id="nav-bill"     href="#bill"     onclick="showTab('bill');return false;">Power Bill</a>
  <a id="nav-program"  href="#program"  onclick="showTab('program');return false;">Program totals</a>
  <a id="nav-exposure" href="#exposure" onclick="showTab('exposure');return false;">Exposure & security</a>
  <a id="nav-evidence" href="#evidence" onclick="showTab('evidence');return false;">Evidence packets</a>
</nav>
<div class="wrap">
"""

_FOOT = """</div>
<footer>
  WattClaw v0.5.0 · server-free static dashboard. Refresh by re-running
  <code>wattclaw gui --repo &lt;path&gt;</code>.
</footer>
</body></html>
"""


def _badge(label: str) -> str:
    cls = "calculated" if "calculated" in label else (
        "estimated" if "estimat" in label else (
            "measured" if "measured" in label else ""))
    return f'<span class="badge {cls}">{html.escape(label)}</span>'


def _power_bill_section(agg) -> str:
    """A single repo's Power Bill table — same KPI rows as the proof pack."""
    def _row(kpi, b, w, sav, proof):
        def fmt(v):
            if isinstance(v, float): return f"{v:,.4f}"
            if isinstance(v, int):   return f"{v:,}"
            return html.escape(str(v))
        return (f'<tr class="power-bill"><td>{html.escape(kpi)}</td>'
                f'<td>{fmt(b)}</td><td>{fmt(w)}</td>'
                f'<td>{html.escape(sav)}</td>'
                f'<td>{_badge(proof)}</td></tr>')

    def pct(b, w):
        return f"{100*(1-w/b):.1f}%" if b else "—"

    rows = "".join([
        _row("Input tokens", agg.baseline_input_tokens, agg.wattclaw_input_tokens,
             pct(agg.baseline_input_tokens, agg.wattclaw_input_tokens), "measured"),
        _row("Output tokens", agg.baseline_output_tokens, agg.wattclaw_output_tokens,
             pct(agg.baseline_output_tokens, agg.wattclaw_output_tokens), "measured"),
        _row("Cached input tokens", 0, agg.wattclaw_cached_input_tokens, "—", "measured"),
        _row("Total model calls", agg.baseline_total_calls, agg.wattclaw_total_calls,
             pct(agg.baseline_total_calls, agg.wattclaw_total_calls), "measured"),
        _row("Frontier calls", agg.baseline_frontier_calls, agg.wattclaw_frontier_calls,
             pct(agg.baseline_frontier_calls, agg.wattclaw_frontier_calls), "measured"),
        _row("Cost USD", agg.baseline_cost_usd, agg.wattclaw_cost_usd,
             pct(agg.baseline_cost_usd, agg.wattclaw_cost_usd),
             "calculated_from_provider_pricing"),
        _row("Failed-attempt cost USD", agg.baseline_failed_cost_usd,
             agg.wattclaw_failed_cost_usd, "—",
             "calculated_from_provider_pricing"),
        _row("Estimated kWh (low)",  agg.baseline_kwh_low,  agg.wattclaw_kwh_low,
             pct(agg.baseline_kwh_low, agg.wattclaw_kwh_low),
             "estimated_with_confidence_band"),
        _row("Estimated kWh (mid)",  agg.baseline_kwh_mid,  agg.wattclaw_kwh_mid,
             pct(agg.baseline_kwh_mid, agg.wattclaw_kwh_mid),
             "estimated_with_confidence_band"),
        _row("Estimated kWh (high)", agg.baseline_kwh_high, agg.wattclaw_kwh_high,
             pct(agg.baseline_kwh_high, agg.wattclaw_kwh_high),
             "estimated_with_confidence_band"),
        _row("Cloud repo exposure %",
             f"{agg.avg_baseline_exposure_pct:.2f}%",
             f"{agg.avg_wattclaw_exposure_pct:.2f}%",
             pct(agg.avg_baseline_exposure_pct, agg.avg_wattclaw_exposure_pct),
             "measured"),
    ])
    return (
        '<section><h2>AI Coding Power Bill</h2>'
        '<table><thead><tr>'
        '<th>KPI</th><th>Baseline</th><th>WattClaw</th>'
        '<th>Savings</th><th>Proof</th></tr></thead>'
        f'<tbody>{rows}</tbody></table></section>'
    )


def _evidence_listing(store: IndexStore, agg, evidence_dir: Path) -> str:
    """Render evidence packets to disk and link them from the page."""
    evidence_dir.mkdir(parents=True, exist_ok=True)
    items: list[tuple[str, str, str]] = []
    for arm, eids in (("baseline", agg.event_ids_baseline),
                      ("wattclaw", agg.event_ids_wattclaw)):
        for eid in eids:
            pkt = build_evidence(store, eid)
            html_doc = render_evidence_html(pkt)
            name = f"{arm}-{eid}.html"
            (evidence_dir / name).write_text(html_doc)
            items.append((arm, eid, f"evidence/{name}"))
    blocks: list[str] = []
    for arm in ("baseline", "wattclaw"):
        arm_items = [i for i in items if i[0] == arm]
        if not arm_items:
            continue
        links = "".join(
            f'<a class="event-link" href="{html.escape(rel)}" target="_blank">'
            f'{html.escape(arm)}-{html.escape(eid)}</a>'
            for arm, eid, rel in arm_items
        )
        blocks.append(f'<details open><summary>{arm} arm '
                      f'({len(arm_items)} packets)</summary>'
                      f'<div style="margin-top:.5rem">{links}</div></details>')
    return ('<section><h2>Evidence packets (SHA-256-hashed)</h2>'
            + "".join(blocks)
            + '<p class="meta" style="color:var(--muted)">Each linked HTML is the canonical evidence packet — '
              'tampering with the contents breaks the hash. JSON copies are written next to each.</p>'
            '</section>')


def _program_section(agg, savings: dict) -> str:
    return (
        '<section><h2>Program totals</h2>'
        '<div class="grid">'
        f'<div class="card"><div class="label">Total events</div>'
        f'<div class="value">{agg.baseline_events + agg.wattclaw_events}</div>'
        f'<div class="meta">{agg.baseline_events} baseline / {agg.wattclaw_events} wattclaw</div></div>'
        f'<div class="card"><div class="label">AI spend (baseline)</div>'
        f'<div class="value">${agg.baseline_cost_usd:,.2f}</div>{_badge("calculated_from_provider_pricing")}</div>'
        f'<div class="card"><div class="label">AI spend (WattClaw)</div>'
        f'<div class="value">${agg.wattclaw_cost_usd:,.2f}</div>{_badge("calculated_from_provider_pricing")}</div>'
        f'<div class="card"><div class="label">Failed-attempt $ avoided</div>'
        f'<div class="value">${agg.baseline_failed_cost_usd - agg.wattclaw_failed_cost_usd:,.2f}</div>{_badge("calculated_from_provider_pricing")}</div>'
        f'<div class="card"><div class="label">Tokens not sent</div>'
        f'<div class="value">{agg.baseline_input_tokens - agg.wattclaw_input_tokens:,}</div>{_badge("measured")}</div>'
        f'<div class="card"><div class="label">Frontier calls avoided</div>'
        f'<div class="value">{agg.baseline_frontier_calls - agg.wattclaw_frontier_calls}</div>{_badge("measured")}</div>'
        '</div>'
        '<div class="callout">'
        '<h2>Monthly extrapolation (CFO view)</h2>'
        f'<p>Avg savings/task <strong>${savings["avg_savings_per_task_usd"]:.2f}</strong> '
        f'× {savings["tasks_per_dev_per_day"]} tasks/dev/day '
        f'× {savings["developers"]} devs '
        f'× {savings["workdays_per_month"]} workdays</p>'
        f'<p style="font-size:1.4rem;font-weight:600">'
        f'Monthly savings: ${savings["monthly_savings_usd"]:,.2f} · '
        f'Annual savings: ${savings["annual_savings_usd"]:,.2f}</p>'
        '</div>'
        '</section>'
    )


def _exposure_section(agg) -> str:
    drop = agg.avg_baseline_exposure_pct - agg.avg_wattclaw_exposure_pct
    return (
        '<section><h2>Repo exposure & security</h2>'
        '<div class="grid">'
        f'<div class="card"><div class="label">Cloud exposure (baseline)</div>'
        f'<div class="value">{agg.avg_baseline_exposure_pct:.2f}%</div>{_badge("measured")}</div>'
        f'<div class="card"><div class="label">Cloud exposure (WattClaw)</div>'
        f'<div class="value">{agg.avg_wattclaw_exposure_pct:.2f}%</div>{_badge("measured")}</div>'
        f'<div class="card"><div class="label">Exposure cut</div>'
        f'<div class="value">{drop:.1f} pts</div>{_badge("measured")}</div>'
        f'<div class="card"><div class="label">Sensitive files blocked</div>'
        f'<div class="value">{agg.sensitive_files_blocked}</div>{_badge("measured")}</div>'
        f'<div class="card"><div class="label">Secrets redacted inline</div>'
        f'<div class="value">{agg.secrets_redacted}</div>{_badge("measured")}</div>'
        f'<div class="card"><div class="label">Total files in repo</div>'
        f'<div class="value">{agg.repo_total_files:,}</div>{_badge("measured")}</div>'
        '</div></section>'
    )


def build_static_dashboard(
    repo_path: str | Path,
    out_dir: str | Path,
    *,
    label: str | None = None,
    assumptions: SavingsAssumptions | None = None,
) -> Path:
    """Generate <out_dir>/index.html and <out_dir>/evidence/*.html. Returns the index path."""
    repo_path = Path(repo_path).resolve()
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)

    with IndexStore(repo_path) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            raise FileNotFoundError(
                f"No .wattclaw index at {repo_path}. "
                f"Run `wattclaw scan {repo_path}` first."
            )
        agg = aggregate_repo(store, repo_id, str(repo_path),
                             label or repo_path.name)
        if agg.baseline_events == 0 or agg.wattclaw_events == 0:
            raise RuntimeError(
                f"No A/B-paired events at {repo_path}. "
                f"Run `wattclaw bench '<task>' --repo {repo_path}` first."
            )
        savings = monthly_savings(agg.avg_savings_per_task_usd, assumptions)
        evidence_html = _evidence_listing(store, agg, out / "evidence")

    bill_html      = _power_bill_section(agg)
    program_html   = _program_section(agg, savings)
    exposure_html  = _exposure_section(agg)

    body = (
        _HEAD.format(
            repo_label=html.escape(agg.repo_label),
            generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )
        + f'<div id="tab-bill"     class="tab">{bill_html}</div>'
        + f'<div id="tab-program"  class="tab hide">{program_html}</div>'
        + f'<div id="tab-exposure" class="tab hide">{exposure_html}</div>'
        + f'<div id="tab-evidence" class="tab hide">{evidence_html}</div>'
        + _FOOT
    )

    index = out / "index.html"
    index.write_text(body)
    return index
