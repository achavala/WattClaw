from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")
from fastapi.testclient import TestClient

from wattclaw.control_plane import create_app
from wattclaw.execution.bench import run_bench
from wattclaw.index.sqlite_store import IndexStore
from wattclaw.scanner.repo_scanner import scan_repo


def _seed(tmp_path: Path) -> Path:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "x.py").write_text("def f(): return 1\n")
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
    res = scan_repo(tmp_path)
    store = IndexStore(tmp_path)
    rid = store.upsert_repo(res["summary"])
    store.replace_files(rid, res["files"])
    store.replace_test_commands(rid, res["summary"]["test_commands"])
    run_bench(store, rid, tmp_path, "tweak x")
    store.close()
    return tmp_path


def _client(tmp_path: Path) -> TestClient:
    repo = _seed(tmp_path)
    app = create_app({"demo": str(repo)})
    return TestClient(app)


def _login(c: TestClient, role: str = "engineer") -> str:
    r = c.post("/auth/token", json={
        "username": "u", "password": "p", "role": role,
    })
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def test_healthz_no_auth(tmp_path: Path):
    c = _client(tmp_path)
    r = c.get("/healthz")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_repos_requires_auth(tmp_path: Path):
    c = _client(tmp_path)
    assert c.get("/repos").status_code == 401
    tok = _login(c)
    r = c.get("/repos", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200
    assert r.json()["repos"] == ["demo"]


def test_report_returns_real_numbers(tmp_path: Path):
    c = _client(tmp_path)
    tok = _login(c)
    r = c.get("/repos/demo/report", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["events"] >= 2
    assert body["cost_usd"] > 0


def test_audit_endpoint(tmp_path: Path):
    c = _client(tmp_path)
    tok = _login(c)
    r = c.get("/repos/demo/audit", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200
    body = r.json()
    assert "total_spend_usd" in body
    assert "avoidable_spend_usd" in body
    assert body["avoidable_spend_usd"] <= body["total_spend_usd"] + 1e-6


def test_admin_endpoints_require_admin_role(tmp_path: Path):
    c = _client(tmp_path)
    eng_tok = _login(c, role="engineer")
    # Engineer cannot read audit log
    r = c.get("/audit-log", headers={"Authorization": f"Bearer {eng_tok}"})
    assert r.status_code == 403
    # Engineer cannot push policy
    r = c.post("/repos/demo/policy",
                json={"yaml_body": "model_policy: {}\n"},
                headers={"Authorization": f"Bearer {eng_tok}"})
    assert r.status_code == 403
    # Admin can do both
    admin_tok = _login(c, role="admin")
    r = c.get("/audit-log", headers={"Authorization": f"Bearer {admin_tok}"})
    assert r.status_code == 200
    r = c.post("/repos/demo/policy",
                json={"yaml_body": "model_policy: {}\n"},
                headers={"Authorization": f"Bearer {admin_tok}"})
    assert r.status_code == 200
    assert r.json()["written"].endswith(".wattclaw/policy.yaml")


def test_unknown_repo_404(tmp_path: Path):
    c = _client(tmp_path)
    tok = _login(c)
    r = c.get("/repos/missing/report",
               headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 404


def test_audit_log_records_actions(tmp_path: Path):
    c = _client(tmp_path)
    admin = _login(c, role="admin")
    # Trigger a few actions
    c.get("/repos", headers={"Authorization": f"Bearer {admin}"})
    c.get("/repos/demo/report", headers={"Authorization": f"Bearer {admin}"})
    log = c.get("/audit-log", headers={"Authorization": f"Bearer {admin}"}).json()
    actions = {e["action"] for e in log["entries"]}
    assert "login" in actions
    assert "repos.list" in actions
    assert "report.read" in actions
