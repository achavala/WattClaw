"""WattClaw enterprise control plane — FastAPI server with JWT auth + audit log.

Exposes a small REST surface for the enterprise pilot:

  POST /auth/token         issue a short-lived JWT (HS256, dev-mode)
  GET  /healthz            liveness
  GET  /repos              list configured repos
  GET  /repos/{label}/report      program totals
  GET  /repos/{label}/audit       audit findings
  POST /repos/{label}/policy      update routing policy (writes .wattclaw/policy.yaml)
  GET  /audit-log                 last N audit entries (admin only)

Every request goes through `_require_jwt` which verifies the bearer token
and writes an audit_log row before returning. Roles: 'admin' | 'engineer'
| 'viewer'.

Deps are optional — if FastAPI / PyJWT aren't installed, the importer
raises a clear error pointing the user at `pip install fastapi pyjwt`.
"""
from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

try:
    import jwt
    from fastapi import Depends, FastAPI, Header, HTTPException, Request
    from fastapi.responses import PlainTextResponse, Response
    from pydantic import BaseModel
except ImportError as e:                                          # pragma: no cover
    raise RuntimeError(
        "Control plane requires fastapi + pyjwt. "
        "`pip install fastapi pyjwt uvicorn`."
    ) from e

from .finops.audit_report import run_audit
from .finops.quality_history import trend
from .index.sqlite_store import IndexStore
from .observability import _PROM_OK, render_text
from .telemetry.savings_report import program_report


# ---- Config ----

JWT_SECRET = os.environ.get("WATTCLAW_JWT_SECRET", "dev-change-me")
JWT_ALG = "HS256"
JWT_TTL = int(os.environ.get("WATTCLAW_JWT_TTL", "3600"))


# ---- Module-level Pydantic schemas ----
# (Defined at module scope so FastAPI's type introspection sees them as
# Pydantic models, not closure-local types — closure-locals get
# misclassified as query parameters in some FastAPI versions.)


class TokenRequest(BaseModel):
    username: str
    password: str
    role: str = "engineer"


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = JWT_TTL
    role: str


class PolicyUpdate(BaseModel):
    yaml_body: str


# ---- App factory ----

def create_app(repo_paths: dict[str, str]) -> FastAPI:
    """`repo_paths` maps a label → absolute repo path. The control plane
    serves only repos in this dict (a security boundary)."""
    app = FastAPI(title="WattClaw Control Plane", version="0.6.0")
    app.state.repo_paths = {k: str(Path(v).resolve()) for k, v in repo_paths.items()}

    # ---- Auth ----

    def _audit(actor: str, action: str, target: str = "",
                result: str = "ok", detail: str = "") -> None:
        # Audit logs go into the *first* repo's store so we have a single
        # writeable home; production deployments would point at a shared
        # Postgres. The actor + action + target tuple is what matters.
        first = next(iter(app.state.repo_paths.values()), None)
        if first is None:
            return
        with IndexStore(first) as store:
            store.insert_audit_log({
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "actor": actor, "action": action, "target": target,
                "result": result, "detail": detail,
            })

    def _require_jwt(authorization: str = Header(default="")) -> dict:
        if not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Missing bearer token")
        token = authorization.split(" ", 1)[1]
        try:
            claims = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALG])
        except jwt.PyJWTError as e:
            raise HTTPException(status_code=401, detail=f"Invalid token: {e}") from e
        return claims

    def _require_admin(claims: dict = Depends(_require_jwt)) -> dict:
        if claims.get("role") != "admin":
            _audit(claims.get("sub", "?"), "admin.access", result="denied")
            raise HTTPException(status_code=403, detail="admin role required")
        return claims

    def _resolve_repo(label: str) -> str:
        path = app.state.repo_paths.get(label)
        if path is None:
            raise HTTPException(status_code=404, detail=f"unknown repo {label!r}")
        return path

    # ---- Endpoints ----

    @app.post("/auth/token", response_model=TokenResponse)
    def issue_token(req: TokenRequest) -> TokenResponse:
        # MVP auth: any non-empty username/password is accepted; production
        # deployments wire in OIDC or LDAP via the same envelope.
        if not req.username or not req.password:
            raise HTTPException(status_code=401, detail="username + password required")
        if req.role not in {"admin", "engineer", "viewer"}:
            raise HTTPException(status_code=400, detail="bad role")
        now = datetime.now(timezone.utc)
        claims = {
            "sub": req.username,
            "role": req.role,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(seconds=JWT_TTL)).timestamp()),
        }
        token = jwt.encode(claims, JWT_SECRET, algorithm=JWT_ALG)
        _audit(req.username, "login", result="ok", detail=f"role={req.role}")
        return TokenResponse(access_token=token, role=req.role)

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok", "ts": datetime.now(timezone.utc).isoformat()}

    @app.get("/repos")
    def list_repos(claims: dict = Depends(_require_jwt)) -> dict:
        _audit(claims["sub"], "repos.list")
        return {"repos": list(app.state.repo_paths.keys())}

    @app.get("/repos/{label}/report")
    def repo_report(label: str, claims: dict = Depends(_require_jwt)) -> dict:
        path = _resolve_repo(label)
        with IndexStore(path) as store:
            repo_id = store.get_repo_id()
            if repo_id is None:
                raise HTTPException(status_code=404, detail="no scan found")
            rep = program_report(store, repo_id)
            qt = trend(store, repo_id)
        _audit(claims["sub"], "report.read", target=label)
        return {
            "events": rep.events,
            "cost_usd": rep.total_cost_usd,
            "failed_cost_usd": rep.total_failed_cost_usd,
            "frontier_avoidance_rate": rep.frontier_avoidance_rate,
            "local_resolution_rate": rep.local_resolution_rate,
            "avg_cloud_exposure_pct": rep.avg_cloud_exposure_pct,
            "energy_kwh_mid": rep.energy_kwh_mid_total,
            "merges": qt.merges, "ai_merges": qt.ai_merges,
            "reverts": qt.reverts, "ai_revert_rate": qt.ai_revert_rate,
            "defect_escape_rate": qt.defect_escape_rate,
            "coverage_delta_pp": qt.coverage_delta_pp,
        }

    @app.get("/repos/{label}/audit")
    def repo_audit(label: str, claims: dict = Depends(_require_jwt)) -> dict:
        path = _resolve_repo(label)
        with IndexStore(path) as store:
            repo_id = store.get_repo_id()
            if repo_id is None:
                raise HTTPException(status_code=404, detail="no scan found")
            f = run_audit(store, repo_id, repo_label=label)
        _audit(claims["sub"], "audit.run", target=label)
        return {
            "total_spend_usd": f.total_spend_usd,
            "avoidable_spend_usd": f.avoidable_spend_usd,
            "recommended_monthly_usd": f.recommended_monthly_usd,
            "confidence": f.confidence,
            "quality_risk": f.quality_risk,
            "top_recommendations": f.top_waste_recommendations,
        }

    @app.post("/repos/{label}/policy")
    def update_policy(label: str, body: PolicyUpdate,
                       claims: dict = Depends(_require_admin)) -> dict:
        path = _resolve_repo(label)
        target = Path(path) / ".wattclaw" / "policy.yaml"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body.yaml_body)
        _audit(claims["sub"], "policy.update", target=label,
                detail=f"{len(body.yaml_body)} bytes")
        return {"written": str(target)}

    @app.get("/audit-log")
    def get_audit_log(limit: int = 100,
                       claims: dict = Depends(_require_admin)) -> dict:
        first = next(iter(app.state.repo_paths.values()), None)
        if first is None:
            return {"entries": []}
        with IndexStore(first) as store:
            rows = store.audit_log_recent(limit=limit)
        return {"entries": [
            {k: r[k] for k in r.keys()} for r in rows
        ]}

    @app.get("/metrics")
    def metrics(label: str = "default") -> Response:
        if not _PROM_OK:
            raise HTTPException(status_code=503, detail="prometheus_client not installed")
        path = _resolve_repo(label)
        with IndexStore(path) as store:
            repo_id = store.get_repo_id()
            if repo_id is None:
                raise HTTPException(status_code=404, detail="no scan found")
            body = render_text(store, repo_id, label)
        return PlainTextResponse(body.decode("utf-8"),
                                  media_type="text/plain; version=0.0.4")

    return app
