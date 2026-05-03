"""SQLite-backed local index for WattClaw."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

SCHEMA_PATH = Path(__file__).parent / "schema.sql"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class IndexStore:
    """Wraps `.wattclaw/index.sqlite` for one repo root."""

    def __init__(self, repo_root: str | Path):
        self.repo_root = str(Path(repo_root).resolve())
        self.db_dir = Path(self.repo_root) / ".wattclaw"
        self.db_dir.mkdir(exist_ok=True)
        self.db_path = self.db_dir / "index.sqlite"
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._ensure_schema()

    def _ensure_schema(self) -> None:
        sql = SCHEMA_PATH.read_text()
        self.conn.executescript(sql)
        self._migrate_events_columns()
        self.conn.commit()

    def _migrate_events_columns(self) -> None:
        """Add v0.8.0 columns onto a pre-existing events table (idempotent)."""
        cols = {row[1] for row in self.conn.execute("PRAGMA table_info(events)")}
        for name, ddl in (
            ("pr_number",         "ALTER TABLE events ADD COLUMN pr_number INTEGER"),
            ("issue_key",         "ALTER TABLE events ADD COLUMN issue_key TEXT"),
            ("intent",            "ALTER TABLE events ADD COLUMN intent TEXT"),
            ("intent_confidence", "ALTER TABLE events ADD COLUMN intent_confidence REAL"),
        ):
            if name not in cols:
                self.conn.execute(ddl)

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "IndexStore":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ---- repo ----
    def upsert_repo(self, summary: dict[str, Any]) -> int:
        cur = self.conn.execute(
            "INSERT INTO repo(root, scanned_at, summary_json) VALUES(?,?,?) "
            "ON CONFLICT(root) DO UPDATE SET scanned_at=excluded.scanned_at, "
            "summary_json=excluded.summary_json",
            (self.repo_root, _now_iso(), json.dumps(summary)),
        )
        self.conn.commit()
        row = self.conn.execute(
            "SELECT id FROM repo WHERE root=?", (self.repo_root,)
        ).fetchone()
        return int(row["id"])

    def get_repo_id(self) -> int | None:
        row = self.conn.execute(
            "SELECT id FROM repo WHERE root=?", (self.repo_root,)
        ).fetchone()
        return int(row["id"]) if row else None

    def get_summary(self) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT summary_json FROM repo WHERE root=?", (self.repo_root,)
        ).fetchone()
        if not row or not row["summary_json"]:
            return None
        return json.loads(row["summary_json"])

    # ---- files ----
    def replace_files(self, repo_id: int, rows: Iterable[dict[str, Any]]) -> None:
        self.conn.execute("DELETE FROM files WHERE repo_id=?", (repo_id,))
        self.conn.executemany(
            "INSERT INTO files(repo_id, path, language, size_bytes, loc, "
            "is_test, is_entrypoint, is_sensitive, sha1) "
            "VALUES(:repo_id,:path,:language,:size_bytes,:loc,:is_test,"
            ":is_entrypoint,:is_sensitive,:sha1)",
            [{"repo_id": repo_id, **r} for r in rows],
        )
        self.conn.commit()

    def all_files(self, repo_id: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM files WHERE repo_id=? ORDER BY path", (repo_id,)
        ).fetchall()

    # ---- dependencies ----
    def replace_dependencies(self, repo_id: int, edges: Iterable[dict[str, str]]) -> None:
        self.conn.execute("DELETE FROM dependencies WHERE repo_id=?", (repo_id,))
        self.conn.executemany(
            "INSERT INTO dependencies(repo_id, src_file, dst_file, kind) "
            "VALUES(:repo_id,:src_file,:dst_file,:kind)",
            [{"repo_id": repo_id, **e} for e in edges],
        )
        self.conn.commit()

    def all_dependencies(self, repo_id: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM dependencies WHERE repo_id=?", (repo_id,)
        ).fetchall()

    # ---- test commands ----
    def replace_test_commands(self, repo_id: int, rows: Iterable[dict[str, str]]) -> None:
        self.conn.execute("DELETE FROM test_commands WHERE repo_id=?", (repo_id,))
        self.conn.executemany(
            "INSERT INTO test_commands(repo_id, framework, command) "
            "VALUES(:repo_id,:framework,:command)",
            [{"repo_id": repo_id, **r} for r in rows],
        )
        self.conn.commit()

    def test_commands(self, repo_id: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM test_commands WHERE repo_id=?", (repo_id,)
        ).fetchall()

    # ---- ledger ----
    def record_ledger(self, entry: dict[str, Any]) -> int:
        cols = (
            "repo_id", "ts", "task", "provider", "model",
            "prompt_tokens", "completion_tokens", "cost_usd",
            "baseline_tokens", "baseline_cost_usd",
            "files_used", "files_total",
            "tests_passed", "tests_total", "success", "notes",
        )
        entry = {**entry}
        entry.setdefault("ts", _now_iso())
        placeholders = ",".join(f":{c}" for c in cols)
        cur = self.conn.execute(
            f"INSERT INTO ledger({','.join(cols)}) VALUES({placeholders})",
            {c: entry.get(c) for c in cols},
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def ledger_entries(self, repo_id: int | None = None) -> list[sqlite3.Row]:
        if repo_id is None:
            return self.conn.execute(
                "SELECT * FROM ledger ORDER BY ts DESC"
            ).fetchall()
        return self.conn.execute(
            "SELECT * FROM ledger WHERE repo_id=? ORDER BY ts DESC", (repo_id,)
        ).fetchall()

    # ---- evidence-grade tables ----
    def upsert_event(self, event: dict[str, Any]) -> None:
        cols = ("event_id", "repo_id", "commit_sha", "task", "task_hash",
                "arm", "started_at", "completed_at", "status",
                "pr_number", "issue_key", "intent", "intent_confidence")
        placeholders = ",".join(f":{c}" for c in cols)
        self.conn.execute(
            f"INSERT INTO events({','.join(cols)}) VALUES({placeholders}) "
            f"ON CONFLICT(event_id) DO UPDATE SET "
            f"completed_at=excluded.completed_at, status=excluded.status, "
            f"pr_number=COALESCE(excluded.pr_number, events.pr_number), "
            f"issue_key=COALESCE(excluded.issue_key, events.issue_key), "
            f"intent=COALESCE(excluded.intent, events.intent), "
            f"intent_confidence=COALESCE(excluded.intent_confidence, events.intent_confidence)",
            {c: event.get(c) for c in cols},
        )
        self.conn.commit()

    def attach_event_metadata(self, event_id: str, *,
                               pr_number: int | None = None,
                               issue_key: str | None = None) -> None:
        if pr_number is None and issue_key is None:
            return
        self.conn.execute(
            "UPDATE events SET "
            "pr_number=COALESCE(?, pr_number), "
            "issue_key=COALESCE(?, issue_key) "
            "WHERE event_id=?",
            (pr_number, issue_key, event_id),
        )
        self.conn.commit()

    def events_by_pr(self, repo_id: int) -> dict[int, list[sqlite3.Row]]:
        rows = self.conn.execute(
            "SELECT * FROM events WHERE repo_id=? AND pr_number IS NOT NULL "
            "ORDER BY pr_number, started_at",
            (repo_id,),
        ).fetchall()
        out: dict[int, list[sqlite3.Row]] = {}
        for r in rows:
            out.setdefault(int(r["pr_number"]), []).append(r)
        return out

    def events_by_issue(self, repo_id: int) -> dict[str, list[sqlite3.Row]]:
        rows = self.conn.execute(
            "SELECT * FROM events WHERE repo_id=? AND issue_key IS NOT NULL "
            "ORDER BY issue_key, started_at",
            (repo_id,),
        ).fetchall()
        out: dict[str, list[sqlite3.Row]] = {}
        for r in rows:
            out.setdefault(r["issue_key"], []).append(r)
        return out

    def events_in_window(self, repo_id: int,
                          start_iso: str, end_iso: str | None) -> list[sqlite3.Row]:
        if end_iso:
            return self.conn.execute(
                "SELECT * FROM events WHERE repo_id=? AND started_at>=? AND started_at<? "
                "ORDER BY started_at",
                (repo_id, start_iso, end_iso),
            ).fetchall()
        return self.conn.execute(
            "SELECT * FROM events WHERE repo_id=? AND started_at>=? ORDER BY started_at",
            (repo_id, start_iso),
        ).fetchall()

    # ---- pilots ----
    def insert_pilot(self, row: dict[str, Any]) -> int:
        cols = ("repo_id", "name", "started_at", "baseline_ended_at",
                "ended_at", "status", "notes")
        placeholders = ",".join(f":{c}" for c in cols)
        cur = self.conn.execute(
            f"INSERT INTO pilots({','.join(cols)}) VALUES({placeholders})",
            {c: row.get(c) for c in cols},
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def update_pilot(self, pilot_id: int, **fields: Any) -> None:
        if not fields:
            return
        sets = ", ".join(f"{k}=:{k}" for k in fields)
        params = {**fields, "id": pilot_id}
        self.conn.execute(f"UPDATE pilots SET {sets} WHERE id=:id", params)
        self.conn.commit()

    def latest_pilot(self, repo_id: int) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM pilots WHERE repo_id=? ORDER BY started_at DESC LIMIT 1",
            (repo_id,),
        ).fetchone()

    # ---- budget_decisions ----
    def insert_budget_decision(self, row: dict[str, Any]) -> int:
        cols = ("ts", "repo_id", "task", "estimated_cost_usd",
                "cap_usd", "decision", "approved_by", "notes")
        placeholders = ",".join(f":{c}" for c in cols)
        cur = self.conn.execute(
            f"INSERT INTO budget_decisions({','.join(cols)}) VALUES({placeholders})",
            {c: row.get(c) for c in cols},
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def budget_decisions_for(self, repo_id: int, limit: int = 100) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM budget_decisions WHERE repo_id=? "
            "ORDER BY ts DESC LIMIT ?", (repo_id, limit),
        ).fetchall()

    def get_event(self, event_id: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM events WHERE event_id=?", (event_id,)
        ).fetchone()

    def events_for_repo(self, repo_id: int, arm: str | None = None) -> list[sqlite3.Row]:
        if arm is None:
            return self.conn.execute(
                "SELECT * FROM events WHERE repo_id=? ORDER BY started_at DESC",
                (repo_id,),
            ).fetchall()
        return self.conn.execute(
            "SELECT * FROM events WHERE repo_id=? AND arm=? ORDER BY started_at DESC",
            (repo_id, arm),
        ).fetchall()

    def insert_model_call(self, call: dict[str, Any]) -> int:
        cols = ("event_id", "ts", "provider", "model", "is_local", "tier",
                "input_tokens", "cached_input_tokens", "output_tokens",
                "tool_calls", "latency_ms", "cost_usd", "retry_index",
                "success", "prompt_hash", "response_hash")
        placeholders = ",".join(f":{c}" for c in cols)
        cur = self.conn.execute(
            f"INSERT INTO model_calls({','.join(cols)}) VALUES({placeholders})",
            {c: call.get(c) for c in cols},
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def model_calls_for_event(self, event_id: str) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM model_calls WHERE event_id=? ORDER BY ts", (event_id,)
        ).fetchall()

    def upsert_context_packet(self, packet: dict[str, Any]) -> None:
        cols = ("event_id", "repo_total_files", "repo_estimated_tokens",
                "files_selected", "files_sent_to_cloud", "selected_context_tokens",
                "sensitive_files_blocked", "secrets_redacted", "cloud_exposure_pct")
        placeholders = ",".join(f":{c}" for c in cols)
        updates = ",".join(f"{c}=excluded.{c}" for c in cols if c != "event_id")
        self.conn.execute(
            f"INSERT INTO context_packets({','.join(cols)}) VALUES({placeholders}) "
            f"ON CONFLICT(event_id) DO UPDATE SET {updates}",
            {c: packet.get(c) for c in cols},
        )
        self.conn.commit()

    def get_context_packet(self, event_id: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM context_packets WHERE event_id=?", (event_id,)
        ).fetchone()

    def insert_test_run(self, row: dict[str, Any]) -> int:
        cols = ("event_id", "command", "passed", "failed", "duration_ms", "log_hash")
        placeholders = ",".join(f":{c}" for c in cols)
        cur = self.conn.execute(
            f"INSERT INTO test_runs({','.join(cols)}) VALUES({placeholders})",
            {c: row.get(c) for c in cols},
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def test_runs_for_event(self, event_id: str) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM test_runs WHERE event_id=?", (event_id,)
        ).fetchall()

    def upsert_energy_estimate(self, row: dict[str, Any]) -> None:
        cols = ("event_id", "baseline_kwh_low", "baseline_kwh_mid", "baseline_kwh_high",
                "actual_kwh_low", "actual_kwh_mid", "actual_kwh_high",
                "pue_assumption", "joules_per_input_token", "joules_per_output_token",
                "confidence", "assumptions_json")
        placeholders = ",".join(f":{c}" for c in cols)
        updates = ",".join(f"{c}=excluded.{c}" for c in cols if c != "event_id")
        self.conn.execute(
            f"INSERT INTO energy_estimates({','.join(cols)}) VALUES({placeholders}) "
            f"ON CONFLICT(event_id) DO UPDATE SET {updates}",
            {c: row.get(c) for c in cols},
        )
        self.conn.commit()

    def get_energy_estimate(self, event_id: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM energy_estimates WHERE event_id=?", (event_id,)
        ).fetchone()

    def upsert_quality(self, row: dict[str, Any]) -> None:
        cols = ("event_id", "first_pass_tests_passed", "final_tests_passed",
                "human_accepted", "rework_required", "rollback_required",
                "defect_escaped", "files_changed", "blast_radius")
        placeholders = ",".join(f":{c}" for c in cols)
        updates = ",".join(f"{c}=excluded.{c}" for c in cols if c != "event_id")
        self.conn.execute(
            f"INSERT INTO quality_records({','.join(cols)}) VALUES({placeholders}) "
            f"ON CONFLICT(event_id) DO UPDATE SET {updates}",
            {c: row.get(c) for c in cols},
        )
        self.conn.commit()

    def get_quality(self, event_id: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM quality_records WHERE event_id=?", (event_id,)
        ).fetchone()

    def upsert_evidence_packet(self, row: dict[str, Any]) -> None:
        cols = ("event_id", "packet_hash", "packet_json",
                "pricing_version", "energy_version", "generated_at")
        placeholders = ",".join(f":{c}" for c in cols)
        updates = ",".join(f"{c}=excluded.{c}" for c in cols if c != "event_id")
        self.conn.execute(
            f"INSERT INTO evidence_packets({','.join(cols)}) VALUES({placeholders}) "
            f"ON CONFLICT(event_id) DO UPDATE SET {updates}",
            {c: row.get(c) for c in cols},
        )
        self.conn.commit()

    def get_evidence_packet(self, event_id: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM evidence_packets WHERE event_id=?", (event_id,)
        ).fetchone()

    # ---- quality_history ----
    def insert_quality_history(self, row: dict[str, Any]) -> int:
        cols = ("repo_id", "ts", "kind", "commit_sha", "reverts_sha",
                "pr_number", "ai_assisted", "event_id", "coverage_pct",
                "defect_severity", "notes")
        placeholders = ",".join(f":{c}" for c in cols)
        cur = self.conn.execute(
            f"INSERT INTO quality_history({','.join(cols)}) VALUES({placeholders})",
            {c: row.get(c) for c in cols},
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def quality_history_for(self, repo_id: int,
                             kind: str | None = None) -> list[sqlite3.Row]:
        if kind is None:
            return self.conn.execute(
                "SELECT * FROM quality_history WHERE repo_id=? ORDER BY ts",
                (repo_id,),
            ).fetchall()
        return self.conn.execute(
            "SELECT * FROM quality_history WHERE repo_id=? AND kind=? ORDER BY ts",
            (repo_id, kind),
        ).fetchall()

    # ---- arch_baselines ----
    def upsert_arch_baseline(self, row: dict[str, Any]) -> int:
        cols = ("repo_id", "taken_at", "edges_json", "layers_json", "notes")
        placeholders = ",".join(f":{c}" for c in cols)
        cur = self.conn.execute(
            f"INSERT INTO arch_baselines({','.join(cols)}) VALUES({placeholders})",
            {c: row.get(c) for c in cols},
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def latest_arch_baseline(self, repo_id: int) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM arch_baselines WHERE repo_id=? "
            "ORDER BY taken_at DESC LIMIT 1",
            (repo_id,),
        ).fetchone()

    # ---- audit_log ----
    def insert_audit_log(self, row: dict[str, Any]) -> int:
        cols = ("ts", "actor", "action", "target", "result", "detail")
        placeholders = ",".join(f":{c}" for c in cols)
        cur = self.conn.execute(
            f"INSERT INTO audit_log({','.join(cols)}) VALUES({placeholders})",
            {c: row.get(c) for c in cols},
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def audit_log_recent(self, limit: int = 100) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM audit_log ORDER BY ts DESC LIMIT ?", (limit,)
        ).fetchall()
