"""Where a plan card lives: a message of kind 'plan_card' and a row in plan_card with the card
and the answer. The message keeps the positional MessageRow the rest of the code reads."""

import uuid
from datetime import datetime
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from app.db import table_exists
from app.message import MessageRow, insert_message
from app.message import apply as apply_message

_MIGRATION = Path(__file__).resolve().parent.parent / "migrations" / "plan_card.sql"

# payload, status, answer, answer text, answered at
CardRow = tuple[dict, str, dict | None, str | None, datetime | None]

_COLUMNS = "c.payload, c.status, c.answer, c.answer_text, c.answered_at"


def apply(connection: psycopg.Connection, force: bool = False) -> None:
    # The migration job passes force, so the new kind lands in the check on an existing message
    # table. A request creates only a missing plan_card table.
    if not force and table_exists(connection, "plan_card"):
        return
    apply_message(connection, force)
    connection.execute(_MIGRATION.read_text())


def insert_card(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    thread_id: uuid.UUID,
    body: str,
    payload: dict,
) -> MessageRow | None:
    """Store a card and its plain text line together, or neither."""
    apply(connection)
    with connection.transaction():
        message = insert_message(connection, account_id, thread_id, "assistant", "plan_card", body)
        if message is None:
            return None
        connection.execute(
            """
            INSERT INTO plan_card (message_id, account_id, payload)
            VALUES (%s, %s, %s)
            """,
            (message[0], account_id, Jsonb(payload)),
        )
    return message


def get_card(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    thread_id: uuid.UUID,
    message_id: uuid.UUID,
) -> CardRow | None:
    apply(connection)
    return connection.execute(  # type: ignore[no-any-return]
        f"""
        SELECT {_COLUMNS}
        FROM plan_card c
        JOIN message m ON m.id = c.message_id AND m.account_id = c.account_id
        WHERE c.message_id = %s
          AND c.account_id = %s
          AND m.thread_id = %s
        """,  # noqa: S608
        (message_id, account_id, thread_id),
    ).fetchone()


def list_cards(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    thread_id: uuid.UUID,
) -> dict[uuid.UUID, CardRow]:
    apply(connection)
    rows = connection.execute(
        f"""
        SELECT c.message_id, {_COLUMNS}
        FROM plan_card c
        JOIN message m ON m.id = c.message_id AND m.account_id = c.account_id
        WHERE m.thread_id = %s
          AND c.account_id = %s
        """,  # noqa: S608
        (thread_id, account_id),
    ).fetchall()
    return {row[0]: (row[1], row[2], row[3], row[4], row[5]) for row in rows}


def card_states(
    messages: list[MessageRow], cards: dict[uuid.UUID, CardRow]
) -> dict[uuid.UUID, str]:
    """open, answered or stale for each card message. A card is stale when the person wrote in
    the chat after it, or a newer card came: the plain conversation went on without it."""
    states: dict[uuid.UUID, str] = {}
    for message in messages:
        card = cards.get(message[0])
        if message[5] != "plan_card" or card is None:
            continue
        if card[1] == "answered":
            states[message[0]] = "answered"
            continue
        later = any(
            other[7] > message[7]
            and ((other[4] == "person" and other[5] == "chat") or other[5] == "plan_card")
            for other in messages
            if other[0] != message[0]
        )
        states[message[0]] = "stale" if later else "open"
    return states


def claim(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    thread_id: uuid.UUID,
    message_id: uuid.UUID,
    answer: dict,
    text: str,
) -> bool:
    """Mark an open card answered. True for the one caller that does it, false for a card that is
    answered, stale or not there. One statement, so two answers at once cannot both succeed."""
    apply(connection)
    row = connection.execute(
        """
        UPDATE plan_card c
        SET status = 'answered', answer = %s, answer_text = %s, answered_at = now()
        FROM message m
        WHERE c.message_id = %s
          AND c.account_id = %s
          AND c.status = 'open'
          AND m.id = c.message_id
          AND m.account_id = c.account_id
          AND m.thread_id = %s
          AND NOT EXISTS (
              SELECT 1
              FROM message n
              WHERE n.thread_id = m.thread_id
                AND n.account_id = m.account_id
                AND n.id <> m.id
                AND n.created_at > m.created_at
                AND ((n.role = 'person' AND n.kind = 'chat') OR n.kind = 'plan_card')
          )
        RETURNING c.message_id
        """,
        (Jsonb(answer), text, message_id, account_id, thread_id),
    ).fetchone()
    return row is not None


def confirmed_plan(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    thread_id: uuid.UUID,
) -> str | None:
    """The plan text the person confirmed on a card, while that answer is still the latest thing
    they said. The answer and its person message are written in one transaction, so the card's
    answered_at is the time of that message. Anything the person writes later is newer, and then
    there is no confirmed plan and the model's own plan stands."""
    apply(connection)
    row = connection.execute(
        """
        SELECT c.answer_text
        FROM plan_card c
        JOIN message m ON m.id = c.message_id AND m.account_id = c.account_id
        WHERE m.thread_id = %s
          AND c.account_id = %s
          AND c.status = 'answered'
          AND c.answered_at >= COALESCE(
              (
                  SELECT max(p.created_at)
                  FROM message p
                  WHERE p.thread_id = m.thread_id
                    AND p.account_id = m.account_id
                    AND p.role = 'person'
                    AND p.kind = 'chat'
              ),
              c.answered_at
          )
        ORDER BY c.answered_at DESC
        LIMIT 1
        """,
        (thread_id, account_id),
    ).fetchone()
    return None if row is None else row[0]  # type: ignore[no-any-return]
