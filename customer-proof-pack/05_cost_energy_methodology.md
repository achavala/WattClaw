# Cost & energy methodology

Every WattClaw KPI carries a proof label. This is the part that lets a CFO
or sustainability officer defend the savings claim under audit.

## Proof labels

| Label                              | Meaning                                                | Examples                                  |
|------------------------------------|---------------------------------------------------------|-------------------------------------------|
| `measured`                         | Direct from API / machine / test run                    | tokens, model calls, tests, exposure      |
| `calculated_from_provider_pricing` | Formula on measured data + public pricing               | cost USD                                  |
| `estimated_with_confidence_band`   | Modeled with low / mid / high band                      | remote kWh                                |
| `provider_reported_when_available` | From AWS CCFT / GCP Carbon / Azure Sustainability       | cloud carbon                              |

## Cost formula

```
cost_usd = sum over model_calls of:
    input * input_price
  + cached_input * cached_rate
  + cache_write * write_rate
  + output * output_price
all divided by 1e6
```

All rates live in `wattclaw/routing/provider_registry.py::MODELS`. Customers
override per-model in `<repo>/.wattclaw/pricing.toml`. Prices stamped with
`PRICING_VERSION` so historical packets remain re-derivable.

## Estimated remote energy — three modes (each carries low/mid/high band)

```
# token mode (default for cloud providers)
remote_kWh = ((input * J_per_input + output * J_per_output) * PUE) / 3_600_000

defaults: J_in  = {low: 0.05, mid: 0.20, high: 0.50}
          J_out = {low: 0.50, mid: 1.50, high: 3.00}
          PUE   = {low: 1.10, mid: 1.30, high: 1.50}

# H100-equivalent mode (executive comms — "GPU-seconds avoided")
remote_kWh = (gpu_seconds * gpu_count * H100_W * PUE) / 3_600_000
H100_W = {low: 350, mid: 500, high: 700}   # NVIDIA H100 SXM TDP envelope

# local powermetrics mode (macOS, measured)
local_kWh = (duration_s * avg_watts) / 3_600_000
            (avg_watts read from `powermetrics --samplers cpu_power`)
```

Energy outputs are stamped with `ENERGY_VERSION` so customers can
re-derive bands from the same assumptions later.

## Provider-reported numbers (optional)

Customers configure cloud-carbon adapters when they want their provider's
own reporting (not WattClaw estimates):

- `AwsCcftAdapter` — AWS Customer Carbon Footprint Tool
- `GcpCarbonAdapter` — Google Cloud Carbon Footprint (BigQuery export)
- `AzureEmissionsAdapter` — Azure Sustainability Manager REST API

Each lazily imports its SDK so WattClaw doesn't pull boto3 /
google-cloud-bigquery / azure-* into the install.
