import uuid
from collections.abc import Iterator

import pytest
from app import bot, operations
from app.account import ensure_account
from app.db import connect
from app.operations import Context


@pytest.fixture
def account_id() -> Iterator[uuid.UUID]:
    email = f"botops-{uuid.uuid4().hex}@example.com"
    created = ensure_account(f"local:{email}", email)
    yield created
    with connect() as connection:
        connection.execute("DELETE FROM account WHERE id = %s", (created,))
        connection.execute("DELETE FROM email_limit WHERE email = %s", (email,))


def _call(account_id, caller, name, arguments, in_run=False):
    with connect() as connection:
        return operations.call(
            connection, account_id, Context(None, bot_id=caller), name, arguments, in_run
        )


@pytest.fixture
def folio(account_id) -> uuid.UUID:
    with connect() as connection:
        return bot.ensure_default_bot(connection, account_id)[0]


def test_list_bots_names_every_bot_with_its_job(account_id, folio):
    with connect() as connection:
        bot.create_bot(connection, account_id, "Scout", "Find things")
    result = _call(account_id, folio, "list_bots", {})
    assert result["ok"] is True
    assert [(item["name"], item["job"]) for item in result["bots"]] == [
        ("Folio", ""),
        ("Scout", "Find things"),
    ]


def test_create_bot_operation(account_id, folio):
    result = _call(account_id, folio, "create_bot", {"name": " Scout ", "job": "Find things"})
    assert result["ok"] is True
    assert result["bot"]["name"] == "Scout"
    with connect() as connection:
        found = bot.get_bot_by_name(connection, account_id, "scout")
    assert found is not None
    assert found[3] == "Find things"


@pytest.mark.parametrize(
    ("arguments", "code"),
    [
        ({"name": "", "job": ""}, "invalid"),
        ({"name": "x" * 41, "job": ""}, "invalid"),
        ({"name": "folio", "job": ""}, "name_taken"),
        ({"name": "ok", "job": "x" * 2_001}, "invalid"),
        ({"name": "ok"}, "invalid"),
    ],
)
def test_create_bot_refuses_with_a_plain_sentence(account_id, folio, arguments, code):
    result = _call(account_id, folio, "create_bot", arguments)
    assert result["ok"] is False
    assert result["code"] == code
    assert result["error"].endswith(".")
    with connect() as connection:
        assert len(bot.list_bots(connection, account_id)) == 1


def test_create_bot_refuses_past_the_limit(account_id, folio):
    with connect() as connection:
        for number in range(bot.MAX_BOTS - 1):
            bot.create_bot(connection, account_id, f"bot {number}")
    result = _call(account_id, folio, "create_bot", {"name": "extra", "job": ""})
    assert result["ok"] is False
    assert result["code"] == "limit"


def test_rename_bot_operation_finds_the_bot_by_name_ignoring_case(account_id, folio):
    with connect() as connection:
        bot.create_bot(connection, account_id, "Scout")
    result = _call(account_id, folio, "rename_bot", {"bot": "sCOUT", "name": "Ranger"})
    assert result["ok"] is True
    assert result["bot"]["name"] == "Ranger"
    taken = _call(account_id, folio, "rename_bot", {"bot": "Ranger", "name": "FOLIO"})
    assert taken["ok"] is False
    assert taken["code"] == "name_taken"
    bad = _call(account_id, folio, "rename_bot", {"bot": "Ranger", "name": " "})
    assert bad["code"] == "invalid"
    missing = _call(account_id, folio, "rename_bot", {"bot": "Nobody", "name": "X"})
    assert missing["code"] == "not_found"


def test_set_bot_job_operation(account_id, folio):
    with connect() as connection:
        bot.create_bot(connection, account_id, "Scout")
    result = _call(account_id, folio, "set_bot_job", {"bot": "Scout", "job": "Watch prices"})
    assert result["ok"] is True
    assert result["bot"]["job"] == "Watch prices"
    assert _call(account_id, folio, "set_bot_job", {"bot": "Nobody", "job": "x"})["code"] == (
        "not_found"
    )
    assert (
        _call(account_id, folio, "set_bot_job", {"bot": "Scout", "job": "x" * 2_001})["code"]
        == "invalid"
    )


def test_set_heartbeat_operation_takes_the_choices_and_null(account_id, folio):
    with connect() as connection:
        bot.create_bot(connection, account_id, "Scout")
    on = _call(account_id, folio, "set_heartbeat", {"bot": "Scout", "every_minutes": 60})
    assert on["ok"] is True
    assert on["bot"]["heartbeat_every_minutes"] == 60
    off = _call(account_id, folio, "set_heartbeat", {"bot": "Scout", "every_minutes": None})
    assert off["ok"] is True
    assert off["bot"]["heartbeat_every_minutes"] is None
    for bad in (45, 0, -30):
        refused = _call(account_id, folio, "set_heartbeat", {"bot": "Scout", "every_minutes": bad})
        assert refused["ok"] is False
        assert refused["code"] == "invalid"
    assert _call(account_id, folio, "set_heartbeat", {"bot": "Scout"})["code"] == "invalid"
    assert (
        _call(account_id, folio, "set_heartbeat", {"bot": "Nobody", "every_minutes": 30})["code"]
        == "not_found"
    )


def test_delete_bot_operation(account_id, folio):
    with connect() as connection:
        bot.create_bot(connection, account_id, "Scout")
    result = _call(account_id, folio, "delete_bot", {"bot": "scout"})
    assert result["ok"] is True
    with connect() as connection:
        assert [row[2] for row in bot.list_bots(connection, account_id)] == ["Folio"]
    assert _call(account_id, folio, "delete_bot", {"bot": "Scout"})["code"] == "not_found"


def test_a_bot_cannot_delete_itself_through_chat(account_id, folio):
    with connect() as connection:
        scout = bot.create_bot(connection, account_id, "Scout")
    result = _call(account_id, scout[0], "delete_bot", {"bot": "SCOUT"})
    assert result["ok"] is False
    assert result["code"] == "invalid"
    assert "another bot" in result["error"]
    with connect() as connection:
        assert bot.get_bot(connection, account_id, scout[0]) == scout


def test_a_run_cannot_create_or_delete_a_bot(account_id, folio):
    chat_only = {"create_bot", "rename_bot", "set_bot_job", "set_heartbeat", "delete_bot"}
    in_chat = {tool.name for tool in operations.agent_tools()}
    in_run = {tool.name for tool in operations.agent_tools(in_run=True)}
    assert chat_only <= in_chat
    assert not chat_only & in_run
    assert "list_bots" in in_chat
    assert "list_bots" in in_run
    with connect() as connection:
        bot.create_bot(connection, account_id, "Scout")
    arguments: dict[str, dict[str, object]] = {
        "create_bot": {"name": "New", "job": ""},
        "rename_bot": {"bot": "Scout", "name": "Other"},
        "set_bot_job": {"bot": "Scout", "job": "x"},
        "set_heartbeat": {"bot": "Scout", "every_minutes": 30},
        "delete_bot": {"bot": "Scout"},
    }
    for name, given in arguments.items():
        refused = _call(account_id, folio, name, given, in_run=True)
        assert refused["ok"] is False
        assert refused["code"] == "unknown"
    with connect() as connection:
        assert [row[2] for row in bot.list_bots(connection, account_id)] == ["Folio", "Scout"]
    assert _call(account_id, folio, "list_bots", {}, in_run=True)["ok"] is True


def test_another_accounts_bot_is_not_found_by_any_operation(account_id, folio):
    other_email = f"botops-other-{uuid.uuid4().hex}@example.com"
    other = ensure_account(f"local:{other_email}", other_email)
    try:
        with connect() as connection:
            theirs = bot.create_bot(connection, other, "Secret", "their job")
        arguments: dict[str, dict[str, object]] = {
            "rename_bot": {"bot": "Secret", "name": "Mine"},
            "set_bot_job": {"bot": "Secret", "job": "x"},
            "set_heartbeat": {"bot": "Secret", "every_minutes": 30},
            "delete_bot": {"bot": "Secret"},
        }
        for name, given in arguments.items():
            result = _call(account_id, folio, name, given)
            assert result["ok"] is False
            assert result["code"] == "not_found"
        listed = _call(account_id, folio, "list_bots", {})
        assert [item["name"] for item in listed["bots"]] == ["Folio"]
        with connect() as connection:
            assert bot.get_bot(connection, other, theirs[0]) == theirs
    finally:
        with connect() as connection:
            connection.execute("DELETE FROM account WHERE id = %s", (other,))
            connection.execute("DELETE FROM email_limit WHERE email = %s", (other_email,))


@pytest.mark.parametrize("char", ["\n", "\r", "\t", "\x0b", "\x0c", "\x85", "\u2028", "\u2029"])
def test_the_bot_operations_refuse_a_name_with_a_line_break(account_id, folio, char):
    created = _call(account_id, folio, "create_bot", {"name": f"a{char}b", "job": ""})
    assert created["ok"] is False and created["code"] == "invalid"
    with connect() as connection:
        bot.create_bot(connection, account_id, "Scout")
    renamed = _call(account_id, folio, "rename_bot", {"bot": "Scout", "name": f"a{char}b"})
    assert renamed["ok"] is False and renamed["code"] == "invalid"
    with connect() as connection:
        assert [row[2] for row in bot.list_bots(connection, account_id)] == ["Folio", "Scout"]
