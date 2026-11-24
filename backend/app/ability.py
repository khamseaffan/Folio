import uuid
from datetime import datetime
from pathlib import Path

import psycopg

from app.account import apply as apply_account
from app.bot import apply as apply_bot
from app.db import table_exists
from app.email_limit import apply as apply_email_limit

_MIGRATION = Path(__file__).resolve().parent.parent / "migrations" / "ability.sql"

# id, account_id, name, body, created_at, updated_at, bot_id (None means shared)
AbilityRow = tuple[uuid.UUID, uuid.UUID, str, str, datetime, datetime, uuid.UUID | None]

_COLUMNS = "id, account_id, name, body, created_at, updated_at, bot_id"


def apply(connection: psycopg.Connection, force: bool = False) -> None:
    # CREATE statements take table locks, and held inside a request they block other writers.
    # The migration job passes force, so a change to an existing table still lands.
    if not force and table_exists(connection, "ability"):
        return
    apply_email_limit(connection, force)
    apply_account(connection, force)
    apply_bot(connection, force)
    connection.execute(_MIGRATION.read_text())


def list_abilities(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    # COMPAT(bots): the default means no bot was given and reads the shared pool only; the
    # cleanup change makes the viewer required.
    viewer: uuid.UUID | None = None,
) -> list[AbilityRow]:
    apply(connection)
    # The viewer's own abilities and the shared ones. A null viewer matches nothing private.
    rows = connection.execute(
        f"""
        SELECT {_COLUMNS}
        FROM ability
        WHERE account_id = %s
          AND (bot_id IS NULL OR bot_id = %s)
        ORDER BY created_at ASC, id ASC
        """,  # noqa: S608
        (account_id, viewer),
    ).fetchall()
    return list(rows)


def create_ability(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    name: str,
    body: str,
    # COMPAT(bots): the default means no bot was given and writes a shared ability; the cleanup
    # change makes the owner required.
    owner: uuid.UUID | None = None,
) -> AbilityRow:
    apply(connection)
    created = connection.execute(
        f"""
        INSERT INTO ability (account_id, name, body, bot_id)
        VALUES (%s, %s, %s, %s)
        RETURNING {_COLUMNS}
        """,  # noqa: S608
        (account_id, name, body, owner),
    ).fetchone()
    if created is None:
        raise RuntimeError("ability was not stored")
    return created


def update_ability(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    ability_id: uuid.UUID,
    name: str,
    body: str,
    # COMPAT(bots): the default means no bot was given, so only a shared ability can change;
    # the cleanup change makes the viewer required.
    viewer: uuid.UUID | None = None,
    *,
    # True when only the viewer's own ability may change, never a shared one.
    own_only: bool = False,
) -> AbilityRow | None:
    apply(connection)
    shared = "FALSE" if own_only else "bot_id IS NULL"
    return connection.execute(
        f"""
        UPDATE ability
        SET name = %s, body = %s, updated_at = now()
        WHERE id = %s
          AND account_id = %s
          AND ({shared} OR bot_id = %s)
        RETURNING {_COLUMNS}
        """,  # noqa: S608
        (name, body, ability_id, account_id, viewer),
    ).fetchone()


def is_shared(connection: psycopg.Connection, account_id: uuid.UUID, ability_id: uuid.UUID) -> bool:
    """True when the ability exists and is shared."""
    apply(connection)
    row = connection.execute(
        "SELECT 1 FROM ability WHERE id = %s AND account_id = %s AND bot_id IS NULL",
        (ability_id, account_id),
    ).fetchone()
    return row is not None


def delete_ability(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    ability_id: uuid.UUID,
    # COMPAT(bots): the default means no bot was given, so only a shared ability can go; the
    # cleanup change makes the viewer required.
    viewer: uuid.UUID | None = None,
) -> bool:
    apply(connection)
    deleted = connection.execute(
        """
        DELETE FROM ability
        WHERE id = %s
          AND account_id = %s
          AND (bot_id IS NULL OR bot_id = %s)
        RETURNING id
        """,
        (ability_id, account_id, viewer),
    ).fetchone()
    return deleted is not None


def share_ability(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    ability_id: uuid.UUID,
    bot_id: uuid.UUID,
) -> bool:
    """Make the bot's own ability shared. False when the bot has no such ability."""
    apply(connection)
    moved = connection.execute(
        """
        UPDATE ability
        SET bot_id = NULL, updated_at = now()
        WHERE id = %s
          AND account_id = %s
          AND bot_id = %s
        RETURNING id
        """,
        (ability_id, account_id, bot_id),
    ).fetchone()
    return moved is not None


def unshare_ability(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    ability_id: uuid.UUID,
    bot_id: uuid.UUID,
) -> bool:
    """Make a shared ability the bot's own. False when there is no such shared ability."""
    apply(connection)
    moved = connection.execute(
        """
        UPDATE ability
        SET bot_id = %s, updated_at = now()
        WHERE id = %s
          AND account_id = %s
          AND bot_id IS NULL
        RETURNING id
        """,
        (bot_id, ability_id, account_id),
    ).fetchone()
    return moved is not None
