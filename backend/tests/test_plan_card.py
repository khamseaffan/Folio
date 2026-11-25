import copy
import json
from pathlib import Path

import pytest
from app.plan_card import (
    CardRejected,
    check_values,
    initial_values,
    parse_card,
    render_answer,
    render_fallback,
)

FIXTURES = Path(__file__).resolve().parents[2] / "frontend" / "lib" / "a2ui" / "fixtures"


def _load(name: str) -> object:
    return json.loads((FIXTURES / name).read_text())


def _good() -> dict:
    loaded = _load("good-plan.json")
    assert isinstance(loaded, dict)
    return loaded


def test_a_good_plan_card_is_accepted() -> None:
    card = parse_card(_good())
    assert card.root == "root"
    assert initial_values(card)["depth"] == ["standard"]


@pytest.mark.parametrize("name", sorted(p.name for p in FIXTURES.glob("bad-*.json")))
def test_each_bad_fixture_is_rejected(name: str) -> None:
    with pytest.raises(CardRejected):
        parse_card(_load(name))


@pytest.mark.parametrize("value", [None, "card", 4, [], True])
def test_a_value_that_is_not_a_card_is_rejected(value: object) -> None:
    with pytest.raises(CardRejected):
        parse_card(value)


def test_the_reason_names_the_problem() -> None:
    with pytest.raises(CardRejected, match="not in the catalog"):
        parse_card(_load("bad-unknown-component.json"))
    with pytest.raises(CardRejected, match="action"):
        parse_card(_load("bad-action-outside-allow-list.json"))


def test_a_boolean_is_not_text_and_text_is_not_a_boolean() -> None:
    card = _good()
    card["createSurface"]["dataModel"]["q1inc"] = "true"
    with pytest.raises(CardRejected):
        parse_card(card)
    card = _good()
    card["createSurface"]["components"][2]["text"] = True
    with pytest.raises(CardRejected):
        parse_card(card)


def test_html_in_a_value_is_rejected() -> None:
    card = _good()
    card["createSurface"]["dataModel"]["q1"] = "<img src=x onerror=alert(1)>"
    with pytest.raises(CardRejected):
        parse_card(card)


def test_values_are_checked_against_the_card() -> None:
    card = parse_card(_good())
    values = {**initial_values(card), "q1inc": False, "focus": ["cost", "cold"]}
    assert check_values(card, values) == values
    bad = [
        {**values, "depth": ["bogus"]},
        {**values, "extra": "x"},
        {**values, "q1inc": "yes"},
        {**values, "q1": "x" * 600},
        {**values, "depth": ["quick", "deep"]},
        {**values, "focus": ["cost", "cost"]},
        {**values, "notes": "a\nb"},
        {k: v for k, v in values.items() if k != "notes"},
    ]
    for given in bad:
        with pytest.raises(CardRejected):
            check_values(card, given)
    with pytest.raises(CardRejected):
        check_values(card, ["not", "a", "dict"])


def test_the_total_of_the_values_is_limited() -> None:
    card = parse_card(_good())
    base = {**initial_values(card), "q1": "a" * 500, "q2": "b" * 500, "ask1": "c" * 499}
    assert check_values(card, {**base, "notes": "d"}) is not None
    with pytest.raises(CardRejected, match="too much"):
        check_values(card, {**base, "notes": "dd"})


def test_the_fallback_text_carries_the_whole_plan() -> None:
    card = parse_card(_good())
    text = render_fallback(card)
    assert "Plan for your report on heat pumps" in text
    assert "Change anything, then confirm." in text
    assert "How deep: Standard" in text
    assert "Focus areas: Running cost" in text
    assert "Question 1: What does a heat pump cost to run per year compared with gas?" in text
    assert "Include question 2: yes" in text
    assert "Which country should the costs be for?:" in text
    assert "Report length: Medium" in text
    assert "Confirm plan" not in text


def test_the_answer_text_carries_the_confirmed_values() -> None:
    card = parse_card(_good())
    values = {
        **initial_values(card),
        "depth": ["deep"],
        "focus": ["cost", "cold"],
        "q2inc": False,
        "q1": "What is the yearly cost in Germany?",
        "ask1": "Germany",
        "length": ["long"],
    }
    text = render_answer(card, check_values(card, values))
    assert text.startswith("I confirm this plan.")
    assert "How deep: Deep dive" in text
    assert "Focus areas: Running cost, Cold climates" in text
    assert "Include question 2: no" in text
    assert "Question 1: What is the yearly cost in Germany?" in text
    assert "Which country should the costs be for?: Germany" in text
    assert "Report length: Long" in text
    assert "Change anything" not in text
    assert "(no answer)" in text


def test_a_shared_fixture_is_not_changed_by_the_tests() -> None:
    before = copy.deepcopy(_good())
    parse_card(_good())
    assert _good() == before
