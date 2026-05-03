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
def dashboard(
    repo_path: str = typer.Option(".", "--repo", "-r"),
    port: int = typer.Option(8501, "--port"),
) -> None:
    """Launch the Streamlit dashboard for this repo."""
    try:
        import streamlit  # noqa: F401
    except ImportError:
        console.print("[red]streamlit not installed.[/red] `pip install streamlit` and re-run.")
        raise typer.Exit(2)
    module = "wattclaw.dashboard"
    cmd = [
        sys.executable, "-m", "streamlit", "run",
        "--server.port", str(port),
        "-m", module, "--", "--repo", str(_resolve_repo(repo_path)),
    ]
    # `streamlit run -m` is supported in recent versions; fall back to file path.
    try:
        os.execvp(cmd[0], cmd)
    except FileNotFoundError as exc:
        console.print(f"[red]could not exec streamlit:[/red] {exc}")
        raise typer.Exit(2)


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
