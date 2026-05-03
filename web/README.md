# WattClaw Web — Next.js 15 + Tailwind v4

Enterprise GUI for WattClaw. Same data as the static `wattclaw gui`,
rendered through React with live data and dark/light theme.

## Quick start (local)

In two terminals:

```bash
# 1) Backend — surfaces the SQLite store on port 8090
cd /Users/chavala/WattClaw
wattclaw scan ~/your-repo --ignore venv --ignore node_modules
wattclaw bench "describe a real coding task"
wattclaw web-api --repo ~/your-repo --port 8090
```

```bash
# 2) Frontend — hot-reloading UI on port 3000
cd /Users/chavala/WattClaw/web
npm install
npm run dev
# → open http://localhost:3000
```

The Next.js app proxies `/api/wc/*` → `http://127.0.0.1:8090/*` (configurable
via the `WATTCLAW_API` env var, see `next.config.ts`).

## Pages

| Route | Source data |
|---|---|
| `/overview`    | `summary` + `audit` + `quality` |
| `/powerbill`   | `summary` |
| `/waste`       | `audit.waste_summary` + `audit.top_recommendations` |
| `/attribution` | `cost-per-pr` + `cost-per-issue` |
| `/quality`     | `quality_history.trend` |
| `/evidence`    | `evidence_packets` (HTML + JSON) |

## Stack

- Next.js 15 (App Router, RSC)
- React 19
- Tailwind CSS v4 (`@theme` tokens, dark mode via `data-theme`)
- SWR for client data fetching with 10-second revalidation
- `lucide-react` for icons
- No global state, no Redux — every page is a self-contained client component
  reading SWR hooks from `lib/api.ts`

## Production build

```bash
npm run build && npm start          # serves on :3000
# behind a reverse proxy that also fronts the wattclaw web-api on /api/wc/*
```
