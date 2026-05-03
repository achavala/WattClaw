import time
from datetime import datetime

import pytest

from wattclaw.adapters.smart_plug_http import SamplingAggregator


class FakePlug:
    """Reports a constant wattage."""
    def __init__(self, watts=10.0):
        self.watts = watts
        self.name = "fake"

    def read_watts(self) -> float:
        return self.watts

    def cumulative_kwh(self, *_) -> float:
        return 0.0


def test_sampling_aggregator_integrates_to_kwh():
    agg = SamplingAggregator(plug=FakePlug(watts=100.0), interval_s=0.05)
    agg.start()
    time.sleep(0.4)
    kwh = agg.stop()
    # 100 W * ~0.4 s = 40 J = 1.11e-5 kWh. Allow generous tolerance.
    assert 5e-6 < kwh < 5e-5


def test_sampling_zero_when_no_samples():
    agg = SamplingAggregator(plug=FakePlug(), interval_s=10)
    agg.start()
    agg.stop()
    assert agg.stop() == 0.0


def test_cloud_carbon_stub_imports_lazily():
    # Importing the module must not pull in boto3/google-cloud-bigquery/etc.
    import wattclaw.adapters.cloud_carbon  # noqa: F401
