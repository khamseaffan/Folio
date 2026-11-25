"""The research plan card from the chat to the run, through the routes with scripted models."""

import json
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from app import turn
from app.bot import default_bot
from app.db import connect
from app.message import insert_message
from app.model import FakeModel, ModelSet, Reply, ToolCall
from app.operations import agent_tools
from app.plan_card import initial_values, parse_card, render_answer

# isort: split
from test_card_routes import Who, _drop

GOOD = json.loads(
    (Path(__file__).resolve().parents[2] / "frontend/lib/a2ui/fixtures/good-plan.json").read_text()
)
CARD = parse_card(GOOD)
BODY = json.dumps(
    {
        "components": GOOD["createSurface"]["components"],
        "dataModel": GOOD["createSurface"]["dataModel"],
    }
)
QUESTION = "How do heat pumps compare with gas?"
CONFIRMED = {**initial_values(CARD), "depth": ["deep"], "q2inc": False, "notes": "Add the UK"}


def _calls(*calls: ToolCall) -> Reply:
    return Reply("", 5, 1, 6, tuple(calls))


@pytest.fixture(autouse=True)
def _quiet(monkeypatch: pytest.MonkeyPatch) -> list[tuple[uuid.UUID, str]]:
    monkeypatch.setattr("app.turn.name_thread", lambda *args, **kwargs: None)
    queued: list[tuple[uuid.UUID, str]] = []
    monkeypatch.setattr(
        "app.queue.enqueue",
        lambda run_id, kind="schedule", client=None: queued.append((run_id, kind)),
    )
    return queued


@pytest.fixture
def who(monkeypatch: pytest.MonkeyPatch) -> Iterator[Who]:
    made = Who(monkeypatch)
    yield made
    _drop(made.email)


def _plans(thread_id: uuid.UUID) -> list[str | None]:
    with connect() as connection:
        rows = connection.execute(
            "SELECT plan FROM run WHERE thread_id = %s AND kind = 'research' ORDER BY created_at",
            (thread_id,),
        ).fetchall()
    return [row[0] for row in rows]


def _show_args() -> dict:
    return {
        "question": QUESTION,
        "plan": "1. Running cost\n2. Cold climates\nOutline: cost, then climate.",
        "clarifying": ["Which country?"],
    }


def test_the_agent_offers_the_card_tool_in_a_chat_and_the_prompt_says_to_use_it():
    assert "show_research_plan" in {tool.name for tool in agent_tools()}
    assert "show_research_plan" in turn.RESEARCH and "start_research" in turn.RESEARCH
    chat = turn._system_prompt(None, None, None, chat=True)
    assert "show_research_plan" in chat
    run_prompt = turn._system_prompt(None, None, None, chat=False)
    assert "show_research_plan" not in run_prompt


def test_the_whole_flow_from_ask_to_card_to_confirm_to_a_run_with_the_confirmed_plan(
    who, monkeypatch, _quiet
):
    # Turn 1: the chat model shows the plan. A second model composes the card.
    composer = FakeModel(script=(Reply(BODY, 100, 200, 300),))
    monkeypatch.setattr("app.model.open_models", lambda: ModelSet.single(composer))
    chat = FakeModel(
        script=(
            _calls(ToolCall("c1", "show_research_plan", _show_args())),
            Reply("Here is the plan. Change anything and confirm.", 5, 1, 6),
        )
    )
    monkeypatch.setattr("app.main.open_model", lambda: chat)
    sent = who.client.post(
        f"/threads/{who.thread_id}/messages", json={"text": "Research heat pumps vs gas"}
    )
    assert sent.status_code == 200

    lines = who.messages()
    card_line = next(line for line in lines if line["kind"] == "plan_card")
    assert card_line["card"]["state"] == "open"
    assert "Plan for your report on heat pumps" in card_line["body"]
    assert len(composer.seen) == 1
    # The tool result told the chat model to wait for the answer.
    result = json.loads(chat.seen[1][0][-1].text)
    assert result["shown"] is True and "start_research" in result["note"]

    # Turn 2: the person confirms. The model passes a paraphrase; code uses the confirmed plan.
    chat2 = FakeModel(
        script=(
            _calls(
                ToolCall("c2", "start_research", {"question": QUESTION, "plan": "my paraphrase"})
            ),
            Reply("Research has started.", 5, 1, 6),
        )
    )
    monkeypatch.setattr("app.main.open_model", lambda: chat2)
    answered = who.client.post(
        f"/threads/{who.thread_id}/cards/{card_line['id']}/answer", json={"values": CONFIRMED}
    )
    assert answered.status_code == 200

    assert _plans(who.thread_id) == [render_answer(CARD, CONFIRMED)]
    assert "Add the UK" in (_plans(who.thread_id)[0] or "")
    assert len(_quiet) == 1 and _quiet[0][1] == "research"
    final = who.messages()
    assert next(line for line in final if line["kind"] == "plan_card")["card"]["state"] == (
        "answered"
    )


def test_a_failed_card_falls_back_to_a_plan_in_text_and_research_still_starts(
    who, monkeypatch, _quiet
):
    composer = FakeModel(script=(Reply("not json", 1, 1, 2), Reply("still not", 1, 1, 2)))
    monkeypatch.setattr("app.model.open_models", lambda: ModelSet.single(composer))
    chat = FakeModel(
        script=(
            _calls(ToolCall("c1", "show_research_plan", _show_args())),
            Reply("1. Running cost\n2. Cold climates\nShall I go ahead?", 5, 1, 6),
        )
    )
    monkeypatch.setattr("app.main.open_model", lambda: chat)
    assert (
        who.client.post(f"/threads/{who.thread_id}/messages", json={"text": "Research it"})
    ).status_code == 200

    lines = who.messages()
    assert [line["kind"] for line in lines] == ["chat", "chat"]
    assert "Shall I go ahead?" in lines[1]["body"]
    result = json.loads(chat.seen[1][0][-1].text)
    assert result["shown"] is False and "plain text" in result["note"]

    # The person says go in the chat, and research starts with the model's own plan, as before.
    chat2 = FakeModel(
        script=(
            _calls(ToolCall("c2", "start_research", {"question": QUESTION, "plan": "1. Cost"})),
            Reply("Started.", 5, 1, 6),
        )
    )
    monkeypatch.setattr("app.main.open_model", lambda: chat2)
    who.client.post(f"/threads/{who.thread_id}/messages", json={"text": "Go"})
    assert _plans(who.thread_id) == ["1. Cost"]
    assert len(_quiet) == 1


def test_a_plan_written_after_the_confirmation_wins_over_the_card(who, monkeypatch, _quiet):
    chat = FakeModel(
        script=(
            _calls(
                ToolCall("c1", "start_research", {"question": QUESTION, "plan": "Changed plan"})
            ),
            Reply("Started.", 5, 1, 6),
        )
    )
    monkeypatch.setattr("app.main.open_model", lambda: chat)
    with connect() as connection:
        from app import card_store

        stored = card_store.insert_card(connection, who.account_id, who.thread_id, "Plan", GOOD)
        assert stored is not None
        with connection.transaction():
            card_store.claim(connection, who.account_id, who.thread_id, stored[0], CONFIRMED, "OLD")
            insert_message(connection, who.account_id, who.thread_id, "person", "chat", "ok")
    who.client.post(f"/threads/{who.thread_id}/messages", json={"text": "Actually change it"})

    assert _plans(who.thread_id) == ["Changed plan"]


def test_a_scheduled_or_handoff_run_never_gets_a_card_or_a_confirmed_plan(who):
    from app.operations import Context, Turn, call

    with connect() as connection:
        from app import card_store

        stored = card_store.insert_card(connection, who.account_id, who.thread_id, "Plan", GOOD)
        assert stored is not None
        with connection.transaction():
            card_store.claim(connection, who.account_id, who.thread_id, stored[0], CONFIRMED, "OLD")
            insert_message(connection, who.account_id, who.thread_id, "person", "chat", "ok")
        context = Context(
            who.thread_id, Turn(opened=set()), bot_id=default_bot(connection, who.account_id)[0]
        )
        for kind in ("schedule", "handoff", "heartbeat"):
            shown = call(
                connection,
                who.account_id,
                context,
                "show_research_plan",
                _show_args(),
                in_run=True,
                run_kind=kind,
            )
            assert shown["ok"] is False and shown["code"] == "unknown"
        started = call(
            connection,
            who.account_id,
            context,
            "start_research",
            {"question": QUESTION},
            in_run=True,
            run_kind="schedule",
        )
        assert started["ok"] is True
    # A run makes its own plan: no plan comes from the card.
    assert _plans(who.thread_id) == [None]


def test_a_broken_card_table_never_blocks_research(who, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("table missing")

    monkeypatch.setattr("app.card_store.confirmed_plan", broken)
    from app.operations import Context, Turn, call

    with connect() as connection:
        started = call(
            connection,
            who.account_id,
            Context(
                who.thread_id,
                Turn(opened=set()),
                bot_id=default_bot(connection, who.account_id)[0],
            ),
            "start_research",
            {"question": QUESTION, "plan": "1. Cost"},
        )
    assert started["ok"] is True
    assert _plans(who.thread_id) == ["1. Cost"]
