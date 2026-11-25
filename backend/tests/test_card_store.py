import json
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from app import card_store
from app.account import ensure_account
from app.bot import default_bot
from app.db import connect
from app.message import insert_message, list_messages
from app.migrate import run as migrate
from app.thread import create_thread

GOOD = json.loads(
    (Path(__file__).resolve().parents[2] / "frontend/lib/a2ui/fixtures/good-plan.json").read_text()
)


def _account() -> tuple[uuid.UUID, str]:
    email = f"cardstore-{uuid.uuid4().hex}@example.com"
    return ensure_account(f"local:{email}", email), email


def _remove(account_id: uuid.UUID, email: str) -> None:
    with connect() as connection:
        connection.execute("DELETE FROM account WHERE id = %s", (account_id,))
        connection.execute("DELETE FROM usage WHERE email = %s", (email,))
        connection.execute("DELETE FROM email_limit WHERE email = %s", (email,))


@pytest.fixture
def account() -> Iterator[tuple[uuid.UUID, str]]:
    created = _account()
    yield created
    _remove(*created)


@pytest.fixture
def other() -> Iterator[tuple[uuid.UUID, str]]:
    created = _account()
    yield created
    _remove(*created)


@pytest.fixture
def connection() -> Iterator[psycopg.Connection]:
    with connect() as opened:
        opened.autocommit = True
        yield opened


def _thread(connection: psycopg.Connection, account_id: uuid.UUID) -> uuid.UUID:
    return create_thread(
        connection, account_id, name=None, bot_id=default_bot(connection, account_id)[0]
    )[0]


def _card(connection: psycopg.Connection, account_id: uuid.UUID, thread_id: uuid.UUID):
    stored = card_store.insert_card(connection, account_id, thread_id, "Plan text", GOOD)
    assert stored is not None
    return stored


def test_a_card_is_a_message_of_its_own_kind_with_its_payload_and_survives_a_reload(
    connection, account
):
    account_id, _ = account
    thread_id = _thread(connection, account_id)
    stored = _card(connection, account_id, thread_id)

    messages = list_messages(connection, account_id, thread_id)
    assert messages is not None
    assert [(m[4], m[5], m[6]) for m in messages] == [("assistant", "plan_card", "Plan text")]
    cards = card_store.list_cards(connection, account_id, thread_id)
    assert cards[stored[0]][0] == GOOD
    assert cards[stored[0]][1] == "open"
    assert card_store.card_states(messages, cards) == {stored[0]: "open"}


def test_the_card_and_its_line_are_stored_together_or_not_at_all(connection, account):
    account_id, _ = account
    thread_id = _thread(connection, account_id)
    with pytest.raises(psycopg.Error):
        # A payload that cannot be stored must not leave a line of text behind.
        card_store.insert_card(connection, account_id, thread_id, "Plan", {"x": float("nan")})
    messages = list_messages(connection, account_id, thread_id)
    assert messages == []


def test_a_card_is_claimed_once(connection, account):
    account_id, _ = account
    thread_id = _thread(connection, account_id)
    stored = _card(connection, account_id, thread_id)
    values = {"depth": ["deep"]}

    assert card_store.claim(connection, account_id, thread_id, stored[0], values, "Confirmed")
    assert not card_store.claim(connection, account_id, thread_id, stored[0], values, "Again")
    card = card_store.get_card(connection, account_id, thread_id, stored[0])
    assert card is not None
    assert card[1] == "answered" and card[2] == values and card[3] == "Confirmed"
    messages = list_messages(connection, account_id, thread_id)
    cards = card_store.list_cards(connection, account_id, thread_id)
    assert card_store.card_states(messages, cards) == {stored[0]: "answered"}


def test_a_card_is_stale_after_the_person_writes_in_the_chat(connection, account):
    account_id, _ = account
    thread_id = _thread(connection, account_id)
    stored = _card(connection, account_id, thread_id)
    insert_message(connection, account_id, thread_id, "person", "chat", "Actually, skip the costs")

    messages = list_messages(connection, account_id, thread_id)
    cards = card_store.list_cards(connection, account_id, thread_id)
    assert card_store.card_states(messages, cards) == {stored[0]: "stale"}
    assert not card_store.claim(connection, account_id, thread_id, stored[0], {}, "Late")
    card = card_store.get_card(connection, account_id, thread_id, stored[0])
    assert card is not None and card[1] == "open"


def test_an_older_card_is_stale_when_a_newer_one_comes(connection, account):
    account_id, _ = account
    thread_id = _thread(connection, account_id)
    first = _card(connection, account_id, thread_id)
    second = _card(connection, account_id, thread_id)

    messages = list_messages(connection, account_id, thread_id)
    cards = card_store.list_cards(connection, account_id, thread_id)
    assert card_store.card_states(messages, cards) == {first[0]: "stale", second[0]: "open"}


def test_another_accounts_card_is_not_found_and_cannot_be_claimed(connection, account, other):
    account_id, _ = account
    other_id, _ = other
    thread_id = _thread(connection, account_id)
    stored = _card(connection, account_id, thread_id)
    other_thread = _thread(connection, other_id)

    assert card_store.get_card(connection, other_id, thread_id, stored[0]) is None
    assert card_store.get_card(connection, other_id, other_thread, stored[0]) is None
    assert card_store.get_card(connection, account_id, other_thread, stored[0]) is None
    assert not card_store.claim(connection, other_id, thread_id, stored[0], {}, "x")
    assert card_store.list_cards(connection, other_id, thread_id) == {}


def test_the_confirmed_plan_stands_only_while_the_answer_is_the_latest_thing_said(
    connection, account
):
    account_id, _ = account
    thread_id = _thread(connection, account_id)
    stored = _card(connection, account_id, thread_id)
    assert card_store.confirmed_plan(connection, account_id, thread_id) is None

    # The answer and its person message are one transaction, as in the answer route.
    with connection.transaction():
        assert card_store.claim(connection, account_id, thread_id, stored[0], {}, "The plan")
        insert_message(connection, account_id, thread_id, "person", "chat", "I confirm")
    assert card_store.confirmed_plan(connection, account_id, thread_id) == "The plan"

    insert_message(connection, account_id, thread_id, "person", "chat", "Also add the UK")
    assert card_store.confirmed_plan(connection, account_id, thread_id) is None


def test_the_migration_is_repeatable_and_allows_the_kind_on_an_old_table(connection):
    connection.execute("ALTER TABLE message DROP CONSTRAINT message_kind_allowed")
    connection.execute(
        """
        ALTER TABLE message ADD CONSTRAINT message_kind_allowed CHECK (
            kind IN ('chat', 'question', 'result', 'failure', 'handoff_in', 'handoff_out',
                     'heartbeat')
        )
        """
    )
    migrate()
    migrate()
    definition = connection.execute(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conrelid = 'message'::regclass AND conname = 'message_kind_allowed'"
    ).fetchone()
    assert definition is not None and "plan_card" in definition[0]
