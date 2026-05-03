# WattClaw — 12-minute customer demo script

## Setup (1 min)
"WattClaw is a local-first orchestration layer that sits above any AI coding
agent. It cuts token cost, frontier-model calls, retries, and cloud repo
exposure — and produces audit-grade evidence packets for every coding event."

## Step 1 — Show the baseline waste (2 min)
"Most coding agents today dump the entire repo into a frontier model on every
task. Across 3 benchmark repos we ran, the baseline cost was
**$71.89** for
**10 simulated retry-heavy runs**.
That's the typical pattern."

## Step 2 — Run WattClaw bench live (3 min)
```
wattclaw scan small-repo (wattclaw) --ignore data --ignore logs --ignore models
wattclaw bench "fix the stop loss take profit calculation" --repo small-repo (wattclaw)
```
"Same task, same repo. Watch the AI Coding Power Bill — every metric is
labeled `measured` (tokens, calls, tests, exposure),
`calculated_from_provider_pricing` ($), or
`estimated_with_confidence_band` (kWh)."

## Step 3 — Show the savings (2 min)
"On small-repo (WattClaw): **$1.35 saved** in this run alone.
Cloud repo exposure dropped from ~100% to <1%. Frontier-model calls dropped
to zero — we routed to a cheaper tier because the prompt was small enough."

## Step 4 — Open one evidence packet (2 min)
```
wattclaw evidence <event_id> --format html --out evidence.html
open evidence.html
```
"This is what your security team and your auditor see. SHA-256 hash of the
canonical JSON. Tampering breaks it. Version stamps for pricing and energy
so we can rederive the same numbers a year from now."

## Step 5 — The CFO slide (2 min)
"At your scale — 100 developers,
8 coding tasks per day,
22 workdays per month — that's
**$119,953.23/month** or
**$1,439,438.70/year** in avoided AI spend, plus the
exposure reduction your CCO will care about."

## Close (1 min)
"Two ways to engage:
- 2-week paid Assessment ($7.5k–$15k): we benchmark 3 of your repos, deliver
  the same proof pack you just saw, with your real numbers.
- Enterprise pilot ($25k–$100k/year): full Kubernetes deployment, OIDC,
  S3 evidence archive, carbon-dashboard adapters, custom pricing overrides."
