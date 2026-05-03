from pathlib import Path

import pytest

from wattclaw.routing import provider_registry as reg


@pytest.fixture(autouse=True)
def restore_models():
    snapshot = dict(reg.MODELS)
    yield
    reg.MODELS.clear()
    reg.MODELS.update(snapshot)


def test_load_overrides_replaces_pricing(tmp_path: Path):
    p = tmp_path / "pricing.toml"
    p.write_text(
        '[models."anthropic/claude-sonnet-4-6"]\n'
        'input_price_per_mtok = 2.0\n'
        'output_price_per_mtok = 10.0\n'
    )
    n = reg.load_overrides(p)
    assert n == 1
    info = reg.get("anthropic/claude-sonnet-4-6")
    assert info.input_price_per_mtok == 2.0
    assert info.output_price_per_mtok == 10.0
    # Other models untouched.
    assert reg.get("anthropic/claude-opus-4-7").input_price_per_mtok == 5.0


def test_unknown_model_skipped(tmp_path: Path):
    p = tmp_path / "pricing.toml"
    p.write_text(
        '[models."anthropic/totally-fake"]\n'
        'input_price_per_mtok = 99.0\n'
    )
    assert reg.load_overrides(p) == 0


def test_auto_load_when_file_missing(tmp_path: Path):
    assert reg.auto_load_overrides(tmp_path) == 0


def test_auto_load_from_repo(tmp_path: Path):
    wc = tmp_path / ".wattclaw"
    wc.mkdir()
    (wc / "pricing.toml").write_text(
        '[models."local/qwen3-coder"]\ninput_price_per_mtok = 0.001\n'
    )
    n = reg.auto_load_overrides(tmp_path)
    assert n == 1
    assert reg.get("local/qwen3-coder").input_price_per_mtok == 0.001
