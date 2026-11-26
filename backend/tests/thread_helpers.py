import uuid

import psycopg
from app.thread import apply


def delete_thread(
    connection: psycopg.Connection, account_id: uuid.UUID, thread_id: uuid.UUID
) -> bool:
    """Removes a thread the way the database does when its bot is deleted, for tests that need a
    thread to vanish while a run or a turn is using it."""
    apply(connection)
    deleted = connection.execute(
        "DELETE FROM thread WHERE id = %s AND account_id = %s RETURNING id",
        (thread_id, account_id),
    ).fetchone()
    return deleted is not None
