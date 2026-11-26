import uuid
from collections.abc import Iterator

import psycopg
import pytest
from app import handoff, operations
from app.account import ensure_account
from app.bot import create_bot, current_thread, default_bot, delete_bot, rename_bot
from app.db import connect
from app.knowledge_file import put_file
from app.message import list_messages
from app.model import FakeModel, Reply, ToolCall
from app.operations import Context, Turn
from app.run import create_run, get_run
from app.scheduled import execute
from app.turn import _CAPPED, _STOPPED, select_blocks
from tests.thread_helpers import delete_thread

TEXT = "handoff-text-find-flights-otter"
RESULT = "handoff-result-wording-wren"
FOLIO_SECRET = "folio-private-note-badger"
FOLIO_PROFILE = "folio-own-profile-marten"
ANN_PROFILE = "ann-own-profile-vole"


def _new_account() -> tuple[uuid.UUID, str]:
    email = f"handoff-{uuid.uuid4().hex}@example.com"
    return ensure_account(f"local:{email}", email), email


def _remove(account_id: uuid.UUID, email: str) -> None:
    with connect() as connection:
        connection.execute("DELETE FROM account WHERE id = %s", (account_id,))
        connection.execute("DELETE FROM usage WHERE email = %s", (email,))
        connection.execute("DELETE FROM email_limit WHERE email = %s", (email,))


@pytest.fixture
def account() -> Iterator[tuple[uuid.UUID, str]]:
    created = _new_account()
    yield created
    _remove(*created)


@pytest.fixture
def other() -> Iterator[tuple[uuid.UUID, str]]:
    created = _new_account()
    yield created
    _remove(*created)


@pytest.fixture
def connection() -> Iterator[psycopg.Connection]:
    with connect() as opened:
        opened.autocommit = True
        yield opened


@pytest.fixture
def enqueued(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    collected: list[uuid.UUID] = []
    monkeypatch.setattr("app.scheduled.enqueue", collected.append)
    return collected


def _team(connection, account_id):
    folio = default_bot(connection, account_id)
    ann = create_bot(connection, account_id, "Ann", "Plans trips.")
    return folio, ann


def _chat_context(connection, account_id, bot_row, turn=None):
    thread = current_thread(connection, account_id, bot_row[0])
    return Context(thread[0], turn if turn is not None else Turn(), bot_id=bot_row[0])


def _run_context(run, turn=None):
    return Context(run[2], turn if turn is not None else Turn(), bot_id=run[13], run=run)


def _send(connection, account_id, context, target, text=TEXT, in_run=False):
    return operations.call(
        connection, account_id, context, "message_bot", {"bot": target, "text": text}, in_run
    )


def _messages(connection, account_id, bot_id):
    thread = current_thread(connection, account_id, bot_id)
    rows = list_messages(connection, account_id, thread[0]) or []
    # role, kind, body, peer_name, run_id
    return [(row[4], row[5], row[6], row[8], row[3]) for row in rows]


def _handoff_runs(connection, account_id):
    return connection.execute(
        "SELECT id, kind, status, bot_id, from_bot_id, depth, task, thread_id FROM run "
        "WHERE account_id = %s AND kind = 'handoff' ORDER BY created_at",
        (account_id,),
    ).fetchall()


def _all_messages(connection, account_id):
    return connection.execute(
        "SELECT kind, body FROM message WHERE account_id = %s ORDER BY created_at",
        (account_id,),
    ).fetchall()


def _tool(name, arguments, call_id="c1"):
    return Reply("", 5, 1, 6, (ToolCall(call_id, name, arguments),))


class _PromptModel(FakeModel):
    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.prompts: list[str] = []

    def stream(self, prompt, blocks, tools=()):
        self.prompts.append(prompt)
        return super().stream(prompt, blocks, tools)


def _handoff_run(connection, account_id, target, sender, depth):
    thread = current_thread(connection, account_id, target[0])
    run = create_run(
        connection, account_id, thread[0], None, "handoff", TEXT,
        bot_id=target[0], from_bot_id=sender[0], depth=depth,
    )  # fmt: skip
    assert run is not None
    return run


def test_message_bot_writes_both_inline_events_and_queues_a_run(connection, account, enqueued):
    account_id, _ = account
    folio, ann = _team(connection, account_id)

    result = _send(connection, account_id, _chat_context(connection, account_id, folio), "ann")

    assert result["ok"] is True
    assert "delivered" in result["note"] and "own conversation" in result["note"]
    runs = _handoff_runs(connection, account_id)
    ann_thread = current_thread(connection, account_id, ann[0])
    assert len(runs) == 1
    run_id = runs[0][0]
    assert runs[0][1:] == ("handoff", "queued", ann[0], folio[0], 1, TEXT, ann_thread[0])
    assert enqueued == [run_id]
    assert _messages(connection, account_id, folio[0]) == [
        ("assistant", "handoff_out", TEXT, "Ann", None)
    ]
    assert _messages(connection, account_id, ann[0]) == [
        ("person", "handoff_in", TEXT, "Folio", run_id)
    ]


def test_the_bot_is_named_without_regard_to_case_or_spaces(connection, account, enqueued):
    account_id, _ = account
    folio, ann = _team(connection, account_id)

    result = _send(connection, account_id, _chat_context(connection, account_id, folio), " ANN ")

    assert result["ok"] is True
    assert [row[3] for row in _handoff_runs(connection, account_id)] == [ann[0]]


def test_the_receiving_run_replies_in_the_target_thread(connection, account, enqueued):
    account_id, email = account
    folio, ann = _team(connection, account_id)
    put_file(connection, account_id, "profile.md", ANN_PROFILE, ann[0])
    _send(connection, account_id, _chat_context(connection, account_id, folio), "Ann")
    run_id = _handoff_runs(connection, account_id)[0][0]
    model = _PromptModel(reply=RESULT, input_tokens=3, output_tokens=2, total_tokens=5)

    assert execute(run_id, model) == "ready"

    prompt = model.prompts[0]
    assert "Your name is Ann." in prompt and ANN_PROFILE in prompt
    assert handoff.HANDOFF_RULE in prompt
    first = model.seen[0][0][0]
    assert first.role == "person"
    assert first.text == handoff.incoming_text("Folio", TEXT)
    assert "not from the person" in first.text
    assert _messages(connection, account_id, ann[0]) == [
        ("person", "handoff_in", TEXT, "Folio", run_id),
        ("assistant", "result", RESULT, None, run_id),
    ]
    # The sender's thread holds only the line it sent.
    assert [row[1] for row in _messages(connection, account_id, folio[0])] == ["handoff_out"]
    assert get_run(connection, run_id)[5] == "ready"
    usage = connection.execute(
        "SELECT bot_id, run_id FROM usage WHERE email = %s", (email,)
    ).fetchall()
    assert usage == [(ann[0], run_id)]


def test_a_handoff_carries_only_the_text_and_never_the_senders_notes(connection, account, enqueued):
    account_id, _ = account
    folio, ann = _team(connection, account_id)
    put_file(connection, account_id, "secret.md", FOLIO_SECRET, folio[0])
    put_file(connection, account_id, "profile.md", FOLIO_PROFILE, folio[0])
    _send(connection, account_id, _chat_context(connection, account_id, folio), "Ann")
    run_id = _handoff_runs(connection, account_id)[0][0]
    model = _PromptModel(
        script=(
            _tool("read_knowledge", {"name": "secret.md"}, "c1"),
            Reply(RESULT, 1, 1, 2),
        )
    )

    assert execute(run_id, model) == "ready"

    ann_thread = current_thread(connection, account_id, ann[0])
    assert {row[6] for row in list_messages(connection, account_id, ann_thread[0])} == {
        TEXT,
        RESULT,
    }
    assert get_run(connection, run_id)[6] == TEXT
    seen = "\n".join(
        [*model.prompts, *(block.text for blocks, _ in model.seen for block in blocks)]
    )
    assert FOLIO_SECRET not in seen and FOLIO_PROFILE not in seen
    read = [block for block in model.seen[1][0] if block.role == "tool"]
    assert '"not_found"' in read[-1].text


def test_a_reply_by_handoff_goes_one_level_deeper(connection, account, enqueued):
    account_id, _ = account
    folio, ann = _team(connection, account_id)
    _send(connection, account_id, _chat_context(connection, account_id, folio), "Ann")
    first = _handoff_runs(connection, account_id)[0][0]
    model = FakeModel(
        script=(
            _tool("message_bot", {"bot": "Folio", "text": "Here are the flights."}, "c1"),
            Reply(RESULT, 1, 1, 2),
        )
    )

    assert execute(first, model) == "ready"

    runs = _handoff_runs(connection, account_id)
    assert len(runs) == 2
    folio_thread = current_thread(connection, account_id, folio[0])
    assert runs[1][1:] == (
        "handoff", "queued", folio[0], ann[0], 2, "Here are the flights.", folio_thread[0]
    )  # fmt: skip
    assert enqueued == [first, runs[1][0]]
    assert _messages(connection, account_id, ann[0]) == [
        ("person", "handoff_in", TEXT, "Folio", first),
        ("assistant", "handoff_out", "Here are the flights.", "Folio", first),
        ("assistant", "result", RESULT, None, first),
    ]
    assert _messages(connection, account_id, folio[0]) == [
        ("assistant", "handoff_out", TEXT, "Ann", None),
        ("person", "handoff_in", "Here are the flights.", "Ann", runs[1][0]),
    ]


def test_a_chain_of_four_is_refused(connection, account, enqueued):
    account_id, _ = account
    folio, ann = _team(connection, account_id)
    third = _handoff_run(connection, account_id, ann, folio, 3)

    result = _send(connection, account_id, _run_context(third), "Folio", in_run=True)

    assert result == {"ok": False, "code": "limit", "error": handoff.TOO_DEEP}
    assert [row[0] for row in _handoff_runs(connection, account_id)] == [third[0]]
    assert _all_messages(connection, account_id) == []
    assert enqueued == []

    second = _handoff_run(connection, account_id, ann, folio, 2)
    allowed = _send(connection, account_id, _run_context(second), "Folio", in_run=True)
    assert allowed["ok"] is True
    assert _handoff_runs(connection, account_id)[-1][5] == 3


def test_refusal_answers_none_when_allowed_and_a_sentence_when_not(connection, account):
    account_id, _ = account
    folio, ann = _team(connection, account_id)
    deep = _handoff_run(connection, account_id, ann, folio, 3)

    assert handoff.refusal(connection, account_id, folio[0], ann[0], None, 0) is None
    assert handoff.refusal(connection, account_id, folio[0], folio[0], None, 0) == handoff.SELF
    assert handoff.refusal(connection, account_id, ann[0], folio[0], deep, 0) == handoff.TOO_DEEP
    assert (
        handoff.refusal(connection, account_id, folio[0], ann[0], None, 5) == handoff.TOO_MANY_SENT
    )
    assert (
        handoff.refusal(connection, account_id, folio[0], uuid.uuid4(), None, 0)
        == handoff.UNKNOWN_BOT
    )


def test_a_bot_cannot_message_itself(connection, account, enqueued):
    account_id, _ = account
    folio, _ann = _team(connection, account_id)

    result = _send(connection, account_id, _chat_context(connection, account_id, folio), "folio")

    assert result == {"ok": False, "code": "invalid", "error": handoff.SELF}
    assert _handoff_runs(connection, account_id) == []
    assert _all_messages(connection, account_id) == []
    assert enqueued == []


def test_an_unknown_bot_is_refused(connection, account, other, enqueued):
    account_id, _ = account
    other_id, _ = other
    folio, _ann = _team(connection, account_id)
    zed = create_bot(connection, other_id, "Zed")
    context = _chat_context(connection, account_id, folio)

    nobody = _send(connection, account_id, context, "Nobody")
    # A bot of another account looks the same as one that does not exist.
    foreign = _send(connection, account_id, context, "Zed")

    assert nobody == {"ok": False, "code": "not_found", "error": handoff.UNKNOWN_BOT}
    assert foreign == nobody
    for owner in (account_id, other_id):
        assert _handoff_runs(connection, owner) == []
        assert _all_messages(connection, owner) == []
    assert handoff.refusal(connection, account_id, folio[0], zed[0], None, 0) == (
        handoff.UNKNOWN_BOT
    )
    assert enqueued == []


def test_another_accounts_bot_cannot_be_reached_by_send(connection, account, other, enqueued):
    account_id, _ = account
    other_id, _ = other
    folio, _ann = _team(connection, account_id)
    zed = create_bot(connection, other_id, "Zed")

    sent = handoff.send(connection, account_id, folio, zed, TEXT, None)

    assert sent == handoff.UNKNOWN_BOT
    for owner in (account_id, other_id):
        assert _handoff_runs(connection, owner) == []
        assert _all_messages(connection, owner) == []


def test_the_sixth_handoff_in_a_run_is_refused(connection, account, enqueued):
    account_id, _ = account
    folio, ann = _team(connection, account_id)
    run = _handoff_run(connection, account_id, ann, folio, 1)
    context = _run_context(run)

    results = [_send(connection, account_id, context, "Folio", in_run=True) for _ in range(6)]

    assert [result["ok"] for result in results] == [True] * 5 + [False]
    assert results[5] == {"ok": False, "code": "limit", "error": handoff.TOO_MANY_SENT}
    # A later attempt of the same run has a fresh turn, and is still held by what was sent.
    again = _send(connection, account_id, _run_context(run), "Folio", in_run=True)
    assert again == results[5]
    assert len(_handoff_runs(connection, account_id)) == 1 + 5


def test_the_sixth_handoff_in_a_chat_turn_is_refused(connection, account, enqueued):
    account_id, _ = account
    folio, _ann = _team(connection, account_id)
    turn = Turn()
    context = _chat_context(connection, account_id, folio, turn)

    results = [_send(connection, account_id, context, "Ann") for _ in range(6)]

    assert [result["ok"] for result in results] == [True] * 5 + [False]
    assert results[5]["error"] == handoff.TOO_MANY_SENT
    assert turn.handoffs == 5
    # The next chat turn may send again.
    fresh = _send(connection, account_id, _chat_context(connection, account_id, folio), "Ann")
    assert fresh["ok"] is True


def test_the_21st_handoff_received_in_an_hour_is_refused(connection, account, enqueued):
    account_id, _ = account
    folio, ann = _team(connection, account_id)
    bo = create_bot(connection, account_id, "Bo")
    for _ in range(20):
        _handoff_run(connection, account_id, ann, bo, 1)
    # Finished, so only the per-bot hourly count holds them, not the account's open bound.
    connection.execute("UPDATE run SET status = 'ready' WHERE account_id = %s", (account_id,))

    refused = _send(connection, account_id, _chat_context(connection, account_id, folio), "Ann")

    assert refused == {"ok": False, "code": "limit", "error": handoff.TOO_MANY_RECEIVED}
    assert len(_handoff_runs(connection, account_id)) == 20
    assert _all_messages(connection, account_id) == []
    # Another bot is not held by Ann's count.
    assert _send(connection, account_id, _chat_context(connection, account_id, folio), "Bo")["ok"]
    # Handoffs older than an hour no longer count.
    connection.execute(
        "UPDATE run SET created_at = now() - interval '61 minutes' "
        "WHERE account_id = %s AND bot_id = %s",
        (account_id, ann[0]),
    )
    assert _send(connection, account_id, _chat_context(connection, account_id, folio), "Ann")["ok"]


def test_a_capped_account_cannot_hand_off(connection, account, enqueued):
    account_id, email = account
    folio, _ann = _team(connection, account_id)
    connection.execute("UPDATE email_limit SET token_cap = 0 WHERE email = %s", (email,))

    result = _send(connection, account_id, _chat_context(connection, account_id, folio), "Ann")

    assert result == {"ok": False, "code": "limit", "error": _CAPPED}
    assert _handoff_runs(connection, account_id) == []
    assert _all_messages(connection, account_id) == []
    assert enqueued == []


def test_a_stopped_account_cannot_hand_off(connection, account, enqueued):
    account_id, email = account
    folio, _ann = _team(connection, account_id)
    connection.execute("UPDATE email_limit SET stopped = true WHERE email = %s", (email,))

    result = _send(connection, account_id, _chat_context(connection, account_id, folio), "Ann")

    assert result == {"ok": False, "code": "limit", "error": _STOPPED}
    assert _handoff_runs(connection, account_id) == []
    assert _all_messages(connection, account_id) == []
    assert enqueued == []


@pytest.mark.parametrize("text", ["", "   ", "x" * 4_001, "bad\x00text"])
def test_empty_or_over_long_text_is_refused(connection, account, enqueued, text):
    account_id, _ = account
    folio, _ann = _team(connection, account_id)

    result = _send(
        connection, account_id, _chat_context(connection, account_id, folio), "Ann", text
    )

    assert result == {"ok": False, "code": "invalid", "error": handoff.BAD_TEXT}
    assert "4,000" in handoff.BAD_TEXT
    assert _handoff_runs(connection, account_id) == []
    assert _all_messages(connection, account_id) == []


def test_text_of_exactly_the_limit_is_sent(connection, account, enqueued):
    account_id, _ = account
    folio, _ann = _team(connection, account_id)
    text = "y" * handoff.TEXT_LIMIT

    result = _send(
        connection, account_id, _chat_context(connection, account_id, folio), "Ann", text
    )

    assert result["ok"] is True
    assert _handoff_runs(connection, account_id)[0][6] == text


def test_peer_name_survives_a_rename_and_a_delete(connection, account, enqueued):
    account_id, _ = account
    folio, ann = _team(connection, account_id)
    _send(connection, account_id, _chat_context(connection, account_id, folio), "Ann")

    rename_bot(connection, account_id, folio[0], "Fred")
    assert [row[3] for row in _messages(connection, account_id, ann[0])] == ["Folio"]
    assert delete_bot(connection, account_id, ann[0]) is True

    assert _messages(connection, account_id, folio[0]) == [
        ("assistant", "handoff_out", TEXT, "Ann", None)
    ]


def test_a_handoff_run_does_not_stop_to_ask(connection, account, enqueued):
    account_id, _ = account
    folio, ann = _team(connection, account_id)
    _send(connection, account_id, _chat_context(connection, account_id, folio), "Ann")
    run_id = _handoff_runs(connection, account_id)[0][0]
    model = _PromptModel(reply="Should I book it?")

    assert execute(run_id, model) == "ready"

    prompt = model.prompts[0]
    assert "Do not ask a question." in prompt
    assert "never stands in for the person's confirmation" in prompt
    tools = {spec.name for spec in model.seen[0][1]}
    assert "message_bot" in tools
    assert not tools & {"write_schedule", "create_bot", "delete_bot", "delete_file"}
    kinds = [row[1] for row in _messages(connection, account_id, ann[0])]
    assert kinds == ["handoff_in", "result"]
    assert get_run(connection, run_id)[5] == "ready"


def test_message_bot_is_offered_in_chat_and_in_runs():
    for in_run in (False, True):
        names = {spec.name for spec in operations.agent_tools(in_run=in_run)}
        assert "message_bot" in names


def test_a_handoff_to_a_bot_with_no_current_thread_makes_one(connection, account, enqueued):
    account_id, _ = account
    folio, ann = _team(connection, account_id)
    connection.execute("UPDATE bot SET current_thread_id = NULL WHERE id = %s", (ann[0],))

    result = _send(connection, account_id, _chat_context(connection, account_id, folio), "Ann")

    assert result["ok"] is True
    fresh = current_thread(connection, account_id, ann[0])
    assert [row[1] for row in _messages(connection, account_id, ann[0])] == ["handoff_in"]
    assert _handoff_runs(connection, account_id)[0][7] == fresh[0]


def test_a_handoff_whose_thread_was_deleted_still_answers(connection, account, enqueued):
    account_id, _ = account
    folio, ann = _team(connection, account_id)
    _send(connection, account_id, _chat_context(connection, account_id, folio), "Ann")
    run_id = _handoff_runs(connection, account_id)[0][0]
    delete_thread(connection, account_id, current_thread(connection, account_id, ann[0])[0])

    assert execute(run_id, FakeModel(reply=RESULT)) == "ready"

    assert _messages(connection, account_id, ann[0]) == [
        ("person", "handoff_in", TEXT, "Folio", run_id),
        ("assistant", "result", RESULT, None, run_id),
    ]


def test_handoff_lines_reach_the_model_as_labeled_person_blocks(connection, account, enqueued):
    account_id, _ = account
    folio, ann = _team(connection, account_id)
    _send(connection, account_id, _chat_context(connection, account_id, folio), "Ann")
    thread = current_thread(connection, account_id, folio[0])

    blocks, omitted = select_blocks(
        "p", list_messages(connection, account_id, thread[0]), FakeModel()
    )

    assert omitted == []
    assert [(block.role, block.text) for block in blocks] == [
        ("person", handoff.outgoing_text("Ann", TEXT))
    ]
    ann_thread = current_thread(connection, account_id, ann[0])
    ann_blocks, _ = select_blocks(
        "p", list_messages(connection, account_id, ann_thread[0]), FakeModel()
    )
    assert [(block.role, block.text) for block in ann_blocks] == [
        ("person", handoff.incoming_text("Folio", TEXT))
    ]


def test_the_thread_route_answers_the_true_kinds_with_the_peer(connection, account, enqueued):
    from app.main import _message_item

    account_id, _ = account
    folio, ann = _team(connection, account_id)
    _send(connection, account_id, _chat_context(connection, account_id, folio), "Ann")
    sent = list_messages(
        connection, account_id, current_thread(connection, account_id, folio[0])[0]
    )
    got = list_messages(connection, account_id, current_thread(connection, account_id, ann[0])[0])

    out_item = _message_item(sent[0])
    in_item = _message_item(got[0])

    assert out_item == {
        "id": str(sent[0][0]),
        "role": "assistant",
        "kind": "handoff_out",
        "body": TEXT,
        "created_at": sent[0][7].isoformat(),
        "peer_name": "Ann",
    }
    assert in_item == {
        "id": str(got[0][0]),
        "role": "person",
        "kind": "handoff_in",
        "body": TEXT,
        "created_at": got[0][7].isoformat(),
        "peer_name": "Folio",
    }
    # The stored rows keep their real kinds.
    assert (sent[0][4], sent[0][5]) == ("assistant", "handoff_out")
    assert (got[0][4], got[0][5]) == ("person", "handoff_in")


def test_a_handoff_and_its_result_reach_the_next_chat_turn_in_order(connection, account, enqueued):
    account_id, _ = account
    folio, ann = _team(connection, account_id)
    _send(connection, account_id, _chat_context(connection, account_id, folio), "Ann")
    run_id = _handoff_runs(connection, account_id)[0][0]
    assert execute(run_id, FakeModel(reply=RESULT)) == "ready"
    thread = current_thread(connection, account_id, ann[0])

    blocks, omitted = select_blocks(
        "p", list_messages(connection, account_id, thread[0]), FakeModel()
    )

    # The answer follows the request, so the request is never left looking open.
    assert omitted == []
    assert [(block.role, block.text) for block in blocks] == [
        ("person", handoff.incoming_text("Folio", TEXT)),
        ("assistant", RESULT),
    ]


# Account-wide bounds, so one account's handoffs cannot fill the shared run queue.


def _open_runs(connection, account_id, target, sender, count, status="queued"):
    made = [_handoff_run(connection, account_id, target, sender, 1) for _ in range(count)]
    connection.execute(
        "UPDATE run SET status = %s WHERE id = ANY(%s)", (status, [run[0] for run in made])
    )
    return made


@pytest.mark.parametrize("status", ["queued", "working"])
def test_the_ninth_open_handoff_of_an_account_is_refused(connection, account, enqueued, status):
    account_id, _ = account
    folio, ann = _team(connection, account_id)
    bo = create_bot(connection, account_id, "Bo")
    cy = create_bot(connection, account_id, "Cy")
    # Seven open handoff runs spread over two bots, under each bot's own limits.
    _open_runs(connection, account_id, ann, bo, 4, status)
    _open_runs(connection, account_id, bo, ann, 3, status)
    before = {row[0] for row in _handoff_runs(connection, account_id)}

    eighth = _send(connection, account_id, _chat_context(connection, account_id, folio), "Cy")
    ninth = _send(connection, account_id, _chat_context(connection, account_id, folio), "Cy")

    assert eighth["ok"] is True
    assert ninth == {"ok": False, "code": "limit", "error": handoff.TOO_MANY_OPEN}
    runs = _handoff_runs(connection, account_id)
    added = [row for row in runs if row[0] not in before]
    assert [(row[3], row[4]) for row in added] == [(cy[0], folio[0])]
    # Only the eighth wrote its two lines; the refused ninth wrote nothing.
    assert _all_messages(connection, account_id) == [("handoff_out", TEXT), ("handoff_in", TEXT)]
    assert len(runs) == 8


def test_a_finished_handoff_frees_a_slot(connection, account, enqueued):
    account_id, _ = account
    folio, ann = _team(connection, account_id)
    bo = create_bot(connection, account_id, "Bo")
    made = _open_runs(connection, account_id, ann, bo, 8)
    refused = _send(connection, account_id, _chat_context(connection, account_id, folio), "Bo")
    assert refused["error"] == handoff.TOO_MANY_OPEN

    connection.execute("UPDATE run SET status = 'ready' WHERE id = %s", (made[0][0],))

    sent = _send(connection, account_id, _chat_context(connection, account_id, folio), "Bo")
    assert sent["ok"] is True
    assert len(_handoff_runs(connection, account_id)) == 9


def test_another_accounts_open_handoffs_do_not_hold_this_one(connection, account, other, enqueued):
    account_id, _ = account
    other_id, _ = other
    folio, _ann = _team(connection, account_id)
    o_folio, o_ann = _team(connection, other_id)
    _open_runs(connection, other_id, o_ann, o_folio, 8)

    sent = _send(connection, account_id, _chat_context(connection, account_id, folio), "Ann")

    assert sent["ok"] is True
    # The other account stays held by its own count.
    held = _send(connection, other_id, _chat_context(connection, other_id, o_folio), "Ann")
    assert held["error"] == handoff.TOO_MANY_OPEN


def test_the_61st_handoff_of_an_account_in_an_hour_is_refused(connection, account, enqueued):
    account_id, _ = account
    folio, ann = _team(connection, account_id)
    bo = create_bot(connection, account_id, "Bo")
    cy = create_bot(connection, account_id, "Cy")
    di = create_bot(connection, account_id, "Di")
    # Sixty finished handoffs in the last hour, twenty to each of three bots.
    for target in (ann, bo, cy):
        _open_runs(connection, account_id, target, folio, 20, "ready")

    refused = _send(connection, account_id, _chat_context(connection, account_id, folio), "Di")

    assert refused == {"ok": False, "code": "limit", "error": handoff.TOO_MANY_IN_HOUR}
    assert len(_handoff_runs(connection, account_id)) == 60
    assert _all_messages(connection, account_id) == []
    # Handoffs older than an hour no longer count.
    connection.execute(
        "UPDATE run SET created_at = now() - interval '61 minutes' WHERE account_id = %s",
        (account_id,),
    )
    sent = _send(connection, account_id, _chat_context(connection, account_id, folio), "Di")
    assert sent["ok"] is True
    assert [row[3] for row in _handoff_runs(connection, account_id)][-1] == di[0]


# Two senders at the same instant, each on its own connection with its own transaction.


def _race(account_id, pairs, monkeypatch, counter_name):
    """Send each (sender, target) pair from its own thread and connection at once.

    The named counter waits for the other sender after it has counted, so without the lock
    that orders the two sends both would count before either wrote. With the lock, the second
    sender cannot count until the first committed, the wait times out, and the counts stay exact.
    """
    import threading

    barrier = threading.Barrier(len(pairs), timeout=2)
    counted = getattr(handoff, counter_name)

    def slow(*args, **kwargs):
        value = counted(*args, **kwargs)
        try:
            barrier.wait()
        except threading.BrokenBarrierError:
            pass
        return value

    monkeypatch.setattr(handoff, counter_name, slow)
    outcomes: list[object] = [None] * len(pairs)

    def one(index, sender, target):
        try:
            with connect() as opened:
                # A regression that deadlocks or waits on a lock fails fast instead of hanging.
                opened.execute("SET lock_timeout = '10s'")
                outcomes[index] = handoff.send(opened, account_id, sender, target, TEXT, None)
        except Exception as error:  # noqa: BLE001
            outcomes[index] = error

    threads = [
        threading.Thread(target=one, args=(index, sender, target))
        for index, (sender, target) in enumerate(pairs)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert not any(thread.is_alive() for thread in threads)
    return outcomes


def _whole(connection, account_id):
    """Every handoff run of the account with whether its received line was written."""
    return connection.execute(
        """
        SELECT r.id, r.bot_id, r.from_bot_id,
               (SELECT count(*) FROM message m
                WHERE m.run_id = r.id AND m.kind = 'handoff_in') AS received
        FROM run r
        WHERE r.account_id = %s
          AND r.kind = 'handoff'
        ORDER BY r.created_at
        """,
        (account_id,),
    ).fetchall()


def test_two_senders_to_one_bot_at_once_keep_its_hourly_count_exact(
    connection, account, enqueued, monkeypatch
):
    account_id, _ = account
    folio, ann = _team(connection, account_id)
    bo = create_bot(connection, account_id, "Bo")
    cy = create_bot(connection, account_id, "Cy")
    for _ in range(19):
        _handoff_run(connection, account_id, ann, cy, 1)
    connection.execute("UPDATE run SET status = 'ready' WHERE account_id = %s", (account_id,))

    outcomes = _race(account_id, [(folio, ann), (bo, ann)], monkeypatch, "_received_in_hour")

    sent = [outcome for outcome in outcomes if not isinstance(outcome, (str, Exception))]
    assert len(sent) == 1
    assert [outcome for outcome in outcomes if isinstance(outcome, str)] == [
        handoff.TOO_MANY_RECEIVED
    ]
    runs = _whole(connection, account_id)
    assert len(runs) == 20
    # No row is half-written: the one new run has its received line, and the sender its sent one.
    new = [row for row in runs if row[0] == sent[0][0]]
    assert [(row[1], row[3]) for row in new] == [(ann[0], 1)]
    out = connection.execute(
        "SELECT count(*) FROM message WHERE account_id = %s AND kind = 'handoff_out'",
        (account_id,),
    ).fetchone()
    assert out == (1,)


def test_two_senders_to_different_bots_at_once_keep_the_account_open_count_exact(
    connection, account, enqueued, monkeypatch
):
    account_id, _ = account
    folio, ann = _team(connection, account_id)
    bo = create_bot(connection, account_id, "Bo")
    cy = create_bot(connection, account_id, "Cy")
    di = create_bot(connection, account_id, "Di")
    _open_runs(connection, account_id, ann, folio, 7)

    outcomes = _race(account_id, [(folio, bo), (cy, di)], monkeypatch, "_account_handoffs")

    sent = [outcome for outcome in outcomes if not isinstance(outcome, (str, Exception))]
    assert len(sent) == 1
    assert [outcome for outcome in outcomes if isinstance(outcome, str)] == [handoff.TOO_MANY_OPEN]
    runs = _whole(connection, account_id)
    assert len(runs) == 8
    assert all(row[3] == 1 for row in runs if row[0] == sent[0][0])
    assert {row[0] for row in runs if row[3] == 0} == {
        row[0] for row in runs if row[0] != sent[0][0]
    }


def test_a_current_thread_repair_and_a_send_at_once_do_not_deadlock(
    connection, account, enqueued, monkeypatch
):
    """A repair (a bot that lost its current thread) and a send to that bot, interleaved.

    The repair pauses after taking its locks and before it inserts the new thread; the send
    starts in that pause. Every writer takes the account row first, then bot rows, so the send
    waits for the repair to commit. With the bot row taken first, the repair's insert would wait
    on the send's account lock while the send waits on the bot row, and Postgres would abort one
    side with a deadlock error. Both connections run one transaction each, with a lock timeout,
    so a regression fails fast instead of hanging.
    """
    import threading
    import time

    from app import bot as bot_module

    account_id, _ = account
    folio, ann = _team(connection, account_id)
    connection.execute(
        "UPDATE bot SET current_thread_id = NULL WHERE id = %s AND account_id = %s",
        (ann[0], account_id),
    )
    ann_lost = (*ann[:4], None, ann[5])
    paused = threading.Event()
    real_create = bot_module.thread.create_thread
    first = [True]

    def slow_create(*args, **kwargs):
        if first[0]:
            first[0] = False
            paused.set()
            # Long enough for the send to take every lock it can before the insert.
            time.sleep(1.5)
        return real_create(*args, **kwargs)

    monkeypatch.setattr(bot_module.thread, "create_thread", slow_create)
    outcomes: dict[str, object] = {}

    def repair():
        try:
            with connect() as opened:
                opened.execute("SET lock_timeout = '10s'")
                outcomes["repair"] = current_thread(opened, account_id, ann[0])
        except Exception as error:  # noqa: BLE001
            outcomes["repair"] = error

    def send():
        try:
            assert paused.wait(10)
            with connect() as opened:
                opened.execute("SET lock_timeout = '10s'")
                outcomes["send"] = handoff.send(opened, account_id, folio, ann_lost, TEXT, None)
        except Exception as error:  # noqa: BLE001
            outcomes["send"] = error

    workers = [threading.Thread(target=repair), threading.Thread(target=send)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(30)
    assert not any(worker.is_alive() for worker in workers)

    assert not isinstance(outcomes["repair"], Exception), outcomes["repair"]
    assert not isinstance(outcomes["send"], Exception), outcomes["send"]
    repaired = outcomes["repair"]
    assert repaired is not None
    # One new current thread, which the send's received line landed in.
    assert current_thread(connection, account_id, ann[0])[0] == repaired[0]
    assert [row[:3] for row in _messages(connection, account_id, ann[0])] == [
        ("person", "handoff_in", TEXT)
    ]
