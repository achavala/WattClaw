"""FastAPI backend that the Next.js GUI talks to.

Single-repo development server that surfaces every WattClaw store as JSON
endpoints the front-end can consume. CORS is open to localhost dev origins.

  uvicorn entrypoint: `wattclaw web-api --repo <path> --port 8090`
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from fastapi import FastAPI, HTTPException
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
except ImportError as e:                                          # pragma: no cover
    raise RuntimeError(
        "web-api requires fastapi + uvicorn. "
        "`pip install fastapi uvicorn`."
    ) from e

from .finops.audit_report import run_audit
from .finops.cost_attribution import cost_per_issue, cost_per_pr
from .finops.quality_history import trend
from .index.sqlite_store import IndexStore
from .proof_pack import (
    SavingsAssumptions, aggregate_repo, monthly_savings,
)
from .telemetry.evidence_packet import build_packet as build_evidence
from .telemetry.renderer import render_html as render_evidence_html


def create_app(repo_path: str | Path,
                assumptions: SavingsAssumptions | None = None) -> FastAPI:
    repo = Path(repo_path).resolve()
    app = FastAPI(title="WattClaw Web API", version="0.8.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_methods=["GET"],
        allow_headers=["*"],
    )
    app.state.repo = repo
    app.state.assumptions = assumptions or SavingsAssumptions()

    def _store_id() -> tuple[IndexStore, int]:
        store = IndexStore(repo)
        rid = store.get_repo_id()
        if rid is None:
            store.close()
            raise HTTPException(status_code=404,
                                 detail=f"No .wattclaw index at {repo}. Run `wattclaw scan` first.")
        return store, rid

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok",
                "repo": str(repo),
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")}

    @app.get("/summary")
    def summary() -> dict:
        store, rid = _store_id()
        try:
            agg = aggregate_repo(store, rid, str(repo), repo.name)
        finally:
            store.close()
        return {
            "repo_label": agg.repo_label,
            "baseline_events": agg.baseline_events,
            "wattclaw_events": agg.wattclaw_events,
            "cost_baseline": agg.baseline_cost_usd,
            "cost_wattclaw": agg.wattclaw_cost_usd,
            "input_tokens_baseline":  agg.baseline_input_tokens,
            "input_tokens_wattclaw":  agg.wattclaw_input_tokens,
            "output_tokens_baseline": agg.baseline_output_tokens,
            "output_tokens_wattclaw": agg.wattclaw_output_tokens,
            "cached_input_tokens_wattclaw": agg.wattclaw_cached_input_tokens,
            "total_calls_baseline":   agg.baseline_total_calls,
            "total_calls_wattclaw":   agg.wattclaw_total_calls,
            "frontier_calls_baseline": agg.baseline_frontier_calls,
            "frontier_calls_wattclaw": agg.wattclaw_frontier_calls,
            "failed_cost_baseline":   agg.baseline_failed_cost_usd,
            "failed_cost_wattclaw":   agg.wattclaw_failed_cost_usd,
            "kwh_low_baseline":  agg.baseline_kwh_low,
            "kwh_mid_baseline":  agg.baseline_kwh_mid,
            "kwh_high_baseline": agg.baseline_kwh_high,
            "kwh_low_wattclaw":  agg.wattclaw_kwh_low,
            "kwh_mid_wattclaw":  agg.wattclaw_kwh_mid,
            "kwh_high_wattclaw": agg.wattclaw_kwh_high,
            "exposure_baseline_pct": agg.avg_baseline_exposure_pct,
            "exposure_wattclaw_pct": agg.avg_wattclaw_exposure_pct,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }

    @app.get("/audit")
    def audit() -> dict:
        store, rid = _store_id()
        try:
            agg = aggregate_repo(store, rid, str(repo), repo.name)
            f = run_audit(store, rid, repo_label=repo.name,
                           assumptions=app.state.assumptions)
            ms = monthly_savings(agg.avg_savings_per_task_usd, app.state.assumptions)
        finally:
            store.close()
        return {
            "total_spend_usd": f.total_spend_usd,
            "avoidable_spend_usd": f.avoidable_spend_usd,
            "recommended_monthly_usd": f.recommended_monthly_usd,
            "confidence": f.confidence,
            "quality_risk": f.quality_risk,
            "cost_by_model": f.cost_by_model,
            "waste_summary": f.waste_summary,
            "top_recommendations": f.top_waste_recommendations,
            "monthly": ms,
        }

    @app.get("/quality")
    def quality() -> dict:
        store, rid = _store_id()
        try:
            t = trend(store, rid)
        finally:
            store.close()
        return {
            "merges": t.merges, "ai_merges": t.ai_merges,
            "reverts": t.reverts, "ai_reverts": t.ai_reverts,
            "revert_rate": t.revert_rate,
            "ai_revert_rate": t.ai_revert_rate,
            "defects": t.defects,
            "defect_escape_rate": t.defect_escape_rate,
            "coverage_first": t.coverage_first,
            "coverage_latest": t.coverage_latest,
            "coverage_delta_pp": t.coverage_delta_pp,
        }

    def _groups(rows) -> list[dict]:
        return [{
            "key": g.key, "events": g.events,
            "input_tokens": g.input_tokens, "output_tokens": g.output_tokens,
            "cost_usd": g.cost_usd, "failed_cost_usd": g.failed_cost_usd,
            "accepted": g.accepted,
        } for g in rows]

    @app.get("/cost-per-pr")
    def per_pr() -> list[dict]:
        store, rid = _store_id()
        try:
            return _groups(cost_per_pr(store, rid))
        finally:
            store.close()

    @app.get("/cost-per-issue")
    def per_issue() -> list[dict]:
        store, rid = _store_id()
        try:
            return _groups(cost_per_issue(store, rid))
        finally:
            store.close()

    @app.get("/evidence")
    def evidence_list() -> list[dict]:
        store, rid = _store_id()
        try:
            agg = aggregate_repo(store, rid, str(repo), repo.name)
            out: list[dict] = []
            for arm, eids in (("baseline", agg.event_ids_baseline),
                              ("wattclaw", agg.event_ids_wattclaw)):
                for eid in eids:
                    pkt = build_evidence(store, eid)
                    out.append({
                        "arm": arm,
                        "event_id": eid,
                        "packet_hash": pkt["packet_hash"],
                    })
            return out
        finally:
            store.close()

    @app.get("/evidence/{event_id}.html", response_class=HTMLResponse)
    def evidence_html(event_id: str) -> HTMLResponse:
        store, _ = _store_id()
        try:
            try:
                pkt = build_evidence(store, event_id)
            except KeyError:
                raise HTTPException(status_code=404, detail=f"unknown event {event_id}")
            return HTMLResponse(render_evidence_html(pkt))
        finally:
            store.close()

    @app.get("/evidence/{event_id}.json", response_class=PlainTextResponse)
    def evidence_json(event_id: str) -> PlainTextResponse:
        store, _ = _store_id()
        try:
            try:
                pkt = build_evidence(store, event_id)
            except KeyError:
                raise HTTPException(status_code=404, detail=f"unknown event {event_id}")
            return PlainTextResponse(pkt["canonical_json"],
                                      media_type="application/json")
        finally:
            store.close()

    return app
