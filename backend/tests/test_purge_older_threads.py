import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import app.purge_older_threads as purge_module
import pytest
from app.account import ensure_account
from app.bot import default_bot
from app.card_store import insert_card
from app.db import connect
from app.knowledge_file import put_file
from app.message import insert_message
from app.purge_older_threads import Refused, main, purge
from app.report import create_report
from app.report_source import NewSource
from app.run import create_run
from app.run_activity import record_activity
from app.schedule import create_schedule
from app.thread import create_thread
from app.usage import record_usage

BODY = "never-print-this-message-body"
PAGE = NewSource("page", "A page", "https://example.com/a", "the first fact")


@dataclass
class World:
    account_id: uuid.UUID
    email: str
    bot_id: uuid.UUID
    current: uuid.UUID
    older: tuple[uuid.UUID, uuid.UUID]
    report_id: uuid.UUID
    schedule_id: uuid.UUID
    run_id: uuid.UUID
    current_usage: uuid.UUID
    older_usage: uuid.UUID


def _world() -> World:
    email = f"purge-{uuid.uuid4().hex}@example.com"
    account_id = ensure_account(f"local:{email}", email)
    with connect() as connection:
        bot = default_bot(connection, account_id)
        current = bot[4]
        first = create_thread(connection, account_id, "My Travel to tokyo", bot[0])[0]
        second = create_thread(connection, account_id, "New thread", bot[0])[0]
        kept_message = insert_message(connection, account_id, current, "person", "chat", BODY)
        assert kept_message is not None
        insert_message(connection, account_id, first, "person", "chat", BODY)
        old_reply = insert_message(connection, account_id, first, "assistant", "chat", BODY)
        insert_message(connection, account_id, second, "person", "chat", BODY)
        assert old_reply is not None
        insert_card(connection, account_id, first, "A plan.", {"title": "Plan"})
        run = create_run(connection, account_id, first, None, "research", "task", bot_id=bot[0])
        assert run is not None
        record_activity(connection, account_id, run[0], "search", "looked something up")
        report = create_report(
            connection, account_id, run[0], first, "Heat pumps", "Q?", "Body.", "Stop.", [PAGE],
            bot_id=bot[0],
        )  # fmt: skip
        assert report is not None
        schedule = create_schedule(connection, account_id, first, "task", "daily", None, bot[0])
        assert schedule is not None
        current_usage = record_usage(
            connection, account_id, email, "chat", "openai", "m", 1, 2, 3, kept_message[0]
        )
        older_usage = record_usage(
            connection, account_id, email, "chat", "openai", "m", 1, 2, 3, old_reply[0]
        )
        put_file(connection, account_id, "note.md", "a note", None)
    return World(
        account_id, email, bot[0], current, (first, second), report[0], schedule[0], run[0],
        current_usage[0], older_usage[0],
    )  # fmt: skip


def _remove(world: World) -> None:
    with connect() as connection:
        connection.execute("DELETE FROM report WHERE account_id = %s", (world.account_id,))
        connection.execute("DELETE FROM account WHERE id = %s", (world.account_id,))
        connection.execute("DELETE FROM usage WHERE email = %s", (world.email,))
        connection.execute("DELETE FROM email_limit WHERE email = %s", (world.email,))


@pytest.fixture
def world() -> Iterator[World]:
    made = _world()
    yield made
    _remove(made)


def _state(world: World) -> dict[str, object]:
    """Everything this account has that the command could touch, as plain values."""
    account = (world.account_id,)
    with connect() as connection:

        def rows(sql: str) -> list[tuple]:
            return connection.execute(sql, account).fetchall()

        return {
            "threads": sorted(rows("SELECT id FROM thread WHERE account_id = %s")),
            "messages": sorted(rows("SELECT id, thread_id FROM message WHERE account_id = %s")),
            "plan_cards": rows("SELECT message_id FROM plan_card WHERE account_id = %s"),
            "runs": rows("SELECT id, thread_id FROM run WHERE account_id = %s"),
            "activity": rows("SELECT id FROM run_activity WHERE account_id = %s"),
            "reports": rows("SELECT id, thread_id FROM report WHERE account_id = %s"),
            "schedules": rows("SELECT id, thread_id FROM schedule WHERE account_id = %s"),
            "usage": sorted(rows("SELECT id, message_id FROM usage WHERE account_id = %s")),
            "notes": rows("SELECT id FROM knowledge_file WHERE account_id = %s"),
            "bots": rows("SELECT id, current_thread_id FROM bot WHERE account_id = %s"),
        }


def _scope(world: World) -> set[uuid.UUID]:
    return {world.account_id}


def test_a_dry_run_prints_counts_and_changes_nothing(world) -> None:
    before = _state(world)

    summary = purge(apply=False, accounts=_scope(world))

    assert _state(world) == before
    assert summary.deleted is False
    counts = summary.older_before[world.account_id]
    assert (counts.threads, counts.messages, counts.plan_cards) == (2, 4, 1)
    assert (counts.runs, counts.run_activity, counts.reports) == (1, 1, 1)
    assert (counts.schedules, counts.usage) == (1, 1)


def test_apply_deletes_the_older_threads_and_nothing_else(world) -> None:
    before = _state(world)

    summary = purge(apply=True, accounts=_scope(world))

    after = _state(world)
    assert summary.deleted is True and summary.older_after == 0
    # The bot's current thread, and its message, stay. Every older thread and its messages go.
    assert after["threads"] == [(world.current,)]
    assert [row[1] for row in after["messages"]] == [world.current]
    assert after["plan_cards"] == []
    # Everything of another kind stays, with only its link to the old thread cleared.
    assert after["bots"] == before["bots"] == [(world.bot_id, world.current)]
    assert after["notes"] == before["notes"]
    assert after["activity"] == before["activity"]
    assert after["runs"] == [(world.run_id, None)]
    assert after["reports"] == [(world.report_id, None)]
    assert after["schedules"] == [(world.schedule_id, None)]
    usage = dict(after["usage"])
    assert set(usage) == {world.current_usage, world.older_usage}
    assert usage[world.older_usage] is None
    assert usage[world.current_usage] is not None


def test_a_second_apply_deletes_nothing(world) -> None:
    purge(apply=True, accounts=_scope(world))
    settled = _state(world)

    again = purge(apply=True, accounts=_scope(world))

    assert again.older_before == {}
    assert again.deleted is True
    assert _state(world) == settled


def test_an_account_outside_the_scope_is_left_alone(world) -> None:
    other = _world()
    try:
        before = _state(other)
        purge(apply=True, accounts=_scope(world))
        assert _state(other) == before
    finally:
        _remove(other)


def test_a_bot_without_a_current_thread_refuses_the_whole_run(world) -> None:
    before = _state(world)
    with connect() as connection:
        connection.execute("UPDATE bot SET current_thread_id = NULL WHERE id = %s", (world.bot_id,))
    expected = {**before, "bots": [(world.bot_id, None)]}

    for apply in (False, True):
        with pytest.raises(Refused, match="no current thread"):
            purge(apply=apply, accounts=_scope(world))

    assert _state(world) == expected


def test_a_table_it_was_not_checked_against_refuses(world) -> None:
    with connect() as connection:
        connection.execute(
            """
            CREATE TABLE purge_probe (
                thread_id uuid,
                account_id uuid,
                FOREIGN KEY (thread_id, account_id) REFERENCES thread (id, account_id)
            )
            """
        )
    try:
        before = _state(world)
        with pytest.raises(Refused, match="not checked against"):
            purge(apply=True, accounts=_scope(world))
        assert _state(world) == before
    finally:
        with connect() as connection:
            connection.execute("DROP TABLE purge_probe")


def test_a_change_to_a_protected_table_rolls_everything_back(world, monkeypatch) -> None:
    before = _state(world)
    real = purge_module._protected
    calls: list[int] = []

    def drifting(connection):
        counts = real(connection)
        calls.append(1)
        if len(calls) > 1:
            counts["report"] += 1
        return counts

    monkeypatch.setattr(purge_module, "_protected", drifting)

    with pytest.raises(Refused, match="would have changed"):
        purge(apply=True, accounts=_scope(world))

    assert _state(world) == before


def test_the_command_prints_only_counts_and_exits_clean(world, monkeypatch, capsys) -> None:
    real = purge_module.purge
    monkeypatch.setattr(purge_module, "purge", lambda apply: real(apply, _scope(world)))

    assert main([]) == 0
    dry = capsys.readouterr().out
    assert "DRY RUN" in dry and "threads 2, messages 4" in dry
    assert len(_state(world)["threads"]) == 3

    assert main(["--apply"]) == 0
    applied = capsys.readouterr().out
    assert "older threads left after: 0" in applied
    assert len(_state(world)["threads"]) == 1
    for text in (dry, applied):
        assert BODY not in text and world.email not in text and "My Travel" not in text


def test_the_command_exits_with_two_when_it_refuses(world, monkeypatch, capsys) -> None:
    with connect() as connection:
        connection.execute("UPDATE bot SET current_thread_id = NULL WHERE id = %s", (world.bot_id,))
    real = purge_module.purge
    monkeypatch.setattr(purge_module, "purge", lambda apply: real(apply, _scope(world)))

    assert main(["--apply"]) == 2
    assert "REFUSED" in capsys.readouterr().err
