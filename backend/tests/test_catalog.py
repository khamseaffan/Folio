from decimal import Decimal

import pytest
from app.catalog import CATALOG, DEFAULT_TIERS, TIERS, CatalogError, spec_for, tier_specs


def test_default_tiers_use_catalog_entries():
    assert all(key in CATALOG for key in DEFAULT_TIERS.values())
    specs = tier_specs({})
    assert set(specs) == set(TIERS)


def test_env_overrides_one_tier():
    base = tier_specs({})
    specs = tier_specs({"FOLIO_MODEL_LIGHT": "anthropic:claude-haiku-5-5"})
    assert specs["light"].provider == "anthropic"
    assert specs["strong"] == base["strong"]


def test_unknown_model_is_refused():
    with pytest.raises(CatalogError) as raised:
        tier_specs({"FOLIO_MODEL_STRONG": "openai:nope"})
    assert "FOLIO_MODEL_STRONG" in str(raised.value)


def test_prices_are_per_token():
    for spec in CATALOG.values():
        assert 0 < spec.input_price < Decimal("0.0001")
        assert spec.output_price >= spec.input_price


def test_spec_for():
    assert spec_for("openai", "gpt-6.1-sol") is CATALOG["openai:gpt-6.1-sol"]
    assert spec_for("openai", "x") is None


def test_a_padded_value_is_read_without_the_spaces():
    specs = tier_specs({"FOLIO_MODEL_LIGHT": "  anthropic:claude-haiku-5-5 \n"})
    assert specs["light"] is CATALOG["anthropic:claude-haiku-5-5"]


def test_a_whitespace_only_value_means_the_default():
    specs = tier_specs({"FOLIO_MODEL_STRONG": "   "})
    assert specs["strong"] is CATALOG[DEFAULT_TIERS["strong"]]
