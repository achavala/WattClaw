"""AI Coding Bill Audit — the lead-magnet report.

Produces a single executive PDF + matching Markdown that answers:
  - Where did the AI spend go (by model, by waste type)?
  - How much is avoidable, with what confidence?
  - What's the recommended monthly spend after fixes?
  - What's the quality risk of acting on the recommendation?

Driven entirely by data already in the SQLite store (events, model_calls,
context_packets, energy_estimates) plus the waste classifier. No external
API calls. The report is the offer surface for a paid pilot.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from ..index.sqlite_store import IndexStore
from ..proof_pack import SavingsAssumptions, monthly_savings
from ..telemetry.cost_calculator import cost_for_event
from .waste_classifier import aggregate_by_type, classify_repo


@dataclass
class AuditFindings:
    repo_label: str
    period_label: str
    total_spend_usd: float
    cost_by_model: dict[str, float]
    cost_by_tier: dict[str, float]
    waste_summary: dict[str, dict]              # {WasteType: {count, cost, savings}}
    avoidable_spend_usd: float
    recommended_monthly_usd: float
    confidence: str                              # 'low' | 'medium' | 'high'
    quality_risk: str                            # 'low' | 'medium' | 'high'
    top_waste_recommendations: list[str]         # de-duplicated, ranked
    monthly_extrapolation: dict


def _confidence(events: int) -> str:
    if events < 3:
        return "low"
    if events < 15:
        return "medium"
    return "high"


def _quality_risk(waste_summary: dict) -> str:
    """Acting on REPEATED_FAILURE recs is low-risk; LONG_CONTEXT_DECAY is also
    safe; MODEL_MISROUTE is medium because cheaper models *can* miss edge
    cases on the routine boundary; FULL_REPO_SCAN is low since dep-graph
    selection is reversible."""
    if waste_summary.get("MODEL_MISROUTE", {}).get("count", 0) > 5:
        return "medium"
    return "low"


def run_audit(
    store: IndexStore,
    repo_id: int,
    *,
    repo_label: str,
    period_label: str = "current",
    assumptions: SavingsAssumptions | None = None,
) -> AuditFindings:
    events = store.events_for_repo(repo_id)
    total_cost = 0.0
    by_model: dict[str, float] = {}
    by_tier: dict[str, float] = {}
    for ev in events:
        cb = cost_for_event(store, ev["event_id"])
        total_cost += cb.total_cost_usd
        for m, c in cb.by_model.items():
            by_model[m] = by_model.get(m, 0.0) + c
        for t, c in cb.by_tier.items():
            by_tier[t] = by_tier.get(t, 0.0) + c

    waste_events = classify_repo(store, repo_id)
    # Dedupe per-call: a single Opus call on a routine task can trigger
    # both MODEL_MISROUTE and FULL_REPO_SCAN — but you can only collect
    # the savings once. Keep the highest-savings finding per call_id.
    by_call: dict[int | None, "WasteEvent"] = {}  # type: ignore[name-defined]
    event_level: list = []
    for w in waste_events:
        if w.call_id is None:
            event_level.append(w)
            continue
        cur = by_call.get(w.call_id)
        if cur is None or w.estimated_savings > cur.estimated_savings:
            by_call[w.call_id] = w
    deduped = list(by_call.values()) + event_level
    summary = aggregate_by_type(deduped)
    avoidable = sum(d["savings"] for d in summary.values())
    # Defense-in-depth: never claim avoidable > total.
    avoidable = min(avoidable, total_cost)
    recommended = max(0.0, total_cost - avoidable)

    # Top recommendations — dedup by recommendation text, sort by savings.
    rec_savings: dict[str, float] = {}
    for e in deduped:
        rec_savings[e.recommendation] = rec_savings.get(e.recommendation, 0.0) + e.estimated_savings
    top_recs = [r for r, _ in sorted(rec_savings.items(), key=lambda x: -x[1])[:6]]

    avg_per_event = (avoidable / len(events)) if events else 0.0
    extrap = monthly_savings(avg_per_event, assumptions)

    return AuditFindings(
        repo_label=repo_label,
        period_label=period_label,
        total_spend_usd=total_cost,
        cost_by_model=by_model,
        cost_by_tier=by_tier,
        waste_summary=summary,
        avoidable_spend_usd=avoidable,
        recommended_monthly_usd=recommended,
        confidence=_confidence(len(events)),
        quality_risk=_quality_risk(summary),
        top_waste_recommendations=top_recs,
        monthly_extrapolation=extrap,
    )


def render_audit_md(f: AuditFindings) -> str:
    waste_lines = []
    for t, d in sorted(f.waste_summary.items(), key=lambda x: -x[1]["savings"]):
        pct = (100.0 * d["savings"] / f.total_spend_usd) if f.total_spend_usd else 0
        waste_lines.append(
            f"| {t} | {d['count']} | ${d['cost']:.2f} | ${d['savings']:.2f} | {pct:.1f}% |"
        )
    model_lines = [
        f"| {m} | ${c:.2f} | {(100*c/f.total_spend_usd if f.total_spend_usd else 0):.1f}% |"
        for m, c in sorted(f.cost_by_model.items(), key=lambda x: -x[1])
    ]
    rec_lines = [f"{i+1}. {r}" for i, r in enumerate(f.top_waste_recommendations)]
    avoidable_pct = (100.0 * f.avoidable_spend_usd / f.total_spend_usd) if f.total_spend_usd else 0

    md = [
        f"# AI Coding Bill Audit — {f.repo_label}",
        "",
        f"_Period: {f.period_label}_   ·   _Confidence: {f.confidence}_   ·   _Quality risk if acted on: {f.quality_risk}_",
        "",
        "## Executive headline",
        "",
        f"- **Total AI coding spend audited:** ${f.total_spend_usd:.2f}",
        f"- **Avoidable spend identified:** ${f.avoidable_spend_usd:.2f} "
        f"(**{avoidable_pct:.1f}%** of total)",
        f"- **Recommended monthly spend after fixes:** ${f.recommended_monthly_usd:.2f}",
        f"- **Estimated savings at scale "
        f"({f.monthly_extrapolation['developers']} devs × "
        f"{f.monthly_extrapolation['tasks_per_dev_per_day']} tasks × "
        f"{f.monthly_extrapolation['workdays_per_month']} workdays):** "
        f"**${f.monthly_extrapolation['monthly_savings_usd']:,.2f}/month** "
        f"(**${f.monthly_extrapolation['annual_savings_usd']:,.2f}/year**)",
        "",
        "## Where the money went",
        "",
        "| Model | Cost | Share |",
        "|---|---:|---:|",
        *model_lines,
        "",
        "## Waste classification",
        "",
        "| Type | Count | Cost | Savings if fixed | Share of total |",
        "|---|---:|---:|---:|---:|",
        *waste_lines,
        "",
        "## Top recommendations (ranked by dollar impact)",
        "",
        *rec_lines,
        "",
        "## Methodology",
        "",
        "- Token, model-call, and cost numbers are **measured** from the recorded events.",
        "- Cost USD is **calculated_from_provider_pricing** using public Anthropic/OpenAI rates "
        "(see `wattclaw/routing/provider_registry.py`, version-stamped).",
        "- Avoidable-spend estimates compare actual frontier-tier calls against the cost of "
        "running the same prompt on Claude Haiku 4.5; this is conservative (Sonnet would also "
        "save money on most routine tasks).",
        "- Confidence label reflects the number of events recorded for this repo: "
        "`low` (<3), `medium` (3-14), `high` (15+).",
        "- Quality risk is `low` when the recommendations are reversible and "
        "evidence-preserving (context pruning, retry caps); `medium` when many MODEL_MISROUTE "
        "events suggest routine/non-routine ambiguity that may need human review on the boundary.",
        "",
        "## What changes nothing else",
        "",
        "Every action recommended in this report is reversible:",
        "",
        "- Pricing overrides live in `.wattclaw/pricing.toml` — delete the file to revert.",
        "- Routing policy lives in `.wattclaw/policy.yaml` — same.",
        "- Context-firewall filtering preserves raw evidence under `.wattclaw/evidence/` "
        "even when the compressed version is what reaches the model.",
        "- Evidence packets are SHA-256-hashed and append-only — nothing is rewritten silently.",
    ]
    return "\n".join(md) + "\n"


def write_audit(
    store: IndexStore, repo_id: int, out_dir: str | Path,
    *, repo_label: str, period_label: str = "current",
    assumptions: SavingsAssumptions | None = None,
) -> dict:
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    findings = run_audit(store, repo_id, repo_label=repo_label,
                         period_label=period_label, assumptions=assumptions)
    md = render_audit_md(findings)
    md_path = out / "ai_coding_bill_audit.md"
    md_path.write_text(md)

    # Try to render PDF too via the same Markdown→PDF helper used by the proof pack.
    pdf_path: Path | None = None
    try:
        from scripts.build_proof_pdfs import md_to_pdf  # type: ignore
        pdf_path = out / "ai_coding_bill_audit.pdf"
        md_to_pdf(md_path, pdf_path)
    except Exception:
        pdf_path = None

    return {
        "findings": asdict(findings),
        "markdown_path": str(md_path),
        "pdf_path": str(pdf_path) if pdf_path else None,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
