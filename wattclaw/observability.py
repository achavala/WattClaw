"""Prometheus + OpenTelemetry exporters.

Both deps are optional and lazy-imported so vanilla installs stay tiny.
The `metrics` HTTP server exposes a `/metrics` endpoint for Prometheus
scrape; the OTel tracer emits spans via the standard
`OTEL_EXPORTER_OTLP_ENDPOINT` env var if set.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any, Callable

from .index.sqlite_store import IndexStore
from .telemetry.savings_report import program_report

_PROM_OK = True
try:
    from prometheus_client import (
        CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Gauge,
        generate_latest, start_http_server,
    )
except ImportError:                                                # pragma: no cover
    _PROM_OK = False

_OTEL_OK = True
try:
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import (
        BatchSpanProcessor, ConsoleSpanExporter,
    )
except ImportError:                                                # pragma: no cover
    _OTEL_OK = False


# ---- Prometheus ----

@dataclass
class _Registry:
    """Holds the metric objects so successive scrapes update in place."""
    registry: Any
    events_total: Any
    cost_total: Any
    failed_cost_total: Any
    kwh_mid_gauge: Any
    avoidable_cost: Any
    cloud_exposure: Any
    ai_assisted_revert_rate: Any


def _new_registry() -> _Registry:
    if not _PROM_OK:
        raise RuntimeError(
            "prometheus_client is not installed. `pip install prometheus_client`."
        )
    reg = CollectorRegistry()
    return _Registry(
        registry=reg,
        events_total=Counter("wattclaw_events_total",
                              "Number of WattClaw events recorded",
                              ["arm"], registry=reg),
        cost_total=Gauge("wattclaw_cost_usd_total",
                          "Total AI cost recorded (USD)",
                          ["repo"], registry=reg),
        failed_cost_total=Gauge("wattclaw_failed_cost_usd_total",
                                 "Failed-attempt AI cost (USD)",
                                 ["repo"], registry=reg),
        kwh_mid_gauge=Gauge("wattclaw_kwh_estimate_mid",
                              "Estimated remote energy (kWh, mid band)",
                              ["repo"], registry=reg),
        avoidable_cost=Gauge("wattclaw_avoidable_cost_usd",
                              "Avoidable AI spend identified by waste classifier",
                              ["repo"], registry=reg),
        cloud_exposure=Gauge("wattclaw_cloud_exposure_pct",
                              "Average % of repo tokens sent to cloud models",
                              ["repo"], registry=reg),
        ai_assisted_revert_rate=Gauge(
            "wattclaw_ai_assisted_revert_rate",
            "Fraction of AI-assisted merges later reverted",
            ["repo"], registry=reg),
    )


def collect_for(store: IndexStore, repo_id: int, repo_label: str,
                r: _Registry) -> None:
    """Pull current values from the SQLite store into the metric objects."""
    from .finops.audit_report import run_audit
    from .finops.quality_history import trend

    rep = program_report(store, repo_id)
    r.events_total.labels(arm="baseline")._value.set(rep.baseline_events)
    r.events_total.labels(arm="wattclaw")._value.set(rep.wattclaw_events)
    r.cost_total.labels(repo=repo_label).set(rep.total_cost_usd)
    r.failed_cost_total.labels(repo=repo_label).set(rep.total_failed_cost_usd)
    r.kwh_mid_gauge.labels(repo=repo_label).set(rep.energy_kwh_mid_total)
    r.cloud_exposure.labels(repo=repo_label).set(rep.avg_cloud_exposure_pct)
    f = run_audit(store, repo_id, repo_label=repo_label)
    r.avoidable_cost.labels(repo=repo_label).set(f.avoidable_spend_usd)
    t = trend(store, repo_id)
    r.ai_assisted_revert_rate.labels(repo=repo_label).set(t.ai_revert_rate)


def render_text(store: IndexStore, repo_id: int, repo_label: str) -> bytes:
    """Build the Prometheus text exposition for one scrape. Useful in tests."""
    if not _PROM_OK:
        raise RuntimeError("prometheus_client not installed")
    r = _new_registry()
    collect_for(store, repo_id, repo_label, r)
    return generate_latest(r.registry)


def serve_metrics(store: IndexStore, repo_id: int, repo_label: str,
                  *, port: int = 9090) -> None:
    """Block on a Prometheus-format HTTP server. Use Ctrl-C to stop."""
    if not _PROM_OK:
        raise RuntimeError("prometheus_client not installed")
    r = _new_registry()

    # Refresh every 5s in a background thread.
    def _refresh() -> None:
        import time
        while True:
            try:
                collect_for(store, repo_id, repo_label, r)
            except Exception:
                pass
            time.sleep(5)
    t = threading.Thread(target=_refresh, daemon=True)
    t.start()

    start_http_server(port, registry=r.registry)
    # Keep the main thread alive.
    import time
    while True:
        time.sleep(60)


# ---- OpenTelemetry ----

_otel_initialized = False


def init_otel(service_name: str = "wattclaw") -> "trace.Tracer | None":
    """Initialize an OTel tracer. Returns None if OTel isn't installed.

    Picks up `OTEL_EXPORTER_OTLP_ENDPOINT` automatically if set; otherwise
    falls back to ConsoleSpanExporter (useful for local debugging).
    """
    global _otel_initialized
    if not _OTEL_OK:
        return None
    if not _otel_initialized:
        provider = TracerProvider()
        try:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                OTLPSpanExporter,
            )
            exporter = OTLPSpanExporter()
        except Exception:
            exporter = ConsoleSpanExporter()
        provider.add_span_processor(BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)
        _otel_initialized = True
    return trace.get_tracer(service_name)


def span(name: str, **attrs) -> Callable:
    """Decorator: wrap a function in an OTel span. No-op if OTel missing."""
    def deco(fn: Callable) -> Callable:
        if not _OTEL_OK:
            return fn

        def inner(*args, **kwargs):
            tracer = init_otel()
            if tracer is None:
                return fn(*args, **kwargs)
            with tracer.start_as_current_span(name) as sp:
                for k, v in attrs.items():
                    sp.set_attribute(k, str(v))
                return fn(*args, **kwargs)
        return inner
    return deco
