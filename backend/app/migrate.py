import psycopg

from app import (
    ability,
    bot,
    card_store,
    file,
    integration,
    knowledge_file,
    report,
    report_source,
    run_activity,
    schedule,
    session,
    usage,
)
from app import run as run_table
from app.db import connect


def apply_all(connection: psycopg.Connection) -> None:
    # usage.apply and session.apply each apply what they depend on first. Every step is repeatable.
    usage.apply(connection, force=True)
    session.apply(connection, force=True)
    bot.apply(connection, force=True)
    knowledge_file.apply(connection, force=True)
    ability.apply(connection, force=True)
    schedule.apply(connection, force=True)
    run_table.apply(connection, force=True)
    report.apply(connection, force=True)
    report_source.apply(connection, force=True)
    file.apply(connection, force=True)
    run_activity.apply(connection, force=True)
    integration.apply(connection, force=True)
    card_store.apply(connection, force=True)


def run() -> None:
    with connect() as connection:
        apply_all(connection)


if __name__ == "__main__":
    run()
