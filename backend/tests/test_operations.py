import json
import uuid
from collections.abc import Iterator

import psycopg
import pytest
from app import live
from app.account import ensure_account
from app.bot import default_bot
from app.db import connect
from app.operations import (
    BAD_INPUT,
    BAD_REPORT_NAME,
    OPERATIONS,
    UNKNOWN,
    Context,
    agent_tools,
    call,
)
from app.usage import apply as apply_usage


def _new_account() -> tuple[uuid.UUID, str]:
    email = f"ops-{uuid.uuid4().hex}@sakana.ai"
    return ensure_account(f"local:{email}", email), email


def _remove(account_id: uuid.UUID, email: str) -> None:
    with connect() as connection:
        # On a new database nothing has created the tables yet.
        apply_usage(connection)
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
        # Each statement commits, so cleanup on another connection never waits on this one.
        opened.autocommit = True
        yield opened


def test_unknown_operation_and_bad_arguments(connection, account) -> None:
    account_id, _ = account
    unknown = call(
        connection,
        account_id,
        Context(None, bot_id=default_bot(connection, account_id)[0]),
        "drop_tables",
        {},
    )
    invalid = call(
        connection,
        account_id,
        Context(None, bot_id=default_bot(connection, account_id)[0]),
        "rename_bot",
        {"name": 5},
    )
    missing = call(
        connection,
        account_id,
        Context(None, bot_id=default_bot(connection, account_id)[0]),
        "rename_bot",
        {},
    )
    assert unknown == {"ok": False, "code": "unknown", "error": UNKNOWN}
    assert invalid == {"ok": False, "code": "invalid", "error": BAD_INPUT}
    assert missing == {"ok": False, "code": "invalid", "error": BAD_INPUT}


def test_agent_tools_never_expose_an_account_id() -> None:
    specs = agent_tools()
    for spec in specs:
        assert "account_id" not in json.dumps(spec.schema)
        assert spec.description != ""
    assert {spec.name for spec in specs} == {
        "message_bot",
        "list_bots",
        "create_bot",
        "rename_bot",
        "set_bot_job",
        "set_heartbeat",
        "delete_bot",
        "list_knowledge",
        "search_knowledge",
        "read_knowledge",
        "write_knowledge",
        "append_knowledge",
        "edit_knowledge",
        "delete_knowledge",
        "delete_profile",
        "share_note",
        "make_note_private",
        "list_abilities",
        "write_ability",
        "delete_ability",
        "share_ability",
        "make_ability_private",
        "list_schedules",
        "write_schedule",
        "delete_schedule",
        "show_research_plan",
        "start_research",
        "cancel_research",
        "list_research_runs",
        "list_reports",
        "rename_report",
        "delete_report",
        "list_files",
        "read_file",
        "delete_file",
        "write_file",
    }
    assert set(OPERATIONS) == {spec.name for spec in specs}


def test_stop_account_stops_every_reply_of_that_account() -> None:
    import asyncio

    async def scenario() -> tuple[bool, bool, bool]:
        account_id, stranger = uuid.uuid4(), uuid.uuid4()
        first, second, theirs = live.LiveReply(), live.LiveReply(), live.LiveReply()
        live.register(account_id, uuid.uuid4(), first)
        live.register(account_id, uuid.uuid4(), second)
        live.register(stranger, uuid.uuid4(), theirs)
        live.stop_account(account_id)
        return first.stop.is_set(), second.stop.is_set(), theirs.stop.is_set()

    assert asyncio.run(scenario()) == (True, True, False)


def test_a_name_with_a_null_character_is_refused(connection, account) -> None:
    from app.report import create_report, get_report
    from app.run import create_run

    account_id, _ = account
    run = create_run(
        connection,
        account_id,
        None,
        None,
        "research",
        "q",
        bot_id=default_bot(connection, account_id)[0],
    )
    assert run is not None
    made = create_report(
        connection,
        account_id,
        run[0],
        None,
        "Tax",
        "Q?",
        "B.",
        "",
        [],
        bot_id=default_bot(connection, account_id)[0],
    )
    assert made is not None
    renamed = call(
        connection,
        account_id,
        Context(None, bot_id=default_bot(connection, account_id)[0]),
        "rename_report",
        {"report_id": str(made[0]), "name": "Tax\x00es"},
    )
    assert renamed == {"ok": False, "code": "invalid", "error": BAD_REPORT_NAME}
    assert get_report(connection, account_id, made[0])[4] == "Tax"


def test_create_thread_and_rename_thread_are_not_agent_tools(connection, account) -> None:
    account_id, _ = account
    names = {spec.name for spec in agent_tools()} | {spec.name for spec in agent_tools(True)}
    assert {"create_thread", "rename_thread"} & names == set()
    assert {"create_thread", "rename_thread"} & set(OPERATIONS) == set()
    current = default_bot(connection, account_id)[6]
    before = connection.execute(
        "SELECT id, name FROM thread WHERE account_id = %s", (account_id,)
    ).fetchall()
    created = call(
        connection,
        account_id,
        Context(current, bot_id=default_bot(connection, account_id)[0]),
        "create_thread",
        {"name": "Trip"},
    )
    renamed = call(
        connection,
        account_id,
        Context(current, bot_id=default_bot(connection, account_id)[0]),
        "rename_thread",
        {"name": "Trip"},
    )
    assert created == {"ok": False, "code": "unknown", "error": UNKNOWN}
    assert renamed == {"ok": False, "code": "unknown", "error": UNKNOWN}
    after = connection.execute(
        "SELECT id, name FROM thread WHERE account_id = %s", (account_id,)
    ).fetchall()
    assert after == before == [(current, "Folio")]
