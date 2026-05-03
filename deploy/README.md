# WattClaw — enterprise pilot deploy

Three-container Docker Compose for evaluating WattClaw the way an enterprise pilot would run it: dashboard + Postgres + S3-compatible evidence archive (MinIO).

## Quick start

```bash
cd deploy
WATTCLAW_REPOS=$HOME/your-repos-parent-dir docker compose up --build
open http://localhost:8501       # Streamlit dashboard
open http://localhost:9001       # MinIO console (admin / admin12345)
```

The `WATTCLAW_REPOS` env var points at a directory containing one or more repos to be scanned, mounted **read-only** inside the dashboard container at `/repos`. Defaults to `./demo-repos` if unset.

## What's in the stack

| Container | Image | Purpose |
|---|---|---|
| wattclaw-dashboard | `wattclaw:dev` (built from `deploy/Dockerfile`) | Streamlit dashboard, scanner, agent, telemetry |
| wattclaw-postgres | `postgres:16-alpine` | Production-shape persistence (events, model_calls, evidence_packets, …) |
| wattclaw-minio | `minio/minio:latest` | S3-compatible archive for canonical-JSON evidence packets |

## What's NOT in this Compose (deliberately)

- OIDC sidecar (`oauth2-proxy`) — you wire your own IdP in production
- Redis Streams agent queue — single-node Compose has no meaningful queue depth
- HPA / multiple agent-worker replicas — Kubernetes-only
- Real cloud-carbon adapters — those need real AWS/GCP/Azure credentials

For production deployments, see `docs/WattClaw-Solutions-Guide.pdf` §3.
