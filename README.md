# WattClaw

**Local-first AI coding efficiency OS.** WattClaw sits above Claude Code, Codex, Cursor, OpenAI, Anthropic, DeepSeek, Qwen, and local models and makes them use **far fewer tokens, less cloud compute, and less context waste**.

> OpenAI and Anthropic sell intelligence by the token. **WattClaw sells token avoidance, energy avoidance, and verified software output per dollar.**

## What it does

1. **RepoDNA** — scans the repo locally and builds a compressed map (languages, entrypoints, tests, sensitive files, dependency graph).
2. **Context compressor** — for each task, picks only the files that matter and builds a minimal context packet with a token estimate.
3. **Model router** — routes the task to a local model, a cheap cloud model, or a frontier model based on difficulty and budget.
4. **Execution harness** — applies patches in an isolated git worktree and verifies them with the repo's own tests/lint.
5. **AI Coding Power Bill** — every task records tokens used vs. tokens avoided, dollars spent vs. dollars saved, files touched vs. files skipped, and a cloud-exposure ratio.

## Install (dev)

```bash
cd WattClaw
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

## CLI

```bash
wattclaw scan <repo_path>           # build .wattclaw/index.sqlite
wattclaw plan "<task>"              # show context packet + token estimate
wattclaw route "<task>"             # show routing decision + cost estimate
wattclaw patch "<task>"             # generate + apply patch in worktree
wattclaw verify                     # run tests/lint, capture results
wattclaw bill                       # show savings dashboard
```

## Design principles

- Local-first. Never send full repo context to a cloud model.
- Every AI call has a token + cost estimate **before** it goes out.
- Every patch runs in an isolated worktree/branch.
- Every patch is verified by the repo's own tests/lint when available.
- All savings numbers come from real token estimates and provider pricing — no fake numbers.

## Status

MVP scaffold. See `tests/` for what's covered.
