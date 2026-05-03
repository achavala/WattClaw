"""WattClaw CLI: scan, plan, route, patch, verify, bench, report, evidence, dashboard, bill."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from .context.context_packet import build_packet
from .execution.bench import run_bench
from .execution.test_runner import run_command
from .execution.worktree_manager import create_worktree, is_git_repo
from .index.sqlite_store import IndexStore
from .routing import provider_registry as reg
from .routing.model_router import choose_model
from .scanner.dep_graph import extract_edges
from .scanner.repo_scanner import scan_repo
from .scanner.test_detector import detect_lint_commands
from .telemetry.cost_ledger import LedgerEntry, record
from .telemetry.evidence_packet import build_packet as build_evidence
from .telemetry.evidence_packet import store_packet
from .telemetry.quality_ledger import QualityRecord, blast_radius
from .telemetry.quality_ledger import record as record_quality
from .telemetry.renderer import render_html, render_markdown
from .telemetry.savings_report import compare_event_pair, program_report

app = typer.Typer(add_completion=False, help="WattClaw — local-first AI coding efficiency OS.")
console = Console()


def _resolve_repo(path: str | None) -> Path:
    return Path(path or ".").resolve()


def _load_overrides(root: Path) -> None:
    """Apply per-repo pricing overrides if present."""
    n = reg.auto_load_overrides(root)
    if n:
        console.print(f"[dim]Loaded {n} pricing override(s) from .wattclaw/pricing.toml[/dim]")


def _load_files(store: IndexStore, repo_id: int) -> tuple[dict, list[dict], list[dict]]:
    summary = store.get_summary() or {}
    files = [dict(r) for r in store.all_files(repo_id)]
    edges = [dict(r) for r in store.all_dependencies(repo_id)]
    return summary, files, edges


@app.command()
def scan(
    repo_path: str = typer.Argument(".", help="Repo root to scan"),
    ignore: list[str] = typer.Option(
        [], "--ignore", "-i",
        help="Extra directory names to skip (repeatable). Common: data logs models",
    ),
) -> None:
    """Build .wattclaw/index.sqlite for this repo (RepoDNA + dep graph + lint detection)."""
    root = _resolve_repo(repo_path)
    extra_ignore = set(ignore)
    if extra_ignore:
        console.print(f"[dim]Extra ignore dirs: {sorted(extra_ignore)}[/dim]")
    console.print(f"[bold]Scanning[/bold] {root}")
    result = scan_repo(root, ignore_dirs=extra_ignore or None)
    summary = result["summary"]
    files = result["files"]
    edges = extract_edges(root, files)
    lint_cmds = detect_lint_commands(root)

    with IndexStore(root) as store:
        repo_id = store.upsert_repo(summary)
        store.replace_files(repo_id, files)
        store.replace_test_commands(
            repo_id, list(summary["test_commands"]) + lint_cmds,
        )
        store.replace_dependencies(repo_id, edges)

    table = Table(title="RepoDNA")
    table.add_column("Field"); table.add_column("Value")
    table.add_row("Repo", summary["repo"])
    table.add_row("Files", str(summary["file_count"]))
    table.add_row("Languages", ", ".join(summary["languages"][:8]) or "—")
    table.add_row("Entrypoints", ", ".join(summary["entrypoints"][:5]) or "—")
    table.add_row("Test commands", ", ".join(t["command"] for t in summary["test_commands"]) or "—")
    table.add_row("Lint commands", ", ".join(c["command"] for c in lint_cmds) or "—")
    table.add_row("Dependency edges", str(len(edges)))
    table.add_row("Sensitive files", str(len(summary["risk_files"])))
    console.print(table)
    console.print(f"[green]Index written to[/green] {root/'.wattclaw'/'index.sqlite'}")


@app.command()
def plan(
    task: str = typer.Argument(..., help="Task description in quotes"),
    repo_path: str = typer.Option(".", "--repo", "-r"),
    max_files: int = typer.Option(8, "--max-files"),
) -> None:
    """Build the compressed context packet for a task and show what it would send."""
    root = _resolve_repo(repo_path)
    _load_overrides(root)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            console.print("[red]No index found.[/red] Run `wattclaw scan` first.")
            raise typer.Exit(1)
        summary, files, edges = _load_files(store, repo_id)

    packet = build_packet(task, summary, files, root, max_files=max_files, edges=edges)

    table = Table(title="Context packet")
    table.add_column("Field"); table.add_column("Value")
    table.add_row("Files used", f"{packet.files_used} of {packet.files_total}")
    table.add_row("Prompt tokens", f"{packet.prompt_tokens:,}")
    table.add_row("Baseline (full repo) tokens", f"{packet.baseline_tokens:,}")
    table.add_row("Compression", f"{packet.compression_ratio*100:.1f}%")
    console.print(table)

    sel = Table(title="Selected files")
    sel.add_column("Path"); sel.add_column("Score"); sel.add_column("Reasons")
    for s in packet.selected:
        sel.add_row(s["path"], f"{s['score']:.2f}", "; ".join(s["reasons"]))
    console.print(sel)


@app.command()
def route(
    task: str = typer.Argument(...),
    repo_path: str = typer.Option(".", "--repo", "-r"),
    max_files: int = typer.Option(8, "--max-files"),
    prefer_local: bool = typer.Option(True, "--prefer-local/--no-prefer-local"),
) -> None:
    """Show the routing decision (model + cost estimate) for a task."""
    root = _resolve_repo(repo_path)
    _load_overrides(root)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            console.print("[red]No index found.[/red] Run `wattclaw scan` first.")
            raise typer.Exit(1)
        summary, files, edges = _load_files(store, repo_id)

    packet = build_packet(task, summary, files, root, max_files=max_files, edges=edges)
    decision = choose_model(
        task, packet.prompt_tokens,
        files_used=packet.files_used,
        prefer_local=prefer_local,
    )
    info = reg.get(decision.model_key)

    table = Table(title="Routing decision")
    table.add_column("Field"); table.add_column("Value")
    table.add_row("Model", decision.model_key)
    table.add_row("Tier", info.tier)
    table.add_row("Reason", decision.reason)
    table.add_row("Prompt tokens", f"{packet.prompt_tokens:,}")
    table.add_row("Est. completion tokens", f"{decision.estimated_completion_tokens:,}")
    table.add_row("Est. cost", f"${decision.estimated_cost_usd:.4f}")
    console.print(table)


@app.command()
def patch(
    task: str = typer.Argument(...),
    repo_path: str = typer.Option(".", "--repo", "-r"),
    max_files: int = typer.Option(8, "--max-files"),
    branch: str = typer.Option("wattclaw-task", "--branch"),
    dry_run: bool = typer.Option(True, "--dry-run/--apply",
        help="Default is dry-run — set --apply to actually call the model"),
    max_attempts: int = typer.Option(3, "--max-attempts",
        help="Local→cloud escalation budget"),
) -> None:
    """Generate a patch. --dry-run prints routing; --apply calls the provider and runs tests."""
    root = _resolve_repo(repo_path)
    _load_overrides(root)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            console.print("[red]No index found.[/red] Run `wattclaw scan` first.")
            raise typer.Exit(1)
        summary, files, edges = _load_files(store, repo_id)

    packet = build_packet(task, summary, files, root, max_files=max_files, edges=edges)
    decision = choose_model(
        task, packet.prompt_tokens, files_used=packet.files_used,
    )
    console.print(f"[bold]Selected model:[/bold] {decision.model_key} — {decision.reason}")
    console.print(f"[bold]Est. cost:[/bold] ${decision.estimated_cost_usd:.4f}")

    if dry_run:
        console.print("[yellow]Dry-run.[/yellow] Re-run with --apply to call the model.")
        with IndexStore(root) as store:
            entry = LedgerEntry(
                repo_id=repo_id,
                task=task,
                provider=reg.get(decision.model_key).provider,
                model=reg.get(decision.model_key).model,
                prompt_tokens=packet.prompt_tokens,
                completion_tokens=0,
                baseline_tokens=packet.baseline_tokens,
                files_used=packet.files_used,
                files_total=packet.files_total,
                success=False,
                notes="dry-run",
            )
            record(store, entry)
        return

    if not is_git_repo(root):
        console.print("[red]Not a git repo — cannot create worktree.[/red]")
        raise typer.Exit(1)

    # Late-bind the agent so import errors only hit users who --apply.
    from .execution import agent
    from .telemetry import event_logger, exposure_ledger

    wt = create_worktree(root, branch)
    console.print(f"[green]Worktree[/green] at {wt.path} on branch [bold]{wt.branch}[/bold]")

    with IndexStore(root) as store:
        evt = event_logger.start_event(store, repo_id, task, arm="wattclaw")
        console.print(f"[bold]event_id[/bold]: {evt.event_id}")

        test_cmds = [c["command"] for c in store.test_commands(repo_id)
                     if "lint" not in c["command"] and "tsc" not in c["command"]]
        attempts = agent.run_with_escalation(
            store, evt, packet, wt, test_cmds,
            starting_model_key=decision.model_key,
            max_attempts=max_attempts,
        )
        success = bool(attempts) and attempts[-1].tests_passed
        event_logger.complete_event(store, evt, status="success" if success else "failed")

        # Record exposure for this real run.
        sensitive_blocked = sum(1 for f in files if f.get("is_sensitive"))
        secrets_redacted = 0
        for sel in packet.selected:
            from .scanner.redactor import redact
            _, n = redact(sel["text"])
            secrets_redacted += n
        exposure_ledger.record(store, exposure_ledger.ExposureRecord(
            event_id=evt.event_id,
            repo_total_files=len(files),
            repo_estimated_tokens=packet.baseline_tokens,
            files_selected=packet.files_used,
            files_sent_to_cloud=packet.files_used,
            selected_context_tokens=packet.prompt_tokens,
            sensitive_files_blocked=sensitive_blocked,
            secrets_redacted=secrets_redacted,
        ))
        store_packet(store, evt.event_id)

    table = Table(title="Patch attempts")
    table.add_column("#"); table.add_column("Model"); table.add_column("Diff applied")
    table.add_column("Tests passed"); table.add_column("$"); table.add_column("Latency")
    for i, a in enumerate(attempts):
        table.add_row(
            str(i),
            a.model_key,
            "yes" if a.diff_applied else "no",
            "yes" if a.tests_passed else "no",
            f"${a.cost_usd:.4f}",
            f"{a.elapsed_ms} ms",
        )
    console.print(table)
    console.print(f"[bold]final:[/bold] {'success' if success else 'failed'} — event_id {evt.event_id}")


@app.command()
def verify(
    repo_path: str = typer.Option(".", "--repo", "-r"),
    only: str = typer.Option("", "--only", help="Substring filter for which commands to run"),
    event_id: str = typer.Option("", "--event-id",
        help="If supplied, write quality_records for this event"),
) -> None:
    """Run the repo's detected test/lint commands and (optionally) update quality_records."""
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            console.print("[red]No index found.[/red] Run `wattclaw scan` first.")
            raise typer.Exit(1)
        cmds = [dict(r) for r in store.test_commands(repo_id)]

    if not cmds:
        console.print("[yellow]No test/lint commands detected.[/yellow]")
        return

    table = Table(title="Verification")
    table.add_column("Command"); table.add_column("Result"); table.add_column("Tests")
    all_passed = True
    total_passed = total_run = 0
    for c in cmds:
        if only and only not in c["command"]:
            continue
        res = run_command(c["command"], cwd=root)
        result_str = "[green]ok[/green]" if res.success else "[red]fail[/red]"
        all_passed = all_passed and res.success
        if res.tests_passed is not None:
            total_passed += res.tests_passed
            total_run += res.tests_total or 0
        tests_str = (
            f"{res.tests_passed}/{res.tests_total}"
            if res.tests_total is not None else "—"
        )
        table.add_row(c["command"], result_str, tests_str)
    console.print(table)

    if event_id:
        with IndexStore(root) as store:
            # files_changed via git diff vs HEAD~1 if possible
            try:
                changed = subprocess.check_output(
                    ["git", "diff", "--name-only", "HEAD~1"], cwd=root, text=True,
                ).strip().splitlines()
            except (subprocess.CalledProcessError, FileNotFoundError):
                changed = []
            br = blast_radius(changed)
            record_quality(store, QualityRecord(
                event_id=event_id,
                final_tests_passed=all_passed,
                files_changed=len(changed),
                blast_radius=br,
            ))
            console.print(f"[green]Recorded quality_records[/green] for {event_id}: "
                          f"{len(changed)} files changed, blast_radius={br}")


@app.command()
def bench(
    task: str = typer.Argument(...),
    repo_path: str = typer.Option(".", "--repo", "-r"),
    max_files: int = typer.Option(8, "--max-files"),
) -> None:
    """A/B benchmark: simulate a baseline raw-agent run vs. a WattClaw run for `task`."""
    root = _resolve_repo(repo_path)
    _load_overrides(root)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            console.print("[red]No index found.[/red] Run `wattclaw scan` first.")
            raise typer.Exit(1)
        result = run_bench(store, repo_id, root, task, max_files=max_files)

        comp = compare_event_pair(store, result.baseline_event_id, result.wattclaw_event_id)

    table = Table(title="AI Coding Power Bill (one event)")
    table.add_column("KPI"); table.add_column("Baseline", justify="right")
    table.add_column("WattClaw", justify="right"); table.add_column("Saved %", justify="right")
    table.add_column("Proof")
    for r in comp["rows"]:
        b = r["baseline"]; w = r["wattclaw"]
        b_str = f"{b:,.4f}" if isinstance(b, float) else f"{b:,}"
        w_str = f"{w:,.4f}" if isinstance(w, float) else f"{w:,}"
        table.add_row(r["kpi"], b_str, w_str, f"{r['savings_pct']:.1f}%", r["proof"])
    console.print(table)
    band = comp["energy_band_pct"]
    console.print(
        f"[dim]Estimated remote-energy reduction band: "
        f"{band['low']:.1f}% – {band['high']:.1f}%[/dim]"
    )
    console.print(
        f"[dim]baseline event {result.baseline_event_id} / wattclaw event {result.wattclaw_event_id}[/dim]"
    )


@app.command()
def report(
    repo_path: str = typer.Option(".", "--repo", "-r"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Program-level KPI report aggregated across all recorded events."""
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            console.print("[red]No index found.[/red] Run `wattclaw scan` first.")
            raise typer.Exit(1)
        rep = program_report(store, repo_id)

    if json_output:
        console.print_json(json.dumps({
            "events": rep.events,
            "baseline_events": rep.baseline_events,
            "wattclaw_events": rep.wattclaw_events,
            "input_tokens": rep.total_input_tokens,
            "output_tokens": rep.total_output_tokens,
            "cost_usd": rep.total_cost_usd,
            "failed_cost_usd": rep.total_failed_cost_usd,
            "frontier_calls": rep.frontier_calls,
            "local_calls": rep.local_calls,
            "cloud_calls": rep.cloud_calls,
            "frontier_avoidance_rate": rep.frontier_avoidance_rate,
            "local_resolution_rate": rep.local_resolution_rate,
            "avg_cloud_exposure_pct": rep.avg_cloud_exposure_pct,
            "energy_kwh_mid_total": rep.energy_kwh_mid_total,
        }))
        return

    table = Table(title="WattClaw program report")
    table.add_column("KPI"); table.add_column("Value", justify="right")
    table.add_row("Events recorded", f"{rep.events} ({rep.baseline_events} baseline / {rep.wattclaw_events} wattclaw)")
    table.add_row("Input tokens", f"{rep.total_input_tokens:,}")
    table.add_row("Output tokens", f"{rep.total_output_tokens:,}")
    table.add_row("AI spend", f"${rep.total_cost_usd:.4f}")
    table.add_row("Failed-attempt spend", f"${rep.total_failed_cost_usd:.4f}")
    table.add_row("Frontier avoidance rate", f"{rep.frontier_avoidance_rate*100:.1f}%")
    table.add_row("Local resolution rate", f"{rep.local_resolution_rate*100:.1f}%")
    table.add_row("Avg. cloud repo exposure", f"{rep.avg_cloud_exposure_pct:.2f}%")
    table.add_row("Estimated remote energy (kWh, mid)", f"{rep.energy_kwh_mid_total:.4f}")
    console.print(table)


@app.command()
def evidence(
    event_id: str = typer.Argument(..., help="Event ID (printed by `bench`/`patch`)"),
    repo_path: str = typer.Option(".", "--repo", "-r"),
    out: str = typer.Option("", "--out", help="Write packet to this file"),
    fmt: str = typer.Option("json", "--format", "-f",
        help="json | markdown | html"),
) -> None:
    """Emit a tamper-evident evidence packet for one event."""
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        pkt = build_evidence(store, event_id)
    console.print(f"[bold]event_id[/bold]: {event_id}")
    console.print(f"[bold]packet_hash[/bold]: {pkt['packet_hash']}")

    if fmt == "json":
        rendered = pkt["canonical_json"]
    elif fmt in ("md", "markdown"):
        rendered = render_markdown(pkt)
    elif fmt == "html":
        rendered = render_html(pkt)
    else:
        console.print(f"[red]Unknown format:[/red] {fmt}. Use json|markdown|html.")
        raise typer.Exit(2)

    if out:
        Path(out).write_text(rendered)
        console.print(f"[green]Wrote {fmt} packet to[/green] {out}")
    elif fmt == "json":
        console.print_json(rendered)
    else:
        console.print(rendered)


@app.command()
def init(
    repo_path: str = typer.Argument(".", help="Repo to initialize"),
    cursor: bool = typer.Option(True, "--cursor/--no-cursor",
        help="Generate Cursor .cursorignore + rule files"),
) -> None:
    """Initialize a repo with WattClaw + Cursor rules (.cursorignore + .cursor/rules/*)."""
    from .finops.cursor_rules import write_cursor_rules
    root = _resolve_repo(repo_path)
    if cursor:
        written = write_cursor_rules(root)
        for p in written:
            console.print(f"[green]wrote[/green] {p.relative_to(root)}")
    console.print(f"[bold]Initialized[/bold] {root}")


@app.command("import-billing")
def import_billing(
    file: str = typer.Argument(..., help="Cursor CSV or Claude Code JSONL"),
    repo_path: str = typer.Option(".", "--repo", "-r"),
) -> None:
    """Import a Cursor billing CSV or Claude Code session JSONL into the local store."""
    from .finops.billing_importer import import_file
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id() or store.upsert_repo({"repo": root.name})
        result = import_file(store, repo_id, file)

    table = Table(title=f"Imported {file} ({result.source})")
    table.add_column("Field"); table.add_column("Value", justify="right")
    table.add_row("Rows ingested", str(result.rows))
    table.add_row("Total cost", f"${result.cost_total:.2f}")
    table.add_row("Event ID", result.event_id or "—")
    console.print(table)
    if result.by_model:
        bm = Table(title="Cost by model")
        bm.add_column("Model"); bm.add_column("USD", justify="right")
        for m, c in sorted(result.by_model.items(), key=lambda x: -x[1]):
            bm.add_row(m, f"${c:.4f}")
        console.print(bm)


@app.command("classify")
def classify_cmd(
    task: str = typer.Argument(..., help="Free-text task description"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Layer-3 intent classifier: route a task description to a model tier."""
    from .finops.intent_classifier import classify
    r = classify(task)
    if json_output:
        console.print_json(json.dumps({
            "intent": r.intent.value, "confidence": r.confidence,
            "matched": r.matched_pattern,
            "recommended_tier": r.recommended_tier,
            "max_input_tokens": r.max_input_tokens,
            "tools": list(r.suggested_tools),
            "notes": r.notes,
        }))
        return
    table = Table(title=f"Intent → {r.intent.value}")
    table.add_column("Field"); table.add_column("Value")
    table.add_row("Confidence", f"{r.confidence:.2f}")
    table.add_row("Matched pattern", r.matched_pattern or "—")
    table.add_row("Recommended tier", r.recommended_tier)
    table.add_row("Max input tokens", f"{r.max_input_tokens:,}")
    table.add_row("Suggested tools", ", ".join(r.suggested_tools) or "—")
    table.add_row("Notes", r.notes)
    console.print(table)


@app.command("budget")
def budget_cmd(
    task: str = typer.Argument(...),
    repo_path: str = typer.Option(".", "--repo", "-r"),
    soft: float = typer.Option(1.00, "--soft"),
    hard: float = typer.Option(10.00, "--hard"),
    block: float = typer.Option(100.00, "--block"),
    auto_approve: bool = typer.Option(False, "--auto-approve"),
    approved_by: str = typer.Option("", "--approved-by",
        help="If set, the decision is recorded as approved"),
    max_files: int = typer.Option(8, "--max-files"),
) -> None:
    """Estimate task cost + apply soft/hard/block caps; record the decision."""
    from .context.context_packet import build_packet
    from .finops.budget_guard import estimate_cost, evaluate, record
    from .routing.model_router import choose_model
    root = _resolve_repo(repo_path)
    _load_overrides(root)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            console.print("[red]No index found.[/red]"); raise typer.Exit(1)
        summary, files, edges = _load_files(store, repo_id)
        packet = build_packet(task, summary, files, root,
                                max_files=max_files, edges=edges)
        decision = choose_model(task, packet.prompt_tokens,
                                  files_used=packet.files_used)
        cost = estimate_cost(decision.model_key, packet.prompt_tokens)
        bd = evaluate(cost, soft_cap_usd=soft, hard_cap_usd=hard,
                       block_cap_usd=block,
                       auto_approve=auto_approve or bool(approved_by))
        record(store, repo_id, task, bd, approved_by=(approved_by or None))

    color = {"allow": "green", "warn": "yellow",
             "require_approval": "yellow", "block": "red"}.get(bd.decision.value, "white")
    table = Table(title=f"Budget decision → [{color}]{bd.decision.value}[/{color}]")
    table.add_column("Field"); table.add_column("Value")
    table.add_row("Task", task)
    table.add_row("Routed model", decision.model_key)
    table.add_row("Estimated cost", f"${bd.estimated_cost_usd:.4f}")
    table.add_row("Cap that triggered", f"${bd.cap_usd:.2f}")
    table.add_row("Rationale", bd.rationale)
    console.print(table)
    if bd.decision.value == "block":
        raise typer.Exit(2)


@app.command("link-pr")
def link_pr_cmd(
    event_id: str = typer.Argument(...),
    pr: int = typer.Argument(...),
    repo_path: str = typer.Option(".", "--repo", "-r"),
) -> None:
    """Tag an event with a PR number for cost-per-PR attribution."""
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        store.attach_event_metadata(event_id, pr_number=pr)
    console.print(f"[green]linked[/green] {event_id} → PR #{pr}")


@app.command("link-issue")
def link_issue_cmd(
    event_id: str = typer.Argument(...),
    issue: str = typer.Argument(...),
    repo_path: str = typer.Option(".", "--repo", "-r"),
) -> None:
    """Tag an event with a Jira/GitHub issue key for cost-per-issue attribution."""
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        store.attach_event_metadata(event_id, issue_key=issue)
    console.print(f"[green]linked[/green] {event_id} → issue {issue}")


@app.command("cost-per-pr")
def cost_per_pr_cmd(
    repo_path: str = typer.Option(".", "--repo", "-r"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Show AI cost per PR (tagged via `wattclaw link-pr`)."""
    from .finops.cost_attribution import cost_per_accepted_pr, cost_per_pr
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            console.print("[red]No index found.[/red]"); raise typer.Exit(1)
        groups = cost_per_pr(store, repo_id)
    if json_output:
        console.print_json(json.dumps([{
            "pr": g.key, "events": g.events,
            "input_tokens": g.input_tokens, "output_tokens": g.output_tokens,
            "cost_usd": g.cost_usd, "failed_cost_usd": g.failed_cost_usd,
            "accepted": g.accepted,
        } for g in groups]))
        return
    table = Table(title="AI cost per PR")
    table.add_column("PR"); table.add_column("Events", justify="right")
    table.add_column("Input tok", justify="right")
    table.add_column("Output tok", justify="right")
    table.add_column("Cost USD", justify="right")
    table.add_column("Accepted", justify="center")
    for g in groups:
        table.add_row(g.key, str(g.events), f"{g.input_tokens:,}",
                      f"{g.output_tokens:,}", f"${g.cost_usd:.4f}",
                      "✓" if g.accepted else "—")
    console.print(table)
    n, total, per = cost_per_accepted_pr(groups)
    if n:
        console.print(f"[bold]Cost per accepted PR:[/bold] "
                      f"${per:.4f}  ({n} accepted, ${total:.2f} total)")


@app.command("cost-per-issue")
def cost_per_issue_cmd(
    repo_path: str = typer.Option(".", "--repo", "-r"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Show AI cost per Jira/GitHub issue (tagged via `wattclaw link-issue`)."""
    from .finops.cost_attribution import cost_per_issue
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            console.print("[red]No index found.[/red]"); raise typer.Exit(1)
        groups = cost_per_issue(store, repo_id)
    if json_output:
        console.print_json(json.dumps([{
            "issue": g.key, "events": g.events,
            "cost_usd": g.cost_usd, "accepted": g.accepted,
        } for g in groups]))
        return
    table = Table(title="AI cost per issue")
    table.add_column("Issue"); table.add_column("Events", justify="right")
    table.add_column("Cost USD", justify="right")
    table.add_column("Accepted", justify="center")
    for g in groups:
        table.add_row(g.key, str(g.events), f"${g.cost_usd:.4f}",
                      "✓" if g.accepted else "—")
    console.print(table)


pilot_app = typer.Typer(help="4-week customer pilot harness (baseline → optimize → report)")
app.add_typer(pilot_app, name="pilot")


@pilot_app.command("init")
def pilot_init_cmd(
    name: str = typer.Argument(..., help="Pilot name (free text)"),
    repo_path: str = typer.Option(".", "--repo", "-r"),
) -> None:
    """Mark the start of a pilot — events recorded after this go in the baseline window."""
    from .finops.pilot import init_pilot
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id() or store.upsert_repo({"repo": root.name})
        pid = init_pilot(store, repo_id, name)
    console.print(f"[green]Started pilot[/green] '{name}' (id={pid})  — baseline phase open")


@pilot_app.command("optimize")
def pilot_optimize_cmd(
    repo_path: str = typer.Option(".", "--repo", "-r"),
) -> None:
    """Close the baseline window; events from now on go in the optimized window."""
    from .finops.pilot import begin_optimize
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            console.print("[red]No index found.[/red]"); raise typer.Exit(1)
        try:
            p = begin_optimize(store, repo_id)
        except RuntimeError as e:
            console.print(f"[red]{e}[/red]"); raise typer.Exit(1)
    console.print(f"[green]Baseline closed[/green] for pilot '{p['name']}'  — optimized phase open")


@pilot_app.command("report")
def pilot_report_cmd(
    repo_path: str = typer.Option(".", "--repo", "-r"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Close the pilot and emit the before/after executive report."""
    from .finops.pilot import finalize
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            console.print("[red]No index found.[/red]"); raise typer.Exit(1)
        try:
            r = finalize(store, repo_id)
        except RuntimeError as e:
            console.print(f"[red]{e}[/red]"); raise typer.Exit(1)
    if json_output:
        console.print_json(json.dumps(r.to_dict())); return
    table = Table(title=f"Pilot report — {r.pilot_name}")
    table.add_column("Phase"); table.add_column("Events", justify="right")
    table.add_column("Input tok", justify="right")
    table.add_column("Cost USD", justify="right")
    table.add_column("Frontier calls", justify="right")
    for label, p in (("baseline", r.baseline), ("optimized", r.optimized)):
        table.add_row(label, str(p.events), f"{p.input_tokens:,}",
                      f"${p.cost_usd:.4f}", str(p.frontier_calls))
    console.print(table)
    console.print(f"[bold cyan]Cost reduction:[/bold cyan] {r.cost_reduction_pct:.1f}%   "
                  f"[bold cyan]Token reduction:[/bold cyan] {r.token_reduction_pct:.1f}%")
    console.print(f"[dim]{r.quality_proof}[/dim]")


@app.command("track-merge")
def track_merge_cmd(
    commit_sha: str = typer.Argument(...),
    repo_path: str = typer.Option(".", "--repo", "-r"),
    pr: int = typer.Option(0, "--pr"),
    event_id: str = typer.Option("", "--event-id"),
) -> None:
    """Record a merged commit (tag --event-id <id> for AI-assisted)."""
    from .finops.quality_history import record_merge
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id() or store.upsert_repo({"repo": root.name})
        record_merge(store, repo_id, commit_sha,
                      pr_number=(pr or None), event_id=(event_id or None))
    console.print(f"[green]Recorded merge[/green] {commit_sha[:12]}"
                  f"{' (AI-assisted)' if event_id else ''}")


@app.command("track-revert")
def track_revert_cmd(
    commit_sha: str = typer.Argument(...),
    repo_path: str = typer.Option(".", "--repo", "-r"),
) -> None:
    """Record a revert commit (auto-resolves the original SHA from `git log`)."""
    from .finops.quality_history import record_revert
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id() or store.upsert_repo({"repo": root.name})
        record_revert(store, repo_id, root, commit_sha)
    console.print(f"[yellow]Recorded revert[/yellow] {commit_sha[:12]}")


@app.command("track-defect")
def track_defect_cmd(
    severity: str = typer.Argument("medium"),
    commit_sha: str = typer.Option("", "--commit"),
    notes: str = typer.Option("", "--notes"),
    repo_path: str = typer.Option(".", "--repo", "-r"),
) -> None:
    """Record a post-merge defect (low|medium|high)."""
    from .finops.quality_history import record_defect
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id() or store.upsert_repo({"repo": root.name})
        record_defect(store, repo_id, severity=severity,
                       commit_sha=(commit_sha or None), notes=notes)
    console.print(f"[red]Recorded defect[/red] severity={severity}")


@app.command("track-coverage")
def track_coverage_cmd(
    pct: float = typer.Argument(...),
    commit_sha: str = typer.Option("", "--commit"),
    repo_path: str = typer.Option(".", "--repo", "-r"),
) -> None:
    """Record a coverage measurement at this point in time."""
    from .finops.quality_history import record_coverage
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id() or store.upsert_repo({"repo": root.name})
        record_coverage(store, repo_id, pct, commit_sha=(commit_sha or None))
    console.print(f"[cyan]Recorded coverage[/cyan] {pct:.1f}%")


@app.command("track-install-hook")
def track_install_hook_cmd(
    repo_path: str = typer.Option(".", "--repo", "-r"),
) -> None:
    """Install `.git/hooks/post-commit` to auto-record reverts."""
    from .finops.quality_history import install_git_hook
    root = _resolve_repo(repo_path)
    try:
        target = install_git_hook(root)
    except FileNotFoundError as e:
        console.print(f"[red]{e}[/red]"); raise typer.Exit(1)
    console.print(f"[green]Installed[/green] {target}")


@app.command("quality-trend")
def quality_trend_cmd(
    repo_path: str = typer.Option(".", "--repo", "-r"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Show post-merge trend (revert rate, defect escape rate, coverage delta)."""
    from .finops.quality_history import trend
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            console.print("[red]No index found.[/red]"); raise typer.Exit(1)
        t = trend(store, repo_id)
    if json_output:
        console.print_json(json.dumps({
            "merges": t.merges, "ai_merges": t.ai_merges,
            "reverts": t.reverts, "ai_reverts": t.ai_reverts,
            "revert_rate": t.revert_rate, "ai_revert_rate": t.ai_revert_rate,
            "defects": t.defects, "defect_escape_rate": t.defect_escape_rate,
            "coverage_delta_pp": t.coverage_delta_pp,
        }))
        return
    table = Table(title="Quality trend (post-merge)")
    table.add_column("Metric"); table.add_column("Value", justify="right")
    table.add_row("Merges", f"{t.merges} ({t.ai_merges} AI-assisted)")
    table.add_row("Reverts", f"{t.reverts} ({t.ai_reverts} of AI-assisted)")
    table.add_row("Revert rate (overall)", f"{t.revert_rate*100:.2f}%")
    table.add_row("Revert rate (AI-assisted only)", f"{t.ai_revert_rate*100:.2f}%")
    table.add_row("Defect escape rate", f"{t.defect_escape_rate*100:.2f}%")
    table.add_row("Defects (low/medium/high)",
                  f"{t.defects['low']}/{t.defects['medium']}/{t.defects['high']}")
    if t.coverage_delta_pp is not None:
        sign = "+" if t.coverage_delta_pp >= 0 else ""
        table.add_row("Coverage delta", f"{sign}{t.coverage_delta_pp:.2f} pp "
                      f"({t.coverage_first:.1f}% → {t.coverage_latest:.1f}%)")
    console.print(table)


@app.command("arch-baseline")
def arch_baseline_cmd(
    repo_path: str = typer.Option(".", "--repo", "-r"),
) -> None:
    """Snapshot current dep_graph as the architecture baseline."""
    from .scanner.arch_drift import save_baseline
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            console.print("[red]No index found.[/red]"); raise typer.Exit(1)
        edges = [dict(r) for r in store.all_dependencies(repo_id)]
        layers_path = root / ".wattclaw" / "layers.toml"
        bid = save_baseline(store, repo_id, edges,
                              layers_path if layers_path.exists() else None)
    console.print(f"[green]Saved baseline[/green] (id={bid}, {len(edges)} edges)")


@app.command("arch-drift")
def arch_drift_cmd(
    repo_path: str = typer.Option(".", "--repo", "-r"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Compute drift score from baseline + flag layer-violation edges."""
    from .scanner.arch_drift import LayerConfig, compute_drift
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            console.print("[red]No index found.[/red]"); raise typer.Exit(1)
        edges = [dict(r) for r in store.all_dependencies(repo_id)]
        layers = LayerConfig.from_file(root / ".wattclaw" / "layers.toml")
        d = compute_drift(store, repo_id, edges, layers)
    if json_output:
        console.print_json(json.dumps(d.to_dict())); return
    if d.baseline_taken_at is None:
        console.print("[yellow]No baseline saved yet.[/yellow] Run `wattclaw arch-baseline` first.")
        raise typer.Exit(1)
    table = Table(title="Architecture drift")
    table.add_column("Metric"); table.add_column("Value", justify="right")
    table.add_row("Baseline taken", d.baseline_taken_at)
    table.add_row("Baseline edges", str(d.baseline_edge_count))
    table.add_row("Current edges", str(d.current_edge_count))
    table.add_row("Edges added", str(len(d.added_edges)))
    table.add_row("Edges removed", str(len(d.removed_edges)))
    table.add_row("Layer violations", str(len(d.layer_violations)))
    table.add_row("Drift score (0..1)", f"{d.drift_score:.4f}")
    console.print(table)
    if d.layer_violations:
        v = Table(title="Layer violations")
        v.add_column("src"); v.add_column("→"); v.add_column("dst"); v.add_column("forbidden")
        for entry in d.layer_violations[:30]:
            v.add_row(entry["src"], "→", entry["dst"],
                      f"{entry['src_layer']} → {entry['dst_layer']}")
        console.print(v)


@app.command("metrics-server")
def metrics_server_cmd(
    repo_path: str = typer.Option(".", "--repo", "-r"),
    label: str = typer.Option("default", "--label"),
    port: int = typer.Option(9090, "--port"),
) -> None:
    """Serve Prometheus metrics on /metrics (blocks until Ctrl-C)."""
    from .observability import serve_metrics
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            console.print("[red]No index found.[/red]"); raise typer.Exit(1)
    console.print(f"[green]Prometheus metrics on[/green] http://0.0.0.0:{port}/metrics")
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        serve_metrics(store, repo_id, label, port=port)


@app.command("web-api")
def web_api_cmd(
    repo_path: str = typer.Option(".", "--repo", "-r"),
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8090, "--port"),
    devs: int = typer.Option(100, "--devs"),
    tasks_per_day: int = typer.Option(8, "--tasks-per-day"),
    workdays: int = typer.Option(22, "--workdays"),
) -> None:
    """Start the FastAPI backend the Next.js GUI talks to (`web/` app)."""
    try:
        from .web_api import create_app
    except RuntimeError as e:
        console.print(f"[red]{e}[/red]"); raise typer.Exit(2)
    from .proof_pack import SavingsAssumptions
    import uvicorn
    root = _resolve_repo(repo_path)
    api = create_app(root, SavingsAssumptions(
        tasks_per_dev_per_day=tasks_per_day,
        developers=devs,
        workdays_per_month=workdays,
    ))
    console.print(f"[green]WattClaw web API[/green] on http://{host}:{port}  "
                  f"(repo: {root})")
    console.print(f"[dim]Next.js dev server: cd web && npm run dev[/dim]")
    uvicorn.run(api, host=host, port=port, log_level="warning")


@app.command("serve")
def serve_cmd(
    repos: list[str] = typer.Option([], "--repo", "-r",
        help="`label=path` per --repo (repeatable)"),
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8080, "--port"),
) -> None:
    """Start the WattClaw enterprise control plane (FastAPI + JWT + audit log)."""
    if not repos:
        console.print("[red]Pass at least one --repo label=path[/red]"); raise typer.Exit(2)
    repo_map: dict[str, str] = {}
    for entry in repos:
        if "=" not in entry:
            console.print(f"[red]Bad --repo {entry!r}; expected label=path[/red]"); raise typer.Exit(2)
        label, path = entry.split("=", 1)
        repo_map[label.strip()] = path.strip()
    try:
        from .control_plane import create_app
    except RuntimeError as e:
        console.print(f"[red]{e}[/red]"); raise typer.Exit(2)
    import uvicorn
    app_inst = create_app(repo_map)
    console.print(f"[green]WattClaw control plane[/green] on http://{host}:{port}  "
                  f"(repos: {list(repo_map.keys())})")
    uvicorn.run(app_inst, host=host, port=port, log_level="warning")


@app.command("audit")
def audit_cmd(
    repo_path: str = typer.Option(".", "--repo", "-r"),
    out: str = typer.Option("./ai-coding-audit", "--out", "-o"),
    label: str = typer.Option("", "--label", "-L"),
    period: str = typer.Option("current", "--period"),
    devs: int = typer.Option(100, "--devs"),
    tasks_per_day: int = typer.Option(8, "--tasks-per-day"),
    workdays: int = typer.Option(22, "--workdays"),
) -> None:
    """Generate the AI Coding Bill Audit (the lead-magnet PDF + Markdown report)."""
    from .finops.audit_report import write_audit
    from .proof_pack import SavingsAssumptions
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            console.print("[red]No index found.[/red] Run `wattclaw scan` first.")
            raise typer.Exit(1)
        result = write_audit(
            store, repo_id, out,
            repo_label=label or root.name,
            period_label=period,
            assumptions=SavingsAssumptions(
                tasks_per_dev_per_day=tasks_per_day,
                developers=devs,
                workdays_per_month=workdays,
            ),
        )
    f = result["findings"]
    console.print(f"[green]Markdown:[/green] {result['markdown_path']}")
    if result["pdf_path"]:
        console.print(f"[green]PDF:[/green]      {result['pdf_path']}")
    table = Table(title="Audit headline")
    table.add_column("Field"); table.add_column("Value", justify="right")
    table.add_row("Total spend", f"${f['total_spend_usd']:.2f}")
    table.add_row("Avoidable spend", f"${f['avoidable_spend_usd']:.2f}")
    table.add_row("Recommended monthly", f"${f['recommended_monthly_usd']:.2f}")
    table.add_row("Confidence", f["confidence"])
    table.add_row("Quality risk if acted on", f["quality_risk"])
    table.add_row("Annual savings (extrapolated)",
                  f"${f['monthly_extrapolation']['annual_savings_usd']:,.2f}")
    console.print(table)


@app.command("quality")
def quality_cmd(
    repo_path: str = typer.Option(".", "--repo", "-r"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Run all detected quality gates (tests/lint/types/security) and report."""
    from .finops.quality_guardian import run_quality_gates
    root = _resolve_repo(repo_path)
    report = run_quality_gates(root)
    if json_output:
        console.print_json(json.dumps(report.to_dict()))
        return
    table = Table(title=f"Quality gates — overall: {report.overall_status}")
    table.add_column("Gate"); table.add_column("Command")
    table.add_column("Status"); table.add_column("Duration", justify="right")
    table.add_column("Summary")
    for g in report.gates:
        color = {"pass": "green", "fail": "red", "not_installed": "yellow",
                 "not_run": "dim"}.get(g.status, "white")
        table.add_row(g.name, g.command,
                      f"[{color}]{g.status}[/{color}]",
                      f"{g.duration_ms} ms" if g.duration_ms else "—",
                      g.summary or "")
    console.print(table)
    if report.overall_status == "fail":
        raise typer.Exit(1)


@app.command("repo-graph")
def repo_graph_cmd(
    repo_path: str = typer.Option(".", "--repo", "-r"),
    no_ownership: bool = typer.Option(False, "--no-ownership",
        help="Skip git-log ownership scan (faster, but no top-author map)"),
    out: str = typer.Option("", "--out", help="Write graph as JSON to this path"),
) -> None:
    """Build the Layer-2 Repo Context Graph (ownership + tests + risk)."""
    from .scanner.repo_graph import build_repo_graph
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            console.print("[red]No index found.[/red] Run `wattclaw scan` first.")
            raise typer.Exit(1)
        files = [dict(r) for r in store.all_files(repo_id)]
    g = build_repo_graph(root, files, with_ownership=not no_ownership)

    table = Table(title="Repo Context Graph")
    table.add_column("Layer"); table.add_column("Size", justify="right")
    table.add_row("ownership (files with git history)", str(len(g.ownership)))
    table.add_row("tests_for (source files with tests)", str(len(g.tests_for)))
    table.add_row("risk (scored files)", str(len(g.risk)))
    high_risk = sum(1 for s in g.risk.values() if s >= 8)
    table.add_row("  high-risk (weight ≥ 8)", str(high_risk))
    console.print(table)
    if out:
        Path(out).write_text(json.dumps(g.to_dict(), indent=2))
        console.print(f"[green]Wrote[/green] {out}")


@app.command("waste")
def waste(
    repo_path: str = typer.Option(".", "--repo", "-r"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Classify waste in all recorded events for this repo."""
    from .finops.waste_classifier import aggregate_by_type, classify_repo
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            console.print("[red]No index found.[/red] Run `wattclaw scan` first.")
            raise typer.Exit(1)
        events = classify_repo(store, repo_id)
    summary = aggregate_by_type(events)
    if json_output:
        console.print_json(json.dumps({
            "events": [
                {"type": e.waste_type.value, "severity": e.severity,
                 "cost": e.estimated_cost, "savings": e.estimated_savings,
                 "recommendation": e.recommendation, "event_id": e.event_id}
                for e in events
            ],
            "summary": summary,
        }))
        return
    table = Table(title="Waste classification")
    table.add_column("Type"); table.add_column("Count", justify="right")
    table.add_column("Cost USD", justify="right"); table.add_column("Savings USD", justify="right")
    for t, d in sorted(summary.items(), key=lambda x: -x[1]["savings"]):
        table.add_row(t, str(d["count"]), f"${d['cost']:.4f}", f"${d['savings']:.4f}")
    console.print(table)
    if not events:
        console.print("[dim]No waste detected — or no events imported yet.[/dim]")


@app.command("run")
def run_cmd(
    command: list[str] = typer.Argument(..., help="Command to wrap, e.g. `wattclaw run -- pytest -q`"),
    repo_path: str = typer.Option(".", "--repo", "-r"),
) -> None:
    """Run a shell command, store raw output, print compressed (context-firewall) output."""
    from .finops.runner import run_command as fr_run
    root = _resolve_repo(repo_path)
    res = fr_run(" ".join(command), repo_root=root)
    print(res.compressed)  # raw stdout — no rich wrapping so the AI sees clean text
    console.print(
        f"[dim]raw {res.raw_bytes} → compressed {res.compressed_bytes} bytes "
        f"({res.reduction_pct:.1f}% reduction); "
        f"exact={res.counts['exact']} drop={res.counts['drop']} summarize={res.counts['summarize']}[/dim]"
    )
    raise typer.Exit(res.returncode)


@app.command("bench-matrix")
def bench_matrix_cmd(
    task: str = typer.Argument(...),
    repo_path: str = typer.Option(".", "--repo", "-r"),
    stacks: str = typer.Option("A,B,C,D,E,F", "--stacks",
        help="Comma-separated subset of A,B,C,D,E,F (full WattClaw stack)"),
) -> None:
    """Run the same task under multiple stack profiles (A→F) for marginal-value comparison."""
    from .bench_matrix import run_matrix
    root = _resolve_repo(repo_path)
    _load_overrides(root)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            console.print("[red]No index found.[/red] Run `wattclaw scan` first.")
            raise typer.Exit(1)
        results = run_matrix(store, repo_id, root, task,
                             stacks=[s.strip() for s in stacks.split(",")])

    table = Table(title="Stack benchmark matrix")
    table.add_column("Stack"); table.add_column("Description")
    table.add_column("Baseline $", justify="right")
    table.add_column("WattClaw $", justify="right")
    table.add_column("Saved %", justify="right")
    table.add_column("Files used", justify="right")
    table.add_column("Firewall (dropped/summarized)", justify="right")
    for r in results:
        table.add_row(
            r.stack, r.description,
            f"${r.baseline_cost_usd:.4f}", f"${r.wattclaw_cost_usd:.4f}",
            f"{r.cost_savings_pct:.1f}%",
            f"{r.files_used}/{r.files_total}",
            f"{r.firewall_dropped_lines}/{r.firewall_summarized_lines}",
        )
    console.print(table)


@app.command()
def gui(
    repo_path: str = typer.Option(".", "--repo", "-r"),
    out: str = typer.Option("./wattclaw-gui", "--out", "-o"),
    open_browser: bool = typer.Option(True, "--open/--no-open"),
    devs: int = typer.Option(100, "--devs"),
    tasks_per_day: int = typer.Option(8, "--tasks-per-day"),
    workdays: int = typer.Option(22, "--workdays"),
) -> None:
    """Generate a server-free static GUI (HTML + linked evidence packets) and open it."""
    from .static_dashboard import build_static_dashboard
    from .proof_pack import SavingsAssumptions
    root = _resolve_repo(repo_path)
    try:
        index = build_static_dashboard(
            root, out,
            assumptions=SavingsAssumptions(
                tasks_per_dev_per_day=tasks_per_day,
                developers=devs,
                workdays_per_month=workdays,
            ),
        )
    except (FileNotFoundError, RuntimeError) as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1)
    console.print(f"[green]Wrote[/green] {index}")
    console.print("Open in your browser — no server required.")
    if open_browser:
        import webbrowser
        webbrowser.open(f"file://{index}")


@app.command()
def dashboard(
    repo_path: str = typer.Option(".", "--repo", "-r"),
    port: int = typer.Option(8501, "--port"),
) -> None:
    """Launch the Streamlit dashboard for this repo."""
    try:
        import streamlit  # noqa: F401
    except ImportError:
        console.print(
            "[red]streamlit not installed.[/red] "
            "`pip install 'wattclaw[dashboard]'` or `pip install streamlit` and re-run."
        )
        raise typer.Exit(2)
    # First-time Streamlit blocks on a terminal email prompt unless disabled.
    os.environ.setdefault("STREAMLIT_SERVER_SHOW_EMAIL_PROMPT", "false")
    # `streamlit run` only accepts a script path; running `dashboard.py` directly
    # breaks package relative imports — use the thin `streamlit_app` shim.
    script = str(Path(__file__).resolve().parent / "streamlit_app.py")
    resolved_repo = str(_resolve_repo(repo_path))
    url = f"http://localhost:{port}"
    console.print("[bold]WattClaw dashboard[/bold] starting…")
    console.print(f"Open in your browser: [link={url}]{url}[/link]")
    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        "--server.port",
        str(port),
        script,
        "--",
        "--repo",
        resolved_repo,
    ]
    try:
        os.execvp(cmd[0], cmd)
    except FileNotFoundError as exc:
        console.print(f"[red]could not exec streamlit:[/red] {exc}")
        raise typer.Exit(2)


@app.command()
def impact(
    repo_path: str = typer.Option(".", "--repo", "-r"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Plain-language executive summary: dollars saved, tokens avoided, kWh range, exposure cut.

    Suitable for CFO/CTO conversations — answers "what did WattClaw save us?"
    in one screen, with proof labels attached to every number.
    """
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            console.print("[red]No index found.[/red] Run `wattclaw scan` first.")
            raise typer.Exit(1)

        events = store.events_for_repo(repo_id)
        baseline = [e for e in events if e["arm"] == "baseline"]
        wattclaw = [e for e in events if e["arm"] == "wattclaw"]

        if not baseline or not wattclaw:
            console.print("[yellow]No A/B events to compare. Run `wattclaw bench '<task>'` first.[/yellow]")
            raise typer.Exit(1)

        from .telemetry.cost_calculator import cost_for_event, token_totals_for_event

        b_input = b_output = w_input = w_output = 0
        b_cost = w_cost = b_failed = w_failed = 0.0
        b_kwh_low = b_kwh_mid = b_kwh_high = 0.0
        w_kwh_low = w_kwh_mid = w_kwh_high = 0.0
        b_exposure: list[float] = []
        w_exposure: list[float] = []

        for e in baseline:
            t = token_totals_for_event(store, e["event_id"])
            c = cost_for_event(store, e["event_id"])
            b_input += t["input_tokens"] + t["cached_input_tokens"]
            b_output += t["output_tokens"]
            b_cost += c.total_cost_usd
            b_failed += c.failed_cost_usd
            en = store.get_energy_estimate(e["event_id"])
            if en:
                b_kwh_low += float(en["actual_kwh_low"])
                b_kwh_mid += float(en["actual_kwh_mid"])
                b_kwh_high += float(en["actual_kwh_high"])
            pkt = store.get_context_packet(e["event_id"])
            if pkt:
                b_exposure.append(float(pkt["cloud_exposure_pct"]))
        for e in wattclaw:
            t = token_totals_for_event(store, e["event_id"])
            c = cost_for_event(store, e["event_id"])
            w_input += t["input_tokens"] + t["cached_input_tokens"]
            w_output += t["output_tokens"]
            w_cost += c.total_cost_usd
            w_failed += c.failed_cost_usd
            en = store.get_energy_estimate(e["event_id"])
            if en:
                w_kwh_low += float(en["actual_kwh_low"])
                w_kwh_mid += float(en["actual_kwh_mid"])
                w_kwh_high += float(en["actual_kwh_high"])
            pkt = store.get_context_packet(e["event_id"])
            if pkt:
                w_exposure.append(float(pkt["cloud_exposure_pct"]))

    def _pct(b: float, w: float) -> float:
        return 100.0 * (1 - w / b) if b > 0 else 0.0

    summary = {
        "tasks_compared": len(wattclaw),
        "dollars_saved": round(b_cost - w_cost, 4),
        "dollars_saved_pct": round(_pct(b_cost, w_cost), 2),
        "input_tokens_saved": b_input - w_input,
        "input_tokens_saved_pct": round(_pct(b_input, w_input), 2),
        "output_tokens_saved": b_output - w_output,
        "output_tokens_saved_pct": round(_pct(b_output, w_output), 2),
        "failed_attempt_dollars_avoided": round(b_failed - w_failed, 4),
        "estimated_kwh_saved_band": {
            "low":  round(b_kwh_low - w_kwh_low, 6),
            "mid":  round(b_kwh_mid - w_kwh_mid, 6),
            "high": round(b_kwh_high - w_kwh_high, 6),
        },
        "estimated_kwh_saved_pct_band": {
            "low":  round(_pct(b_kwh_high, w_kwh_high), 2),  # conservative
            "high": round(_pct(b_kwh_low,  w_kwh_low),  2),  # optimistic
        },
        "avg_exposure_baseline_pct": round(sum(b_exposure)/len(b_exposure), 2) if b_exposure else 0.0,
        "avg_exposure_wattclaw_pct": round(sum(w_exposure)/len(w_exposure), 2) if w_exposure else 0.0,
        "proof_labels": {
            "dollars": "calculated_from_provider_pricing",
            "tokens": "measured",
            "kwh": "estimated_with_confidence_band",
            "exposure": "measured",
        },
    }

    if json_output:
        console.print_json(json.dumps(summary))
        return

    console.print()
    console.print("[bold cyan]WattClaw — what we saved[/bold cyan]")
    console.print(f"[dim]across {summary['tasks_compared']} A/B-compared coding events[/dim]")
    console.print()

    money_table = Table(show_header=False, box=None)
    money_table.add_row(
        "[bold green]${:.2f}[/bold green]".format(summary["dollars_saved"]),
        f"saved ({summary['dollars_saved_pct']:.1f}% of baseline AI spend)",
        "[dim](calculated_from_provider_pricing)[/dim]",
    )
    money_table.add_row(
        "[bold green]${:.2f}[/bold green]".format(summary["failed_attempt_dollars_avoided"]),
        "avoided on failed-attempt retries alone",
        "[dim](calculated_from_provider_pricing)[/dim]",
    )
    money_table.add_row(
        "[bold cyan]{:,}[/bold cyan]".format(summary["input_tokens_saved"]),
        f"input tokens not sent to a provider ({summary['input_tokens_saved_pct']:.1f}%)",
        "[dim](measured)[/dim]",
    )
    money_table.add_row(
        "[bold cyan]{:,}[/bold cyan]".format(summary["output_tokens_saved"]),
        f"output tokens not generated ({summary['output_tokens_saved_pct']:.1f}%)",
        "[dim](measured)[/dim]",
    )
    band = summary["estimated_kwh_saved_band"]
    pct_band = summary["estimated_kwh_saved_pct_band"]
    money_table.add_row(
        "[bold yellow]{:.4f}–{:.4f} kWh[/bold yellow]".format(band["low"], band["high"]),
        f"estimated remote-energy reduction ({pct_band['low']:.1f}–{pct_band['high']:.1f}% band)",
        "[dim](estimated_with_confidence_band)[/dim]",
    )
    money_table.add_row(
        "[bold magenta]{:.2f}% → {:.2f}%[/bold magenta]".format(
            summary["avg_exposure_baseline_pct"], summary["avg_exposure_wattclaw_pct"],
        ),
        "average cloud repo-exposure",
        "[dim](measured)[/dim]",
    )
    console.print(money_table)
    console.print()
    console.print(
        "[dim]Proof model: dollars + tokens + exposure are derived directly from "
        "API usage and public provider pricing. kWh is estimated using public "
        "hardware envelopes (NVIDIA H100 350–700W) and PUE 1.10–1.50. "
        "WattClaw never claims exact provider-side wattage.[/dim]"
    )


@app.command("proof-pack")
def proof_pack(
    repo: list[str] = typer.Option([], "--repo", "-r",
        help="Repeatable: --repo <path> --repo <path> ..."),
    label: list[str] = typer.Option([], "--label", "-L",
        help="Optional matching --label per --repo"),
    out: str = typer.Option("./customer-proof-pack", "--out", "-o"),
    devs: int = typer.Option(100, "--devs", help="Developers (CFO calculator)"),
    tasks_per_day: int = typer.Option(8, "--tasks-per-day"),
    workdays: int = typer.Option(22, "--workdays"),
) -> None:
    """Generate the customer-grade /customer-proof-pack/ folder for sales/audit use."""
    from .proof_pack import (
        SavingsAssumptions,
        generate_proof_pack,
    )
    if not repo:
        console.print("[red]Pass at least one --repo <path>.[/red]")
        raise typer.Exit(2)
    repos: list[tuple[str, str]] = []
    for i, r in enumerate(repo):
        lbl = label[i] if i < len(label) else Path(r).name
        repos.append((str(_resolve_repo(r)), lbl))

    summary = generate_proof_pack(
        repos, out,
        savings_assumptions=SavingsAssumptions(
            tasks_per_dev_per_day=tasks_per_day,
            developers=devs,
            workdays_per_month=workdays,
        ),
    )

    console.print(f"[green]Proof pack written to[/green] {summary['out_dir']}")
    table = Table(title="Per-repo summary")
    table.add_column("Repo"); table.add_column("Baseline $", justify="right")
    table.add_column("WattClaw $", justify="right"); table.add_column("Saved %", justify="right")
    table.add_column("Events", justify="right")
    for r in summary["repos"]:
        table.add_row(
            r["label"], f"${r['cost_baseline']:.2f}", f"${r['cost_wattclaw']:.2f}",
            f"{r['savings_pct']:.1f}%",
            f"{r['events_baseline']}/{r['events_wattclaw']}",
        )
    console.print(table)
    ms = summary["monthly_savings"]
    console.print(
        f"[bold cyan]CFO extrapolation:[/bold cyan] "
        f"${ms['monthly_savings_usd']:,.2f}/month · "
        f"${ms['annual_savings_usd']:,.2f}/year "
        f"(${ms['avg_savings_per_task_usd']:.2f}/task × "
        f"{ms['tasks_per_dev_per_day']} tasks × {ms['developers']} devs × "
        f"{ms['workdays_per_month']} days)"
    )


@app.command()
def bill(
    repo_path: str = typer.Option(".", "--repo", "-r"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """[legacy] Show the simple per-task ledger view from `wattclaw patch --dry-run`."""
    from .telemetry.savings_report import program_report
    root = _resolve_repo(repo_path)
    with IndexStore(root) as store:
        repo_id = store.get_repo_id()
        rep = program_report(store, repo_id)
    if json_output:
        console.print_json(json.dumps({
            "events": rep.events,
            "cost_usd": rep.total_cost_usd,
            "energy_kwh_mid": rep.energy_kwh_mid_total,
        }))
        return
    table = Table(title="AI Coding Power Bill (program totals)")
    table.add_column("Field"); table.add_column("Value", justify="right")
    table.add_row("Events", str(rep.events))
    table.add_row("AI spend", f"${rep.total_cost_usd:.4f}")
    table.add_row("Estimated remote energy (kWh)", f"{rep.energy_kwh_mid_total:.4f}")
    console.print(table)


if __name__ == "__main__":
    app()
