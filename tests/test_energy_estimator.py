from wattclaw.telemetry.energy_estimator import (
    estimate_from_h100_seconds,
    estimate_from_tokens,
    estimate_local,
    h100_seconds_avoided,
)


def test_token_band_is_ordered():
    e = estimate_from_tokens(input_tokens=100_000, output_tokens=20_000)
    assert e.band.low_kwh < e.band.mid_kwh < e.band.high_kwh
    assert e.method == "token"
    # assumptions must be present for auditability
    assert "j_input_mid" in e.assumptions
    assert "pue_mid" in e.assumptions
    assert e.version


def test_token_zero_is_zero():
    e = estimate_from_tokens(0, 0)
    assert e.band.low_kwh == 0
    assert e.band.mid_kwh == 0
    assert e.band.high_kwh == 0


def test_h100_seconds_proportional():
    a = estimate_from_h100_seconds(1.0)
    b = estimate_from_h100_seconds(10.0)
    assert b.band.mid_kwh > a.band.mid_kwh * 9.5
    assert b.band.mid_kwh < a.band.mid_kwh * 10.5


def test_local_estimate_uses_watts_and_seconds():
    e = estimate_local(duration_seconds=60.0, avg_watts=30.0)
    # 60s * 30W = 1800J = 0.0005 kWh
    assert abs(e.band.mid_kwh - 0.0005) < 1e-6
    assert "duration_s" in e.assumptions


def test_h100_seconds_avoided_positive():
    avoided = h100_seconds_avoided(baseline_kwh=0.5, actual_kwh=0.1)
    # 0.4 kWh = 1.44e6 J. Divided by (500W * 1.30) = 650W → ~2215 GPU-seconds.
    assert 2000 < avoided < 2400


def test_h100_seconds_avoided_clamps_to_zero():
    assert h100_seconds_avoided(0.1, 0.5) == 0.0


def test_to_row_includes_baseline_and_actual_band():
    actual = estimate_from_tokens(50_000, 10_000)
    baseline = estimate_from_tokens(500_000, 60_000)
    row = actual.to_row("evt_x", baseline=baseline)
    assert row["event_id"] == "evt_x"
    assert row["baseline_kwh_mid"] > row["actual_kwh_mid"]
    assert row["confidence"]
    assert row["assumptions_json"]
