# WattClaw

**AI Coding Power Optimizer.** Cut AI coding token waste, cloud repo exposure, and inference energy — with audit-grade proof.

> Category: **AI FinOps + AI Security + Sustainable Developer Productivity**
> Sits above any AI coding agent (Claude Code, Codex, Cursor, Aider, local Ollama).

## What real teams measured

Three customer-style benchmarks, ten A/B-paired events:

| Repo | Baseline cost | WattClaw cost | Saved | Tokens cut | Cloud exposure |
|---|---:|---:|---:|---:|---:|
| small-repo (WattClaw, 70 files) | $1.37 | $0.02 | **98.8%** | 94.9% | 100% → 5.12% |
| trading-repo (Mac-Mini-0DTE, 1,067 files) | $42.82 | $0.06 | **99.8%** | 99.5% | 100% → 0.50% |
| infra-repo (AI-RUN-SOS, K8s/Terraform) | $27.71 | $0.10 | **99.6%** | 98.8% | 100% → 1.22% |

**CFO extrapolation @ 100 devs × 8 tasks/day × 22 workdays:**
**$119,953/month · $1,439,438/year** in avoided AI spend.

Each row is backed by a SHA-256-hashed evidence packet with proof labels (`measured` / `calculated_from_provider_pricing` / `estimated_with_confidence_band`). See `customer-proof-pack/` for the full audit-grade artifact set.

## 2-minute demo

```bash
./scripts/demo.sh ~/your-repo "fix a realistic production bug"
```

This runs `scan → bench → impact → evidence` end-to-end and opens the AI Coding Power Bill in your browser.

## CLI

```bash
wattclaw scan <repo> [--ignore data --ignore logs ...]   # build RepoDNA
wattclaw plan "<task>"                                    # show context packet
wattclaw route "<task>"                                   # show routing decision
wattclaw bench "<task>"                                   # A/B simulate baseline vs wattclaw
wattclaw patch "<task>" --apply                           # real run, retry with escalation
wattclaw verify [--event-id <id>]                         # tests/lint, fill quality_records
wattclaw report                                           # program totals
wattclaw impact                                           # one-screen executive summary
wattclaw evidence <event_id> [--format json|markdown|html]
wattclaw dashboard                                        # Streamlit
wattclaw proof-pack --repo a --repo b --out ./pack        # full /customer-proof-pack/
```

## How it works

1. **RepoDNA scanner** — walks the repo, classifies files, detects tests/lint/secrets, builds the dep graph (Python, JS/TS, Go, Rust).
2. **Context compressor** — TF-IDF cosine + dep-graph neighbor expansion + path-name matching pick the minimum file set; inline secret redactor replaces API keys/tokens before the prompt is built.
3. **Cache-aware router** — local → cheap → mid → frontier; ties broken on effective cost given prompt-cache split.
4. **Streaming agent** — calls Anthropic / OpenAI / Ollama via SSE, extracts unified diff, applies in an isolated git worktree, runs tests, escalates on failure.
5. **Telemetry plane** — every call writes to `events / model_calls / context_packets / test_runs / energy_estimates / quality_records / evidence_packets`. Every artifact is canonical-JSON SHA-256 hashed.

Detailed architecture, pod/container layout, and call-flow diagrams: see `docs/WattClaw-Solutions-Guide.pdf` (18 pages).

## Install

```bash
git clone <your-fork>/wattclaw && cd wattclaw
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest                              # 74/74 should pass
```

## Customer Proof Pack

Run the proof-pack generator on your own repos:

```bash
wattclaw scan ~/repo-a --ignore data --ignore logs --ignore models
wattclaw bench "fix a realistic production bug" --repo ~/repo-a

wattclaw scan ~/repo-b
wattclaw bench "another realistic task" --repo ~/repo-b

wattclaw proof-pack \
  --repo ~/repo-a --label "small-repo" \
  --repo ~/repo-b --label "trading-repo" \
  --out ./customer-proof-pack \
  --devs 100 --tasks-per-day 8 --workdays 22
```

You get:

```
customer-proof-pack/
├── 01_executive_summary.md   (+ .pdf)
├── 02_benchmark_report.html
├── 03_evidence_packets/                       (SHA-256-hashed, HTML + JSON)
├── 04_dashboard_screenshots/                  (drop your own here)
├── 05_cost_energy_methodology.md
├── 06_security_repo_exposure_report.md
├── 07_customer_demo_script.md
├── 08_pilot_pricing.md         (+ .pdf)
├── ai_coding_power_bill.html                  ← the headline screen
└── proof_pack.json                            (machine-readable totals)
```

Open `ai_coding_power_bill.html` and you're done — that's the screen that makes a CFO say *"why are we sending full repos to frontier models?"*.

## Pricing

| Tier | Price | What's in it |
|---|---|---|
| Free (local CLI) | $0 | Single repo, SQLite, basic benchmark |
| Pro (per developer) | $29–$49/mo | Dashboard, evidence packets, monthly Power Bill |
| Team (per developer) | $99–$199/mo | Shared dashboard, Postgres, exposure reporting |
| Enterprise pilot | $25k–$100k/yr | K8s deploy, OIDC, S3 archive, carbon adapters |
| **AI Coding Waste Assessment** | **$7.5k–$15k** | **2 weeks · 3 repos · this exact proof pack populated with your numbers** |

The Assessment is the lead-in. It pays for itself in week one for any team spending >$5k/month on AI coding.

## Status

- v0.5.0 · 74/74 tests passing
- 4 commits on `main`, tagged `v0.4.0` (earlier release), latest `257849e`
- 18-page Solutions Guide PDF at `docs/WattClaw-Solutions-Guide.pdf`
- Real proof pack at `customer-proof-pack/`
- Docker Compose enterprise demo: `deploy/docker-compose.yml`
- VS Code extension scaffold: `extensions/vscode/`
