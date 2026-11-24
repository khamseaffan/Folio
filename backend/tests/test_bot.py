import uuid

import pytest
from app import bot, thread
from app.account import ensure_account
from app.db import connect


@pytest.fixture
def account_id():
    email = f"bot-{uuid.uuid4().hex}@example.com"
    created = ensure_account(f"local:{email}", email)
    yield created
    with connect() as connection:
        connection.execute("DELETE FROM account WHERE id = %s", (created,))
        connection.execute("DELETE FROM email_limit WHERE email = %s", (email,))


def _count(connection, table: str, account: uuid.UUID) -> int:
    row = connection.execute(
        f"SELECT count(*) FROM {table} WHERE account_id = %s",  # noqa: S608
        (account,),
    ).fetchone()
    assert row is not None
    return row[0]


def test_create_bot_makes_its_current_thread(account_id):
    with connect() as connection:
        created = bot.create_bot(connection, account_id, "Scout", "Find things")
        current = bot.current_thread(connection, account_id, created[0])
        assert current is not None
        assert current[2] == "Scout"
        assert created[6] == current[0]
        assert created[3] == "Find things"
        assert bot.bot_for_thread(connection, account_id, current[0]) == created


def test_bot_names_are_unique_ignoring_case(account_id):
    with connect() as connection:
        bot.create_bot(connection, account_id, "Scout")
        with pytest.raises(bot.BotError) as raised:
            bot.create_bot(connection, account_id, "sCOUT")
        assert raised.value.code == "name_taken"
        assert bot.get_bot_by_name(connection, account_id, "SCOUT") is not None


def test_bot_name_length_is_1_to_40(account_id):
    with connect() as connection:
        for name in ("", "x" * 41):
            with pytest.raises(bot.BotError) as raised:
                bot.create_bot(connection, account_id, name)
            assert raised.value.code == "bad_name"
        assert bot.create_bot(connection, account_id, "x" * 40) is not None


def test_an_account_holds_at_most_20_bots(account_id):
    with connect() as connection:
        # The account already has Folio.
        for number in range(bot.MAX_BOTS - 1):
            bot.create_bot(connection, account_id, f"bot {number}")
        with pytest.raises(bot.BotError) as raised:
            bot.create_bot(connection, account_id, "one too many")
        assert raised.value.code == "limit"


def test_ensure_default_bot_is_idempotent(account_id):
    with connect() as connection:
        first = bot.ensure_default_bot(connection, account_id)
        second = bot.ensure_default_bot(connection, account_id)
        assert first[0] == second[0]
        assert first[2] == "Folio"
        assert bot.default_bot(connection, account_id)[0] == first[0]
        assert len(bot.list_bots(connection, account_id)) == 1
        assert _count(connection, "thread", account_id) == 1


def test_backfill_adopts_legacy_threads_as_older_conversations(account_id):
    from app.message import insert_message

    with connect() as connection:
        connection.execute("DELETE FROM bot WHERE account_id = %s", (account_id,))
        legacy = []
        for number in range(3):
            row = thread.create_thread(connection, account_id, f"old {number}")
            insert_message(connection, account_id, row[0], "person", "chat", f"hello {number}")
            legacy.append(row[0])
        assert _count(connection, "thread", account_id) == 3
        bots_before = _count(connection, "bot", account_id)
        assert bots_before == 0

        bot.apply(connection, force=True)

        folio = bot.default_bot(connection, account_id)
        assert folio[2] == "Folio"
        owners = connection.execute(
            "SELECT bot_id FROM thread WHERE id = ANY(%s)", (legacy,)
        ).fetchall()
        assert {row[0] for row in owners} == {folio[0]}
        assert folio[6] is not None
        assert folio[6] not in legacy
        assert _count(connection, "message", account_id) == 3
        counts = (
            _count(connection, "thread", account_id),
            _count(connection, "bot", account_id),
            _count(connection, "message", account_id),
        )
        assert counts == (4, 1, 3)

        bot.apply(connection, force=True)

        again = (
            _count(connection, "thread", account_id),
            _count(connection, "bot", account_id),
            _count(connection, "message", account_id),
        )
        assert again == counts
        assert bot.default_bot(connection, account_id)[6] == folio[6]


def test_backfill_gives_an_account_with_no_threads_a_default_bot(account_id):
    with connect() as connection:
        connection.execute("DELETE FROM bot WHERE account_id = %s", (account_id,))
        assert _count(connection, "thread", account_id) == 0

        bot.apply(connection, force=True)

        folio = bot.default_bot(connection, account_id)
        assert folio[2] == "Folio"
        assert bot.current_thread(connection, account_id, folio[0]) is not None
        assert _count(connection, "thread", account_id) == 1


def test_a_thread_made_by_old_code_is_adopted_by_the_next_migration(account_id):
    with connect() as connection:
        folio = bot.ensure_default_bot(connection, account_id)
        old = connection.execute(
            "INSERT INTO thread (account_id, name) VALUES (%s, 'from old code') RETURNING id",
            (account_id,),
        ).fetchone()
        assert old is not None

        bot.apply(connection, force=True)

        owner = connection.execute("SELECT bot_id FROM thread WHERE id = %s", (old[0],)).fetchone()
        assert owner == (folio[0],)
        assert bot.default_bot(connection, account_id)[6] == folio[6]
        assert folio[6] != old[0]


def test_new_accounts_get_folio(account_id):
    with connect() as connection:
        folio = bot.default_bot(connection, account_id)
        assert folio[2] == "Folio"
        assert bot.current_thread(connection, account_id, folio[0]) is not None


def test_heartbeat_and_rename_and_job(account_id):
    with connect() as connection:
        folio = bot.default_bot(connection, account_id)
        on = bot.set_heartbeat(connection, account_id, folio[0], 60)
        assert on is not None
        assert on[4] == 60
        assert on[5] is not None
        off = bot.set_heartbeat(connection, account_id, folio[0], None)
        assert off is not None
        assert off[4] is None
        assert off[5] is None
        with pytest.raises(bot.BotError) as raised:
            bot.set_heartbeat(connection, account_id, folio[0], 7)
        assert raised.value.code == "bad_heartbeat"
        renamed = bot.rename_bot(connection, account_id, folio[0], "Prime")
        assert renamed is not None
        assert renamed[2] == "Prime"
        worked = bot.set_job(connection, account_id, folio[0], "Do the job")
        assert worked is not None
        assert worked[3] == "Do the job"


def test_a_deleted_current_thread_is_made_again(account_id):
    with connect() as connection:
        folio = bot.default_bot(connection, account_id)
        assert folio[6] is not None
        assert thread.delete_thread(connection, account_id, folio[6])
        assert bot.get_bot(connection, account_id, folio[0])[6] is None

        fresh = bot.current_thread(connection, account_id, folio[0])

        assert fresh is not None
        assert fresh[0] != folio[6]
        assert bot.get_bot(connection, account_id, folio[0])[6] == fresh[0]


def test_two_repairs_make_only_one_thread(account_id):
    with connect() as connection:
        folio = bot.default_bot(connection, account_id)
        thread.delete_thread(connection, account_id, folio[6])

        first = bot.current_thread(connection, account_id, folio[0])
        second = bot.ensure_default_bot(connection, account_id)

        assert first is not None
        assert second[6] == first[0]
        assert _count(connection, "thread", account_id) == 1


def test_renaming_onto_an_existing_name_is_refused(account_id):
    with connect() as connection:
        scout = bot.create_bot(connection, account_id, "Scout")
        with pytest.raises(bot.BotError) as raised:
            bot.rename_bot(connection, account_id, scout[0], "fOLIO")
        assert raised.value.code == "name_taken"
        same = bot.rename_bot(connection, account_id, scout[0], "SCOUT")
        assert same is not None
        assert same[2] == "SCOUT"
