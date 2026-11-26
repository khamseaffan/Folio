"""The schema stops naming the removed heartbeat: columns, indexes and check values.

Each test builds its own throwaway schema, so no shared data is touched. A schema is made as the
migration builds it today, then aged back to what a database made before the removal holds.
"""

import uuid
from collections.abc import Iterator

import psycopg
import pytest
from app.db import database_url
from app.migrate import apply_all

OLD_RUN_KINDS = "'research', 'schedule', 'browser', 'web', 'handoff', 'heartbeat'"
OLD_MESSAGE_KINDS = (
    "'chat', 'question', 'result', 'failure', 'handoff_in', 'handoff_out', 'heartbeat', 'plan_card'"
)
OLD_OPERATIONS = "'chat', 'research', 'schedule', 'transcription', 'browser', 'heartbeat'"


@pytest.fixture
def schema() -> Iterator[psycopg.Connection]:
    name = f"hb_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(database_url(), autocommit=True) as connection:
        connection.execute(f"CREATE SCHEMA {name}")  # noqa: S608
        connection.execute(f"SET search_path TO {name}")
        try:
            apply_all(connection)
            yield connection
        finally:
            connection.execute("SET search_path TO public")
            connection.execute(f"DROP SCHEMA {name} CASCADE")  # noqa: S608


def _age(connection: psycopg.Connection) -> None:
    """Make the tables as a database made before the removal has them."""
    connection.execute(
        """
        ALTER TABLE bot ADD COLUMN heartbeat_every_minutes integer,
                        ADD COLUMN heartbeat_next_at timestamptz;
        CREATE INDEX bot_heartbeat_next_at ON bot (heartbeat_next_at)
            WHERE heartbeat_every_minutes IS NOT NULL;
        CREATE INDEX run_heartbeat_by_bot ON run (bot_id, created_at) WHERE kind = 'heartbeat';
        """
    )
    for table, name, column, values in (
        ("run", "run_kind_allowed", "kind", OLD_RUN_KINDS),
        ("message", "message_kind_allowed", "kind", OLD_MESSAGE_KINDS),
        ("usage", "usage_operation_allowed", "operation", OLD_OPERATIONS),
    ):
        connection.execute(f"ALTER TABLE {table} DROP CONSTRAINT {name}")  # noqa: S608
        connection.execute(
            f"ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({column} IN ({values}))"  # noqa: S608
        )


def _columns(connection: psycopg.Connection) -> set[str]:
    rows = connection.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = current_schema() AND table_name = 'bot'"
    ).fetchall()
    return {row[0] for row in rows}


def _indexes(connection: psycopg.Connection) -> set[str]:
    rows = connection.execute(
        "SELECT indexname FROM pg_indexes WHERE schemaname = current_schema()"
    ).fetchall()
    return {row[0] for row in rows}


def _check(connection: psycopg.Connection, table: str, name: str) -> str:
    row = connection.execute(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conrelid = %s::regclass AND conname = %s",
        (table, name),
    ).fetchone()
    assert row is not None
    return row[0]


CHECKS = {
    "run": "run_kind_allowed",
    "message": "message_kind_allowed",
    "usage": "usage_operation_allowed",
}


def _clean(connection: psycopg.Connection) -> None:
    assert not {"heartbeat_every_minutes", "heartbeat_next_at"} & _columns(connection)
    assert not {"bot_heartbeat_next_at", "run_heartbeat_by_bot"} & _indexes(connection)
    for table, name in CHECKS.items():
        assert "heartbeat" not in _check(connection, table, name)


def _seed(connection: psycopg.Connection) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """An account with a bot, a thread, a message, a run and a usage row of ordinary kinds."""
    email = f"contract-{uuid.uuid4().hex}@example.com"
    connection.execute("INSERT INTO email_limit (email) VALUES (%s)", (email,))
    account_id = connection.execute(
        "INSERT INTO account (email) VALUES (%s) RETURNING id", (email,)
    ).fetchone()[0]  # type: ignore[index]
    bot_id = connection.execute(
        "INSERT INTO bot (account_id, name) VALUES (%s, 'Pulse') RETURNING id", (account_id,)
    ).fetchone()[0]  # type: ignore[index]
    thread_id = connection.execute(
        "INSERT INTO thread (account_id, bot_id) VALUES (%s, %s) RETURNING id",
        (account_id, bot_id),
    ).fetchone()[0]  # type: ignore[index]
    connection.execute(
        "INSERT INTO message (account_id, thread_id, role, kind, body) "
        "VALUES (%s, %s, 'assistant', 'chat', 'hi')",
        (account_id, thread_id),
    )
    connection.execute(
        "INSERT INTO run (account_id, thread_id, bot_id, kind, status, task) "
        "VALUES (%s, %s, %s, 'schedule', 'ready', 't')",
        (account_id, thread_id, bot_id),
    )
    connection.execute(
        "INSERT INTO usage (account_id, email, provider, model, usage_missing, operation) "
        "VALUES (%s, %s, 'p', 'm', true, 'chat')",
        (account_id, email),
    )
    return account_id, bot_id, thread_id


def test_a_fresh_database_has_none_of_it(schema):
    _clean(schema)


def test_an_old_database_is_upgraded_and_keeps_its_rows(schema):
    account_id, bot_id, _ = _seed(schema)
    _age(schema)
    schema.execute("UPDATE bot SET heartbeat_every_minutes = NULL WHERE id = %s", (bot_id,))

    apply_all(schema)

    _clean(schema)
    kept = schema.execute(
        "SELECT (SELECT count(*) FROM bot WHERE id = %s), (SELECT count(*) FROM message),"
        " (SELECT count(*) FROM run), (SELECT count(*) FROM usage)",
        (bot_id,),
    ).fetchone()
    assert kept == (1, 1, 1, 1)
    for table in CHECKS:
        with pytest.raises(psycopg.errors.CheckViolation):
            if table == "run":
                schema.execute(
                    "INSERT INTO run (account_id, bot_id, kind, status, task) "
                    "VALUES (%s, %s, 'heartbeat', 'queued', 't')",
                    (account_id, bot_id),
                )
            elif table == "message":
                schema.execute(
                    "INSERT INTO message (account_id, thread_id, role, kind, body) "
                    "SELECT account_id, id, 'assistant', 'heartbeat', 'x' FROM thread LIMIT 1"
                )
            else:
                schema.execute(
                    "INSERT INTO usage (account_id, email, provider, model, usage_missing, "
                    "operation) SELECT id, email, 'p', 'm', true, 'heartbeat' FROM account "
                    "LIMIT 1"
                )


def test_running_it_twice_changes_nothing_more(schema):
    _seed(schema)
    _age(schema)
    apply_all(schema)
    first = (_columns(schema), _indexes(schema))
    apply_all(schema)
    apply_all(schema)
    assert (_columns(schema), _indexes(schema)) == first
    _clean(schema)


def test_a_bot_with_a_heartbeat_setting_stops_the_migration(schema):
    _, bot_id, _ = _seed(schema)
    _age(schema)
    schema.execute("UPDATE bot SET heartbeat_every_minutes = 60 WHERE id = %s", (bot_id,))
    with pytest.raises(psycopg.errors.RaiseException, match="heartbeat setting"):
        apply_all(schema)
    # Nothing was dropped.
    assert {"heartbeat_every_minutes", "heartbeat_next_at"} <= _columns(schema)
    assert schema.execute("SELECT heartbeat_every_minutes FROM bot").fetchone() == (60,)


@pytest.mark.parametrize(
    "table, statement, message",
    [
        (
            "message",
            "INSERT INTO message (account_id, thread_id, role, kind, body) "
            "SELECT account_id, id, 'assistant', 'heartbeat', 'woke' FROM thread LIMIT 1",
            "message rows still have",
        ),
        (
            "run",
            "INSERT INTO run (account_id, bot_id, kind, status, task) "
            "SELECT account_id, id, 'heartbeat', 'ready', 't' FROM bot LIMIT 1",
            "run rows still have",
        ),
        (
            "usage",
            "INSERT INTO usage (account_id, email, provider, model, usage_missing, operation) "
            "SELECT id, email, 'p', 'm', true, 'heartbeat' FROM account LIMIT 1",
            "usage rows still have",
        ),
    ],
)
def test_a_row_with_a_removed_value_stops_the_migration_and_is_not_deleted(
    schema, table, statement, message
):
    _seed(schema)
    _age(schema)
    schema.execute(statement)
    before = schema.execute(f"SELECT count(*) FROM {table}").fetchone()  # noqa: S608

    with pytest.raises(psycopg.errors.RaiseException, match=message):
        apply_all(schema)

    assert schema.execute(f"SELECT count(*) FROM {table}").fetchone() == before  # noqa: S608
    assert "heartbeat" in _check(schema, table, CHECKS[table])


def test_a_refusal_in_the_migration_transaction_leaves_every_table_as_it_was(schema):
    _seed(schema)
    _age(schema)
    schema.execute(
        "INSERT INTO message (account_id, thread_id, role, kind, body) "
        "SELECT account_id, id, 'assistant', 'heartbeat', 'woke' FROM thread LIMIT 1"
    )
    # The migration job runs every step on one connection and commits only at the end.
    with pytest.raises(psycopg.errors.RaiseException):
        with schema.transaction():
            apply_all(schema)
    assert {"heartbeat_every_minutes", "heartbeat_next_at"} <= _columns(schema)
    assert {"bot_heartbeat_next_at", "run_heartbeat_by_bot"} <= _indexes(schema)
    for table, name in CHECKS.items():
        assert "heartbeat" in _check(schema, table, name)
