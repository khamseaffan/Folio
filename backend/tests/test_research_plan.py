from app.model import FakeModel
from app.research_plan import PLAN_CHARS, make_plan

QUESTION = "How do heat pumps compare with gas boilers for a small house?"


def test_make_plan_returns_the_reply_text():
    model = FakeModel(reply="1. A\n2. B")
    assert make_plan(model.complete, QUESTION) == "1. A\n2. B"


def test_make_plan_cuts_a_long_reply_to_the_limit():
    model = FakeModel(reply="x" * (PLAN_CHARS + 500))
    assert len(make_plan(model.complete, QUESTION)) == PLAN_CHARS


def test_make_plan_of_an_empty_reply_is_empty():
    model = FakeModel(reply="  \n ")
    assert make_plan(model.complete, QUESTION) == ""


def test_make_plan_sends_the_question_and_no_tools():
    model = FakeModel(reply="1. A")
    make_plan(model.complete, QUESTION)
    blocks, tools = model.seen[0]
    assert QUESTION in blocks[0].text
    assert tools == ()


def test_make_plan_strips_null_characters():
    model = FakeModel(reply="1. A\x00B")
    assert make_plan(model.complete, QUESTION) == "1. AB"
