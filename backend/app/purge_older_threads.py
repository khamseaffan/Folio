"""Permanently deletes every thread that is not a bot's current thread.

Run by hand: `python -m app.purge_older_threads` is a dry run that prints counts and changes
nothing. `python -m app.purge_older_threads --apply` deletes, in one transaction.

A thread's messages go with it, and so do the research plan cards that are messages of their own
kind. Reports, runs, schedules and usage rows stay, with their link to the thread cleared by the
existing foreign keys. Nothing else is touched: after the delete the command counts every other
table again and rolls everything back if one of them changed. It never prints message text.
"""

import argparse
import sys
import uuid
from dataclasses import dataclass, field

import psycopg

from app.db import connect

# The tables that may point at a thread. A new one means this command has not been checked
# against it, so it refuses to run.
KNOWN_REFERENCES = {"bot", "message", "report", "run", "schedule"}

# Counts that must be the same before and after: the delete may not reach any of these.
PROTECTED = (
    "account",
    "bot",
    "report",
    "report_source",
    "schedule",
    "usage",
    "run",
    "run_activity",
    "file",
    "knowledge_file",
    "ability",
    "integration",
    "session",
    "email_limit",
)


class Refused(Exception):
    """The database is not in a state this command may change."""


@dataclass
class Counts:
    threads: int = 0
    messages: int = 0
    plan_cards: int = 0
    # Rows that stay and only lose their link to the thread.
    runs: int = 0
    run_activity: int = 0
    reports: int = 0
    schedules: int = 0
    usage: int = 0

    def add(self, other: "Counts") -> None:
        for name in self.__dataclass_fields__:
            setattr(self, name, getattr(self, name) + getattr(other, name))


@dataclass
class Summary:
    older_before: dict[uuid.UUID, Counts] = field(default_factory=dict)
    current_threads: int = 0
    older_after: int = 0
    deleted: bool = False

    @property
    def total(self) -> Counts:
        total = Counts()
        for counts in self.older_before.values():
            total.add(counts)
        return total


_OLDER = """
    SELECT t.id, t.account_id
    FROM thread t
    WHERE NOT EXISTS (
        SELECT 1 FROM bot b WHERE b.current_thread_id = t.id AND b.account_id = t.account_id
    )
"""


def _scoped(accounts: set[uuid.UUID] | None, alias: str = "t") -> tuple[str, list[object]]:
    """The extra condition that limits a query to some accounts. The command passes none."""
    if accounts is None:
        return "", []
    return f" AND {alias}.account_id = ANY(%s)", [list(accounts)]


def _check(connection: psycopg.Connection, accounts: set[uuid.UUID] | None) -> None:
    """Refuses unless every bot has a current thread and every current thread is its bot's own."""
    referencing = {
        row[0]
        for row in connection.execute(
            """
            SELECT DISTINCT c.conrelid::regclass::text
            FROM pg_constraint c
            WHERE c.contype = 'f' AND c.confrelid = 'public.thread'::regclass
            """
        ).fetchall()
    }
    unknown = referencing - KNOWN_REFERENCES
    if unknown:
        raise Refused(f"a table this command was not checked against points at thread: {unknown}")
    where, params = (
        ("", []) if accounts is None else (" AND b.account_id = ANY(%s)", [list(accounts)])
    )
    missing = connection.execute(
        f"SELECT count(*) FROM bot b WHERE b.current_thread_id IS NULL{where}",  # noqa: S608
        params,
    ).fetchone()
    if missing is not None and missing[0] > 0:
        raise Refused(f"{missing[0]} bot(s) have no current thread")
    foreign = connection.execute(
        f"""
        SELECT count(*)
        FROM bot b
        JOIN thread t ON t.id = b.current_thread_id AND t.account_id = b.account_id
        WHERE t.bot_id <> b.id{where}
        """,  # noqa: S608
        params,
    ).fetchone()
    if foreign is not None and foreign[0] > 0:
        raise Refused(f"{foreign[0]} bot(s) have a current thread that belongs to another bot")
    where_t, params_t = _scoped(accounts)
    orphans = connection.execute(
        f"""
        SELECT count(*)
        FROM thread t
        WHERE NOT EXISTS (SELECT 1 FROM bot b WHERE b.id = t.bot_id AND b.account_id = t.account_id)
        {where_t}
        """,  # noqa: S608
        params_t,
    ).fetchone()
    if orphans is not None and orphans[0] > 0:
        raise Refused(f"{orphans[0]} thread(s) have no bot")


def _count(
    connection: psycopg.Connection, accounts: set[uuid.UUID] | None
) -> dict[uuid.UUID, Counts]:
    where, params = _scoped(accounts)
    older = f"WITH older AS ({_OLDER}{where})"  # noqa: S608
    queries = {
        "threads": f"{older} SELECT account_id, count(*) FROM older GROUP BY 1",
        "messages": f"""{older}
            SELECT m.account_id, count(*) FROM message m JOIN older o ON o.id = m.thread_id
            GROUP BY 1""",
        "plan_cards": f"""{older}
            SELECT p.account_id, count(*)
            FROM plan_card p
            JOIN message m ON m.id = p.message_id AND m.account_id = p.account_id
            JOIN older o ON o.id = m.thread_id
            GROUP BY 1""",
        "runs": f"""{older}
            SELECT r.account_id, count(*) FROM run r JOIN older o ON o.id = r.thread_id
            GROUP BY 1""",
        "run_activity": f"""{older}
            SELECT a.account_id, count(*)
            FROM run_activity a
            JOIN run r ON r.id = a.run_id AND r.account_id = a.account_id
            JOIN older o ON o.id = r.thread_id
            GROUP BY 1""",
        "reports": f"""{older}
            SELECT r.account_id, count(*) FROM report r JOIN older o ON o.id = r.thread_id
            GROUP BY 1""",
        "schedules": f"""{older}
            SELECT s.account_id, count(*) FROM schedule s JOIN older o ON o.id = s.thread_id
            GROUP BY 1""",
        "usage": f"""{older}
            SELECT u.account_id, count(*)
            FROM usage u
            JOIN message m ON m.id = u.message_id AND m.account_id = u.account_id
            JOIN older o ON o.id = m.thread_id
            GROUP BY 1""",
    }
    found: dict[uuid.UUID, Counts] = {}
    for name, sql in queries.items():
        for account_id, number in connection.execute(sql, params).fetchall():
            setattr(found.setdefault(account_id, Counts()), name, number)
    return found


def _protected(connection: psycopg.Connection) -> dict[str, int]:
    found: dict[str, int] = {}
    for name in PROTECTED:
        row = connection.execute(f"SELECT count(*) FROM {name}").fetchone()  # noqa: S608
        found[name] = row[0] if row is not None else 0
    return found


def _current(connection: psycopg.Connection, accounts: set[uuid.UUID] | None) -> int:
    where, params = (
        ("", []) if accounts is None else (" WHERE account_id = ANY(%s)", [list(accounts)])
    )
    row = connection.execute(
        f"SELECT count(*) FROM bot{where}",  # noqa: S608
        params,
    ).fetchone()
    return row[0] if row is not None else 0


def purge(apply: bool, accounts: set[uuid.UUID] | None = None) -> Summary:
    """Counts the older threads and, with apply, deletes them. The command passes no accounts, so
    it covers every account; a test passes the accounts it made."""
    summary = Summary()
    with connect() as connection:
        if not apply:
            # The database refuses a write, so a dry run cannot change anything.
            connection.read_only = True
        else:
            # Nobody can move a bot's current thread while the delete decides what is older.
            connection.execute("SELECT id FROM bot FOR UPDATE")
        _check(connection, accounts)
        summary.older_before = _count(connection, accounts)
        summary.current_threads = _current(connection, accounts)
        if not apply:
            return summary
        before = _protected(connection)
        where, params = _scoped(accounts)
        connection.execute(
            f"DELETE FROM thread WHERE id IN (SELECT t.id FROM ({_OLDER}{where}) AS t)",  # noqa: S608
            params,
        )
        after = _protected(connection)
        if after != before:
            changed = sorted(name for name in before if before[name] != after[name])
            raise Refused(
                f"nothing was deleted, because these tables would have changed: {changed}"
            )
        summary.older_after = sum(c.threads for c in _count(connection, accounts).values())
        if summary.older_after != 0 or _current(connection, accounts) != summary.current_threads:
            raise Refused("nothing was deleted, because the result was not what was expected")
        summary.deleted = True
    return summary


def _line(counts: Counts) -> str:
    return (
        f"threads {counts.threads}, messages {counts.messages}, plan cards {counts.plan_cards}; "
        f"kept with the thread link cleared: runs {counts.runs}, run activity "
        f"{counts.run_activity}, reports {counts.reports}, schedules {counts.schedules}, "
        f"usage rows {counts.usage}"
    )


def report(summary: Summary, apply: bool) -> str:
    lines = [("APPLY" if apply else "DRY RUN, nothing is changed") + ": older threads"]
    for account_id, counts in sorted(summary.older_before.items(), key=lambda item: str(item[0])):
        lines.append(f"  account {str(account_id)[:8]}: {_line(counts)}")
    lines.append(f"  total: {_line(summary.total)}")
    lines.append(f"  bots, each with one current thread that is kept: {summary.current_threads}")
    if apply:
        lines.append(f"  older threads left after: {summary.older_after}")
    else:
        lines.append("  Run again with --apply to delete them. This cannot be undone.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.purge_older_threads")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="delete the older threads, for good. Without it nothing is changed.",
    )
    args = parser.parse_args(argv)
    try:
        summary = purge(args.apply)
    except Refused as refused:
        print(f"REFUSED: {refused}", file=sys.stderr)
        return 2
    print(report(summary, args.apply))
    return 0


if __name__ == "__main__":
    sys.exit(main())
