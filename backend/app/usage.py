import uuid
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import psycopg

from app.bot import apply as apply_bot
from app.catalog import spec_for
from app.db import table_exists
from app.message import apply as apply_message

_MIGRATION = Path(__file__).resolve().parent.parent / "migrations" / "usage.sql"

# https://www.tavily.com/pricing pay as you go $0.008 per credit, and a basic search is 1 credit
# (https://docs.tavily.com/documentation/api-reference/endpoint/search).
SEARCH_PRICE = Decimal("0.008")

UsageRow = tuple[
    uuid.UUID,
    uuid.UUID | None,
    str,
    datetime,
    str,
    str,
    int | None,
    int | None,
    int | None,
    Decimal | None,
    bool,
    uuid.UUID | None,
    uuid.UUID | None,
    str,
]


def apply(connection: psycopg.Connection, force: bool = False) -> None:
    # CREATE statements take table locks, and held inside a request they block other writers.
    # The migration job passes force, so a change to an existing table still lands.
    if not force and table_exists(connection, "usage"):
        return
    apply_message(connection, force)
    apply_bot(connection, force)
    connection.execute(_MIGRATION.read_text())


def record_usage(
    connection: psycopg.Connection,
    account_id: uuid.UUID | None,
    email: str,
    operation: str,
    provider: str,
    model: str,
    input_tokens: int | None,
    output_tokens: int | None,
    total_tokens: int | None,
    message_id: uuid.UUID | None = None,
    run_id: uuid.UUID | None = None,
    estimated: bool = False,
    bot_id: uuid.UUID | None = None,
) -> UsageRow:
    apply(connection)
    usage_missing = input_tokens is None or output_tokens is None or total_tokens is None
    expected_cost: Decimal | None = None
    if input_tokens is not None and output_tokens is not None and total_tokens is not None:
        spec = spec_for(provider, model)
        if spec is not None:
            expected_cost = input_tokens * spec.input_price + output_tokens * spec.output_price
    # The bot tag is stored only while the bot exists: a run cancelled by deleting its bot still
    # pays for its calls, and the spend must count with the tag cleared.
    stored = connection.execute(
        """
        INSERT INTO usage (
            account_id,
            email,
            provider,
            model,
            input_tokens,
            output_tokens,
            total_tokens,
            expected_cost,
            usage_missing,
            message_id,
            run_id,
            operation,
            estimated,
            bot_id
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                (SELECT id FROM bot WHERE id = %s AND account_id = %s))
        RETURNING
            id,
            account_id,
            email,
            at,
            provider,
            model,
            input_tokens,
            output_tokens,
            total_tokens,
            expected_cost,
            usage_missing,
            message_id,
            run_id,
            operation
        """,
        (
            account_id,
            email.lower(),
            provider,
            model,
            input_tokens,
            output_tokens,
            total_tokens,
            expected_cost,
            usage_missing,
            message_id,
            run_id,
            operation,
            estimated and not usage_missing,
            bot_id,
            account_id,
        ),
    ).fetchone()
    if stored is None:
        raise RuntimeError("usage was not stored")
    return stored


def record_search(
    connection: psycopg.Connection,
    account_id: uuid.UUID | None,
    email: str,
    run_id: uuid.UUID | None,
    operation: str = "research",
    bot_id: uuid.UUID | None = None,
) -> UsageRow:
    apply(connection)
    # A search has no tokens by nature, so it is not "missing" usage.
    stored = connection.execute(
        """
        INSERT INTO usage (
            account_id, email, provider, model, expected_cost, usage_missing,
            run_id, operation, estimated, bot_id
        )
        VALUES (%s, %s, 'tavily', 'search', %s, false, %s, %s, false,
                (SELECT id FROM bot WHERE id = %s AND account_id = %s))
        RETURNING
            id,
            account_id,
            email,
            at,
            provider,
            model,
            input_tokens,
            output_tokens,
            total_tokens,
            expected_cost,
            usage_missing,
            message_id,
            run_id,
            operation
        """,
        (account_id, email.lower(), SEARCH_PRICE, run_id, operation, bot_id, account_id),
    ).fetchone()
    if stored is None:
        raise RuntimeError("usage was not stored")
    return stored


def tokens_for_email(connection: psycopg.Connection, email: str) -> int:
    apply(connection)
    total = connection.execute(
        """
        SELECT SUM(total_tokens)
        FROM usage
        WHERE email = %s
          AND usage_missing = false
        """,
        (email.lower(),),
    ).fetchone()
    if total is None or total[0] is None:
        return 0
    return int(total[0])


def token_totals_for_email(connection: psycopg.Connection, email: str) -> tuple[int, int, int]:
    apply(connection)
    row = connection.execute(
        """
        SELECT COALESCE(SUM(input_tokens), 0),
               COALESCE(SUM(output_tokens), 0),
               COALESCE(SUM(total_tokens), 0)
        FROM usage
        WHERE email = %s
          AND usage_missing = false
        """,
        (email.lower(),),
    ).fetchone()
    if row is None:
        return 0, 0, 0
    return int(row[0]), int(row[1]), int(row[2])
