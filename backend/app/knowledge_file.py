import uuid
from datetime import datetime
from pathlib import Path

import psycopg

from app.account import apply as apply_account
from app.bot import apply as apply_bot
from app.db import table_exists
from app.email_limit import apply as apply_email_limit

_MIGRATION = Path(__file__).resolve().parent.parent / "migrations" / "knowledge_file.sql"

PROFILE = "profile.md"

# A bot's own profile.md is capped here; the shared one keeps its larger limit.
BOT_PROFILE_CHARS = 8_000

# id, account_id, name, body, byte_size, created_at, updated_at, bot_id (None means shared)
KnowledgeRow = tuple[uuid.UUID, uuid.UUID, str, str, int, datetime, datetime, uuid.UUID | None]

_COLUMNS = "id, account_id, name, body, byte_size, created_at, updated_at, bot_id"

# Stands for "no bot" inside the unique index on notes, which cannot hold a null.
_SHARED = "00000000-0000-0000-0000-000000000000"


class NoteConflict(Exception):
    """The note cannot move because its new owner already has a note with that name."""


def apply(connection: psycopg.Connection, force: bool = False) -> None:
    # CREATE statements take table locks, and held inside a request they block other writers.
    # The migration job passes force, so a change to an existing table still lands.
    if not force and table_exists(connection, "knowledge_file"):
        return
    apply_email_limit(connection, force)
    apply_account(connection, force)
    apply_bot(connection, force)
    connection.execute(_MIGRATION.read_text())


def list_files(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    # COMPAT(bots): the default means no bot was given and reads the shared pool only; the
    # cleanup change makes the viewer required.
    viewer: uuid.UUID | None = None,
) -> list[KnowledgeRow]:
    apply(connection)
    # The viewer's own notes and the shared ones. A null viewer matches nothing private.
    rows = connection.execute(
        f"""
        SELECT {_COLUMNS}
        FROM knowledge_file
        WHERE account_id = %s
          AND (bot_id IS NULL OR bot_id = %s)
        ORDER BY name ASC, bot_id ASC NULLS LAST
        """,  # noqa: S608
        (account_id, viewer),
    ).fetchall()
    return list(rows)


def _lock_name(connection: psycopg.Connection, account_id: uuid.UUID, name: str) -> None:
    # A first write has no row to lock, so the name is locked for the transaction instead.
    connection.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
        (f"{account_id}:{name}",),
    )


def get_file(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    name: str,
    # COMPAT(bots): the default means no bot was given and reads the shared note only; the
    # cleanup change makes the viewer required.
    viewer: uuid.UUID | None = None,
    lock: bool = False,
) -> KnowledgeRow | None:
    apply(connection)
    if lock:
        _lock_name(connection, account_id, name)
    suffix = " FOR UPDATE" if lock else ""
    # The viewer's own note wins over the shared one of the same name.
    return connection.execute(
        f"""
        SELECT {_COLUMNS}
        FROM knowledge_file
        WHERE account_id = %s
          AND name = %s
          AND (bot_id IS NULL OR bot_id = %s)
        ORDER BY bot_id ASC NULLS LAST
        LIMIT 1{suffix}
        """,  # noqa: S608
        (account_id, name, viewer),
    ).fetchone()


def get_file_by_id(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    file_id: uuid.UUID,
    # COMPAT(bots): the default means no bot was given and reads the shared note only; the
    # cleanup change makes the viewer required.
    viewer: uuid.UUID | None = None,
) -> KnowledgeRow | None:
    apply(connection)
    return connection.execute(
        f"""
        SELECT {_COLUMNS}
        FROM knowledge_file
        WHERE account_id = %s
          AND id = %s
          AND (bot_id IS NULL OR bot_id = %s)
        """,  # noqa: S608
        (account_id, file_id, viewer),
    ).fetchone()


def put_file(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    name: str,
    body: str,
    # COMPAT(bots): the default means no bot was given and writes the shared note; the cleanup
    # change makes the owner required.
    owner: uuid.UUID | None = None,
) -> KnowledgeRow:
    apply(connection)
    stored = connection.execute(
        f"""
        INSERT INTO knowledge_file (account_id, name, body, byte_size, bot_id)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (account_id, COALESCE(bot_id, '{_SHARED}'::uuid), name)
        DO UPDATE SET body = EXCLUDED.body, byte_size = EXCLUDED.byte_size, updated_at = now()
        RETURNING {_COLUMNS}
        """,  # noqa: S608
        (account_id, name, body, len(body.encode("utf-8")), owner),
    ).fetchone()
    if stored is None:
        raise RuntimeError("knowledge file was not stored")
    return stored


def delete_file(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    name: str,
    # COMPAT(bots): the default means no bot was given and deletes the shared note; the cleanup
    # change makes the owner required.
    owner: uuid.UUID | None = None,
) -> bool:
    apply(connection)
    # Only the owner's own note goes, never another owner's note of the same name.
    deleted = connection.execute(
        """
        DELETE FROM knowledge_file
        WHERE account_id = %s
          AND name = %s
          AND bot_id IS NOT DISTINCT FROM %s
        RETURNING id
        """,
        (account_id, name, owner),
    ).fetchone()
    return deleted is not None


def _move(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    name: str,
    source: uuid.UUID | None,
    target: uuid.UUID | None,
) -> bool:
    _lock_name(connection, account_id, name)
    taken = connection.execute(
        """
        SELECT 1
        FROM knowledge_file
        WHERE account_id = %s
          AND name = %s
          AND bot_id IS NOT DISTINCT FROM %s
        """,
        (account_id, name, target),
    ).fetchone()
    exists = connection.execute(
        """
        SELECT 1
        FROM knowledge_file
        WHERE account_id = %s
          AND name = %s
          AND bot_id IS NOT DISTINCT FROM %s
        """,
        (account_id, name, source),
    ).fetchone()
    if exists is None:
        return False
    if taken is not None:
        raise NoteConflict(name)
    connection.execute(
        """
        UPDATE knowledge_file
        SET bot_id = %s, updated_at = now()
        WHERE account_id = %s
          AND name = %s
          AND bot_id IS NOT DISTINCT FROM %s
        """,
        (target, account_id, name, source),
    )
    return True


def share_file(
    connection: psycopg.Connection, account_id: uuid.UUID, name: str, bot_id: uuid.UUID
) -> bool:
    """Make the bot's own note shared. False when the bot has no such note."""
    apply(connection)
    return _move(connection, account_id, name, bot_id, None)


def unshare_file(
    connection: psycopg.Connection, account_id: uuid.UUID, name: str, bot_id: uuid.UUID
) -> bool:
    """Make a shared note the bot's own. False when there is no such shared note."""
    apply(connection)
    return _move(connection, account_id, name, None, bot_id)


def delete_all(connection: psycopg.Connection, account_id: uuid.UUID) -> int:
    apply(connection)
    cursor = connection.execute("DELETE FROM knowledge_file WHERE account_id = %s", (account_id,))
    return cursor.rowcount


def delete_shared(connection: psycopg.Connection, account_id: uuid.UUID) -> int:
    """Delete every shared note of the account. The bots' own notes stay."""
    apply(connection)
    cursor = connection.execute(
        "DELETE FROM knowledge_file WHERE account_id = %s AND bot_id IS NULL", (account_id,)
    )
    return cursor.rowcount


def delete_owned(connection: psycopg.Connection, account_id: uuid.UUID, bot_id: uuid.UUID) -> int:
    """Delete every note the bot owns, its profile.md included. Other bots' notes stay."""
    apply(connection)
    cursor = connection.execute(
        "DELETE FROM knowledge_file WHERE account_id = %s AND bot_id = %s", (account_id, bot_id)
    )
    return cursor.rowcount


def search_files(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    query: str,
    # COMPAT(bots): the default means no bot was given and searches the shared notes only; the
    # cleanup change makes the viewer required.
    viewer: uuid.UUID | None = None,
    limit: int = 5,
) -> list[tuple[str, str]]:
    return [
        (name, snippet)
        for name, snippet, _ in search_with_owner(connection, account_id, query, viewer, limit)
    ]


def search_with_owner(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    query: str,
    # COMPAT(bots): the default means no bot was given and searches the shared notes only; the
    # cleanup change makes the viewer required.
    viewer: uuid.UUID | None = None,
    limit: int = 5,
) -> list[tuple[str, str, uuid.UUID | None]]:
    """Like search_files, with the owner of each match (None means shared)."""
    apply(connection)
    # Any word may match, and a file that matches more words ranks higher. The text is only
    # ever a parameter. The name counts too, with punctuation turned to spaces so that
    # "travel.md" is not read as one host name.
    rows = connection.execute(
        """
        WITH q AS (
            SELECT replace(plainto_tsquery('english', %s)::text, '&', '|')::tsquery AS query
        )
        SELECT name,
               ts_headline('english', body, q.query, 'MaxWords=30, MinWords=10'),
               bot_id
        FROM knowledge_file, q
        WHERE account_id = %s
          AND (bot_id IS NULL OR bot_id = %s)
          AND (
              to_tsvector('english', body) @@ q.query
              OR to_tsvector('english', regexp_replace(name, '[^[:alnum:]]+', ' ', 'g'))
                 @@ q.query
          )
        ORDER BY ts_rank(to_tsvector('english', body), q.query)
                 + ts_rank(
                     to_tsvector('english', regexp_replace(name, '[^[:alnum:]]+', ' ', 'g')),
                     q.query
                 ) DESC,
                 name ASC
        LIMIT %s
        """,
        (query, account_id, viewer, limit),
    ).fetchall()
    return [(row[0], row[1], row[2]) for row in rows]
