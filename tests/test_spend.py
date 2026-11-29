from types import SimpleNamespace

import pytest

from app import config
from app import spend


def test_ledger_prices_and_blocks_at_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(config, "SPEND_CAP_USD", 1.0)
    monkeypatch.setattr(config, "SPEND_RESERVE_USD", 0.1)
    monkeypatch.setattr(config, "PRICE_SAFETY_MULTIPLIER", 1.0)
    led = spend.SpendLedger()
    usage = SimpleNamespace(input_tokens=1_000_000, output_tokens=0, cache_creation_input_tokens=0,
                            cache_read_input_tokens=0)
    assert led.record("claude-haiku-5-5", usage, "t") == pytest.approx(0.10)
    led.check()                                         # 0.10 + 0.10 reserve < 1.0
    led.record("claude-opus-5-5", SimpleNamespace(input_tokens=0, output_tokens=40_000,
                                                  cache_creation_input_tokens=0, cache_read_input_tokens=0), "t")
    assert led.total == pytest.approx(0.90)            # 40k output x $20/M = 0.80
    with pytest.raises(spend.BudgetExceeded):
        led.check()
    assert spend.SpendLedger().total == pytest.approx(0.90)   # persisted across restarts


def test_unknown_model_priced_as_most_expensive():
    assert spend._price("some-new-model") == spend.PRICES["opus"]


def test_bedrock_model_ids(monkeypatch):
    monkeypatch.setattr(config, "CLAUDE_PROVIDER", "bedrock")
    assert config.model_id("claude-opus-5-5") == "anthropic.claude-opus-5-5"
    assert config.model_id("us.anthropic.claude-opus-5-5") == "us.anthropic.claude-opus-5-5"
    monkeypatch.setattr(config, "CLAUDE_PROVIDER", "anthropic")
    assert config.model_id("claude-opus-5-5") == "claude-opus-5-5"
