import uuid
from collections.abc import Iterator

import psycopg
import pytest
from app.ability import (
    create_ability,
    delete_ability,
    list_abilities,
    share_ability,
    unshare_ability,
    update_ability,
)
from app.account import ensure_account
from app.bot import create_bot, default_bot
from app.db import connect
from app.knowledge_file import (
    NoteConflict,
    delete_file,
    get_file,
    get_file_by_id,
    list_files,
    put_file,
    search_files,
    share_file,
    unshare_file,
)


def _new_account() -> tuple[uuid.UUID, str]:
    email = f"owner-{uuid.uuid4().hex}@sakana.ai"
    return ensure_account(f"local:{email}", email), email


@pytest.fixture
def account() -> Iterator[tuple[uuid.UUID, str]]:
    account_id, email = _new_account()
    yield account_id, email
    with connect() as connection:
        connection.execute("DELETE FROM account WHERE id = %s", (account_id,))
        connection.execute("DELETE FROM email_limit WHERE email = %s", (email,))


@pytest.fixture
def connection() -> Iterator[psycopg.Connection]:
    with connect() as opened:
        opened.autocommit = True
        yield opened


@pytest.fixture
def bots(connection, account) -> tuple[uuid.UUID, uuid.UUID]:
    first = create_bot(connection, account[0], "Ann")
    second = create_bot(connection, account[0], "Ben")
    return first[0], second[0]


def test_a_private_note_is_invisible_to_another_bot(connection, account, bots) -> None:
    account_id, _ = account
    ann, ben = bots
    made = put_file(connection, account_id, "diet.md", "Ann eats plums every day.", ann)
    assert made[7] == ann
    assert list_files(connection, account_id, ben) == []
    assert get_file(connection, account_id, "diet.md", ben) is None
    assert get_file_by_id(connection, account_id, made[0], ben) is None
    assert search_files(connection, account_id, "plums", ben) == []
    assert get_file(connection, account_id, "diet.md", ann) == made
    assert get_file_by_id(connection, account_id, made[0], ann) == made
    assert [row[0] for row in list_files(connection, account_id, ann)] == [made[0]]
    assert [name for name, _ in search_files(connection, account_id, "plums", ann)] == ["diet.md"]


def test_the_same_name_can_be_private_to_two_bots(connection, account, bots) -> None:
    account_id, _ = account
    ann, ben = bots
    first = put_file(connection, account_id, "diet.md", "Ann", ann)
    second = put_file(connection, account_id, "diet.md", "Ben", ben)
    assert first[0] != second[0]
    assert get_file(connection, account_id, "diet.md", ann)[3] == "Ann"
    assert get_file(connection, account_id, "diet.md", ben)[3] == "Ben"
    again = put_file(connection, account_id, "diet.md", "Ann again", ann)
    assert again[0] == first[0]
    assert get_file(connection, account_id, "diet.md", ben)[3] == "Ben"


def test_a_private_and_a_shared_note_can_share_a_name_and_the_viewers_own_wins(
    connection, account, bots
) -> None:
    account_id, _ = account
    ann, ben = bots
    shared = put_file(connection, account_id, "plan.md", "shared plan", None)
    own = put_file(connection, account_id, "plan.md", "ann plan", ann)
    assert get_file(connection, account_id, "plan.md", ann) == own
    assert get_file(connection, account_id, "plan.md", ben) == shared
    assert get_file(connection, account_id, "plan.md", None) == shared
    assert {row[0] for row in list_files(connection, account_id, ann)} == {own[0], shared[0]}
    assert get_file(connection, account_id, "plan.md", ann, lock=True) == own


def test_legacy_notes_are_shared_and_visible_to_every_bot(connection, account, bots) -> None:
    account_id, _ = account
    ann, ben = bots
    connection.execute(
        "INSERT INTO knowledge_file (account_id, name, body, byte_size) "
        "VALUES (%s, 'old.md', 'kept', 4)",
        (account_id,),
    )
    for viewer in (ann, ben, None):
        found = get_file(connection, account_id, "old.md", viewer)
        assert found is not None
        assert found[3] == "kept"
        assert found[7] is None


def test_viewer_none_sees_shared_only(connection, account, bots) -> None:
    account_id, _ = account
    ann, _ = bots
    shared = put_file(connection, account_id, "s.md", "shared words", None)
    put_file(connection, account_id, "p.md", "private words", ann)
    assert list_files(connection, account_id, viewer=default_bot(connection, account_id)[0]) == [
        shared
    ]
    assert (
        get_file(connection, account_id, "p.md", viewer=default_bot(connection, account_id)[0])
        is None
    )
    assert [
        name
        for name, _ in search_files(
            connection, account_id, "words", viewer=default_bot(connection, account_id)[0]
        )
    ] == ["s.md"]


def test_share_moves_a_private_note_to_shared(connection, account, bots) -> None:
    account_id, _ = account
    ann, ben = bots
    made = put_file(connection, account_id, "a.md", "text", ann)
    assert share_file(connection, account_id, "a.md", ben) is False
    assert get_file(connection, account_id, "a.md", ben) is None
    assert share_file(connection, account_id, "a.md", ann) is True
    moved = get_file(connection, account_id, "a.md", ben)
    assert moved is not None
    assert moved[0] == made[0]
    assert moved[7] is None
    assert share_file(connection, account_id, "a.md", ann) is False


def test_unshare_moves_a_shared_note_to_private(connection, account, bots) -> None:
    account_id, _ = account
    ann, ben = bots
    made = put_file(connection, account_id, "a.md", "text", None)
    assert unshare_file(connection, account_id, "a.md", ann) is True
    assert get_file(connection, account_id, "a.md", ben) is None
    assert get_file(connection, account_id, "a.md", ann)[0] == made[0]
    assert unshare_file(connection, account_id, "a.md", ann) is False
    assert unshare_file(connection, account_id, "missing.md", ann) is False


def test_share_conflicts_when_a_shared_note_has_the_name(connection, account, bots) -> None:
    account_id, _ = account
    ann, _ = bots
    put_file(connection, account_id, "a.md", "shared", None)
    put_file(connection, account_id, "a.md", "private", ann)
    with pytest.raises(NoteConflict):
        share_file(connection, account_id, "a.md", ann)
    assert get_file(connection, account_id, "a.md", ann)[3] == "private"
    with pytest.raises(NoteConflict):
        unshare_file(connection, account_id, "a.md", ann)
    assert get_file(connection, account_id, "a.md", None)[3] == "shared"


def test_delete_removes_only_the_owners_note(connection, account, bots) -> None:
    account_id, _ = account
    ann, ben = bots
    put_file(connection, account_id, "a.md", "shared", None)
    put_file(connection, account_id, "a.md", "ann", ann)
    put_file(connection, account_id, "a.md", "ben", ben)
    assert delete_file(connection, account_id, "a.md", ann) is True
    assert delete_file(connection, account_id, "a.md", ann) is False
    assert get_file(connection, account_id, "a.md", ben)[3] == "ben"
    assert get_file(connection, account_id, "a.md", ann)[3] == "shared"
    assert delete_file(connection, account_id, "a.md", None) is True
    assert get_file(connection, account_id, "a.md", ben)[3] == "ben"
    assert delete_file(connection, account_id, "only-ben.md", ann) is False


def test_deleting_a_bot_deletes_its_private_notes_and_keeps_shared_ones(
    connection, account, bots
) -> None:
    account_id, _ = account
    ann, _ = bots
    put_file(connection, account_id, "p.md", "private", ann)
    create_ability(connection, account_id, "Tone", "Brief.", ann)
    shared = put_file(connection, account_id, "s.md", "shared", None)
    connection.execute("DELETE FROM bot WHERE id = %s", (ann,))
    assert list_files(connection, account_id, viewer=default_bot(connection, account_id)[0]) == [
        shared
    ]
    left = connection.execute(
        "SELECT count(*) FROM ability WHERE account_id = %s", (account_id,)
    ).fetchone()
    assert left == (0,)


def test_a_note_cannot_belong_to_a_bot_of_another_account(connection, account, bots) -> None:
    other_id, email = _new_account()
    try:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            put_file(connection, other_id, "a.md", "x", bots[0])
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            create_ability(connection, other_id, "Tone", "x", bots[0])
    finally:
        connection.execute("DELETE FROM account WHERE id = %s", (other_id,))
        connection.execute("DELETE FROM email_limit WHERE email = %s", (email,))


def test_an_ability_is_private_unless_shared(connection, account, bots) -> None:
    account_id, _ = account
    ann, ben = bots
    mine = create_ability(connection, account_id, "Tone", "Be brief.", ann)
    common = create_ability(connection, account_id, "Style", "Be kind.", None)
    assert mine[6] == ann
    assert common[6] is None
    assert [row[0] for row in list_abilities(connection, account_id, ann)] == [mine[0], common[0]]
    assert [row[0] for row in list_abilities(connection, account_id, ben)] == [common[0]]
    assert [
        row[0]
        for row in list_abilities(
            connection, account_id, viewer=default_bot(connection, account_id)[0]
        )
    ] == [common[0]]
    assert share_ability(connection, account_id, mine[0], ben) is False
    assert share_ability(connection, account_id, mine[0], ann) is True
    assert [row[0] for row in list_abilities(connection, account_id, ben)] == [mine[0], common[0]]
    assert share_ability(connection, account_id, mine[0], ann) is False
    assert unshare_ability(connection, account_id, mine[0], ben) is True
    assert [row[0] for row in list_abilities(connection, account_id, ann)] == [common[0]]
    assert [row[0] for row in list_abilities(connection, account_id, ben)] == [mine[0], common[0]]
    assert unshare_ability(connection, account_id, uuid.uuid4(), ben) is False


def test_update_and_delete_ability_respect_the_viewer(connection, account, bots) -> None:
    account_id, _ = account
    ann, ben = bots
    mine = create_ability(connection, account_id, "Tone", "Be brief.", ann)
    common = create_ability(connection, account_id, "Style", "Be kind.", None)
    assert update_ability(connection, account_id, mine[0], "Tone", "Be long.", ben) is None
    assert update_ability(connection, account_id, mine[0], "Tone", "Be long.", None) is None
    assert delete_ability(connection, account_id, mine[0], ben) is False
    assert delete_ability(connection, account_id, mine[0], None) is False
    assert list_abilities(connection, account_id, ann)[0][3] == "Be brief."
    changed = update_ability(connection, account_id, mine[0], "Tone", "Be long.", ann)
    assert changed is not None
    assert changed[3] == "Be long."
    assert update_ability(connection, account_id, common[0], "Style", "Be warm.", ben) is not None
    assert delete_ability(connection, account_id, common[0], ann) is True
    assert delete_ability(connection, account_id, mine[0], ann) is True
    assert list_abilities(connection, account_id, ann) == []
