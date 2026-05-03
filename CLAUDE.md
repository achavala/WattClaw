# Agent Rules

Be concise. Do not restate the task. Do not explain obvious steps.

## Before editing
- Inspect only files needed for this change.
- Prefer symbols / diffs over reading whole files.
- Never read logs, build artifacts, or test fixtures unless explicitly asked.
- Run the smallest relevant test first; expand only on failure.

## When reporting
- Show changed files and their roles.
- Show tests run and the pass/fail summary.
- Include failing-test output only when actionable; otherwise reference it.
- Do not include full install logs, lint runs, or successful test output.

## Token discipline
This repo has a context firewall (`wattclaw/context_policy.py`).
- **Exact** (must be preserved verbatim): failing assertion lines, stack
  trace root cause, file:line references, API status codes, security
  findings, schema/migration changes, package version changes.
- **Summarize** (compress aggressively): successful install logs, passing
  test runs, repeated warnings, large JSON arrays, kubectl describe
  output, browser DOM snapshots.
- **Reference** (point at, do not paste): unchanged file listings,
  long-form docs, evidence packets, prior session transcripts.
- **Drop** (never enter context): progress chatter, ASCII banners, dep
  install logs, "no changes" lines.

## WattClaw conventions
- Bump `PRICING_VERSION` if `wattclaw/routing/provider_registry.py` changes.
- Bump `ENERGY_VERSION` if `wattclaw/telemetry/energy_estimator.py` constants change.
- Tests live in `tests/`; run `pytest -q`.
- Never write to `.wattclaw/` — it is per-repo state.
