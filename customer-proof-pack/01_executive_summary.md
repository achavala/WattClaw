# WattClaw — Executive Summary

**Local-first AI coding efficiency OS.** WattClaw sits above any AI
coding agent (Claude Code, Codex, Cursor, Aider, local Ollama) and
reduces the tokens, frontier-model calls, retries, and repo content
sent to expensive providers. Every saving carries a proof label so
a CFO or sustainability officer can defend it under audit.

## What we measured (real repos, not synthetic)

Across **3 benchmarked repos** (**10 A/B-compared events**):

- **$71.71** AI spend saved (`calculated_from_provider_pricing`)
- **13,811,257** input tokens not sent to a provider (`measured`)
- **30** frontier-model calls avoided (`measured`)
- **1.0381 kWh** estimated remote-energy reduction, mid band (`estimated_with_confidence_band`)
- **35** sensitive files blocked from leaving any developer machine (`measured`)
- **0** inline secrets redacted from prompts (`measured`)

## Per-repo headline

| Repo | Baseline cost | WattClaw cost | Saved | Tokens cut | Exposure |
|---|---:|---:|---:|---:|---:|
| small-repo (WattClaw) | $1.37 | $0.02 | 98.8% | 94.9% | 100% → 5.12% |
| trading-repo (Mac-Mini-0DTE) | $42.82 | $0.06 | 99.8% | 99.5% | 100% → 0.50% |
| infra-repo (AI-RUN-SOS) | $27.71 | $0.10 | 99.6% | 98.8% | 100% → 1.22% |

## CFO extrapolation

- Average savings per task: **$6.82**
- Tasks per dev per day: 8
- Developers: 100
- Workdays per month: 22

**Monthly savings: $119,953.23**
**Annual savings: $1,439,438.70**

## Audit

- Evidence packets: see `03_evidence_packets/` (20 packets, each canonical-JSON SHA-256 hashed)
- Methodology: see `05_cost_energy_methodology.md`
- Security report: see `06_security_repo_exposure_report.md`
