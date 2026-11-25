import json
from pathlib import Path

from app.card_compose import COMPOSE_PROMPT, compose
from app.model import FakeModel, Reply

GOOD = json.loads(
    (Path(__file__).resolve().parents[2] / "frontend/lib/a2ui/fixtures/good-plan.json").read_text()
)
BODY = {
    "components": GOOD["createSurface"]["components"],
    "dataModel": GOOD["createSurface"]["dataModel"],
}


def _reply(text: str) -> Reply:
    return Reply(text, 10, 20, 30)


def _run(model: FakeModel):
    return compose(model.complete, "Heat pumps?", "1. Cost\n2. Cold", ["Which country?"])


def test_good_output_becomes_a_card_in_one_call():
    model = FakeModel(script=(_reply(json.dumps(BODY)),))
    done = _run(model)
    assert done.card is not None and done.payload == GOOD
    assert len(done.replies) == 1 and len(model.seen) == 1
    assert "Which country?" in model.seen[0][0][0].text
    assert model.seen[0][1] == ()


def test_output_in_a_code_fence_is_read():
    model = FakeModel(script=(_reply("```json\n" + json.dumps(BODY) + "\n```"),))
    assert _run(model).card is not None


def test_malformed_output_gets_one_repair_with_the_reason_and_then_a_card():
    model = FakeModel(script=(_reply("Here is your plan: not json"), _reply(json.dumps(BODY))))
    done = _run(model)
    assert done.card is not None
    assert len(done.replies) == 2
    repair = model.seen[1][0]
    assert [block.role for block in repair] == ["person", "assistant", "person"]
    assert "rejected" in repair[2].text and "not JSON" in repair[2].text


def test_a_card_that_breaks_a_rule_is_repaired_with_the_rule_named():
    bad = {**BODY, "components": [*BODY["components"], {"id": "v", "component": "Video"}]}
    model = FakeModel(script=(_reply(json.dumps(bad)), _reply(json.dumps(BODY))))
    done = _run(model)
    assert done.card is not None
    assert "not in the catalog" in model.seen[1][0][2].text


def test_malformed_twice_gives_no_card_after_exactly_two_calls():
    model = FakeModel(script=(_reply("nope"), _reply("still nope"), _reply(json.dumps(BODY))))
    done = _run(model)
    assert done.card is None and done.payload is None
    assert len(done.replies) == 2 and len(model.seen) == 2
    assert done.reason != ""


def test_a_model_that_raises_gives_no_card_and_no_repair():
    class Broken:
        calls = 0

        def complete(self, prompt, blocks, tools=()):
            Broken.calls += 1
            raise RuntimeError("down")

    done = compose(Broken().complete, "q", "p", [])
    assert done.card is None and Broken.calls == 1


def test_extra_keys_in_the_reply_are_rejected():
    model = FakeModel(script=(_reply(json.dumps({**BODY, "script": "x"})),) * 2)
    assert _run(model).card is None


def test_the_prompt_names_only_the_catalog():
    for name in (
        "Text",
        "Column",
        "Row",
        "Divider",
        "CheckBox",
        "TextField",
        "ChoicePicker",
        "Button",
    ):
        assert name in COMPOSE_PROMPT
    assert "Image" not in COMPOSE_PROMPT.replace("no image", "")
