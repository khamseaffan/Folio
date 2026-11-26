import uuid
from datetime import datetime
from decimal import Decimal

import psycopg
import pytest
from app.account import ensure_account
from app.bot import bot_for_thread, default_bot
from app.db import connect
from app.message import insert_message
from app.thread import create_thread
from app.usage import (
    SEARCH_PRICE,
    apply,
    record_search,
    record_usage,
    token_totals_for_email,
    tokens_for_email,
)

PROVIDER = "openai"
MODEL = "gpt-6.1-sol"


def _account_existed(email: str) -> bool:
    stored = email.lower()
    with connect() as connection:
        present = connection.execute("SELECT to_regclass('public.account')").fetchone()
        if present is None or present[0] is None:
            return False
        row = connection.execute(
            "SELECT id FROM account WHERE email = %s",
            (stored,),
        ).fetchone()
    return row is not None


def _delete_usage(account_id: uuid.UUID, email: str) -> None:
    stored = email.lower()
    with connect() as connection:
        present = connection.execute("SELECT to_regclass('public.usage')").fetchone()
        if present is None or present[0] is None:
            return
        connection.execute(
            """
            DELETE FROM usage
            WHERE email = %s
               OR account_id = %s
            """,
            (stored, account_id),
        )


def _delete_account(account_id: uuid.UUID, email: str) -> None:
    stored = email.lower()
    with connect() as connection:
        account = connection.execute("SELECT to_regclass('public.account')").fetchone()
        if account is not None and account[0] is not None:
            connection.execute("DELETE FROM account WHERE id = %s", (account_id,))
        limit = connection.execute("SELECT to_regclass('public.email_limit')").fetchone()
        if limit is not None and limit[0] is not None:
            connection.execute(
                "DELETE FROM email_limit WHERE email = %s",
                (stored,),
            )


@pytest.fixture
def account():
    email = f"usage-{uuid.uuid4()}@example.com"
    existed = _account_existed(email)
    account_id = ensure_account(str(uuid.uuid4()), email)
    try:
        yield account_id, email
    finally:
        _delete_usage(account_id, email)
        if not existed:
            _delete_account(account_id, email)


def test_complete_row_stores_counts_and_decimal_cost(account) -> None:
    account_id, email = account
    with connect() as connection:
        stored = record_usage(
            connection,
            account_id,
            email.upper(),
            "chat",
            PROVIDER,
            MODEL,
            1_000_000,
            2,
            1_000_002,
        )
    assert stored[1] == account_id
    assert stored[2] == email
    assert isinstance(stored[3], datetime)
    assert stored[3].tzinfo is not None
    assert stored[4] == PROVIDER
    assert stored[5] == MODEL
    assert stored[6] == 1_000_000
    assert stored[7] == 2
    assert stored[8] == 1_000_002
    assert stored[9] == Decimal("2.00002")
    assert isinstance(stored[9], Decimal)
    assert stored[10] is False
    assert stored[11] is None
    assert stored[12] is None
    assert stored[13] == "chat"


def test_missing_count_is_stored_null(account) -> None:
    account_id, email = account
    cases = ((None, 4, 5), (4, None, 5), (4, 5, None))
    with connect() as connection:
        for given in cases:
            stored = record_usage(
                connection,
                account_id,
                email,
                "chat",
                PROVIDER,
                MODEL,
                given[0],
                given[1],
                given[2],
            )
            row = connection.execute(
                """
                SELECT input_tokens, output_tokens, total_tokens, usage_missing, expected_cost
                FROM usage
                WHERE id = %s
                """,
                (stored[0],),
            ).fetchone()
            assert row == (given[0], given[1], given[2], True, None)
            assert row[0] != 0
            assert row[1] != 0
            assert row[2] != 0


def test_unknown_model_has_null_cost(account) -> None:
    account_id, email = account
    with connect() as connection:
        stored = record_usage(
            connection,
            account_id,
            email,
            "research",
            PROVIDER,
            "not-a-published-model",
            4,
            5,
            9,
        )
    assert stored[6] == 4
    assert stored[7] == 5
    assert stored[8] == 9
    assert stored[9] is None
    assert stored[10] is False


def test_bad_operation_is_rejected(account) -> None:
    account_id, email = account
    with connect() as connection:
        apply(connection)
    with pytest.raises(psycopg.errors.CheckViolation):
        with connect() as connection:
            record_usage(
                connection,
                account_id,
                email,
                "summary",
                PROVIDER,
                MODEL,
                1,
                1,
                2,
            )
    with connect() as connection:
        count = connection.execute(
            "SELECT count(*) FROM usage WHERE email = %s",
            (email,),
        ).fetchone()
    assert count == (0,)


def test_run_id_stays_null_or_names_a_real_run(account) -> None:
    from app.run import create_run
    from app.thread import create_thread

    account_id, email = account
    with connect() as connection:
        thread = create_thread(
            connection, account_id, name=None, bot_id=default_bot(connection, account_id)[0]
        )
        run = create_run(
            connection,
            account_id,
            thread[0],
            None,
            "research",
            "look",
            bot_id=bot_for_thread(connection, account_id, thread[0])[0],
        )
        assert run is not None
        omitted = record_usage(
            connection,
            account_id,
            email,
            "schedule",
            PROVIDER,
            MODEL,
            1,
            1,
            2,
        )
        supplied = record_usage(
            connection,
            account_id,
            email,
            "browser",
            PROVIDER,
            MODEL,
            1,
            1,
            2,
            None,
            run[0],
        )
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            record_usage(
                connection,
                account_id,
                email,
                "browser",
                PROVIDER,
                MODEL,
                1,
                1,
                2,
                None,
                uuid.uuid4(),
            )
    assert omitted[12] is None
    assert supplied[12] == run[0]


def test_delete_message_keeps_usage_account_and_email(account) -> None:
    account_id, email = account
    with connect() as connection:
        thread = create_thread(
            connection, account_id, name=None, bot_id=default_bot(connection, account_id)[0]
        )
        message = insert_message(
            connection,
            account_id,
            thread[0],
            "assistant",
            "chat",
            "hi",
        )
        assert message is not None
        stored = record_usage(
            connection,
            account_id,
            email,
            "chat",
            PROVIDER,
            MODEL,
            8,
            9,
            17,
            message[0],
        )
        connection.execute(
            "DELETE FROM message WHERE id = %s AND account_id = %s",
            (message[0], account_id),
        )
        kept = connection.execute(
            """
            SELECT account_id, email, message_id
            FROM usage
            WHERE id = %s
            """,
            (stored[0],),
        ).fetchone()
    assert kept == (account_id, email, None)


def test_delete_thread_keeps_usage_account_and_email(account) -> None:
    account_id, email = account
    with connect() as connection:
        thread = create_thread(
            connection, account_id, name=None, bot_id=default_bot(connection, account_id)[0]
        )
        message = insert_message(
            connection,
            account_id,
            thread[0],
            "assistant",
            "chat",
            "hi",
        )
        assert message is not None
        stored = record_usage(
            connection,
            account_id,
            email,
            "chat",
            PROVIDER,
            MODEL,
            8,
            9,
            17,
            message[0],
        )
        connection.execute(
            "DELETE FROM thread WHERE id = %s AND account_id = %s",
            (thread[0], account_id),
        )
        removed = connection.execute(
            "SELECT count(*) FROM message WHERE id = %s",
            (message[0],),
        ).fetchone()
        kept = connection.execute(
            """
            SELECT account_id, email, message_id
            FROM usage
            WHERE id = %s
            """,
            (stored[0],),
        ).fetchone()
    assert removed == (0,)
    assert kept == (account_id, email, None)


def test_tokens_for_email_sums_only_complete_totals(account) -> None:
    account_id, email = account
    with connect() as connection:
        record_usage(
            connection,
            account_id,
            email,
            "chat",
            PROVIDER,
            MODEL,
            3,
            4,
            10,
        )
        record_usage(
            connection,
            account_id,
            email,
            "transcription",
            PROVIDER,
            MODEL,
            None,
            1,
            99,
        )
        record_usage(
            connection,
            account_id,
            email,
            "chat",
            PROVIDER,
            MODEL,
            1,
            1,
            5,
        )
        assert tokens_for_email(connection, email.upper()) == 15
        assert tokens_for_email(connection, f"none-{uuid.uuid4()}@example.com") == 0


def test_token_totals_for_email_sums_each_count_and_skips_missing(account) -> None:
    account_id, email = account
    with connect() as connection:
        record_usage(connection, account_id, email, "chat", PROVIDER, MODEL, 3, 4, 7)
        record_usage(connection, account_id, email, "chat", PROVIDER, MODEL, 1, 1, 2)
        record_usage(connection, account_id, email, "chat", PROVIDER, MODEL, None, 9, 99)
        assert token_totals_for_email(connection, email.upper()) == (4, 5, 9)
        none = f"none-{uuid.uuid4()}@example.com"
        assert token_totals_for_email(connection, none) == (0, 0, 0)


def _run_id(account_id: uuid.UUID) -> uuid.UUID:
    from app.run import create_run

    with connect() as connection:
        thread = create_thread(
            connection, account_id, name=None, bot_id=default_bot(connection, account_id)[0]
        )
        run = create_run(
            connection,
            account_id,
            thread[0],
            None,
            "research",
            "look",
            bot_id=bot_for_thread(connection, account_id, thread[0])[0],
        )
    assert run is not None
    return run[0]


def test_record_search_stores_one_priced_row_without_tokens(account) -> None:
    account_id, email = account
    run_id = _run_id(account_id)
    with connect() as connection:
        row = record_search(connection, account_id, email.upper(), run_id)
    assert row[1] == account_id
    assert row[2] == email
    assert (row[4], row[5]) == ("tavily", "search")
    assert row[6:9] == (None, None, None)
    assert row[9] == SEARCH_PRICE
    assert row[10] is False
    assert row[12] == run_id
    assert row[13] == "research"
    with connect() as connection:
        flags = connection.execute(
            "SELECT estimated, usage_missing FROM usage WHERE id = %s", (row[0],)
        ).fetchone()
    assert flags == (False, False)


def test_a_search_row_can_be_named_for_a_scheduled_run(account) -> None:
    account_id, email = account
    with connect() as connection:
        row = record_search(connection, account_id, email, _run_id(account_id), "schedule")
    assert (row[4], row[5], row[13]) == ("tavily", "search", "schedule")


def test_a_search_row_adds_no_tokens(account) -> None:
    account_id, email = account
    with connect() as connection:
        record_usage(connection, account_id, email, "chat", PROVIDER, MODEL, 3, 4, 7)
        record_search(connection, account_id, email, _run_id(account_id))
        assert tokens_for_email(connection, email) == 7
        assert token_totals_for_email(connection, email) == (3, 4, 7)


def test_a_search_row_keeps_the_account_until_it_is_deleted(account) -> None:
    account_id, email = account
    with connect() as connection:
        row = record_search(connection, account_id, email, _run_id(account_id))
    with connect() as connection:
        kept = connection.execute(
            "SELECT account_id FROM usage WHERE id = %s", (row[0],)
        ).fetchone()
    assert kept == (account_id,)
    with connect() as connection:
        connection.execute("DELETE FROM account WHERE id = %s", (account_id,))
    with connect() as connection:
        after = connection.execute(
            "SELECT account_id, email FROM usage WHERE id = %s", (row[0],)
        ).fetchone()
    assert after == (None, email)


def test_apply_is_idempotent() -> None:
    with connect() as connection:
        apply(connection)
        apply(connection)
        columns = connection.execute(
            """
            SELECT column_name, is_nullable, column_default
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'usage'
            ORDER BY ordinal_position
            """
        ).fetchall()
        checks = connection.execute(
            """
            SELECT conname
            FROM pg_constraint
            WHERE conrelid = 'public.usage'::regclass
              AND contype = 'c'
            ORDER BY conname
            """
        ).fetchall()
        operation = connection.execute(
            """
            SELECT pg_get_constraintdef(oid)
            FROM pg_constraint
            WHERE conrelid = 'public.usage'::regclass
              AND conname = 'usage_operation_allowed'
            """
        ).fetchone()
        message_fk = connection.execute(
            """
            SELECT pg_get_constraintdef(oid)
            FROM pg_constraint
            WHERE conrelid = 'public.usage'::regclass
              AND conname = 'usage_message_account_fkey'
            """
        ).fetchone()
        foreign_keys = connection.execute(
            """
            SELECT pg_get_constraintdef(oid)
            FROM pg_constraint
            WHERE conrelid = 'public.usage'::regclass
              AND contype = 'f'
            """
        ).fetchall()
        indexes = connection.execute(
            """
            SELECT indexname, indexdef
            FROM pg_indexes
            WHERE schemaname = 'public'
              AND tablename = 'usage'
            """
        ).fetchall()
    by_name = {column[0]: column for column in columns}
    assert [column[0] for column in columns] == [
        "id",
        "account_id",
        "email",
        "at",
        "provider",
        "model",
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "expected_cost",
        "usage_missing",
        "message_id",
        "run_id",
        "operation",
        "estimated",
        "bot_id",
    ]
    assert by_name["account_id"][1] == "YES"
    assert by_name["input_tokens"] == ("input_tokens", "YES", None)
    assert by_name["output_tokens"] == ("output_tokens", "YES", None)
    assert by_name["total_tokens"] == ("total_tokens", "YES", None)
    assert by_name["expected_cost"][1] == "YES"
    assert by_name["expected_cost"][2] is None
    assert by_name["usage_missing"] == ("usage_missing", "NO", None)
    assert by_name["run_id"] == ("run_id", "YES", None)
    assert by_name["id"][2] is not None
    assert "gen_random_uuid()" in by_name["id"][2]
    assert by_name["at"][2] is not None
    assert "now()" in by_name["at"][2]
    assert checks == [("usage_email_lowercase",), ("usage_operation_allowed",)]
    assert operation is not None
    for name in ("chat", "research", "schedule", "transcription", "browser"):
        assert name in operation[0]
    assert "heartbeat" not in operation[0]
    assert "summary" not in operation[0]
    assert message_fk is not None
    assert "FOREIGN KEY (message_id, account_id)" in message_fk[0]
    assert "REFERENCES message" in message_fk[0]
    assert "ON DELETE SET NULL (message_id)" in message_fk[0]
    assert "SET NULL (account_id" not in message_fk[0]
    run_fk = [definition[0] for definition in foreign_keys if "run_id" in definition[0]]
    assert len(run_fk) == 1
    assert "FOREIGN KEY (run_id, account_id)" in run_fk[0]
    assert "REFERENCES run" in run_fk[0]
    assert "ON DELETE SET NULL (run_id)" in run_fk[0]
    bot_fk = [definition[0] for definition in foreign_keys if "bot_id" in definition[0]]
    assert len(bot_fk) == 1
    assert "FOREIGN KEY (bot_id, account_id)" in bot_fk[0]
    assert "REFERENCES bot" in bot_fk[0]
    assert "ON DELETE SET NULL (bot_id)" in bot_fk[0]
    assert by_name["bot_id"] == ("bot_id", "YES", None)
    index_by_name = {row[0]: row[1] for row in indexes}
    assert "usage_bot_id" in index_by_name
    assert "usage_email" in index_by_name
    assert "usage_account_id_at" in index_by_name
    assert "usage_account_id_provider_model" in index_by_name
    assert "WHERE (account_id IS NOT NULL)" in index_by_name["usage_account_id_at"]


def test_expected_cost_for_an_anthropic_model(account) -> None:
    account_id, email = account
    with connect() as connection:
        row = record_usage(
            connection, account_id, email, "chat", "anthropic", "claude-haiku-5-5", 1000, 100, 1100
        )
    assert (
        row[9]
        == Decimal("1000") * Decimal("0.10") / 1_000_000
        + Decimal("100") * Decimal("0.50") / 1_000_000
    )


def test_a_usage_row_carries_the_bot(account) -> None:
    from app.bot import create_bot, default_bot

    account_id, email = account
    with connect() as connection:
        folio = default_bot(connection, account_id)
        ann = create_bot(connection, account_id, "Ann")
        tagged = record_usage(
            connection, account_id, email, "chat", PROVIDER, MODEL, 1, 1, 2, bot_id=ann[0]
        )
        plain = record_usage(connection, account_id, email, "chat", PROVIDER, MODEL, 1, 1, 2)
        searched = record_search(connection, account_id, email, None, bot_id=folio[0])

        def bot_of(row):
            return connection.execute(
                "SELECT bot_id FROM usage WHERE id = %s", (row[0],)
            ).fetchone()

        assert bot_of(tagged) == (ann[0],)
        assert bot_of(plain) == (None,)
        assert bot_of(searched) == (folio[0],)
        # Deleting the bot keeps the row, with the tag cleared.
        connection.execute("DELETE FROM bot WHERE id = %s", (ann[0],))
        assert bot_of(tagged) == (None,)
        assert connection.execute(
            "SELECT account_id FROM usage WHERE id = %s", (tagged[0],)
        ).fetchone() == (account_id,)


def test_usage_for_a_deleted_bot_is_still_recorded_with_the_tag_cleared() -> None:
    from app import bot

    email = f"usage-bot-{uuid.uuid4().hex}@example.com"
    account_id = ensure_account(f"local:{email}", email)
    try:
        with connect() as connection:
            scout = bot.create_bot(connection, account_id, "Scout")
            kept = record_usage(
                connection, account_id, email, "chat", PROVIDER, MODEL, 1, 2, 3, bot_id=scout[0]
            )
            assert bot.delete_bot(connection, account_id, scout[0]) is True
            late = record_usage(
                connection, account_id, email, "chat", PROVIDER, MODEL, 10, 20, 30, bot_id=scout[0]
            )
            searched = record_search(connection, account_id, email, None, bot_id=scout[0])
            rows = connection.execute(
                "SELECT id, bot_id, email, total_tokens FROM usage WHERE email = %s",
                (email.lower(),),
            ).fetchall()
            assert set(rows) == {
                (kept[0], None, email.lower(), 3),
                (late[0], None, email.lower(), 30),
                (searched[0], None, email.lower(), None),
            }
            assert tokens_for_email(connection, email) == 33
    finally:
        _delete_usage(account_id, email)
