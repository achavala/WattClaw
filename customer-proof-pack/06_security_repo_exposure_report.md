# Security & repo-exposure report

WattClaw's security guarantee is twofold:
  1. Sensitive files (`.env*`, `secrets.*`, `*.pem`, `id_rsa*`, etc.) are blocked at scan time and **never appear in any context packet**.
  2. Inside non-sensitive files, AWS / GitHub / Slack / OpenAI / Anthropic key patterns and PEM blocks are **redacted inline** before the prompt is built.

## Per-repo exposure

| Repo | Baseline exposure | WattClaw exposure | Sensitive files blocked | Secrets redacted |
|---|---:|---:|---:|---:|
| small-repo (WattClaw) | 100.00% | 5.12% | 0 | 0 |
| trading-repo (Mac-Mini-0DTE) | 100.00% | 0.50% | 0 | 0 |
| infra-repo (AI-RUN-SOS) | 100.00% | 1.22% | 35 | 0 |

**Totals:** 35 sensitive files blocked, 0 inline secrets redacted across all benchmarks.

## Audit trail

Every coding event records a SHA-256-hashed evidence packet with:
- prompt hash (truncated)
- response hash (truncated)
- diff (when patch --apply was used)
- model + tier + provider used
- pricing version + energy version stamps

Tampering with any field of the canonical JSON breaks the hash, verifiable via `wattclaw evidence <id>` or `verify_packet()` API call.

## Compliance posture

WattClaw is suitable for regulated engineering teams because:
- No source code reaches a third-party model unless explicitly selected and exposure-tracked.
- The cloud-exposure ratio is the audit-grade KPI for procurement / internal-control conversations.
- Evidence packets are append-only and version-stamped so historical savings claims remain re-derivable.
