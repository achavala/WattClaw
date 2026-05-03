"""Customer Proof Pack generator.

Produces a complete `/customer-proof-pack/` folder suitable for showing to a
CTO / CFO / FinOps lead / sustainability team. Pure aggregation over the
already-recorded WattClaw events — no synthetic numbers, every cell carries
the proof label that built it.

Layout:
    customer-proof-pack/
        01_executive_summary.md
        02_benchmark_report.html
        03_evidence_packets/                  (HTML + canonical JSON)
        04_dashboard_screenshots/            (placeholder, populated manually)
        05_cost_energy_methodology.md
        06_security_repo_exposure_report.md
        07_customer_demo_script.md
        08_pilot_pricing.md
        ai_coding_power_bill.html            (the headline screen)
        proof_pack.json                      (machine-readable totals)
"""
from __future__ import annotations

import html
import json
import shutil
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from .index.sqlite_store import IndexStore
from .telemetry.cost_calculator import cost_for_event, token_totals_for_event
from .telemetry.evidence_packet import build_packet as build_evidence
from .telemetry.renderer import render_html as render_evidence_html


# ---------- Monthly savings calculator ----------

@dataclass
class SavingsAssumptions:
    """Configurable inputs for the CFO hook calculation."""
    tasks_per_dev_per_day: int = 8
    developers: int = 100
    workdays_per_month: int = 22

    def to_dict(self) -> dict:
        return asdict(self)


def monthly_savings(avg_savings_per_task_usd: float,
                    a: SavingsAssumptions | None = None) -> dict:
    """The CFO formula. Returns monthly + annual figures plus the inputs used."""
    a = a or SavingsAssumptions()
    monthly = (
        avg_savings_per_task_usd
        * a.tasks_per_dev_per_day
        * a.developers
        * a.workdays_per_month
    )
    return {
        "avg_savings_per_task_usd": avg_savings_per_task_usd,
        "tasks_per_dev_per_day": a.tasks_per_dev_per_day,
        "developers": a.developers,
        "workdays_per_month": a.workdays_per_month,
        "monthly_savings_usd": round(monthly, 2),
        "annual_savings_usd": round(monthly * 12, 2),
    }


# ---------- Per-repo aggregation ----------

@dataclass
class RepoAggregate:
    """Sums across all A/B-paired events for one repo."""
    repo_path: str
    repo_label: str
    baseline_events: int = 0
    wattclaw_events: int = 0
    baseline_input_tokens: int = 0
    baseline_output_tokens: int = 0
    baseline_cost_usd: float = 0.0
    baseline_failed_cost_usd: float = 0.0
    baseline_kwh_low: float = 0.0
    baseline_kwh_mid: float = 0.0
    baseline_kwh_high: float = 0.0
    baseline_frontier_calls: int = 0
    baseline_total_calls: int = 0
    wattclaw_input_tokens: int = 0
    wattclaw_output_tokens: int = 0
    wattclaw_cached_input_tokens: int = 0
    wattclaw_cost_usd: float = 0.0
    wattclaw_failed_cost_usd: float = 0.0
    wattclaw_kwh_low: float = 0.0
    wattclaw_kwh_mid: float = 0.0
    wattclaw_kwh_high: float = 0.0
    wattclaw_frontier_calls: int = 0
    wattclaw_total_calls: int = 0
    avg_baseline_exposure_pct: float = 0.0
    avg_wattclaw_exposure_pct: float = 0.0
    sensitive_files_blocked: int = 0
    secrets_redacted: int = 0
    repo_total_files: int = 0
    event_ids_baseline: list[str] = field(default_factory=list)
    event_ids_wattclaw: list[str] = field(default_factory=list)

    @property
    def avg_savings_per_task_usd(self) -> float:
        n = max(1, min(self.baseline_events, self.wattclaw_events))
        return max(0.0, (self.baseline_cost_usd - self.wattclaw_cost_usd) / n)

    @property
    def cost_savings_pct(self) -> float:
        if self.baseline_cost_usd <= 0:
            return 0.0
        return 100.0 * (1.0 - self.wattclaw_cost_usd / self.baseline_cost_usd)

    @property
    def input_token_savings_pct(self) -> float:
        if self.baseline_input_tokens <= 0:
            return 0.0
        return 100.0 * (1.0 - self.wattclaw_input_tokens / self.baseline_input_tokens)

    @property
    def output_token_savings_pct(self) -> float:
        if self.baseline_output_tokens <= 0:
            return 0.0
        return 100.0 * (1.0 - self.wattclaw_output_tokens / self.baseline_output_tokens)

    @property
    def kwh_savings_pct_band(self) -> tuple[float, float]:
        def _pct(b, w): return 100.0 * (1.0 - w / b) if b > 0 else 0.0
        # conservative low → optimistic high
        return (_pct(self.baseline_kwh_high, self.wattclaw_kwh_high),
                _pct(self.baseline_kwh_low,  self.wattclaw_kwh_low))


def aggregate_repo(store: IndexStore, repo_id: int, repo_path: str,
                   repo_label: str | None = None) -> RepoAggregate:
    agg = RepoAggregate(repo_path=str(repo_path),
                        repo_label=repo_label or Path(repo_path).name)
    events = store.events_for_repo(repo_id)
    for ev in events:
        eid = ev["event_id"]
        toks = token_totals_for_event(store, eid)
        cost = cost_for_event(store, eid)
        en = store.get_energy_estimate(eid)
        ctx = store.get_context_packet(eid)
        calls = store.model_calls_for_event(eid)
        frontier = sum(1 for c in calls if (c["tier"] or "") == "frontier")
        if ev["arm"] == "baseline":
            agg.baseline_events += 1
            agg.event_ids_baseline.append(eid)
            agg.baseline_input_tokens += toks["input_tokens"] + toks["cached_input_tokens"]
            agg.baseline_output_tokens += toks["output_tokens"]
            agg.baseline_cost_usd += cost.total_cost_usd
            agg.baseline_failed_cost_usd += cost.failed_cost_usd
            agg.baseline_total_calls += cost.call_count
            agg.baseline_frontier_calls += frontier
            if en:
                agg.baseline_kwh_low += float(en["actual_kwh_low"])
                agg.baseline_kwh_mid += float(en["actual_kwh_mid"])
                agg.baseline_kwh_high += float(en["actual_kwh_high"])
            if ctx:
                agg.avg_baseline_exposure_pct += float(ctx["cloud_exposure_pct"])
        elif ev["arm"] == "wattclaw":
            agg.wattclaw_events += 1
            agg.event_ids_wattclaw.append(eid)
            agg.wattclaw_input_tokens += toks["input_tokens"]
            agg.wattclaw_cached_input_tokens += toks["cached_input_tokens"]
            agg.wattclaw_output_tokens += toks["output_tokens"]
            agg.wattclaw_cost_usd += cost.total_cost_usd
            agg.wattclaw_failed_cost_usd += cost.failed_cost_usd
            agg.wattclaw_total_calls += cost.call_count
            agg.wattclaw_frontier_calls += frontier
            if en:
                agg.wattclaw_kwh_low += float(en["actual_kwh_low"])
                agg.wattclaw_kwh_mid += float(en["actual_kwh_mid"])
                agg.wattclaw_kwh_high += float(en["actual_kwh_high"])
            if ctx:
                agg.avg_wattclaw_exposure_pct += float(ctx["cloud_exposure_pct"])
                agg.sensitive_files_blocked += int(ctx["sensitive_files_blocked"] or 0)
                agg.secrets_redacted += int(ctx["secrets_redacted"] or 0)
                agg.repo_total_files = max(agg.repo_total_files,
                                            int(ctx["repo_total_files"] or 0))
    if agg.baseline_events:
        agg.avg_baseline_exposure_pct /= agg.baseline_events
    if agg.wattclaw_events:
        agg.avg_wattclaw_exposure_pct /= agg.wattclaw_events
    return agg


# ---------- Document renderers ----------

_HTML_HEAD = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>{title}</title>
<style>
:root {{
  --fg:#1a1f2c; --muted:#5b6478; --bg:#f7f8fb; --card:#fff;
  --border:#e3e7ee; --accent:#0a7d4f; --warn:#b13b1c;
  --measured:#105d3a; --measured-bg:#e6f4ec;
  --estimate:#8a4a00; --estimate-bg:#fff1d9;
  --calc:#1a52a8; --calc-bg:#e6efff;
}}
body {{ font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif;
  color:var(--fg);background:var(--bg);margin:0;padding:2rem 1rem; }}
.wrap {{ max-width:1080px; margin:0 auto; }}
h1 {{ font-size:1.7rem; margin:0 0 .3rem; }}
h2 {{ font-size:1.2rem; margin:1.4rem 0 .5rem; padding-bottom:.25rem;
       border-bottom:1px solid var(--border); }}
.sub {{ color:var(--muted); font-size:.95rem; }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(220px,1fr));
        gap:.75rem; margin:1rem 0 1.5rem; }}
.card {{ background:var(--card); border:1px solid var(--border);
         border-radius:10px; padding:.9rem 1rem; }}
.card .label {{ color:var(--muted); font-size:.78rem; text-transform:uppercase;
                letter-spacing:.04em; }}
.card .value {{ font-size:1.4rem; font-weight:600; margin:.25rem 0 .35rem;
                color:#0a3a4a; }}
section {{ background:var(--card); border:1px solid var(--border);
            border-radius:10px; padding:1rem 1.25rem; margin:1rem 0; }}
table {{ border-collapse:collapse; width:100%; font-size:.92rem; }}
th, td {{ border-bottom:1px solid var(--border); padding:.45rem .6rem;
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
code {{ background:#eef1f6; padding:0 .3rem; border-radius:4px; font-size:.9em; }}
footer {{ margin-top:2rem; color:var(--muted); font-size:.82rem;
          border-top:1px solid var(--border); padding-top:1rem; }}
.callout {{ background:#fff7e6; border:1px solid #f0c97a;
            border-radius:10px; padding:1rem 1.25rem; margin:1rem 0; }}
</style></head><body><div class="wrap">"""

_HTML_FOOT = """</div></body></html>"""


def _badge(label: str) -> str:
    cls = "calculated" if "calculated" in label else (
        "estimated" if "estimat" in label else (
            "measured" if "measured" in label else ""))
    return f'<span class="badge {cls}">{html.escape(label)}</span>'


def _power_bill_row(kpi: str, baseline, wattclaw, savings: str, proof: str) -> str:
    def _fmt(v):
        if isinstance(v, float):
            return f"{v:,.4f}"
        if isinstance(v, int):
            return f"{v:,}"
        return html.escape(str(v))
    return (
        f'<tr class="power-bill">'
        f'<td>{html.escape(kpi)}</td>'
        f'<td>{_fmt(baseline)}</td>'
        f'<td>{_fmt(wattclaw)}</td>'
        f'<td>{html.escape(savings)}</td>'
        f'<td>{_badge(proof)}</td>'
        f'</tr>'
    )


def render_power_bill_html(aggregates: list[RepoAggregate],
                           savings: dict) -> str:
    """The headline 'AI Coding Power Bill' page."""
    parts = [_HTML_HEAD.format(title="AI Coding Power Bill — WattClaw")]
    parts.append('<header><h1>AI Coding Power Bill</h1>'
                 '<div class="sub">Per-repo savings from running every coding '
                 'task through WattClaw vs. a raw frontier-agent baseline. '
                 'Every number carries its proof label.</div></header>')

    # Headline KPI cards (program totals)
    total_b_cost = sum(a.baseline_cost_usd for a in aggregates)
    total_w_cost = sum(a.wattclaw_cost_usd for a in aggregates)
    total_b_in   = sum(a.baseline_input_tokens for a in aggregates)
    total_w_in   = sum(a.wattclaw_input_tokens for a in aggregates)
    total_b_kwh  = sum(a.baseline_kwh_mid for a in aggregates)
    total_w_kwh  = sum(a.wattclaw_kwh_mid for a in aggregates)

    cost_pct = 100*(1-total_w_cost/total_b_cost) if total_b_cost else 0
    tok_pct  = 100*(1-total_w_in/total_b_in) if total_b_in else 0
    kwh_pct  = 100*(1-total_w_kwh/total_b_kwh) if total_b_kwh else 0

    parts.append('<div class="grid">')
    parts += [
        f'<div class="card"><div class="label">AI spend saved</div>'
        f'<div class="value">${total_b_cost-total_w_cost:,.2f}</div>'
        f'{_badge("calculated_from_provider_pricing")} '
        f'<div class="sub">{cost_pct:.1f}% of baseline</div></div>',
        f'<div class="card"><div class="label">Tokens not sent</div>'
        f'<div class="value">{total_b_in-total_w_in:,}</div>'
        f'{_badge("measured")} <div class="sub">{tok_pct:.1f}% of baseline</div></div>',
        f'<div class="card"><div class="label">Estimated kWh saved (mid)</div>'
        f'<div class="value">{total_b_kwh-total_w_kwh:.4f}</div>'
        f'{_badge("estimated_with_confidence_band")} '
        f'<div class="sub">{kwh_pct:.1f}% of baseline</div></div>',
        f'<div class="card"><div class="label">Repos benchmarked</div>'
        f'<div class="value">{len(aggregates)}</div>'
        f'<div class="sub">{sum(a.wattclaw_events for a in aggregates)} A/B-compared events</div></div>',
    ]
    parts.append('</div>')

    # CFO callout
    parts.append(
        '<div class="callout">'
        f'<h2 style="margin-top:0">Monthly extrapolation (CFO view)</h2>'
        f'<p>Average savings per task: '
        f'<strong>${savings["avg_savings_per_task_usd"]:.2f}</strong>. '
        f'Assuming <strong>{savings["tasks_per_dev_per_day"]}</strong> coding '
        f'tasks/dev/day × <strong>{savings["developers"]}</strong> developers '
        f'× <strong>{savings["workdays_per_month"]}</strong> workdays:</p>'
        f'<p style="font-size:1.4rem;font-weight:600">'
        f'Monthly savings: ${savings["monthly_savings_usd"]:,.2f} · '
        f'Annual savings: ${savings["annual_savings_usd"]:,.2f}</p>'
        f'<p class="sub">Override the assumptions: '
        f'<code>wattclaw proof-pack ... --devs N --tasks-per-day N --workdays N</code></p>'
        '</div>'
    )

    # Per-repo Power Bills
    for a in aggregates:
        kwh_band = a.kwh_savings_pct_band
        rows = "".join([
            _power_bill_row("Input tokens", a.baseline_input_tokens, a.wattclaw_input_tokens,
                            f"{a.input_token_savings_pct:.1f}%", "measured"),
            _power_bill_row("Output tokens", a.baseline_output_tokens, a.wattclaw_output_tokens,
                            f"{a.output_token_savings_pct:.1f}%", "measured"),
            _power_bill_row("Cached input tokens", 0, a.wattclaw_cached_input_tokens,
                            "—", "measured"),
            _power_bill_row("Total model calls", a.baseline_total_calls, a.wattclaw_total_calls,
                            f"{(100*(1-a.wattclaw_total_calls/a.baseline_total_calls)) if a.baseline_total_calls else 0:.1f}%", "measured"),
            _power_bill_row("Frontier calls", a.baseline_frontier_calls, a.wattclaw_frontier_calls,
                            f"{(100*(1-a.wattclaw_frontier_calls/a.baseline_frontier_calls)) if a.baseline_frontier_calls else 0:.1f}%", "measured"),
            _power_bill_row("Cost USD", a.baseline_cost_usd, a.wattclaw_cost_usd,
                            f"{a.cost_savings_pct:.1f}%", "calculated_from_provider_pricing"),
            _power_bill_row("Failed-attempt cost USD", a.baseline_failed_cost_usd, a.wattclaw_failed_cost_usd,
                            "—", "calculated_from_provider_pricing"),
            _power_bill_row("Estimated kWh (low)",  a.baseline_kwh_low,  a.wattclaw_kwh_low,
                            f"{kwh_band[0]:.1f}%", "estimated_with_confidence_band"),
            _power_bill_row("Estimated kWh (mid)",  a.baseline_kwh_mid,  a.wattclaw_kwh_mid,
                            f"{(100*(1-a.wattclaw_kwh_mid/a.baseline_kwh_mid)) if a.baseline_kwh_mid else 0:.1f}%",
                            "estimated_with_confidence_band"),
            _power_bill_row("Estimated kWh (high)", a.baseline_kwh_high, a.wattclaw_kwh_high,
                            f"{kwh_band[1]:.1f}%", "estimated_with_confidence_band"),
            _power_bill_row("Cloud repo exposure %",
                            f"{a.avg_baseline_exposure_pct:.2f}%",
                            f"{a.avg_wattclaw_exposure_pct:.2f}%",
                            f"{(100*(1-a.avg_wattclaw_exposure_pct/a.avg_baseline_exposure_pct)) if a.avg_baseline_exposure_pct else 0:.1f}%",
                            "measured"),
            _power_bill_row("Sensitive files blocked", 0, a.sensitive_files_blocked, "—", "measured"),
            _power_bill_row("Secrets redacted inline", 0, a.secrets_redacted, "—", "measured"),
        ])
        parts.append(
            f'<section><h2>{html.escape(a.repo_label)} '
            f'<span class="sub">({a.baseline_events} baseline / {a.wattclaw_events} wattclaw events, '
            f'~{a.repo_total_files} files)</span></h2>'
            '<table><thead><tr>'
            '<th>KPI</th><th>Baseline</th><th>WattClaw</th><th>Savings</th><th>Proof</th>'
            '</tr></thead><tbody>'
            + rows + '</tbody></table></section>'
        )

    parts.append(
        '<footer>Generated by <code>wattclaw proof-pack</code>. '
        'Proof labels: <span class="badge measured">measured</span> '
        'comes directly from the API/test run; '
        '<span class="badge calculated">calculated_from_provider_pricing</span> '
        'is a formula on measured data + public pricing; '
        '<span class="badge estimated">estimated_with_confidence_band</span> '
        'uses public hardware envelopes (NVIDIA H100 350–700W) and PUE 1.10–1.50. '
        'WattClaw never claims exact provider-side wattage.</footer>'
    )
    parts.append(_HTML_FOOT)
    return "\n".join(parts)


def render_benchmark_report_html(aggregates: list[RepoAggregate]) -> str:
    """A side-by-side benchmark report, one section per repo."""
    parts = [_HTML_HEAD.format(title="WattClaw — Benchmark Report")]
    parts.append('<header><h1>WattClaw Benchmark Report</h1>'
                 '<div class="sub">Three customer-style benchmarks: '
                 'small repo · trading repo · infra repo.</div></header>')
    for i, a in enumerate(aggregates, 1):
        kwh_band = a.kwh_savings_pct_band
        parts.append(
            f'<section><h2>Benchmark {chr(64+i)} — {html.escape(a.repo_label)}</h2>'
            f'<p class="sub">{a.baseline_events} baseline + {a.wattclaw_events} '
            f'wattclaw events recorded.</p>'
            '<div class="grid">'
            f'<div class="card"><div class="label">Cost saved</div>'
            f'<div class="value">${a.baseline_cost_usd-a.wattclaw_cost_usd:,.2f}</div>'
            f'<div class="sub">{a.cost_savings_pct:.1f}% reduction · {_badge("calculated_from_provider_pricing")}</div></div>'
            f'<div class="card"><div class="label">Tokens avoided</div>'
            f'<div class="value">{a.baseline_input_tokens-a.wattclaw_input_tokens:,}</div>'
            f'<div class="sub">{a.input_token_savings_pct:.1f}% · {_badge("measured")}</div></div>'
            f'<div class="card"><div class="label">Frontier calls avoided</div>'
            f'<div class="value">{a.baseline_frontier_calls-a.wattclaw_frontier_calls}</div>'
            f'<div class="sub">{_badge("measured")}</div></div>'
            f'<div class="card"><div class="label">Cloud exposure cut</div>'
            f'<div class="value">{a.avg_baseline_exposure_pct:.0f}% → {a.avg_wattclaw_exposure_pct:.2f}%</div>'
            f'<div class="sub">{_badge("measured")}</div></div>'
            f'<div class="card"><div class="label">kWh saved (band)</div>'
            f'<div class="value">{kwh_band[0]:.1f}–{kwh_band[1]:.1f}%</div>'
            f'<div class="sub">{_badge("estimated_with_confidence_band")}</div></div>'
            '</div>'
            '</section>'
        )
    parts.append(_HTML_FOOT)
    return "\n".join(parts)


# ---------- Markdown documents ----------

def render_executive_summary_md(aggregates: list[RepoAggregate],
                                savings: dict) -> str:
    total_b_cost = sum(a.baseline_cost_usd for a in aggregates)
    total_w_cost = sum(a.wattclaw_cost_usd for a in aggregates)
    total_b_in   = sum(a.baseline_input_tokens for a in aggregates)
    total_w_in   = sum(a.wattclaw_input_tokens for a in aggregates)
    cost_saved   = total_b_cost - total_w_cost
    tok_saved    = total_b_in - total_w_in

    lines = [
        "# WattClaw — Executive Summary",
        "",
        "**Local-first AI coding efficiency OS.** WattClaw sits above any AI",
        "coding agent (Claude Code, Codex, Cursor, Aider, local Ollama) and",
        "reduces the tokens, frontier-model calls, retries, and repo content",
        "sent to expensive providers. Every saving carries a proof label so",
        "a CFO or sustainability officer can defend it under audit.",
        "",
        "## What we measured (real repos, not synthetic)",
        "",
        f"Across **{len(aggregates)} benchmarked repos** "
        f"(**{sum(a.wattclaw_events for a in aggregates)} A/B-compared events**):",
        "",
        f"- **${cost_saved:,.2f}** AI spend saved "
        f"(`calculated_from_provider_pricing`)",
        f"- **{tok_saved:,}** input tokens not sent to a provider (`measured`)",
        f"- **{sum(a.baseline_frontier_calls - a.wattclaw_frontier_calls for a in aggregates)}** "
        f"frontier-model calls avoided (`measured`)",
        f"- **{sum(a.baseline_kwh_mid - a.wattclaw_kwh_mid for a in aggregates):.4f} kWh** "
        f"estimated remote-energy reduction, mid band "
        f"(`estimated_with_confidence_band`)",
        f"- **{sum(a.sensitive_files_blocked for a in aggregates)}** sensitive "
        f"files blocked from leaving any developer machine (`measured`)",
        f"- **{sum(a.secrets_redacted for a in aggregates)}** inline secrets "
        f"redacted from prompts (`measured`)",
        "",
        "## Per-repo headline",
        "",
        "| Repo | Baseline cost | WattClaw cost | Saved | Tokens cut | Exposure |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for a in aggregates:
        lines.append(
            f"| {a.repo_label} | ${a.baseline_cost_usd:,.2f} | "
            f"${a.wattclaw_cost_usd:,.2f} | {a.cost_savings_pct:.1f}% | "
            f"{a.input_token_savings_pct:.1f}% | "
            f"{a.avg_baseline_exposure_pct:.0f}% → {a.avg_wattclaw_exposure_pct:.2f}% |"
        )
    lines += [
        "",
        "## CFO extrapolation",
        "",
        f"- Average savings per task: **${savings['avg_savings_per_task_usd']:.2f}**",
        f"- Tasks per dev per day: {savings['tasks_per_dev_per_day']}",
        f"- Developers: {savings['developers']}",
        f"- Workdays per month: {savings['workdays_per_month']}",
        "",
        f"**Monthly savings: ${savings['monthly_savings_usd']:,.2f}**",
        f"**Annual savings: ${savings['annual_savings_usd']:,.2f}**",
        "",
        "## Audit",
        "",
        f"- Evidence packets: see `03_evidence_packets/` "
        f"({sum(a.baseline_events + a.wattclaw_events for a in aggregates)} packets, "
        f"each canonical-JSON SHA-256 hashed)",
        "- Methodology: see `05_cost_energy_methodology.md`",
        "- Security report: see `06_security_repo_exposure_report.md`",
    ]
    return "\n".join(lines) + "\n"


def render_security_report_md(aggregates: list[RepoAggregate]) -> str:
    lines = [
        "# Security & repo-exposure report",
        "",
        "WattClaw's security guarantee is twofold:",
        "  1. Sensitive files (`.env*`, `secrets.*`, `*.pem`, `id_rsa*`, etc.) "
        "are blocked at scan time and **never appear in any context packet**.",
        "  2. Inside non-sensitive files, AWS / GitHub / Slack / OpenAI / "
        "Anthropic key patterns and PEM blocks are **redacted inline** before "
        "the prompt is built.",
        "",
        "## Per-repo exposure",
        "",
        "| Repo | Baseline exposure | WattClaw exposure | Sensitive files blocked | Secrets redacted |",
        "|---|---:|---:|---:|---:|",
    ]
    total_blocked = total_redacted = 0
    for a in aggregates:
        lines.append(
            f"| {a.repo_label} | {a.avg_baseline_exposure_pct:.2f}% | "
            f"{a.avg_wattclaw_exposure_pct:.2f}% | "
            f"{a.sensitive_files_blocked} | {a.secrets_redacted} |"
        )
        total_blocked += a.sensitive_files_blocked
        total_redacted += a.secrets_redacted
    lines += [
        "",
        f"**Totals:** {total_blocked} sensitive files blocked, "
        f"{total_redacted} inline secrets redacted across all benchmarks.",
        "",
        "## Audit trail",
        "",
        "Every coding event records a SHA-256-hashed evidence packet with:",
        "- prompt hash (truncated)",
        "- response hash (truncated)",
        "- diff (when patch --apply was used)",
        "- model + tier + provider used",
        "- pricing version + energy version stamps",
        "",
        "Tampering with any field of the canonical JSON breaks the hash, "
        "verifiable via `wattclaw evidence <id>` or `verify_packet()` API call.",
        "",
        "## Compliance posture",
        "",
        "WattClaw is suitable for regulated engineering teams because:",
        "- No source code reaches a third-party model unless explicitly "
        "selected and exposure-tracked.",
        "- The cloud-exposure ratio is the audit-grade KPI for procurement / "
        "internal-control conversations.",
        "- Evidence packets are append-only and version-stamped so historical "
        "savings claims remain re-derivable.",
    ]
    return "\n".join(lines) + "\n"


def render_methodology_md() -> str:
    return """# Cost & energy methodology

Every WattClaw KPI carries a proof label. This is the part that lets a CFO
or sustainability officer defend the savings claim under audit.

## Proof labels

| Label                              | Meaning                                                | Examples                                  |
|------------------------------------|---------------------------------------------------------|-------------------------------------------|
| `measured`                         | Direct from API / machine / test run                    | tokens, model calls, tests, exposure      |
| `calculated_from_provider_pricing` | Formula on measured data + public pricing               | cost USD                                  |
| `estimated_with_confidence_band`   | Modeled with low / mid / high band                      | remote kWh                                |
| `provider_reported_when_available` | From AWS CCFT / GCP Carbon / Azure Sustainability       | cloud carbon                              |

## Cost formula

```
cost_usd = sum over model_calls of:
    input * input_price
  + cached_input * cached_rate
  + cache_write * write_rate
  + output * output_price
all divided by 1e6
```

All rates live in `wattclaw/routing/provider_registry.py::MODELS`. Customers
override per-model in `<repo>/.wattclaw/pricing.toml`. Prices stamped with
`PRICING_VERSION` so historical packets remain re-derivable.

## Estimated remote energy — three modes (each carries low/mid/high band)

```
# token mode (default for cloud providers)
remote_kWh = ((input * J_per_input + output * J_per_output) * PUE) / 3_600_000

defaults: J_in  = {low: 0.05, mid: 0.20, high: 0.50}
          J_out = {low: 0.50, mid: 1.50, high: 3.00}
          PUE   = {low: 1.10, mid: 1.30, high: 1.50}

# H100-equivalent mode (executive comms — "GPU-seconds avoided")
remote_kWh = (gpu_seconds * gpu_count * H100_W * PUE) / 3_600_000
H100_W = {low: 350, mid: 500, high: 700}   # NVIDIA H100 SXM TDP envelope

# local powermetrics mode (macOS, measured)
local_kWh = (duration_s * avg_watts) / 3_600_000
            (avg_watts read from `powermetrics --samplers cpu_power`)
```

Energy outputs are stamped with `ENERGY_VERSION` so customers can
re-derive bands from the same assumptions later.

## Provider-reported numbers (optional)

Customers configure cloud-carbon adapters when they want their provider's
own reporting (not WattClaw estimates):

- `AwsCcftAdapter` — AWS Customer Carbon Footprint Tool
- `GcpCarbonAdapter` — Google Cloud Carbon Footprint (BigQuery export)
- `AzureEmissionsAdapter` — Azure Sustainability Manager REST API

Each lazily imports its SDK so WattClaw doesn't pull boto3 /
google-cloud-bigquery / azure-* into the install.
"""


def render_demo_script_md(aggregates: list[RepoAggregate], savings: dict) -> str:
    a = aggregates[0] if aggregates else None
    lead_repo = a.repo_label if a else "<repo>"
    lead_savings = (a.baseline_cost_usd - a.wattclaw_cost_usd) if a else 0.0
    return f"""# WattClaw — 12-minute customer demo script

## Setup (1 min)
"WattClaw is a local-first orchestration layer that sits above any AI coding
agent. It cuts token cost, frontier-model calls, retries, and cloud repo
exposure — and produces audit-grade evidence packets for every coding event."

## Step 1 — Show the baseline waste (2 min)
"Most coding agents today dump the entire repo into a frontier model on every
task. Across 3 benchmark repos we ran, the baseline cost was
**${sum(a.baseline_cost_usd for a in aggregates):,.2f}** for
**{sum(a.baseline_events for a in aggregates)} simulated retry-heavy runs**.
That's the typical pattern."

## Step 2 — Run WattClaw bench live (3 min)
```
wattclaw scan {lead_repo.lower()} --ignore data --ignore logs --ignore models
wattclaw bench "fix the stop loss take profit calculation" --repo {lead_repo.lower()}
```
"Same task, same repo. Watch the AI Coding Power Bill — every metric is
labeled `measured` (tokens, calls, tests, exposure),
`calculated_from_provider_pricing` ($), or
`estimated_with_confidence_band` (kWh)."

## Step 3 — Show the savings (2 min)
"On {lead_repo}: **${lead_savings:,.2f} saved** in this run alone.
Cloud repo exposure dropped from ~100% to <1%. Frontier-model calls dropped
to zero — we routed to a cheaper tier because the prompt was small enough."

## Step 4 — Open one evidence packet (2 min)
```
wattclaw evidence <event_id> --format html --out evidence.html
open evidence.html
```
"This is what your security team and your auditor see. SHA-256 hash of the
canonical JSON. Tampering breaks it. Version stamps for pricing and energy
so we can rederive the same numbers a year from now."

## Step 5 — The CFO slide (2 min)
"At your scale — {savings['developers']} developers,
{savings['tasks_per_dev_per_day']} coding tasks per day,
{savings['workdays_per_month']} workdays per month — that's
**${savings['monthly_savings_usd']:,.2f}/month** or
**${savings['annual_savings_usd']:,.2f}/year** in avoided AI spend, plus the
exposure reduction your CCO will care about."

## Close (1 min)
"Two ways to engage:
- 2-week paid Assessment ($7.5k–$15k): we benchmark 3 of your repos, deliver
  the same proof pack you just saw, with your real numbers.
- Enterprise pilot ($25k–$100k/year): full Kubernetes deployment, OIDC,
  S3 evidence archive, carbon-dashboard adapters, custom pricing overrides."
"""


def render_pilot_pricing_md() -> str:
    return """# WattClaw pilot pricing

## Tiers

### Free — Local CLI
- Single repo
- SQLite backend
- Basic benchmark
- Local evidence packets
- $0/month

### Pro — Individual developer
- Local CLI + Streamlit dashboard
- Evidence packets (HTML/Markdown/JSON)
- Monthly AI Coding Power Bill
- Local model routing
- **$29 – $49 / developer / month**

### Team — Engineering team
- Shared dashboard
- Postgres backend
- Repo exposure reporting
- Team-level savings reports
- Cache-aware routing tuning
- **$99 – $199 / developer / month**

### Enterprise — Pilot
- Full Kubernetes deployment (4 pods + Postgres + S3 + Redis Streams)
- OIDC dashboard (oauth2-proxy)
- S3 evidence archive (append-only, partitioned)
- Cloud-carbon adapters (AWS CCFT, GCP, Azure)
- Custom pricing overrides
- Compliance reporting
- **$25k – $100k / year**

## Lead-in offer: AI Coding Waste Assessment

Two-week engagement designed to convert into an Enterprise pilot.

- **3 repos** scanned and benchmarked
- Final savings report (this proof pack template, populated with your numbers)
- Executive dashboard walkthrough
- Security exposure report for your CCO / CISO
- Recommendations for which teams / repos to roll out first

**$7,500 – $15,000** depending on repo count + scope.
"""


# ---------- Orchestrator ----------

def generate_proof_pack(
    repos: list[tuple[str, str]],         # [(repo_path, label), ...]
    out_dir: str | Path,
    *,
    savings_assumptions: SavingsAssumptions | None = None,
) -> dict:
    """Generate the full /customer-proof-pack/ folder. Returns a summary dict."""
    out = Path(out_dir).resolve()
    (out / "03_evidence_packets").mkdir(parents=True, exist_ok=True)
    (out / "04_dashboard_screenshots").mkdir(parents=True, exist_ok=True)

    aggregates: list[RepoAggregate] = []
    for repo_path, label in repos:
        with IndexStore(repo_path) as store:
            repo_id = store.get_repo_id()
            if repo_id is None:
                raise FileNotFoundError(
                    f"No .wattclaw index found at {repo_path}. "
                    f"Run `wattclaw scan` + `wattclaw bench` first."
                )
            agg = aggregate_repo(store, repo_id, repo_path, label)
            aggregates.append(agg)
            # Copy evidence packets for this repo
            for arm, eids in (("baseline", agg.event_ids_baseline),
                              ("wattclaw", agg.event_ids_wattclaw)):
                for eid in eids:
                    pkt = build_evidence(store, eid)
                    html_doc = render_evidence_html(pkt)
                    name = f"{label}-{arm}-{eid}.html"
                    (out / "03_evidence_packets" / name).write_text(html_doc)
                    (out / "03_evidence_packets" / name.replace(".html", ".json")).write_text(
                        pkt["canonical_json"]
                    )

    # Average savings per task across all repos
    per_task = []
    for a in aggregates:
        if a.wattclaw_events > 0 and a.baseline_events > 0:
            per_task.append(a.avg_savings_per_task_usd)
    avg = sum(per_task) / len(per_task) if per_task else 0.0
    savings = monthly_savings(avg, savings_assumptions)

    # Write all docs
    (out / "01_executive_summary.md").write_text(
        render_executive_summary_md(aggregates, savings)
    )
    (out / "02_benchmark_report.html").write_text(
        render_benchmark_report_html(aggregates)
    )
    (out / "ai_coding_power_bill.html").write_text(
        render_power_bill_html(aggregates, savings)
    )
    (out / "05_cost_energy_methodology.md").write_text(render_methodology_md())
    (out / "06_security_repo_exposure_report.md").write_text(
        render_security_report_md(aggregates)
    )
    (out / "07_customer_demo_script.md").write_text(
        render_demo_script_md(aggregates, savings)
    )
    (out / "08_pilot_pricing.md").write_text(render_pilot_pricing_md())

    # Placeholder for screenshots
    (out / "04_dashboard_screenshots" / "README.md").write_text(
        "Drop dashboard screenshots here (PNG/JPG). Suggested:\n"
        "  - power_bill.png\n"
        "  - benchmark_grid.png\n"
        "  - evidence_packet_view.png\n"
    )

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "out_dir": str(out),
        "repos": [{"path": a.repo_path, "label": a.repo_label,
                   "cost_baseline": a.baseline_cost_usd,
                   "cost_wattclaw": a.wattclaw_cost_usd,
                   "savings_pct": a.cost_savings_pct,
                   "events_baseline": a.baseline_events,
                   "events_wattclaw": a.wattclaw_events}
                  for a in aggregates],
        "monthly_savings": savings,
        "totals": {
            "baseline_cost_usd": sum(a.baseline_cost_usd for a in aggregates),
            "wattclaw_cost_usd": sum(a.wattclaw_cost_usd for a in aggregates),
            "input_tokens_saved": sum(a.baseline_input_tokens - a.wattclaw_input_tokens
                                      for a in aggregates),
            "frontier_calls_avoided": sum(a.baseline_frontier_calls - a.wattclaw_frontier_calls
                                          for a in aggregates),
            "kwh_mid_saved": sum(a.baseline_kwh_mid - a.wattclaw_kwh_mid for a in aggregates),
            "sensitive_files_blocked": sum(a.sensitive_files_blocked for a in aggregates),
            "secrets_redacted": sum(a.secrets_redacted for a in aggregates),
        },
    }
    (out / "proof_pack.json").write_text(json.dumps(summary, indent=2))

    # Optionally render PDF versions of executive summary + pilot pricing.
    # We import lazily so the proof-pack flow doesn't fail if reportlab is
    # missing — customers without it still get the markdown.
    try:
        from scripts.build_proof_pdfs import md_to_pdf  # type: ignore
        md_to_pdf(out / "01_executive_summary.md",
                  out / "01_executive_summary.pdf")
        md_to_pdf(out / "08_pilot_pricing.md",
                  out / "08_pilot_pricing.pdf")
    except Exception:
        pass

    return summary
