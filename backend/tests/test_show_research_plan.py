import json
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from app import card_store
from app.account import ensure_account
from app.bot import default_bot
from app.db import connect
from app.message import list_messages
from app.model import FakeModel, ModelSet, Reply
from app.operations import OPERATIONS, Context, Turn, agent_tools, call
from app.thread import create_thread

GOOD = json.loads(
    (Path(__file__).resolve().parents[2] / "frontend/lib/a2ui/fixtures/good-plan.json").read_text()
)
BODY = json.dumps(
    {
        "components": GOOD["createSurface"]["components"],
        "dataModel": GOOD["createSurface"]["dataModel"],
    }
)
ARGS = {
    "question": "How do heat pumps compare with gas?",
    "plan": "1. Running cost\n2. Cold climates\nOutline: cost first, then climate.",
    "clarifying": ["Which country?"],
}


def _reply(text: str) -> Reply:
    return Reply(text, 100, 200, 300)


@pytest.fixture
def account() -> Iterator[tuple[uuid.UUID, str]]:
    email = f"showplan-{uuid.uuid4().hex}@example.com"
    account_id = ensure_account(f"local:{email}", email)
    yield account_id, email
    with connect() as connection:
        connection.execute("DELETE FROM account WHERE id = %s", (account_id,))
        connection.execute("DELETE FROM usage WHERE email = %s", (email,))
        connection.execute("DELETE FROM email_limit WHERE email = %s", (email,))


@pytest.fixture
def other() -> Iterator[tuple[uuid.UUID, str]]:
    email = f"showplan-{uuid.uuid4().hex}@example.com"
    account_id = ensure_account(f"local:{email}", email)
    yield account_id, email
    with connect() as connection:
        connection.execute("DELETE FROM account WHERE id = %s", (account_id,))
        connection.execute("DELETE FROM usage WHERE email = %s", (email,))
        connection.execute("DELETE FROM email_limit WHERE email = %s", (email,))


@pytest.fixture
def connection() -> Iterator[psycopg.Connection]:
    with connect() as opened:
        yield opened


def _models(monkeypatch: pytest.MonkeyPatch, model: FakeModel) -> None:
    monkeypatch.setattr("app.model.open_models", lambda: ModelSet.single(model))


def _context(connection, account_id, thread_id, **extra) -> Context:
    return Context(
        thread_id,
        Turn(opened=set()),
        bot_id=default_bot(connection, account_id)[0],
        **extra,
    )


def _thread(connection, account_id) -> uuid.UUID:
    return create_thread(
        connection, account_id, name=None, bot_id=default_bot(connection, account_id)[0]
    )[0]


def _show(connection, account_id, thread_id, **extra):
    return call(
        connection,
        account_id,
        _context(connection, account_id, thread_id),
        "show_research_plan",
        ARGS,
        **extra,
    )


def _usage(email: str) -> list[tuple]:
    with connect() as connection:
        return connection.execute(
            "SELECT operation, input_tokens, output_tokens FROM usage WHERE email = %s", (email,)
        ).fetchall()


def test_a_good_card_is_stored_as_a_message_and_counted_in_usage(account, connection, monkeypatch):
    account_id, email = account
    thread_id = _thread(connection, account_id)
    model = FakeModel(script=(_reply(BODY),))
    _models(monkeypatch, model)

    result = _show(connection, account_id, thread_id)
    connection.commit()

    assert result["ok"] is True and result["shown"] is True
    messages = list_messages(connection, account_id, thread_id)
    assert [(m[4], m[5]) for m in messages] == [("assistant", "plan_card")]
    assert "Plan for your report on heat pumps" in messages[0][6]
    cards = card_store.list_cards(connection, account_id, thread_id)
    assert cards[messages[0][0]][0] == GOOD
    assert _usage(email) == [("chat", 100, 200)]


def test_a_malformed_reply_is_repaired_once_then_the_plain_text_fallback(
    account, connection, monkeypatch
):
    account_id, email = account
    thread_id = _thread(connection, account_id)
    model = FakeModel(script=(_reply("nope"), _reply("still nope")))
    _models(monkeypatch, model)

    result = _show(connection, account_id, thread_id)
    connection.commit()

    assert result["shown"] is False
    assert "plain text" in result["note"]
    assert list_messages(connection, account_id, thread_id) == []
    assert len(model.seen) == 2
    assert len(_usage(email)) == 2


def test_a_reply_that_is_repaired_gives_a_card(account, connection, monkeypatch):
    account_id, _ = account
    thread_id = _thread(connection, account_id)
    _models(monkeypatch, FakeModel(script=(_reply("nope"), _reply(BODY))))
    assert _show(connection, account_id, thread_id)["shown"] is True


def test_a_failing_model_or_store_means_no_card_and_never_an_error(
    account, connection, monkeypatch
):
    account_id, email = account
    thread_id = _thread(connection, account_id)

    def broken():
        raise RuntimeError("no key")

    monkeypatch.setattr("app.model.open_models", broken)
    assert _show(connection, account_id, thread_id)["shown"] is False

    _models(monkeypatch, FakeModel(script=(_reply(BODY),)))

    def refuse(*args, **kwargs):
        raise psycopg.errors.CheckViolation("kind not allowed")

    monkeypatch.setattr("app.card_store.insert_card", refuse)
    result = _show(connection, account_id, thread_id)
    connection.commit()
    assert result["ok"] is True and result["shown"] is False
    # The call was made, so it is counted even though nothing could be stored.
    assert len(_usage(email)) == 1
    assert list_messages(connection, account_id, thread_id) == []


def test_a_capped_account_makes_no_model_call(account, connection, monkeypatch):
    account_id, email = account
    thread_id = _thread(connection, account_id)
    connection.execute("UPDATE email_limit SET token_cap = 0 WHERE email = %s", (email,))
    model = FakeModel(script=(_reply(BODY),))
    _models(monkeypatch, model)

    assert _show(connection, account_id, thread_id)["shown"] is False
    assert model.seen == []


def test_the_tool_is_never_offered_or_run_in_a_scheduled_handoff_or_heartbeat_run(
    account, connection, monkeypatch
):
    account_id, _ = account
    thread_id = _thread(connection, account_id)
    model = FakeModel(script=(_reply(BODY),))
    _models(monkeypatch, model)

    assert "show_research_plan" in {tool.name for tool in agent_tools()}
    assert OPERATIONS["show_research_plan"].chat_only is True
    for kind in (None, "schedule", "handoff", "heartbeat"):
        assert "show_research_plan" not in {
            tool.name for tool in agent_tools(in_run=True, run_kind=kind)
        }
        refused = call(
            connection,
            account_id,
            _context(connection, account_id, thread_id),
            "show_research_plan",
            ARGS,
            in_run=True,
            run_kind=kind,
        )
        assert refused["ok"] is False and refused["code"] == "unknown"
    assert model.seen == []
    assert list_messages(connection, account_id, thread_id) == []


def test_another_accounts_thread_is_not_found(account, other, connection, monkeypatch):
    account_id, _ = account
    other_id, _ = other
    their_thread = _thread(connection, other_id)
    model = FakeModel(script=(_reply(BODY),))
    _models(monkeypatch, model)

    result = call(
        connection,
        account_id,
        _context(connection, account_id, their_thread),
        "show_research_plan",
        ARGS,
    )
    assert result["ok"] is False and result["code"] == "not_found"
    assert model.seen == []


@pytest.mark.parametrize(
    "bad",
    [
        {"question": "", "plan": "x"},
        {"question": "q", "plan": ""},
        {"question": "q", "plan": "x" * 6001},
        {"question": "q", "plan": "p", "clarifying": ["a"] * 5},
        {"question": "q", "plan": "p", "clarifying": ["a" * 201]},
        {"question": "q", "plan": "p", "extra": 1},
    ],
)
def test_bad_input_is_refused_without_a_model_call(account, connection, monkeypatch, bad):
    account_id, _ = account
    thread_id = _thread(connection, account_id)
    model = FakeModel(script=(_reply(BODY),))
    _models(monkeypatch, model)
    result = call(
        connection,
        account_id,
        _context(connection, account_id, thread_id),
        "show_research_plan",
        bad,
    )
    assert result["ok"] is False
    assert model.seen == []
