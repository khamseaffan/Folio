import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal, get_args

Tier = Literal["strong", "standard", "light"]
TIERS: tuple[Tier, ...] = get_args(Tier)

Provider = Literal["openai", "anthropic", "xai"]


class CatalogError(Exception):
    pass


@dataclass(frozen=True)
class ModelSpec:
    provider: Provider
    model_id: str
    label: str
    context_tokens: int
    # USD per token, short context list price.
    input_price: Decimal
    output_price: Decimal
    init_kwargs: Mapping[str, object] = field(default_factory=dict)


def _spec(
    provider: Provider,
    model_id: str,
    label: str,
    context_tokens: int,
    input_per_million: str,
    output_per_million: str,
    **init_kwargs: object,
) -> tuple[str, ModelSpec]:
    million = Decimal(1_000_000)
    spec = ModelSpec(
        provider=provider,
        model_id=model_id,
        label=label,
        context_tokens=context_tokens,
        input_price=Decimal(input_per_million) / million,
        output_price=Decimal(output_per_million) / million,
        init_kwargs=init_kwargs,
    )
    return f"{provider}:{model_id}", spec


# The figures come from third-party price pages. A request above 272K tokens (OpenAI) or 100K
# tokens (Haiku) costs more, and xAI bills all tokens at a higher rate above 200K, so expected
# cost can be understated. Source for Grok: https://docs.x.ai/docs/models.
CATALOG: dict[str, ModelSpec] = dict(
    [
        _spec("openai", "gpt-6.1-sol", "Sol", 1_050_000, "2", "10", reasoning_effort="medium"),
        _spec("openai", "gpt-6.1-terra", "Terra", 1_050_000, "1", "5", reasoning_effort="low"),
        _spec("openai", "gpt-6-luna", "Luna", 1_050_000, "0.10", "0.50", reasoning_effort="low"),
        _spec("anthropic", "claude-sonnet-5-5", "Sonnet", 1_000_000, "2", "10"),
        _spec("anthropic", "claude-haiku-5-5", "Haiku", 1_000_000, "0.10", "0.50"),
        _spec("xai", "grok-4.7", "Grok 4.7", 500_000, "2", "6"),
        _spec("xai", "grok-4.3", "Grok 4.3", 1_000_000, "1.25", "2.50"),
    ]
)

DEFAULT_TIERS: dict[Tier, str] = {
    "strong": "openai:gpt-6.1-sol",
    "standard": "openai:gpt-6.1-terra",
    "light": "openai:gpt-6-luna",
}


def tier_specs(env: Mapping[str, str] | None = None) -> dict[Tier, ModelSpec]:
    source = os.environ if env is None else env
    specs: dict[Tier, ModelSpec] = {}
    for tier in TIERS:
        name = f"FOLIO_MODEL_{tier.upper()}"
        # A value that is empty or only spaces means unset, so the tier keeps its default.
        key = (source.get(name) or "").strip() or DEFAULT_TIERS[tier]
        if key not in CATALOG:
            raise CatalogError(f"{name}={key} is not in the model catalog")
        specs[tier] = CATALOG[key]
    return specs


def spec_for(provider: str, model_id: str) -> ModelSpec | None:
    return CATALOG.get(f"{provider}:{model_id}")
