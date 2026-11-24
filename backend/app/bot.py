import unicodedata
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import psycopg

from app import thread
from app.db import table_exists

_MIGRATION = Path(__file__).resolve().parent.parent / "migrations" / "bot.sql"

# id, account_id, name, job, heartbeat_every_minutes, heartbeat_next_at, current_thread_id,
# created_at.
BotRow = tuple[
    uuid.UUID, uuid.UUID, str, str, int | None, datetime | None, uuid.UUID | None, datetime
]

MAX_BOTS = 20
NAME_LIMIT = 40
# A job is read in every call of its bot and in the other bots' prompts, so it is bounded.
JOB_LIMIT = 2_000
DEFAULT_NAME = "Folio"
HEARTBEAT_CHOICES = (30, 60, 180, 360, 720, 1440)

_COLUMNS = (
    "id, account_id, name, job, heartbeat_every_minutes, heartbeat_next_at, "
    "current_thread_id, created_at"
)


ROSTER_JOB_CHARS = 120


@dataclass(frozen=True)
class BotContext:
    """What a bot's prompt knows about the bots, found once when a turn or run starts."""

    name: str
    job: str
    own_profile: str | None
    # The other bots, oldest first, as (name, first line of the job). Nothing else of theirs.
    others: tuple[tuple[str, str], ...]


class BotError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        # One of bad_name, bad_job, name_taken, limit, bad_heartbeat, last_bot.
        self.code = code


def apply(connection: psycopg.Connection, force: bool = False) -> None:
    # CREATE statements take table locks, and held inside a request they block other writers.
    # The migration job passes force, so a change to an existing table still lands.
    if not force and table_exists(connection, "bot"):
        return
    thread.apply(connection, force)
    connection.execute(_MIGRATION.read_text())


def _unprintable(char: str) -> bool:
    """A control, line-separator or invisible format character; a joiner of emoji is kept."""
    if char == "\u200d":
        return False
    return unicodedata.category(char) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp")


def _roster_name(name: str) -> str:
    """A name on one line, whatever was stored before names were checked."""
    return " ".join("".join(c for c in name if not _unprintable(c) or c.isspace()).split())


def _clean_name(name: str) -> str:
    stripped = name.strip()
    if not 1 <= len(stripped) <= NAME_LIMIT or any(_unprintable(c) for c in stripped):
        raise BotError("bad_name")
    return stripped


def _clean_job(job: str) -> str:
    if len(job) > JOB_LIMIT or "\x00" in job:
        raise BotError("bad_job")
    try:
        job.encode("utf-8")
    except UnicodeEncodeError:
        raise BotError("bad_job") from None
    return job.strip()


def create_bot(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    name: str,
    job: str = "",
) -> BotRow:
    apply(connection)
    clean = _clean_name(name)
    clean_job = _clean_job(job)
    # Holding the account row makes two creations of the same account take turns, so the count
    # below is not raced.
    connection.execute("SELECT id FROM account WHERE id = %s FOR UPDATE", (account_id,))
    total = connection.execute(
        "SELECT count(*) FROM bot WHERE account_id = %s", (account_id,)
    ).fetchone()
    if total is not None and total[0] >= MAX_BOTS:
        raise BotError("limit")
    taken = connection.execute(
        "SELECT 1 FROM bot WHERE account_id = %s AND lower(name) = lower(%s)",
        (account_id, clean),
    ).fetchone()
    if taken is not None:
        raise BotError("name_taken")
    created = connection.execute(
        """
        INSERT INTO bot (account_id, name, job)
        VALUES (%s, %s, %s)
        RETURNING id
        """,
        (account_id, clean, clean_job),
    ).fetchone()
    if created is None:
        raise RuntimeError("bot was not stored")
    made = thread.create_thread(connection, account_id, clean, created[0])
    row = connection.execute(
        f"""
        UPDATE bot
        SET current_thread_id = %s
        WHERE id = %s
          AND account_id = %s
        RETURNING {_COLUMNS}
        """,  # noqa: S608
        (made[0], created[0], account_id),
    ).fetchone()
    if row is None:
        raise RuntimeError("bot was not stored")
    return row


def _with_current_thread(connection: psycopg.Connection, row: BotRow) -> BotRow:
    """Give a bot without a current thread a fresh one.

    The pointer is null after its thread was deleted. The bot row is locked, so two callers
    do not both create a thread.
    """
    if row[6] is not None:
        return row
    # The account row first, then the bot row: the one lock order of every writer (send,
    # create, rename, delete, ensure_default_bot). Taking the bot row first would deadlock with a
    # send that holds the account row and waits on this bot, because the thread insert below
    # takes a key-share lock on the account row. A caller that already holds it keeps it.
    connection.execute("SELECT id FROM account WHERE id = %s FOR UPDATE", (row[1],))
    locked = connection.execute(
        f"""
        SELECT {_COLUMNS}
        FROM bot
        WHERE id = %s
          AND account_id = %s
        FOR UPDATE
        """,  # noqa: S608
        (row[0], row[1]),
    ).fetchone()
    if locked is None:
        return row
    if locked[6] is not None:
        return locked
    made = thread.create_thread(connection, row[1], locked[2], locked[0])
    fixed = connection.execute(
        f"""
        UPDATE bot
        SET current_thread_id = %s
        WHERE id = %s
          AND account_id = %s
        RETURNING {_COLUMNS}
        """,  # noqa: S608
        (made[0], row[0], row[1]),
    ).fetchone()
    if fixed is None:
        raise RuntimeError("bot was not stored")
    return fixed


def list_bots(connection: psycopg.Connection, account_id: uuid.UUID) -> list[BotRow]:
    apply(connection)
    rows = connection.execute(
        f"""
        SELECT {_COLUMNS}
        FROM bot
        WHERE account_id = %s
        ORDER BY created_at ASC, id ASC
        """,  # noqa: S608
        (account_id,),
    ).fetchall()
    return list(rows)


def get_bot(
    connection: psycopg.Connection, account_id: uuid.UUID, bot_id: uuid.UUID
) -> BotRow | None:
    apply(connection)
    return connection.execute(
        f"""
        SELECT {_COLUMNS}
        FROM bot
        WHERE id = %s
          AND account_id = %s
        """,  # noqa: S608
        (bot_id, account_id),
    ).fetchone()


def get_bot_by_name(
    connection: psycopg.Connection, account_id: uuid.UUID, name: str
) -> BotRow | None:
    apply(connection)
    return connection.execute(
        f"""
        SELECT {_COLUMNS}
        FROM bot
        WHERE account_id = %s
          AND lower(name) = lower(%s)
        """,  # noqa: S608
        (account_id, name.strip()),
    ).fetchone()


def rename_bot(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    bot_id: uuid.UUID,
    name: str,
) -> BotRow | None:
    apply(connection)
    clean = _clean_name(name)
    # The same account lock as create_bot, so two renames or a create do not race on a name.
    connection.execute("SELECT id FROM account WHERE id = %s FOR UPDATE", (account_id,))
    taken = connection.execute(
        """
        SELECT 1
        FROM bot
        WHERE account_id = %s
          AND lower(name) = lower(%s)
          AND id <> %s
        """,
        (account_id, clean, bot_id),
    ).fetchone()
    if taken is not None:
        raise BotError("name_taken")
    renamed = connection.execute(
        f"""
        UPDATE bot
        SET name = %s
        WHERE id = %s
          AND account_id = %s
        RETURNING {_COLUMNS}
        """,  # noqa: S608
        (clean, bot_id, account_id),
    ).fetchone()
    # A bot is one conversation, named after the bot, so its current thread takes the new name
    # in the same transaction. Older conversations keep theirs.
    if renamed is not None and renamed[6] is not None:
        thread.rename_thread(connection, account_id, renamed[6], clean)
    return renamed


def set_job(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    bot_id: uuid.UUID,
    job: str,
) -> BotRow | None:
    apply(connection)
    clean_job = _clean_job(job)
    return connection.execute(
        f"""
        UPDATE bot
        SET job = %s
        WHERE id = %s
          AND account_id = %s
        RETURNING {_COLUMNS}
        """,  # noqa: S608
        (clean_job, bot_id, account_id),
    ).fetchone()


def set_heartbeat(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    bot_id: uuid.UUID,
    every_minutes: int | None,
) -> BotRow | None:
    apply(connection)
    if every_minutes is not None and every_minutes not in HEARTBEAT_CHOICES:
        raise BotError("bad_heartbeat")
    return connection.execute(
        f"""
        UPDATE bot
        SET heartbeat_every_minutes = %(every)s::integer,
            heartbeat_next_at = CASE
                WHEN %(every)s::integer IS NULL THEN NULL
                ELSE now() + make_interval(mins => %(every)s::integer)
            END
        WHERE id = %(id)s
          AND account_id = %(account)s
        RETURNING {_COLUMNS}
        """,  # noqa: S608
        {"every": every_minutes, "id": bot_id, "account": account_id},
    ).fetchone()


def default_bot(connection: psycopg.Connection, account_id: uuid.UUID) -> BotRow:
    """The oldest bot of the account, which an account always has."""
    apply(connection)
    row = connection.execute(
        f"""
        SELECT {_COLUMNS}
        FROM bot
        WHERE account_id = %s
        ORDER BY created_at ASC, id ASC
        LIMIT 1
        """,  # noqa: S608
        (account_id,),
    ).fetchone()
    if row is None:
        raise RuntimeError("account has no bot")
    return row


def ensure_default_bot(connection: psycopg.Connection, account_id: uuid.UUID) -> BotRow:
    apply(connection)
    # The account row is held so two first requests do not both create Folio.
    connection.execute("SELECT id FROM account WHERE id = %s FOR UPDATE", (account_id,))
    existing = connection.execute(
        f"""
        SELECT {_COLUMNS}
        FROM bot
        WHERE account_id = %s
        ORDER BY created_at ASC, id ASC
        LIMIT 1
        """,  # noqa: S608
        (account_id,),
    ).fetchone()
    if existing is not None:
        return _with_current_thread(connection, existing)
    return create_bot(connection, account_id, DEFAULT_NAME)


def default_bot_or_repair(connection: psycopg.Connection, account_id: uuid.UUID) -> BotRow:
    """The default bot, made first when the account has none.

    COMPAT(bots): only an account left with no bot by old code during the rollout lacks one;
    the rollout-only callers (a route with no bot, a legacy thread) use this, and the cleanup
    change that removes them removes it. The usual answer is a plain read; the repair locks the
    account row and writes, so the caller's connection must commit.
    """
    try:
        return default_bot(connection, account_id)
    except RuntimeError:
        return ensure_default_bot(connection, account_id)


def bot_for_thread(
    connection: psycopg.Connection, account_id: uuid.UUID, thread_id: uuid.UUID
) -> BotRow | None:
    apply(connection)
    return connection.execute(
        """
        SELECT b.id, b.account_id, b.name, b.job, b.heartbeat_every_minutes,
               b.heartbeat_next_at, b.current_thread_id, b.created_at
        FROM bot b
        JOIN thread t ON t.bot_id = b.id AND t.account_id = b.account_id
        WHERE t.id = %s
          AND t.account_id = %s
        """,
        (thread_id, account_id),
    ).fetchone()


def is_current_thread(
    connection: psycopg.Connection, account_id: uuid.UUID, thread_id: uuid.UUID
) -> bool:
    """True when the thread is some bot's current conversation. Every other thread, a thread
    with no bot included, is an older conversation: readable and deletable, not writable."""
    apply(connection)
    found = connection.execute(
        """
        SELECT 1
        FROM bot
        WHERE account_id = %s
          AND current_thread_id = %s
        """,
        (account_id, thread_id),
    ).fetchone()
    return found is not None


def current_thread(
    connection: psycopg.Connection, account_id: uuid.UUID, bot_id: uuid.UUID
) -> thread.ThreadRow | None:
    apply(connection)
    found = get_bot(connection, account_id, bot_id)
    if found is None:
        return None
    # The pointer is null once the bot's current thread was deleted, so it is made again.
    fixed = _with_current_thread(connection, found)
    if fixed[6] is None:
        return None
    return thread.get_thread(connection, account_id, fixed[6])


def delete_bot(connection: psycopg.Connection, account_id: uuid.UUID, bot_id: uuid.UUID) -> bool:
    """Delete a bot with its threads, schedules, own notes and abilities.

    Reports, runs and usage rows stay with their bot tag cleared. The shared notes and abilities
    stay. A run of the bot that is still going is cancelled first, and so is a reply being typed.
    """
    # These modules import this one, so they are imported here.
    from app import live, run

    apply(connection)
    # The account row is held, so a delete does not race a create or another delete into an
    # account with no bot.
    connection.execute("SELECT id FROM account WHERE id = %s FOR UPDATE", (account_id,))
    found = get_bot(connection, account_id, bot_id)
    if found is None:
        return False
    total = connection.execute(
        "SELECT count(*) FROM bot WHERE account_id = %s", (account_id,)
    ).fetchone()
    if total is not None and total[0] <= 1:
        raise BotError("last_bot")
    run.cancel_bot_runs(connection, account_id, bot_id)
    for row in connection.execute(
        "SELECT id FROM thread WHERE account_id = %s AND bot_id = %s", (account_id, bot_id)
    ).fetchall():
        live.stop_reply(account_id, row[0])
    deleted = connection.execute(
        "DELETE FROM bot WHERE id = %s AND account_id = %s RETURNING id", (bot_id, account_id)
    ).fetchone()
    return deleted is not None


def bot_context(
    connection: psycopg.Connection, account_id: uuid.UUID, bot_id: uuid.UUID
) -> BotContext:
    """The bot's name, job and own profile, and the other bots' names and one-line jobs."""
    # Imported here because the note module imports this one.
    from app.knowledge_file import PROFILE, get_file

    rows = list_bots(connection, account_id)
    mine = next((row for row in rows if row[0] == bot_id), None)
    if mine is None:
        raise LookupError("bot is missing")
    profile = get_file(connection, account_id, PROFILE, bot_id)
    # The read falls back to the shared note, which the prompt already shows on its own.
    own = profile[3] if profile is not None and profile[7] == bot_id else None
    if own is not None and not own.strip():
        own = None
    others = tuple(
        (_roster_name(row[2]), (row[3].splitlines() or [""])[0][:ROSTER_JOB_CHARS].strip())
        for row in rows
        if row[0] != bot_id
    )
    return BotContext(mine[2], mine[3], own, others)
