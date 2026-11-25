import uuid
from pathlib import Path

import psycopg
import pytest
from app import ability, knowledge_file, schedule
from app.account import ensure_account
from app.db import connect

ROOT = Path(__file__).resolve().parents[2]
MARKER = "COMPAT" + "(bots)"
SKIPPED = {".venv", "node_modules", ".next", ".git", "__pycache__", ".ruff_cache"}


@pytest.fixture
def account():
    email = f"cleanup-{uuid.uuid4().hex}@sakana.ai"
    account_id = ensure_account(f"local:{email}", email)
    yield account_id
    with connect() as connection:
        connection.execute("DELETE FROM account WHERE id = %s", (account_id,))
        connection.execute("DELETE FROM email_limit WHERE email = %s", (email,))


def test_no_thread_or_schedule_can_lack_a_bot(account) -> None:
    with connect() as connection:
        with pytest.raises(psycopg.errors.NotNullViolation):
            connection.execute("INSERT INTO thread (account_id) VALUES (%s)", (account,))
    with connect() as connection:
        bot_id, thread_id = connection.execute(
            "SELECT id, current_thread_id FROM bot WHERE account_id = %s", (account,)
        ).fetchone()
        with pytest.raises(psycopg.errors.NotNullViolation):
            connection.execute(
                "INSERT INTO schedule (account_id, thread_id, task, when_text)"
                " VALUES (%s, %s, 't', 'w')",
                (account, thread_id),
            )


@pytest.mark.parametrize(
    "call",
    [
        knowledge_file.list_files,
        knowledge_file.get_file,
        knowledge_file.get_file_by_id,
        knowledge_file.put_file,
        knowledge_file.delete_file,
        knowledge_file.search_files,
        knowledge_file.search_with_owner,
        ability.list_abilities,
        ability.create_ability,
        ability.update_ability,
        ability.delete_ability,
        schedule.list_schedules,
    ],
)
def test_note_functions_require_a_bot(call) -> None:
    import inspect

    for name in ("viewer", "owner", "bot_id"):
        parameter = inspect.signature(call).parameters.get(name)
        if parameter is not None:
            assert parameter.default is inspect.Parameter.empty, (call.__name__, name)
            return
    pytest.fail(f"{call.__name__} takes no bot argument")


def test_migrations_hold_no_backfill() -> None:
    hits = []
    for folder in ("backend", "frontend"):
        for path in (ROOT / folder).rglob("*"):
            if not path.is_file() or set(path.parts) & SKIPPED:
                continue
            if path.suffix not in {".py", ".sql", ".ts", ".tsx", ".md", ".css", ".json"}:
                continue
            if MARKER in path.read_text(errors="ignore"):
                hits.append(str(path.relative_to(ROOT)))
    assert hits == []
    for path in (ROOT / "backend" / "migrations").glob("*.sql"):
        text = path.read_text()
        assert "UPDATE thread" not in text, path.name
        assert "UPDATE schedule" not in text, path.name
        assert "UPDATE run " not in text and "UPDATE run\n" not in text, path.name
        assert "UPDATE report" not in text, path.name
        assert "INSERT INTO bot" not in text, path.name
        assert "DROP CONSTRAINT IF EXISTS" not in text, path.name
