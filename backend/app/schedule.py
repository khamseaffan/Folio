import uuid
from datetime import datetime
from pathlib import Path

import psycopg

from app.bot import apply as apply_bot
from app.bot import default_bot
from app.db import table_exists
from app.thread import apply as apply_thread

_MIGRATION = Path(__file__).resolve().parent.parent / "migrations" / "schedule.sql"

# id, account_id, thread_id, task, when_text, next_run_at, created_at, updated_at, bot_id
ScheduleRow = tuple[
    uuid.UUID,
    uuid.UUID,
    uuid.UUID | None,
    str,
    str,
    datetime | None,
    datetime,
    datetime,
    uuid.UUID | None,
]

_COLUMNS = "id, account_id, thread_id, task, when_text, next_run_at, created_at, updated_at, bot_id"


def apply(connection: psycopg.Connection, force: bool = False) -> None:
    # CREATE statements take table locks, and held inside a request they block other writers.
    # The migration job passes force, so a change to an existing table still lands.
    if not force and table_exists(connection, "schedule"):
        return
    apply_thread(connection, force)
    apply_bot(connection, force)
    connection.execute(_MIGRATION.read_text())


def list_schedules(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    # COMPAT(bots): None lists every bot's schedules, for the profile panel and the due finder;
    # the cleanup change makes the bot required where a bot is acting.
    bot_id: uuid.UUID | None = None,
) -> list[ScheduleRow]:
    apply(connection)
    rows = connection.execute(
        f"""
        SELECT {_COLUMNS}
        FROM schedule
        WHERE account_id = %s
          AND (%s::uuid IS NULL OR bot_id = %s)
        ORDER BY next_run_at ASC NULLS LAST, created_at ASC
        """,
        (account_id, bot_id, bot_id),
    ).fetchall()
    return list(rows)


def get_schedule(
    connection: psycopg.Connection, account_id: uuid.UUID, schedule_id: uuid.UUID
) -> ScheduleRow | None:
    apply(connection)
    return connection.execute(
        f"SELECT {_COLUMNS} FROM schedule WHERE id = %s AND account_id = %s",
        (schedule_id, account_id),
    ).fetchone()


def create_schedule(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    thread_id: uuid.UUID,
    task: str,
    when_text: str,
    next_run_at: datetime | None,
    # COMPAT(bots): None means the thread's bot (the default bot for a thread without one); the
    # cleanup change makes the bot required.
    bot_id: uuid.UUID | None = None,
) -> ScheduleRow | None:
    apply(connection)
    owned = connection.execute(
        "SELECT id, bot_id FROM thread WHERE id = %s AND account_id = %s",
        (thread_id, account_id),
    ).fetchone()
    if owned is None:
        return None
    owner = bot_id if bot_id is not None else owned[1]
    if owner is None:
        owner = default_bot(connection, account_id)[0]
    return connection.execute(
        f"""
        INSERT INTO schedule (account_id, thread_id, task, when_text, next_run_at, bot_id)
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING {_COLUMNS}
        """,
        (account_id, thread_id, task, when_text, next_run_at, owner),
    ).fetchone()


def update_schedule(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    schedule_id: uuid.UUID,
    task: str,
    when_text: str,
    next_run_at: datetime | None,
    # COMPAT(bots): None means any bot's schedule, for a call with no bot (the existing
    # frontend); the cleanup change makes the bot required.
    bot_id: uuid.UUID | None = None,
) -> ScheduleRow | None:
    apply(connection)
    return connection.execute(
        f"""
        UPDATE schedule
        SET task = %s, when_text = %s, next_run_at = %s, updated_at = now()
        WHERE id = %s
          AND account_id = %s
          AND (%s::uuid IS NULL OR bot_id = %s)
        RETURNING {_COLUMNS}
        """,
        (task, when_text, next_run_at, schedule_id, account_id, bot_id, bot_id),
    ).fetchone()


def delete_schedule(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    schedule_id: uuid.UUID,
    # COMPAT(bots): None means any bot's schedule; the cleanup change makes the bot required.
    bot_id: uuid.UUID | None = None,
) -> bool:
    apply(connection)
    deleted = connection.execute(
        """
        DELETE FROM schedule
        WHERE id = %s
          AND account_id = %s
          AND (%s::uuid IS NULL OR bot_id = %s)
        RETURNING id
        """,
        (schedule_id, account_id, bot_id, bot_id),
    ).fetchone()
    return deleted is not None


def due_schedules(connection: psycopg.Connection, limit: int = 50) -> list[ScheduleRow]:
    # Across accounts by design: the tick looks for work and returns nothing to a person.
    apply(connection)
    rows = connection.execute(
        f"""
        SELECT {_COLUMNS}
        FROM schedule
        WHERE next_run_at IS NOT NULL
          AND next_run_at <= now()
        ORDER BY next_run_at ASC
        LIMIT %s
        """,
        (limit,),
    ).fetchall()
    return list(rows)


def set_next_run(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    schedule_id: uuid.UUID,
    expected: datetime,
    next_run_at: datetime | None,
) -> bool:
    apply(connection)
    changed = connection.execute(
        """
        UPDATE schedule
        SET next_run_at = %s, updated_at = now()
        WHERE id = %s
          AND account_id = %s
          AND next_run_at = %s
        RETURNING id
        """,
        (next_run_at, schedule_id, account_id, expected),
    ).fetchone()
    return changed is not None


def park_schedule(connection: psycopg.Connection, schedule_id: uuid.UUID) -> bool:
    # COMPAT(bots): a schedule with no bot and no thread can never fire, so it is taken out of
    # the due list. The row is kept for the person to see. True when this call parked it.
    apply(connection)
    parked = connection.execute(
        """
        UPDATE schedule
        SET next_run_at = NULL, updated_at = now()
        WHERE id = %s
          AND bot_id IS NULL
          AND thread_id IS NULL
          AND next_run_at IS NOT NULL
        RETURNING id
        """,
        (schedule_id,),
    ).fetchone()
    return parked is not None
