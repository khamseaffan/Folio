import json
import uuid
from collections.abc import Iterator

import psycopg
import pytest
from app import research
from app.ability import create_ability
from app.account import ensure_account
from app.bot import create_bot, default_bot
from app.db import connect
from app.knowledge_file import BOT_PROFILE_CHARS, PROFILE, put_file
from app.main import app
from app.model import ToolCall
from app.operations import (
    BOT_PROFILE_TOO_LONG,
    NO_ABILITY,
    NO_FILE,
    PROFILE_LIMIT,
    PROFILE_TOO_LONG,
    Context,
    agent_tools,
    call,
    thread_context,
)
from app.session import apply as apply_session
from app.sign_in_proof import VerifiedSignIn
from fastapi.testclient import TestClient

NOTE_TOOLS = ("share_note", "make_note_private", "share_ability", "make_ability_private")


def _new_account() -> tuple[uuid.UUID, str]:
    email = f"privacy-{uuid.uuid4().hex}@sakana.ai"
    return ensure_account(f"local:{email}", email), email


def _remove_account(account_id: uuid.UUID, email: str) -> None:
    with connect() as connection:
        connection.execute("DELETE FROM account WHERE id = %s", (account_id,))
        connection.execute("DELETE FROM email_limit WHERE email = %s", (email,))


@pytest.fixture
def account() -> Iterator[uuid.UUID]:
    account_id, email = _new_account()
    yield account_id
    _remove_account(account_id, email)


@pytest.fixture
def connection() -> Iterator[psycopg.Connection]:
    with connect() as opened:
        opened.autocommit = True
        yield opened


@pytest.fixture
def bots(connection, account) -> tuple[uuid.UUID, uuid.UUID]:
    ann = create_bot(connection, account, "Ann")
    ben = create_bot(connection, account, "Ben")
    return ann[0], ben[0]


def _as(bot_id: uuid.UUID | None) -> Context:
    return Context(None, bot_id=bot_id)


def _call(connection, account_id, bot_id, name, arguments):
    return call(connection, account_id, _as(bot_id), name, arguments)


def _notes(connection, account_id) -> list[tuple[str, uuid.UUID | None, str]]:
    # Every note of the account as stored, read past any viewer, so a leak cannot hide.
    rows = connection.execute(
        """
        SELECT name, bot_id, body
        FROM knowledge_file
        WHERE account_id = %s
        ORDER BY name, bot_id NULLS FIRST
        """,
        (account_id,),
    ).fetchall()
    return [(row[0], row[1], row[2]) for row in rows]


def _abilities(connection, account_id) -> list[tuple[uuid.UUID, uuid.UUID | None, str, str]]:
    rows = connection.execute(
        """
        SELECT id, bot_id, name, body
        FROM ability
        WHERE account_id = %s
        ORDER BY created_at, id
        """,
        (account_id,),
    ).fetchall()
    return [(row[0], row[1], row[2], row[3]) for row in rows]


def _not_found(result) -> None:
    assert result["ok"] is False
    assert result["code"] == "not_found"


# Notes: bot Ben against bot Ann's private note.


@pytest.fixture
def ann_note(connection, account, bots) -> list[tuple[str, uuid.UUID | None, str]]:
    ann, _ = bots
    put_file(connection, account, "diet.md", "Ann eats plums every day.", ann)
    put_file(connection, account, "shared.md", "Everyone knows this.")
    return _notes(connection, account)


def test_list_as_another_bot_does_not_show_a_private_note(
    connection, account, bots, ann_note
) -> None:
    ann, ben = bots
    listed = _call(connection, account, ben, "list_knowledge", {})
    assert [(item["name"], item["owner"]) for item in listed["files"]] == [("shared.md", "shared")]
    own = _call(connection, account, ann, "list_knowledge", {})
    assert [(item["name"], item["owner"]) for item in own["files"]] == [
        ("diet.md", "own"),
        ("shared.md", "shared"),
    ]


def test_search_as_another_bot_does_not_find_a_private_note(
    connection, account, bots, ann_note
) -> None:
    ann, ben = bots
    assert _call(connection, account, ben, "search_knowledge", {"query": "plums"})["matches"] == []
    found = _call(connection, account, ann, "search_knowledge", {"query": "plums"})["matches"]
    assert [(match["name"], match["owner"]) for match in found] == [("diet.md", "own")]


def test_read_as_another_bot_is_not_found(connection, account, bots, ann_note) -> None:
    ann, ben = bots
    refused = _call(connection, account, ben, "read_knowledge", {"name": "diet.md"})
    assert refused == {"ok": False, "code": "not_found", "error": NO_FILE}
    read = _call(connection, account, ann, "read_knowledge", {"name": "diet.md"})
    assert read == {
        "ok": True,
        "name": "diet.md",
        "body": "Ann eats plums every day.",
        "owner": "own",
    }


def test_write_as_another_bot_makes_its_own_note(connection, account, bots, ann_note) -> None:
    ann, ben = bots
    written = _call(connection, account, ben, "write_knowledge", {"name": "diet.md", "body": "Ben"})
    assert written["ok"] is True
    assert set(_notes(connection, account)) == {*ann_note, ("diet.md", ben, "Ben")}
    assert _call(connection, account, ann, "read_knowledge", {"name": "diet.md"})["body"] == (
        "Ann eats plums every day."
    )


def test_append_as_another_bot_does_not_touch_a_private_note(
    connection, account, bots, ann_note
) -> None:
    _, ben = bots
    appended = _call(
        connection, account, ben, "append_knowledge", {"name": "diet.md", "text": "Ben's line"}
    )
    assert appended["ok"] is True
    assert set(_notes(connection, account)) == {*ann_note, ("diet.md", ben, "Ben's line")}


def test_edit_as_another_bot_is_not_found(connection, account, bots, ann_note) -> None:
    _, ben = bots
    refused = _call(
        connection,
        account,
        ben,
        "edit_knowledge",
        {"name": "diet.md", "find": "plums", "replace": "pears"},
    )
    _not_found(refused)
    assert _notes(connection, account) == ann_note


def test_delete_as_another_bot_is_not_found(connection, account, bots, ann_note) -> None:
    _, ben = bots
    _not_found(_call(connection, account, ben, "delete_knowledge", {"name": "diet.md"}))
    assert _notes(connection, account) == ann_note


def test_delete_profile_deletes_the_callers_own_and_all_shared_notes(
    connection, account, bots
) -> None:
    ann, ben = bots
    put_file(connection, account, PROFILE, "Shared profile.")
    put_file(connection, account, "shared.md", "Shared note.")
    put_file(connection, account, PROFILE, "Ann's profile.", ann)
    put_file(connection, account, "diet.md", "Ann eats plums.", ann)
    put_file(connection, account, PROFILE, "Ben's profile.", ben)
    put_file(connection, account, "ben.md", "Ben's note.", ben)
    create_ability(connection, account, "Shared", "kind")
    create_ability(connection, account, "AnnOnly", "brief", ann)
    create_ability(connection, account, "BenOnly", "loud", ben)
    abilities = _abilities(connection, account)
    deleted = _call(connection, account, ben, "delete_profile", {})
    assert deleted == {"ok": True, "deleted": 4, "own": 2, "shared": 2}
    # Only Ann's own notes, her profile.md included, survive, and every ability stays.
    assert set(_notes(connection, account)) == {
        (PROFILE, ann, "Ann's profile."),
        ("diet.md", ann, "Ann eats plums."),
    }
    assert _abilities(connection, account) == abilities
    again = _call(connection, account, ben, "delete_profile", {})
    assert again == {"ok": True, "deleted": 0, "own": 0, "shared": 0}
    assert len(_notes(connection, account)) == 2


def test_a_vanished_thread_does_not_turn_writes_shared(connection, account, bots) -> None:
    ann, ben = bots
    put_file(connection, account, "shared.md", "Shared note.")
    thread_id = connection.execute(
        "SELECT current_thread_id FROM bot WHERE id = %s", (ann,)
    ).fetchone()[0]
    context = thread_context(connection, account, thread_id)
    connection.execute("DELETE FROM thread WHERE id = %s", (thread_id,))
    written = call(
        connection, account, context, "write_knowledge", {"name": "x.md", "body": "private"}
    )
    assert written["ok"] is True
    assert set(_notes(connection, account)) == {
        ("shared.md", None, "Shared note."),
        ("x.md", ann, "private"),
    }
    put_file(connection, account, "ben.md", "Ben's note.", ben)
    # Still Ann: her own note goes with the shared one, which a call with no bot would not do.
    forgot = call(connection, account, context, "delete_profile", {})
    assert forgot == {"ok": True, "deleted": 2, "own": 1, "shared": 1}
    assert _notes(connection, account) == [("ben.md", ben, "Ben's note.")]


def test_research_memory_keeps_its_bot_after_the_thread_is_gone(connection, account, bots) -> None:
    ann, _ = bots
    put_file(connection, account, "diet.md", "Ann eats plums.", ann)
    thread_id = connection.execute(
        "SELECT current_thread_id FROM bot WHERE id = %s", (ann,)
    ).fetchone()[0]
    memory = research._memory_for(account, thread_id)
    connection.execute("DELETE FROM thread WHERE id = %s", (thread_id,))
    listed = json.loads(memory(ToolCall("c", "list_knowledge", {})))
    assert [(item["name"], item["owner"]) for item in listed["files"]] == [("diet.md", "own")]


def test_share_as_another_bot_is_not_found(connection, account, bots, ann_note) -> None:
    _, ben = bots
    refused = _call(connection, account, ben, "share_note", {"name": "diet.md"})
    assert refused == {"ok": False, "code": "not_found", "error": NO_FILE}
    assert _notes(connection, account) == ann_note


def test_make_private_as_another_bot_is_not_found(connection, account, bots, ann_note) -> None:
    _, ben = bots
    refused = _call(connection, account, ben, "make_note_private", {"name": "diet.md"})
    assert refused == {"ok": False, "code": "not_found", "error": NO_FILE}
    assert _notes(connection, account) == ann_note


def test_route_style_calls_without_a_bot_never_see_a_private_note(
    connection, account, bots, ann_note
) -> None:
    listed = _call(connection, account, None, "list_knowledge", {})
    assert [(item["name"], item["owner"]) for item in listed["files"]] == [("shared.md", "shared")]
    assert _call(connection, account, None, "search_knowledge", {"query": "plums"})["matches"] == []
    _not_found(_call(connection, account, None, "read_knowledge", {"name": "diet.md"}))
    _not_found(
        _call(
            connection,
            account,
            None,
            "edit_knowledge",
            {"name": "diet.md", "find": "plums", "replace": "x"},
        )
    )
    _not_found(_call(connection, account, None, "delete_knowledge", {"name": "diet.md"}))
    assert _call(connection, account, None, "delete_profile", {}) == {"ok": True, "deleted": 1}
    assert _notes(connection, account) == [n for n in ann_note if n[1] is not None]
    for name in ("share_note", "make_note_private"):
        refused = _call(connection, account, None, name, {"name": "diet.md"})
        assert refused["ok"] is False
    assert _notes(connection, account) == [n for n in ann_note if n[1] is not None]


# Notes: sharing, same names, and the profile limits.


def test_a_shared_note_can_be_edited_by_any_bot(connection, account, bots) -> None:
    ann, ben = bots
    put_file(connection, account, "trip.md", "Going to Kyoto.")
    edited = _call(
        connection,
        account,
        ben,
        "edit_knowledge",
        {"name": "trip.md", "find": "Kyoto", "replace": "Osaka"},
    )
    assert edited["ok"] is True
    appended = _call(
        connection, account, ann, "append_knowledge", {"name": "trip.md", "text": "In May."}
    )
    assert appended["ok"] is True
    assert _notes(connection, account) == [("trip.md", None, "Going to Osaka.\nIn May.")]
    read = _call(connection, account, ben, "read_knowledge", {"name": "trip.md"})
    assert read["owner"] == "shared"
    assert _call(connection, account, ann, "delete_knowledge", {"name": "trip.md"})["ok"] is True
    assert _notes(connection, account) == []


def test_a_new_note_is_private_unless_shared_is_true(connection, account, bots) -> None:
    ann, ben = bots
    _call(connection, account, ann, "write_knowledge", {"name": "mine.md", "body": "Ann only"})
    _call(
        connection,
        account,
        ann,
        "write_knowledge",
        {"name": "ours.md", "body": "For everyone", "shared": True},
    )
    _call(connection, account, ann, "append_knowledge", {"name": "new.md", "text": "Appended"})
    assert set(_notes(connection, account)) == {
        ("mine.md", ann, "Ann only"),
        ("ours.md", None, "For everyone"),
        ("new.md", ann, "Appended"),
    }
    seen = _call(connection, account, ben, "list_knowledge", {})["files"]
    assert [(item["name"], item["owner"]) for item in seen] == [("ours.md", "shared")]


def test_without_a_bot_a_new_note_is_shared(connection, account) -> None:
    _call(connection, account, None, "write_knowledge", {"name": "a.md", "body": "x"})
    assert _notes(connection, account) == [("a.md", None, "x")]


def test_own_and_shared_notes_of_one_name_are_both_listed_and_own_wins(
    connection, account, bots
) -> None:
    ann, ben = bots
    put_file(connection, account, "diet.md", "Shared diet.")
    put_file(connection, account, "diet.md", "Ann's diet.", ann)
    listed = _call(connection, account, ann, "list_knowledge", {})["files"]
    assert sorted((item["name"], item["owner"]) for item in listed) == [
        ("diet.md", "own"),
        ("diet.md", "shared"),
    ]
    found = _call(connection, account, ann, "search_knowledge", {"query": "diet"})["matches"]
    assert sorted((match["name"], match["owner"]) for match in found) == [
        ("diet.md", "own"),
        ("diet.md", "shared"),
    ]
    read = _call(connection, account, ann, "read_knowledge", {"name": "diet.md"})
    assert (read["body"], read["owner"]) == ("Ann's diet.", "own")
    _call(connection, account, ann, "append_knowledge", {"name": "diet.md", "text": "More."})
    _call(
        connection,
        account,
        ann,
        "edit_knowledge",
        {"name": "diet.md", "find": "Ann's", "replace": "My"},
    )
    assert set(_notes(connection, account)) == {
        ("diet.md", None, "Shared diet."),
        ("diet.md", ann, "My diet.\nMore."),
    }
    benread = _call(connection, account, ben, "read_knowledge", {"name": "diet.md"})
    assert (benread["body"], benread["owner"]) == ("Shared diet.", "shared")
    assert _call(connection, account, ann, "delete_knowledge", {"name": "diet.md"})["ok"] is True
    assert _notes(connection, account) == [("diet.md", None, "Shared diet.")]


def test_share_and_make_private_move_a_note(connection, account, bots) -> None:
    ann, ben = bots
    put_file(connection, account, "trip.md", "Kyoto.", ann)
    assert _call(connection, account, ann, "share_note", {"name": "trip.md"}) == {
        "ok": True,
        "name": "trip.md",
        "owner": "shared",
    }
    assert _notes(connection, account) == [("trip.md", None, "Kyoto.")]
    assert _call(connection, account, ben, "make_note_private", {"name": "trip.md"}) == {
        "ok": True,
        "name": "trip.md",
        "owner": "own",
    }
    assert _notes(connection, account) == [("trip.md", ben, "Kyoto.")]
    _not_found(_call(connection, account, ann, "read_knowledge", {"name": "trip.md"}))


def test_a_share_or_make_private_onto_a_taken_name_is_refused(connection, account, bots) -> None:
    ann, _ = bots
    put_file(connection, account, "diet.md", "Shared.")
    put_file(connection, account, "diet.md", "Ann's.", ann)
    before = _notes(connection, account)
    for name in ("share_note", "make_note_private"):
        refused = _call(connection, account, ann, name, {"name": "diet.md"})
        assert refused["ok"] is False
        assert refused["code"] == "conflict"
        assert "already" in refused["error"]
    assert _notes(connection, account) == before


def test_bot_profile_is_capped_at_8000(connection, account, bots) -> None:
    ann, _ = bots
    assert BOT_PROFILE_CHARS == 8_000
    over = _call(
        connection,
        account,
        ann,
        "write_knowledge",
        {"name": PROFILE, "body": "a" * (BOT_PROFILE_CHARS + 1)},
    )
    assert over == {"ok": False, "code": "limit", "error": BOT_PROFILE_TOO_LONG}
    assert _notes(connection, account) == []
    exact = _call(
        connection, account, ann, "write_knowledge", {"name": PROFILE, "body": "a" * 7_999}
    )
    assert exact["ok"] is True
    grown = _call(connection, account, ann, "append_knowledge", {"name": PROFILE, "text": "bc"})
    assert grown == {"ok": False, "code": "limit", "error": BOT_PROFILE_TOO_LONG}
    edited = _call(
        connection,
        account,
        ann,
        "edit_knowledge",
        {"name": PROFILE, "find": "a" * 7_999, "replace": "b" * 8_001},
    )
    assert edited == {"ok": False, "code": "limit", "error": BOT_PROFILE_TOO_LONG}
    assert _notes(connection, account) == [(PROFILE, ann, "a" * 7_999)]


def test_shared_profile_keeps_its_20000_limit(connection, account, bots) -> None:
    ann, _ = bots
    assert PROFILE_LIMIT == 20_000
    written = _call(
        connection,
        account,
        ann,
        "write_knowledge",
        {"name": PROFILE, "body": "a" * 15_000, "shared": True},
    )
    assert written["ok"] is True
    # Ann has no profile of her own, so the append lands on the shared one and its limit holds.
    grown = _call(connection, account, ann, "append_knowledge", {"name": PROFILE, "text": "b"})
    assert grown["ok"] is True
    over = _call(
        connection,
        account,
        ann,
        "write_knowledge",
        {"name": PROFILE, "body": "a" * 20_001, "shared": True},
    )
    assert over == {"ok": False, "code": "limit", "error": PROFILE_TOO_LONG}
    assert [(name, owner) for name, owner, _ in _notes(connection, account)] == [(PROFILE, None)]


# Abilities: bot Ben against bot Ann's private ability.


@pytest.fixture
def ann_ability(connection, account, bots) -> uuid.UUID:
    ann, _ = bots
    made = create_ability(connection, account, "Tone", "Ann is brief.", ann)
    create_ability(connection, account, "Shared", "Everyone is kind.")
    return made[0]


def test_ability_list_as_another_bot_does_not_show_a_private_ability(
    connection, account, bots, ann_ability
) -> None:
    ann, ben = bots
    seen = _call(connection, account, ben, "list_abilities", {})["abilities"]
    assert [(item["name"], item["owner"]) for item in seen] == [("Shared", "shared")]
    own = _call(connection, account, ann, "list_abilities", {})["abilities"]
    assert [(item["id"], item["name"], item["owner"]) for item in own] == [
        (str(ann_ability), "Tone", "own"),
        (own[1]["id"], "Shared", "shared"),
    ]


def test_ability_write_as_another_bot_is_not_found(connection, account, bots, ann_ability) -> None:
    _, ben = bots
    before = _abilities(connection, account)
    refused = _call(
        connection,
        account,
        ben,
        "write_ability",
        {"ability_id": str(ann_ability), "name": "Tone", "body": "Ben was here."},
    )
    assert refused == {"ok": False, "code": "not_found", "error": NO_ABILITY}
    assert _abilities(connection, account) == before
    made = _call(connection, account, ben, "write_ability", {"name": "Tone", "body": "Ben's."})
    assert made["ok"] is True
    after = _abilities(connection, account)
    assert after[:2] == before
    assert after[2][1:] == (ben, "Tone", "Ben's.")


def test_ability_delete_as_another_bot_is_not_found(connection, account, bots, ann_ability) -> None:
    _, ben = bots
    before = _abilities(connection, account)
    refused = _call(connection, account, ben, "delete_ability", {"ability_id": str(ann_ability)})
    assert refused == {"ok": False, "code": "not_found", "error": NO_ABILITY}
    assert _abilities(connection, account) == before


def test_ability_share_and_make_private_as_another_bot_are_not_found(
    connection, account, bots, ann_ability
) -> None:
    _, ben = bots
    before = _abilities(connection, account)
    for name in ("share_ability", "make_ability_private"):
        refused = _call(connection, account, ben, name, {"ability_id": str(ann_ability)})
        assert refused == {"ok": False, "code": "not_found", "error": NO_ABILITY}
    assert _abilities(connection, account) == before


def test_ability_calls_without_a_bot_never_touch_a_private_ability(
    connection, account, bots, ann_ability
) -> None:
    before = _abilities(connection, account)
    seen = _call(connection, account, None, "list_abilities", {})["abilities"]
    assert [(item["name"], item["owner"]) for item in seen] == [("Shared", "shared")]
    for name, arguments in (
        ("write_ability", {"ability_id": str(ann_ability), "name": "x", "body": "y"}),
        ("delete_ability", {"ability_id": str(ann_ability)}),
        ("share_ability", {"ability_id": str(ann_ability)}),
        ("make_ability_private", {"ability_id": str(ann_ability)}),
    ):
        assert _call(connection, account, None, name, arguments)["ok"] is False
    assert _abilities(connection, account) == before


def test_a_new_ability_is_private_unless_shared_is_true(connection, account, bots) -> None:
    ann, ben = bots
    _call(connection, account, ann, "write_ability", {"name": "Mine", "body": "a"})
    _call(connection, account, ann, "write_ability", {"name": "Ours", "body": "b", "shared": True})
    assert [(owner, name) for _, owner, name, _ in _abilities(connection, account)] == [
        (ann, "Mine"),
        (None, "Ours"),
    ]
    seen = _call(connection, account, ben, "list_abilities", {})["abilities"]
    assert [(item["name"], item["owner"]) for item in seen] == [("Ours", "shared")]


def test_a_shared_ability_can_be_changed_by_any_bot(connection, account, bots) -> None:
    ann, ben = bots
    shared = create_ability(connection, account, "Tone", "Brief.")
    changed = _call(
        connection,
        account,
        ben,
        "write_ability",
        {"ability_id": str(shared[0]), "name": "Tone", "body": "Very brief."},
    )
    assert changed["ok"] is True
    assert _abilities(connection, account) == [(shared[0], None, "Tone", "Very brief.")]
    deleted = _call(connection, account, ann, "delete_ability", {"ability_id": str(shared[0])})
    assert deleted["ok"] is True
    assert _abilities(connection, account) == []


def test_share_and_make_private_move_an_ability(connection, account, bots) -> None:
    ann, ben = bots
    made = create_ability(connection, account, "Tone", "Brief.", ann)
    shared = _call(connection, account, ann, "share_ability", {"ability_id": str(made[0])})
    assert shared == {"ok": True, "ability_id": str(made[0]), "owner": "shared"}
    assert _abilities(connection, account)[0][1] is None
    taken = _call(connection, account, ben, "make_ability_private", {"ability_id": str(made[0])})
    assert taken == {"ok": True, "ability_id": str(made[0]), "owner": "own"}
    assert _abilities(connection, account)[0][1] == ben
    assert _call(connection, account, ann, "list_abilities", {})["abilities"] == []


def test_the_new_operations_are_agent_tools_in_chat_and_runs() -> None:
    for in_run in (False, True):
        names = {spec.name for spec in agent_tools(in_run=in_run)}
        assert set(NOTE_TOOLS) <= names
    for in_run in (False, True):
        specs = {spec.name: spec for spec in agent_tools(in_run=in_run)}
        assert "shared" in specs["write_knowledge"].schema["properties"]
        assert "shared" in specs["write_ability"].schema["properties"]


def test_the_new_operations_work_in_a_run(connection, account, bots) -> None:
    ann, _ = bots
    put_file(connection, account, "trip.md", "Kyoto.", ann)
    shared = call(connection, account, _as(ann), "share_note", {"name": "trip.md"}, in_run=True)
    assert shared["ok"] is True
    assert _notes(connection, account) == [("trip.md", None, "Kyoto.")]


# Contexts built for a thread.


def test_a_thread_context_belongs_to_the_threads_bot(connection, account, bots) -> None:
    ann, ben = bots
    ann_thread = connection.execute(
        "SELECT current_thread_id FROM bot WHERE id = %s", (ann,)
    ).fetchone()[0]
    context = thread_context(connection, account, ann_thread)
    assert context.bot_id == ann
    assert context.thread_id == ann_thread
    put_file(connection, account, "diet.md", "Ann's.", ann)
    put_file(connection, account, "ben.md", "Ben's.", ben)
    listed = call(connection, account, context, "list_knowledge", {})["files"]
    assert [item["name"] for item in listed] == ["diet.md"]


def test_a_thread_without_a_bot_falls_back_to_the_default_bot(connection, account, bots) -> None:
    ann, _ = bots
    folio = default_bot(connection, account)
    thread_id = connection.execute(
        "SELECT current_thread_id FROM bot WHERE id = %s", (ann,)
    ).fetchone()[0]
    connection.execute("UPDATE thread SET bot_id = NULL WHERE id = %s", (thread_id,))
    assert thread_context(connection, account, thread_id).bot_id == folio[0]


def test_a_missing_thread_reads_shared_notes_only(connection, account, bots) -> None:
    assert thread_context(connection, account, uuid.uuid4()).bot_id is None
    assert thread_context(connection, account, None).bot_id is None


# Routes.


def _email(label: str) -> str:
    return f"{label}.{uuid.uuid4()}@Example.com"


def _remove(email: str) -> None:
    with connect() as connection:
        apply_session(connection)
        connection.execute("DELETE FROM account WHERE email = %s", (email.lower(),))
        connection.execute("DELETE FROM email_limit WHERE email = %s", (email.lower(),))


def _account_id(email: str) -> uuid.UUID:
    with connect() as connection:
        row = connection.execute(
            "SELECT id FROM account WHERE email = %s", (email.lower(),)
        ).fetchone()
    assert row is not None
    return row[0]


def _sign_in(monkeypatch: pytest.MonkeyPatch, email: str) -> TestClient:
    uid = str(uuid.uuid4())

    def verify(id_token: str) -> VerifiedSignIn:
        return VerifiedSignIn(firebase_uid=uid, email=email)

    monkeypatch.setattr("app.main.verify_allowed_sign_in", verify)
    client = TestClient(app)
    assert client.post("/sign-in", json={"id_token": "token"}).status_code == 200
    return client


@pytest.fixture
def signed_in(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, object]]:
    mine, theirs = _email("PrivacyRoutes"), _email("PrivacyOther")
    _remove(mine)
    _remove(theirs)
    try:
        client = _sign_in(monkeypatch, mine)
        _sign_in(monkeypatch, theirs)
        with connect() as connection:
            account_id = _account_id(mine)
            other_id = _account_id(theirs)
            ann = create_bot(connection, account_id, "Ann")[0]
            ben = create_bot(connection, account_id, "Ben")[0]
            stranger_bot = create_bot(connection, other_id, "Ann")[0]
            shared = put_file(connection, account_id, "a.md", "shared")
            ann_note = put_file(connection, account_id, "diet.md", "Ann's diet.", ann)
            ben_note = put_file(connection, account_id, "ben.md", "Ben's note.", ben)
            folio = default_bot(connection, account_id)[0]
            folio_note = put_file(connection, account_id, "folio.md", "Folio's note.", folio)
            stranger_note = put_file(connection, other_id, "stranger.md", "Not yours.")
            create_ability(connection, account_id, "Shared", "kind")
            create_ability(connection, account_id, "AnnOnly", "brief", ann)
            create_ability(connection, account_id, "BenOnly", "loud", ben)
            create_ability(connection, account_id, "FolioOnly", "calm", folio)
        yield {
            "client": client,
            "ann": ann,
            "ben": ben,
            "stranger_bot": stranger_bot,
            "shared": shared[0],
            "ann_note": ann_note[0],
            "ben_note": ben_note[0],
            "folio_note": folio_note[0],
            "stranger_note": stranger_note[0],
        }
    finally:
        _remove(mine)
        _remove(theirs)


def test_knowledge_route_with_a_bot_lists_own_and_shared(signed_in) -> None:
    client = signed_in["client"]
    listed = client.get(f"/knowledge?bot={signed_in['ann']}")
    assert listed.status_code == 200
    assert [(item["name"], item["owner"], item["shared"]) for item in listed.json()] == [
        ("a.md", "shared", True),
        ("diet.md", "Ann", False),
    ]
    assert set(listed.json()[0]) == {"id", "name", "byte_size", "updated_at", "owner", "shared"}
    abilities = client.get(f"/abilities?bot={signed_in['ann']}")
    assert abilities.status_code == 200
    # The fixture makes every ability in one transaction, so their order is by random id.
    assert sorted((item["name"], item["owner"]) for item in abilities.json()) == [
        ("AnnOnly", "Ann"),
        ("Shared", "shared"),
    ]


def test_knowledge_by_id_of_another_bots_note_is_404(signed_in) -> None:
    client = signed_in["client"]
    note = signed_in["ann_note"]
    for query in (f"?bot={signed_in['ben']}", ""):
        refused = client.get(f"/knowledge/{note}{query}")
        assert refused.status_code == 404
        assert refused.json() == {"error": "Not found"}
    opened = client.get(f"/knowledge/{note}?bot={signed_in['ann']}")
    assert opened.status_code == 200
    assert (opened.json()["body"], opened.json()["owner"]) == ("Ann's diet.", "Ann")
    shared = client.get(f"/knowledge/{signed_in['shared']}?bot={signed_in['ben']}")
    assert shared.status_code == 200
    assert shared.json()["owner"] == "shared"


def test_knowledge_route_with_another_accounts_bot_is_404(signed_in) -> None:
    client = signed_in["client"]
    for bot in (signed_in["stranger_bot"], uuid.uuid4(), "not-an-id"):
        for path in (
            f"/knowledge?bot={bot}",
            f"/knowledge/{signed_in['shared']}?bot={bot}",
            f"/abilities?bot={bot}",
        ):
            refused = client.get(path)
            assert refused.status_code == 404, path
            assert refused.json() == {"error": "Not found"}


def test_knowledge_route_with_no_bot_lists_the_default_bots_and_shared(signed_in) -> None:
    client = signed_in["client"]
    listed = client.get("/knowledge")
    assert listed.status_code == 200
    # Exactly these: Ann's and Ben's own notes and the other account's note never show.
    assert [(item["name"], item["owner"]) for item in listed.json()] == [
        ("a.md", "shared"),
        ("folio.md", "Folio"),
    ]
    abilities = client.get("/abilities")
    assert sorted((item["name"], item["owner"]) for item in abilities.json()) == [
        ("FolioOnly", "Folio"),
        ("Shared", "shared"),
    ]
    opened = client.get(f"/knowledge/{signed_in['shared']}")
    assert opened.status_code == 200
    assert opened.json()["owner"] == "shared"
    own = client.get(f"/knowledge/{signed_in['folio_note']}")
    assert own.status_code == 200
    assert (own.json()["body"], own.json()["owner"]) == ("Folio's note.", "Folio")


def test_a_non_default_bots_note_never_shows_without_a_bot(signed_in) -> None:
    client = signed_in["client"]
    names = {item["name"] for item in client.get("/knowledge").json()}
    assert "diet.md" not in names and "ben.md" not in names and "stranger.md" not in names
    abilities = {item["name"] for item in client.get("/abilities").json()}
    assert "AnnOnly" not in abilities and "BenOnly" not in abilities
    for note in (signed_in["ann_note"], signed_in["ben_note"], signed_in["stranger_note"]):
        refused = client.get(f"/knowledge/{note}")
        assert refused.status_code == 404
        assert refused.json() == {"error": "Not found"}


def test_a_bot_named_shared_is_told_apart_from_the_shared_pool(signed_in) -> None:
    client = signed_in["client"]
    made = client.post("/bots", json={"name": "shared", "job": ""})
    assert made.status_code == 200
    bot_id = made.json()["id"]
    account_id = _account_id_of(client)
    with connect() as connection:
        own = put_file(connection, account_id, "own.md", "Mine.", uuid.UUID(bot_id))
        create_ability(connection, account_id, "OwnSkill", "mine", uuid.UUID(bot_id))
    listed = client.get(f"/knowledge?bot={bot_id}").json()
    assert [(item["name"], item["owner"], item["shared"]) for item in listed] == [
        ("a.md", "shared", True),
        ("own.md", "shared", False),
    ]
    opened = client.get(f"/knowledge/{own[0]}?bot={bot_id}").json()
    assert (opened["owner"], opened["shared"]) == ("shared", False)
    pool = client.get(f"/knowledge/{signed_in['shared']}?bot={bot_id}").json()
    assert (pool["owner"], pool["shared"]) == ("shared", True)
    abilities = client.get(f"/abilities?bot={bot_id}").json()
    assert sorted((item["name"], item["owner"], item["shared"]) for item in abilities) == [
        ("OwnSkill", "shared", False),
        ("Shared", "shared", True),
    ]


def _account_id_of(client) -> uuid.UUID:
    session = client.cookies.get("session")
    with connect() as connection:
        row = connection.execute(
            "SELECT account_id FROM session WHERE id = %s", (session,)
        ).fetchone()
    assert row is not None
    return row[0]
