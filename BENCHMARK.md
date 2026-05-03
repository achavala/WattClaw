# WattClaw v0.4.0 benchmark — Mac-Mini-0DTE

Three real coding tasks against a 1,067-file Python/TS trading repo (~/Mac-Mini-0DTE).
The baseline arm simulates a raw frontier-agent run that dumps the full repo into
Claude Opus 4.7 with three retry attempts. The WattClaw arm uses RepoDNA + TF-IDF
relevance + dep-graph expansion + secret redaction + cache-aware routing.

| Task | Baseline cost | WattClaw cost | Saved | Tokens saved | Repo exposure |
|---|---:|---:|---:|---:|---:|
| Fix stop-loss/take-profit calc in live conductor | $14.27 | $0.02 | **99.9%** | 99.5% | 100% → 0.46% |
| Add VPIN feature to augment_training | $14.27 | $0.02 | **99.9%** | 99.5% | 100% → 0.46% |
| Improve telegram alerts retry logic | $14.27 | $0.02 | **99.9%** | 99.4% | 100% → 0.59% |

**Program totals over 6 events (3 baseline / 3 wattclaw):**

| KPI | Value | Proof |
|---|---:|---|
| Input tokens | 8,470,849 | measured |
| AI spend | $42.88 | calculated_from_provider_pricing |
| Failed-attempt spend avoided | $28.54 | calculated_from_provider_pricing |
| Frontier avoidance rate | 25.0% | measured |
| Avg. cloud repo exposure | 50.25% | measured |
| Estimated remote energy (kWh, mid) | 0.6288 | estimated_with_confidence_band |

The measured savings come from sending only 13k input tokens (vs. ~2.8M baseline) on
each WattClaw run, while still routing to a cheap-tier cloud model. Estimated remote
energy uses the public J/token envelope + PUE band (see `wattclaw/telemetry/energy_estimator.py`).

Per-event evidence packets (HTML, with SHA-256 hashes) are saved under
`examples/evidence/`. Reproduce with:

```bash
wattclaw scan ~/Mac-Mini-0DTE --ignore data --ignore logs --ignore models --ignore venv
wattclaw bench "fix the stop loss take profit calculation in the live trading conductor" --repo ~/Mac-Mini-0DTE
wattclaw report --repo ~/Mac-Mini-0DTE
```
