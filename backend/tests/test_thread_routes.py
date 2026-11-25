import json
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from app.account import ensure_account
from app.bot import bot_for_thread, default_bot
from app.catalog import CATALOG, DEFAULT_TIERS
from app.db import connect
from app.loop import ROUNDS_REACHED
from app.main import app
from app.message import insert_message
from app.model import Block, Reply, ToolCall
from app.model import FakeModel as ScriptedModel
from app.session import apply as apply_session
from app.session import end_session
from app.sign_in_proof import VerifiedSignIn
from app.turn import MEMORY, RESEARCH
from app.turn import name_thread as real_name_thread
from fastapi.testclient import TestClient

_CONTEXT_TOKENS = CATALOG[DEFAULT_TIERS["strong"]].context_tokens

ALLOWED = "khamseaffan@gmail.com"
STOPPED = "A system admin has stopped your account. Contact khamseaffan@gmail.com."
CAPPED = "You have reached the allowed usage limit."
FAILED = "That didn't go through."
CAUSE = "distinctive-cause-zebra"
SUMMARY = "hidden-summary-quill"


class _Script:
    def __init__(
        self,
        chunks: tuple[str, ...],
        holds: tuple[threading.Event | None, ...],
        error: BaseException | None,
        error_at: int | None,
        final: Reply,
        arrived: threading.Event,
    ) -> None:
        self._chunks = chunks
        self._holds = holds
        self._error = error
        self._error_at = error_at
        self._final = final
        self._arrived = arrived
        self._parts: list[str] = []
        self._done = False

    def __iter__(self):
        if self._error is not None and not self._chunks:
            raise self._error
        for index, chunk in enumerate(self._chunks):
            hold = self._holds[index] if index < len(self._holds) else None
            if hold is not None:
                self._arrived.set()
                hold.wait()
            if self._error is not None and self._error_at == index:
                raise self._error
            self._parts.append(chunk)
            yield chunk
        self._done = True

    def reply(self) -> Reply:
        if not self._done:
            return Reply(
                text="".join(self._parts),
                input_tokens=None,
                output_tokens=None,
                total_tokens=None,
            )
        return self._final


class FakeModel:
    def __init__(
        self,
        reply: Reply | None = None,
        error: BaseException | None = None,
        chunks: tuple[str, ...] | None = None,
        holds: tuple[threading.Event | None, ...] = (),
        error_at: int | None = None,
        arrived: threading.Event | None = None,
        summary_reply: Reply | None = None,
        complete_error: BaseException | None = None,
        token_count: int = 1,
        overflow_text: str | None = None,
    ) -> None:
        self.completed = 0
        self.calls = 0
        self.order: list[str] = []
        self._reply = reply if reply is not None else Reply("fake-reply", 424242, 434343, 858585)
        self._error = error
        self._chunks = chunks
        self._holds = holds
        self._error_at = error_at
        self._arrived = arrived if arrived is not None else threading.Event()
        self._summary_reply = summary_reply
        self._complete_error = complete_error
        self._token_count = token_count
        self._overflow_text = overflow_text
        self.seen: list[tuple[str, list[tuple[str, str]]]] = []
        self.folded: list[tuple[str, list[tuple[str, str]]]] = []

    def complete(self, prompt: str, blocks: list[Block], tools=()) -> Reply:
        self.completed += 1
        self.order.append("complete")
        self.folded.append((prompt, [(block.role, block.text) for block in blocks]))
        if self._complete_error is not None:
            raise self._complete_error
        if self._summary_reply is not None:
            return self._summary_reply
        if self._error is not None:
            raise self._error
        return self._reply

    def stream(self, prompt: str, blocks: list[Block], tools=()) -> _Script:
        self.calls += 1
        self.order.append("stream")
        self.seen.append((prompt, [(block.role, block.text) for block in blocks]))
        if self._chunks is None:
            chunks = () if self._error is not None else (self._reply.text,)
        else:
            chunks = self._chunks
        return _Script(
            chunks,
            self._holds,
            self._error,
            self._error_at,
            self._reply,
            self._arrived,
        )

    def count_tokens(self, prompt: str, blocks: list[Block]) -> int:
        if (
            self._overflow_text is not None
            and any(block.text == self._overflow_text for block in blocks)
            and len(blocks) > 1
        ):
            return _CONTEXT_TOKENS + 1
        return self._token_count


def _email(label: str) -> str:
    return f"{label}.{uuid.uuid4()}@Example.com"


def _remove(email: str) -> None:
    stored = email.lower()
    with connect() as connection:
        usage = connection.execute("SELECT to_regclass('public.usage')").fetchone()
        account = connection.execute("SELECT to_regclass('public.account')").fetchone()
        session = connection.execute("SELECT to_regclass('public.session')").fetchone()
        limit = connection.execute("SELECT to_regclass('public.email_limit')").fetchone()
        if usage is not None and usage[0] is not None:
            connection.execute("DELETE FROM usage WHERE email = %s", (stored,))
        if account is not None and account[0] is not None:
            if session is not None and session[0] is not None:
                connection.execute(
                    """
                    DELETE FROM session
                    WHERE account_id IN (
                        SELECT id FROM account WHERE email = %s
                    )
                    """,
                    (stored,),
                )
            connection.execute("DELETE FROM account WHERE email = %s", (stored,))
        if limit is not None and limit[0] is not None:
            connection.execute("DELETE FROM email_limit WHERE email = %s", (stored,))


def _allow(monkeypatch: pytest.MonkeyPatch, email: str) -> None:
    uid = str(uuid.uuid4())

    def verify(id_token: str) -> VerifiedSignIn:
        assert id_token == "token"
        return VerifiedSignIn(firebase_uid=uid, email=email)

    monkeypatch.setattr("app.main.verify_allowed_sign_in", verify)


def _sign_in(monkeypatch: pytest.MonkeyPatch, email: str) -> TestClient:
    _allow(monkeypatch, email)
    client = TestClient(app)
    signed_in = client.post("/sign-in", json={"id_token": "token"})
    assert signed_in.status_code == 200
    return client


@pytest.fixture(autouse=True)
def _no_titles(monkeypatch: pytest.MonkeyPatch) -> None:
    # Titles cost one extra model call; the tests here count calls, so they opt in explicitly.
    monkeypatch.setattr("app.turn.name_thread", lambda *args, **kwargs: None)


def _use_model(monkeypatch: pytest.MonkeyPatch, model: FakeModel) -> None:
    monkeypatch.setattr("app.main.open_model", lambda: model)


def _account_exists(email: str) -> bool:
    stored = email.lower()
    with connect() as connection:
        present = connection.execute("SELECT to_regclass('public.account')").fetchone()
        if present is None or present[0] is None:
            return False
        row = connection.execute(
            "SELECT id FROM account WHERE email = %s",
            (stored,),
        ).fetchone()
    return row is not None


def _usage_ids(email: str) -> set[uuid.UUID]:
    stored = email.lower()
    with connect() as connection:
        present = connection.execute("SELECT to_regclass('public.usage')").fetchone()
        if present is None or present[0] is None:
            return set()
        rows = connection.execute(
            "SELECT id FROM usage WHERE email = %s",
            (stored,),
        ).fetchall()
    return {row[0] for row in rows}


def _thread_ids(email: str) -> set[uuid.UUID]:
    stored = email.lower()
    with connect() as connection:
        present = connection.execute("SELECT to_regclass('public.thread')").fetchone()
        if present is None or present[0] is None:
            return set()
        rows = connection.execute(
            """
            SELECT thread.id
            FROM thread
            JOIN account ON account.id = thread.account_id
            WHERE account.email = %s
            """,
            (stored,),
        ).fetchall()
    return {row[0] for row in rows}


def _message_count(thread_id: str) -> int:
    with connect() as connection:
        row = connection.execute(
            "SELECT count(*) FROM message WHERE thread_id = %s",
            (thread_id,),
        ).fetchone()
    assert row is not None
    return int(row[0])


def _events(text: str) -> list[dict[str, object]]:
    found: list[dict[str, object]] = []
    for block in text.split("\n\n"):
        line = block.strip()
        if line == "":
            continue
        assert line.startswith("data: ")
        payload = json.loads(line.removeprefix("data: "))
        assert isinstance(payload, dict)
        found.append(payload)
    return found


def _next_event(lines) -> dict[str, object]:
    for line in lines:
        if not line.startswith("data: "):
            continue
        payload = json.loads(line.removeprefix("data: "))
        assert isinstance(payload, dict)
        return payload
    raise AssertionError("stream ended")


def _wait_until(ready) -> None:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if ready():
            return
        time.sleep(0.02)
    raise AssertionError("timed out")


def _stored_messages(thread_id: str) -> list[tuple[str, str, str]]:
    with connect() as connection:
        rows = connection.execute(
            """
            SELECT role, kind, body
            FROM message
            WHERE thread_id = %s
            ORDER BY created_at ASC
            """,
            (thread_id,),
        ).fetchall()
    return [(row[0], row[1], row[2]) for row in rows]


def _usage_rows(email: str) -> list[tuple]:
    with connect() as connection:
        rows = connection.execute(
            """
            SELECT operation, provider, model, input_tokens, output_tokens,
                   total_tokens, message_id
            FROM usage
            WHERE email = %s
            """,
            (email.lower(),),
        ).fetchall()
    return list(rows)


def _usage_flags(email: str) -> list[tuple[bool, bool]]:
    with connect() as connection:
        rows = connection.execute(
            "SELECT usage_missing, estimated FROM usage WHERE email = %s",
            (email.lower(),),
        ).fetchall()
    return [(bool(row[0]), bool(row[1])) for row in rows]


def _usage_count(email: str) -> int:
    with connect() as connection:
        present = connection.execute("SELECT to_regclass('public.usage')").fetchone()
        if present is None or present[0] is None:
            return 0
        row = connection.execute(
            "SELECT count(*) FROM usage WHERE email = %s",
            (email.lower(),),
        ).fetchone()
    assert row is not None
    return int(row[0])


def _allowed_client() -> tuple[TestClient, uuid.UUID]:
    account_id = ensure_account(str(uuid.uuid4()), ALLOWED)
    with connect() as connection:
        apply_session(connection)
        created = connection.execute(
            """
            INSERT INTO session (account_id)
            VALUES (%s)
            RETURNING id
            """,
            (account_id,),
        ).fetchone()
    if created is None:
        raise RuntimeError("session was not stored")
    client = TestClient(app)
    client.cookies.set("session", str(created[0]))
    return client, created[0]


def _cleanup_allowed(
    existed: bool,
    usage_before: set[uuid.UUID],
    threads_before: set[uuid.UUID],
    session_id: uuid.UUID | None,
) -> None:
    if not existed:
        _remove(ALLOWED)
        return
    with connect() as connection:
        thread = connection.execute("SELECT to_regclass('public.thread')").fetchone()
        if thread is not None and thread[0] is not None:
            current = connection.execute(
                """
                SELECT thread.id
                FROM thread
                JOIN account ON account.id = thread.account_id
                WHERE account.email = %s
                """,
                (ALLOWED,),
            ).fetchall()
            extra_threads = [row[0] for row in current if row[0] not in threads_before]
            if extra_threads:
                connection.execute("DELETE FROM thread WHERE id = ANY(%s)", (extra_threads,))
        if session_id is not None:
            session = connection.execute("SELECT to_regclass('public.session')").fetchone()
            if session is not None and session[0] is not None:
                connection.execute("DELETE FROM session WHERE id = %s", (session_id,))
        usage = connection.execute("SELECT to_regclass('public.usage')").fetchone()
        if usage is None or usage[0] is None:
            return
        rows = connection.execute(
            "SELECT id FROM usage WHERE email = %s",
            (ALLOWED,),
        ).fetchall()
        extra_usage = [row[0] for row in rows if row[0] not in usage_before]
        if extra_usage:
            connection.execute("DELETE FROM usage WHERE id = ANY(%s)", (extra_usage,))


def _assert_item(body: object) -> None:
    assert isinstance(body, dict)
    assert set(body) == {"id", "name", "created_at"}


def _assert_thread(body: object) -> dict[str, object]:
    assert isinstance(body, dict)
    assert set(body) == {"id", "name", "created_at", "bot_id", "messages"}
    messages = body["messages"]
    assert isinstance(messages, list)
    for message in messages:
        assert isinstance(message, dict)
        assert set(message) == {"id", "role", "kind", "body", "created_at", "peer_name"}
    return body


def _assert_not_found(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
    thread_id: str,
) -> None:
    model = FakeModel()
    _use_model(monkeypatch, model)
    loaded = client.get(f"/threads/{thread_id}")
    posted = client.post(
        f"/threads/{thread_id}/messages",
        json={"text": "cross-account-text"},
    )
    stopped = client.post(f"/threads/{thread_id}/stop")
    retried = client.post(f"/threads/{thread_id}/retry")
    assert loaded.status_code == 404
    assert loaded.json() == {"error": "Not found"}
    assert posted.status_code == 404
    assert posted.json() == {"error": "Not found"}
    assert stopped.status_code == 404
    assert stopped.json() == {"error": "Not found"}
    assert retried.status_code == 404
    assert retried.json() == {"error": "Not found"}
    assert model.completed == 0
    assert model.calls == 0


def test_no_session_uses_the_sign_in_status(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbid() -> None:
        raise AssertionError("model should not be opened")

    monkeypatch.setattr("app.main.open_model", forbid)
    client = TestClient(app)
    thread_id = str(uuid.uuid4())
    missing = [
        client.get("/threads"),
        client.get(f"/threads/{thread_id}"),
        client.post(f"/threads/{thread_id}/messages", json={"text": "hello"}),
        client.post(f"/threads/{thread_id}/stop"),
        client.post(f"/threads/{thread_id}/retry"),
    ]
    client.cookies.set("session", "not-a-session")
    invalid = client.get("/threads")
    client.cookies.set("session", str(uuid.uuid4()))
    unknown = client.get("/threads")
    for response in [*missing, invalid, unknown]:
        assert response.status_code == 401
        assert response.json() == {"error": "Sign in to continue."}


def test_create_and_list_only_the_callers_threads(monkeypatch: pytest.MonkeyPatch) -> None:
    caller_email = _email("Caller")
    other_email = _email("Other")
    _remove(caller_email)
    _remove(other_email)
    try:
        caller = _sign_in(monkeypatch, caller_email)
        other = _sign_in(monkeypatch, other_email)
        # POST /threads is gone: older conversations from before bots are made here.
        first_id = _extra_thread(caller_email)
        second_id = _extra_thread(caller_email)
        their_id = _extra_thread(other_email)
        with connect() as connection:
            connection.execute(
                """
                UPDATE thread
                SET created_at = timestamptz '2020-01-02',
                    summary = %s
                WHERE id = %s
                """,
                (SUMMARY, second_id),
            )
            connection.execute(
                """
                UPDATE thread
                SET created_at = timestamptz '2020-01-01'
                WHERE id = %s
                """,
                (first_id,),
            )
        listed = caller.get("/threads")
        assert listed.status_code == 200
        # Every account starts with Folio's own thread.
        # Every account starts with its own Folio thread, newest here. Any other id fails.
        all_rows = listed.json()
        assert [item["id"] for item in all_rows] == [first_id, second_id, _folio_id(caller_email)]
        rows = all_rows[:2]
        for item in rows:
            assert item.pop("working") is False
            assert item.pop("working_since") is None
            assert item.pop("working_kind") is None
            assert item.pop("latest_message_at") is None
            assert isinstance(item.pop("bot_id"), str)
            _assert_item(item)
            assert item["name"] == "New thread"
        assert their_id not in {item["id"] for item in rows}
        assert SUMMARY not in listed.text
        assert "summary" not in listed.text
        other_rows = other.get("/threads").json()
        assert sorted(item["id"] for item in other_rows) == sorted(
            [their_id, _folio_id(other_email)]
        )
    finally:
        _remove(caller_email)
        _remove(other_email)


def test_a_new_bots_thread_is_named_after_the_bot(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("Named")
    _remove(email)
    try:
        client = _sign_in(monkeypatch, email)
        created = client.post("/bots", json={"name": "Ann", "job": ""})
        assert created.status_code == 200
        thread_id = created.json()["current_thread_id"]
        loaded = client.get(f"/threads/{thread_id}")
        body = _assert_thread(loaded.json())
        assert body["name"] == "Ann"
        assert body["messages"] == []
        uuid.UUID(str(body["id"]))
        assert isinstance(body["created_at"], str)
        assert "summary" not in loaded.text
    finally:
        _remove(email)


def test_post_message_streams_chunks_in_order_and_stores_one_usage_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Chat")
    stored = email.lower()
    _remove(email)
    model = FakeModel(
        reply=Reply("fakereply", 424242, 434343, 858585),
        chunks=("fake", "reply"),
    )
    try:
        client = _sign_in(monkeypatch, email)
        thread_id = _current_thread(client)
        with connect() as connection:
            connection.execute(
                "UPDATE thread SET summary = %s WHERE id = %s",
                (SUMMARY, thread_id),
            )
        _use_model(monkeypatch, model)
        posted = client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        loaded = client.get(f"/threads/{thread_id}")
        assert posted.status_code == 200
        assert "text/event-stream" in posted.headers["content-type"]
        assert loaded.status_code == 200
        events = _events(posted.text)
        assert events == [
            {"text": "fake"},
            {"text": "reply"},
            {"done": True},
        ]
        for event in events:
            if "text" in event:
                assert set(event) == {"text"}
        assert SUMMARY not in posted.text
        assert "summary" not in posted.text
        assert "424242" not in posted.text
        assert "434343" not in posted.text
        assert "858585" not in posted.text
        assert "gpt-6.1-sol" not in posted.text
        assert "expected_cost" not in posted.text
        body = _assert_thread(loaded.json())
        messages = body["messages"]
        assert isinstance(messages, list)
        created_at = [item["created_at"] for item in messages]
        assert created_at == sorted(created_at)
        by_role = {item["role"]: item for item in messages}
        person = by_role["person"]
        assistant = by_role["assistant"]
        assert isinstance(person, dict)
        assert isinstance(assistant, dict)
        assert person["body"] == "hello"
        assert str(person["created_at"]) <= str(assistant["created_at"])
        assert person["kind"] == "chat"
        assert assistant["body"] == "fakereply"
        assert assistant["kind"] == "chat"
        assert SUMMARY not in loaded.text
        usage = _usage_rows(stored)
        assert usage == [
            (
                "chat",
                "openai",
                "gpt-6.1-sol",
                424242,
                434343,
                858585,
                uuid.UUID(str(assistant["id"])),
            )
        ]
        assert model.calls == 1
        assert model.completed == 0
    finally:
        _remove(email)


def test_another_accounts_thread_is_not_found(monkeypatch: pytest.MonkeyPatch) -> None:
    owner_email = _email("Owner")
    other_email = _email("Other")
    _remove(owner_email)
    _remove(other_email)
    allowed_existed = _account_exists(ALLOWED)
    allowed_usage = _usage_ids(ALLOWED)
    allowed_threads = _thread_ids(ALLOWED)
    allowed_session: uuid.UUID | None = None
    try:
        owner = _sign_in(monkeypatch, owner_email)
        thread_id = _current_thread(owner)
        other = _sign_in(monkeypatch, other_email)
        _assert_not_found(monkeypatch, other, thread_id)
        admin, allowed_session = _allowed_client()
        _assert_not_found(monkeypatch, admin, thread_id)
        missing = owner.get(f"/threads/{uuid.uuid4()}")
        assert missing.status_code == 404
        assert missing.json() == {"error": "Not found"}
        assert owner_email.lower() not in missing.text
        assert _message_count(thread_id) == 0
    finally:
        _remove(owner_email)
        _remove(other_email)
        _cleanup_allowed(allowed_existed, allowed_usage, allowed_threads, allowed_session)


def test_stopped_email_returns_the_sentence_and_stores_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Stopped")
    stored = email.lower()
    _remove(email)
    model = FakeModel()
    try:
        client = _sign_in(monkeypatch, email)
        thread_id = _current_thread(client)
        with connect() as connection:
            connection.execute(
                "UPDATE email_limit SET stopped = true WHERE email = %s",
                (stored,),
            )
        _use_model(monkeypatch, model)
        text = "stopped-person-text"
        response = client.post(f"/threads/{thread_id}/messages", json={"text": text})
        assert response.status_code == 403
        assert response.json() == {"error": STOPPED}
        assert text not in response.text
        assert _message_count(thread_id) == 0
        assert _usage_count(stored) == 0
        assert model.completed == 0
        assert model.calls == 0
    finally:
        _remove(email)


def test_token_cap_returns_the_sentence_without_digits_and_stores_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Capped")
    stored = email.lower()
    _remove(email)
    model = FakeModel(reply=Reply("should-not-run", 9, 9, 18))
    try:
        client = _sign_in(monkeypatch, email)
        thread_id = _current_thread(client)
        with connect() as connection:
            connection.execute(
                "UPDATE email_limit SET token_cap = %s WHERE email = %s",
                (0, stored),
            )
        _use_model(monkeypatch, model)
        text = "capped-person-text"
        response = client.post(f"/threads/{thread_id}/messages", json={"text": text})
        assert response.status_code == 403
        assert response.json() == {"error": CAPPED}
        assert not any(character.isdigit() for character in response.text)
        assert text not in response.text
        assert _message_count(thread_id) == 0
        assert _usage_count(stored) == 0
        assert model.completed == 0
        assert model.calls == 0
    finally:
        _remove(email)


def test_model_error_keeps_the_person_message_and_hides_the_cause(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Failed")
    _remove(email)
    model = FakeModel(error=RuntimeError(CAUSE))
    try:
        client = _sign_in(monkeypatch, email)
        thread_id = _current_thread(client)
        _use_model(monkeypatch, model)
        response = client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        loaded = client.get(f"/threads/{thread_id}")
        assert response.status_code == 200
        assert _events(response.text) == [{"failed": True}]
        assert CAUSE not in response.text
        assert "summary" not in response.text
        assert "gpt-6.1-sol" not in response.text
        assert "expected_cost" not in response.text
        body = _assert_thread(loaded.json())
        messages = body["messages"]
        assert isinstance(messages, list)
        by_role = {item["role"]: item for item in messages}
        person = by_role["person"]
        assistant = by_role["assistant"]
        assert isinstance(person, dict)
        assert isinstance(assistant, dict)
        assert person["body"] == "hello"
        assert person["kind"] == "chat"
        assert assistant["kind"] == "failure"
        assert assistant["body"] == FAILED
        assert CAUSE not in loaded.text
        assert _usage_rows(email) == [("chat", "openai", "gpt-6.1-sol", None, None, None, None)]
        assert model.calls == 1
        assert model.completed == 0
    finally:
        _remove(email)


def _current_thread(client: TestClient) -> str:
    """Folio's current thread: a bot is one conversation, and only it takes a message."""
    listed = client.get("/bots")
    assert listed.status_code == 200
    return str(listed.json()[0]["current_thread_id"])


def _extra_thread(email: str) -> str:
    """An older conversation of the default bot."""
    from app.thread import create_thread

    with connect() as connection:
        return str(
            create_thread(
                connection,
                _account_id(email),
                name=None,
                bot_id=default_bot(connection, _account_id(email))[0],
            )[0]
        )


def _open_thread(monkeypatch: pytest.MonkeyPatch, email: str) -> tuple[TestClient, str]:
    client = _sign_in(monkeypatch, email)
    return client, _current_thread(client)


def _bot_job(client: TestClient) -> str:
    return str(client.get("/bots").json()[0]["job"])


def _last_active(session_id: uuid.UUID) -> datetime:
    with connect() as connection:
        row = connection.execute(
            "SELECT last_active_at FROM session WHERE id = %s",
            (session_id,),
        ).fetchone()
    assert row is not None
    return row[0]


def _assistant_id(thread_id: str) -> uuid.UUID:
    with connect() as connection:
        row = connection.execute(
            """
            SELECT id FROM message
            WHERE thread_id = %s AND role = 'assistant' AND kind = 'chat'
            """,
            (thread_id,),
        ).fetchone()
    assert row is not None
    return row[0]


def test_stop_after_the_first_chunk_stores_that_text_and_one_usage_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Stop")
    _remove(email)
    release = threading.Event()
    arrived = threading.Event()
    model = FakeModel(
        reply=Reply("keptlater", 424242, 434343, 858585),
        chunks=("kept", "later"),
        holds=(None, release),
        arrived=arrived,
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        session_raw = client.cookies.get("session")
        assert session_raw is not None
        session_id = uuid.UUID(session_raw)
        _use_model(monkeypatch, model)
        with client.stream(
            "POST",
            f"/threads/{thread_id}/messages",
            json={"text": "hello"},
        ) as response:
            assert response.status_code == 200
            lines = response.iter_lines()
            first = _next_event(lines)
            assert first == {"text": "kept"}
            assert set(first) == {"text"}
            assert arrived.wait(2)
            after_person = _last_active(session_id)
            assert _stored_messages(thread_id) == [("person", "chat", "hello")]
            stopped = client.post(f"/threads/{thread_id}/stop")
            assert stopped.status_code == 204
            release.set()
            done = _next_event(lines)
            assert done == {"done": True}
            assert "424242" not in json.dumps(first)
            assert "424242" not in json.dumps(done)
        assert _stored_messages(thread_id) == [
            ("person", "chat", "hello"),
            ("assistant", "chat", "kept"),
        ]
        assert _last_active(session_id) > after_person
        rows = _usage_rows(email)
        assert len(rows) == 1
        # The provider sent no counts for the stopped call, so they are counted here.
        assert rows[0][0:6] == ("chat", "openai", "gpt-6.1-sol", 1, 1, 2)
        assert rows[0][6] == _assistant_id(thread_id)
        assert _usage_flags(email) == [(False, True)]
        assert FAILED not in "".join(body for _, _, body in _stored_messages(thread_id))
    finally:
        release.set()
        _remove(email)


def test_stop_before_any_word_stores_usage_and_no_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Early")
    _remove(email)
    release = threading.Event()
    arrived = threading.Event()
    model = FakeModel(
        reply=Reply("later", 11, 12, 23),
        chunks=("later",),
        holds=(release,),
        arrived=arrived,
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, model)
        with client.stream(
            "POST",
            f"/threads/{thread_id}/messages",
            json={"text": "hello"},
        ) as response:
            assert response.status_code == 200
            assert arrived.wait(2)
            assert _stored_messages(thread_id) == [("person", "chat", "hello")]
            stopped = client.post(f"/threads/{thread_id}/stop")
            assert stopped.status_code == 204
            release.set()
            assert _next_event(response.iter_lines()) == {"done": True}
        assert _stored_messages(thread_id) == [("person", "chat", "hello")]
        # The chunk reached Folio before the stop, so it is counted, though the person never saw it.
        assert _usage_rows(email) == [("chat", "openai", "gpt-6.1-sol", 1, 1, 2, None)]
        assert _usage_flags(email) == [(False, True)]
    finally:
        release.set()
        _remove(email)


def test_closing_the_stream_does_not_stop_the_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Close")
    _remove(email)
    release = threading.Event()
    arrived = threading.Event()
    model = FakeModel(
        reply=Reply("keptlater", 424242, 434343, 858585),
        chunks=("kept", "later"),
        holds=(None, release),
        arrived=arrived,
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, model)
        stream_cm = client.stream(
            "POST",
            f"/threads/{thread_id}/messages",
            json={"text": "hello"},
        )
        response = stream_cm.__enter__()
        try:
            assert response.status_code == 200
            first = _next_event(response.iter_lines())
            assert first == {"text": "kept"}
            assert arrived.wait(2)
        finally:

            def _close() -> None:
                stream_cm.__exit__(None, None, None)

            closer = threading.Thread(target=_close)
            closer.start()
            closer.join(3)
            if closer.is_alive():
                release.set()
                closer.join(3)
                raise AssertionError("closing the stream waited on the reply")
        release.set()
        _wait_until(lambda: _usage_count(email) == 1)
        assert _stored_messages(thread_id) == [
            ("person", "chat", "hello"),
            ("assistant", "chat", "keptlater"),
        ]
        rows = _usage_rows(email)
        assert len(rows) == 1
        assert rows[0][0:6] == ("chat", "openai", "gpt-6.1-sol", 424242, 434343, 858585)
        stored = "".join(body for _, _, body in _stored_messages(thread_id))
        assert FAILED not in stored
    finally:
        release.set()
        _remove(email)


def test_ending_the_session_does_not_stop_the_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Ended")
    _remove(email)
    release = threading.Event()
    arrived = threading.Event()
    model = FakeModel(
        reply=Reply("keptlater", 7, 8, 15),
        chunks=("kept", "later"),
        holds=(None, release),
        arrived=arrived,
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        session_raw = client.cookies.get("session")
        assert session_raw is not None
        _use_model(monkeypatch, model)
        with client.stream(
            "POST",
            f"/threads/{thread_id}/messages",
            json={"text": "hello"},
        ) as response:
            lines = response.iter_lines()
            assert _next_event(lines) == {"text": "kept"}
            assert arrived.wait(2)
            end_session(uuid.UUID(session_raw))
            signed_out = client.post("/sign-out")
            assert signed_out.status_code == 204
            release.set()
            assert _next_event(lines) == {"text": "later"}
            assert _next_event(lines) == {"done": True}
        assert _stored_messages(thread_id) == [
            ("person", "chat", "hello"),
            ("assistant", "chat", "keptlater"),
        ]
        assert _usage_rows(email) == [
            ("chat", "openai", "gpt-6.1-sol", 7, 8, 15, _assistant_id(thread_id))
        ]
    finally:
        release.set()
        _remove(email)


def test_another_account_cannot_stop_the_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner_email = _email("Owner")
    other_email = _email("Other")
    _remove(owner_email)
    _remove(other_email)
    allowed_existed = _account_exists(ALLOWED)
    allowed_usage = _usage_ids(ALLOWED)
    allowed_threads = _thread_ids(ALLOWED)
    allowed_session: uuid.UUID | None = None
    release = threading.Event()
    arrived = threading.Event()
    model = FakeModel(
        reply=Reply("keptlater", 3, 4, 7),
        chunks=("kept", "later"),
        holds=(None, release),
        arrived=arrived,
    )
    try:
        owner, thread_id = _open_thread(monkeypatch, owner_email)
        _use_model(monkeypatch, model)
        other = _sign_in(monkeypatch, other_email)
        with owner.stream(
            "POST",
            f"/threads/{thread_id}/messages",
            json={"text": "hello"},
        ) as response:
            lines = response.iter_lines()
            assert _next_event(lines) == {"text": "kept"}
            assert arrived.wait(2)
            refused = other.post(f"/threads/{thread_id}/stop")
            assert refused.status_code == 404
            assert refused.json() == {"error": "Not found"}
            admin, allowed_session = _allowed_client()
            admin_stop = admin.post(f"/threads/{thread_id}/stop")
            assert admin_stop.status_code == 404
            assert admin_stop.json() == {"error": "Not found"}
            release.set()
            later = _next_event(lines)
            done = _next_event(lines)
            assert later == {"text": "later"}
            assert done == {"done": True}
            assert "3" not in json.dumps([later, done])
        assert _stored_messages(thread_id) == [
            ("person", "chat", "hello"),
            ("assistant", "chat", "keptlater"),
        ]
        assert len(_usage_rows(owner_email)) == 1
    finally:
        release.set()
        _remove(owner_email)
        _remove(other_email)
        _cleanup_allowed(allowed_existed, allowed_usage, allowed_threads, allowed_session)


def test_mid_stream_model_error_keeps_the_arrived_text_and_hides_the_cause(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Partial")
    _remove(email)
    model = FakeModel(
        chunks=("kept", "later"),
        error=RuntimeError(CAUSE),
        error_at=1,
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, model)
        response = client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        assert response.status_code == 200
        assert _events(response.text) == [{"text": "kept"}, {"failed": True}]
        assert CAUSE not in response.text
        assert "gpt-6.1-sol" not in response.text
        assert _stored_messages(thread_id) == [
            ("person", "chat", "hello"),
            ("assistant", "chat", "kept"),
            ("assistant", "failure", FAILED),
        ]
        assert _usage_rows(email) == [
            ("chat", "openai", "gpt-6.1-sol", None, None, None, _assistant_id(thread_id))
        ]
    finally:
        _remove(email)


NOW = datetime(2026, 11, 14, 9, 30, 41, tzinfo=UTC)
TIME_LINE = "The time now is 2026-11-14T09:30+00:00. The person's time zone is UTC."
# A thread of the old route belongs to the default bot, which the prompt now names.
BOT_LINE = "Your name is Folio."
HARM = (
    "A task that would cause physical harm stops and asks."
    f"\n{MEMORY}\n{RESEARCH}\n{TIME_LINE}\n{BOT_LINE}"
)


@pytest.fixture(autouse=True)
def _fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    # The prompt carries the time, so the exact-prompt checks need a clock that does not move.
    monkeypatch.setattr("app.turn._now", lambda: NOW)


NO_FAILURE = "There is no failed reply."


def _message_rows(thread_id: str) -> list[tuple[uuid.UUID, str, str, str]]:
    with connect() as connection:
        rows = connection.execute(
            """
            SELECT id, role, kind, body
            FROM message
            WHERE thread_id = %s
            ORDER BY created_at ASC, id ASC
            """,
            (thread_id,),
        ).fetchall()
    return [(row[0], row[1], row[2], row[3]) for row in rows]


def _cause_stored(thread_id: str, email: str, cause: str) -> bool:
    with connect() as connection:
        messages = connection.execute(
            """
            SELECT body FROM message WHERE thread_id = %s
            UNION ALL
            SELECT name FROM thread WHERE id = %s
            UNION ALL
            SELECT coalesce(summary, '') FROM thread WHERE id = %s
            """,
            (thread_id, thread_id, thread_id),
        ).fetchall()
        usage = connection.execute(
            "SELECT * FROM usage WHERE email = %s",
            (email.lower(),),
        ).fetchall()
    if any(cause in str(row[0]) for row in messages):
        return True
    return any(cause in str(row) for row in usage)


def test_retry_replaces_the_partial_and_keeps_one_person_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Retry")
    _remove(email)
    failed = FakeModel(
        chunks=("kept", "later"),
        error=RuntimeError(CAUSE),
        error_at=1,
    )
    retry = FakeModel(
        reply=Reply("newreply", 424242, 434343, 858585),
        chunks=("new", "reply"),
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        named = client.post("/display-name", json={"display_name": "Ada"})
        assert named.status_code == 200
        with connect() as connection:
            connection.execute(
                "UPDATE thread SET summary = %s WHERE id = %s",
                (SUMMARY, thread_id),
            )
        session_raw = client.cookies.get("session")
        assert session_raw is not None
        session_id = uuid.UUID(session_raw)
        _use_model(monkeypatch, failed)
        first = client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        assert first.status_code == 200
        before = _message_rows(thread_id)
        assert [(role, kind, body) for _, role, kind, body in before] == [
            ("person", "chat", "hello"),
            ("assistant", "chat", "kept"),
            ("assistant", "failure", FAILED),
        ]
        person_id = before[0][0]
        partial_id = before[1][0]
        active = _last_active(session_id)
        _use_model(monkeypatch, retry)
        posted = client.post(f"/threads/{thread_id}/retry")
        assert posted.status_code == 200
        events = _events(posted.text)
        assert events == [{"text": "new"}, {"text": "reply"}, {"done": True}]
        for event in events:
            if "text" in event:
                assert set(event) == {"text"}
        assert CAUSE not in posted.text
        assert SUMMARY not in posted.text
        assert "summary" not in posted.text
        assert "424242" not in posted.text
        assert "434343" not in posted.text
        assert "858585" not in posted.text
        assert "gpt-6.1-sol" not in posted.text
        after = _message_rows(thread_id)
        assert after == [
            (person_id, "person", "chat", "hello"),
            (partial_id, "assistant", "chat", "newreply"),
        ]
        assert _last_active(session_id) > active
        assert set(_usage_rows(email)) == {
            ("chat", "openai", "gpt-6.1-sol", None, None, None, partial_id),
            ("chat", "openai", "gpt-6.1-sol", 424242, 434343, 858585, partial_id),
        }
        assert len(_usage_rows(email)) == 2
        assert retry.calls == 1
        assert retry.completed == 0
        assert retry.seen == [
            (
                f"The person's name is Ada.\n{HARM}\n{SUMMARY}",
                [("person", "hello")],
            )
        ]
    finally:
        _remove(email)


def test_retry_sends_earlier_chat_and_leaves_out_the_partial(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Context")
    _remove(email)
    first_model = FakeModel(reply=Reply("full", 1, 1, 2), chunks=("full",))
    failed = FakeModel(
        chunks=("kept", "later"),
        error=RuntimeError(CAUSE),
        error_at=1,
    )
    retry = FakeModel(reply=Reply("done", 5, 6, 11), chunks=("done",))
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, first_model)
        earlier = client.post(f"/threads/{thread_id}/messages", json={"text": "earlier"})
        assert earlier.status_code == 200
        _use_model(monkeypatch, failed)
        again = client.post(f"/threads/{thread_id}/messages", json={"text": "again"})
        assert again.status_code == 200
        before = _message_rows(thread_id)
        assert [row[1] for row in before].count("person") == 2
        partial_id = next(row[0] for row in before if row[3] == "kept")
        _use_model(monkeypatch, retry)
        posted = client.post(f"/threads/{thread_id}/retry")
        assert posted.status_code == 200
        after = _message_rows(thread_id)
        assert [row[1] for row in after].count("person") == 2
        assert [row[0] for row in after if row[1] == "person"] == [
            row[0] for row in before if row[1] == "person"
        ]
        assert (partial_id, "assistant", "chat", "done") in after
        assert all(row[2] != "failure" for row in after)
        assert retry.seen == [
            (
                HARM,
                [
                    ("person", "earlier"),
                    ("assistant", "full"),
                    ("person", "again"),
                ],
            )
        ]
        assert "kept" not in [text for _, blocks in retry.seen for _, text in blocks]
    finally:
        _remove(email)


def test_retry_failure_keeps_one_of_each_row_and_hides_the_cause(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Again")
    _remove(email)
    failed = FakeModel(
        chunks=("kept", "later"),
        error=RuntimeError(CAUSE),
        error_at=1,
    )
    retry = FakeModel(
        chunks=("fresh", "hidden"),
        error=RuntimeError(CAUSE),
        error_at=1,
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        session_raw = client.cookies.get("session")
        assert session_raw is not None
        session_id = uuid.UUID(session_raw)
        _use_model(monkeypatch, failed)
        first = client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        assert first.status_code == 200
        before = _message_rows(thread_id)
        person_id, partial_id, failure_id = (row[0] for row in before)
        active = _last_active(session_id)
        _use_model(monkeypatch, retry)
        posted = client.post(f"/threads/{thread_id}/retry")
        assert posted.status_code == 200
        assert _events(posted.text) == [{"text": "fresh"}, {"failed": True}]
        assert CAUSE not in posted.text
        assert "424242" not in posted.text
        assert "gpt-6.1-sol" not in posted.text
        assert "summary" not in posted.text
        after = _message_rows(thread_id)
        assert after == [
            (person_id, "person", "chat", "hello"),
            (partial_id, "assistant", "chat", "fresh"),
            (failure_id, "assistant", "failure", FAILED),
        ]
        assert _last_active(session_id) == active
        rows = _usage_rows(email)
        assert len(rows) == 2
        assert all(
            row == ("chat", "openai", "gpt-6.1-sol", None, None, None, partial_id) for row in rows
        )
        assert not _cause_stored(thread_id, email, CAUSE)
        assert retry.calls == 1
        assert retry.seen == [(HARM, [("person", "hello")])]
    finally:
        _remove(email)


def test_retry_inserts_a_reply_when_the_failure_has_no_partial(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Insert")
    _remove(email)
    failed = FakeModel(error=RuntimeError(CAUSE))
    retry = FakeModel(reply=Reply("arrived", 8, 9, 17), chunks=("arrived",))
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        session_raw = client.cookies.get("session")
        assert session_raw is not None
        session_id = uuid.UUID(session_raw)
        _use_model(monkeypatch, failed)
        first = client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        assert first.status_code == 200
        before = _message_rows(thread_id)
        assert [(role, kind, body) for _, role, kind, body in before] == [
            ("person", "chat", "hello"),
            ("assistant", "failure", FAILED),
        ]
        person_id = before[0][0]
        active = _last_active(session_id)
        _use_model(monkeypatch, retry)
        posted = client.post(f"/threads/{thread_id}/retry")
        assert posted.status_code == 200
        assert _events(posted.text) == [{"text": "arrived"}, {"done": True}]
        assert CAUSE not in posted.text
        assert "8" not in posted.text
        after = _message_rows(thread_id)
        assert len(after) == 2
        assert after[0] == (person_id, "person", "chat", "hello")
        assert after[1][1:] == ("assistant", "chat", "arrived")
        reply_id = after[1][0]
        assert _last_active(session_id) > active
        assert set(_usage_rows(email)) == {
            ("chat", "openai", "gpt-6.1-sol", None, None, None, None),
            ("chat", "openai", "gpt-6.1-sol", 8, 9, 17, reply_id),
        }
        assert len(_usage_rows(email)) == 2
    finally:
        _remove(email)


def test_retry_stopped_email_adds_no_row(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("RetryStopped")
    stored = email.lower()
    _remove(email)
    failed = FakeModel(error=RuntimeError(CAUSE))
    retry = FakeModel(reply=Reply("should-not-run", 9, 9, 18))
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, failed)
        first = client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        assert first.status_code == 200
        before = _stored_messages(thread_id)
        usage = _usage_count(stored)
        with connect() as connection:
            connection.execute(
                "UPDATE email_limit SET stopped = true WHERE email = %s",
                (stored,),
            )
        _use_model(monkeypatch, retry)
        response = client.post(f"/threads/{thread_id}/retry")
        assert response.status_code == 403
        assert response.json() == {"error": STOPPED}
        assert _stored_messages(thread_id) == before
        assert _usage_count(stored) == usage
        assert retry.calls == 0
        assert retry.completed == 0
    finally:
        _remove(email)


def test_retry_at_the_cap_adds_no_row_and_no_figures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("RetryCapped")
    stored = email.lower()
    _remove(email)
    failed = FakeModel(error=RuntimeError(CAUSE))
    retry = FakeModel(reply=Reply("should-not-run", 9, 9, 18))
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, failed)
        first = client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        assert first.status_code == 200
        before = _stored_messages(thread_id)
        usage = _usage_count(stored)
        with connect() as connection:
            connection.execute(
                "UPDATE email_limit SET token_cap = %s WHERE email = %s",
                (0, stored),
            )
        _use_model(monkeypatch, retry)
        response = client.post(f"/threads/{thread_id}/retry")
        assert response.status_code == 403
        assert response.json() == {"error": CAPPED}
        assert not any(character.isdigit() for character in response.text)
        assert _stored_messages(thread_id) == before
        assert _usage_count(stored) == usage
        assert retry.calls == 0
        assert retry.completed == 0
    finally:
        _remove(email)


def test_another_account_cannot_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    owner_email = _email("Owner")
    other_email = _email("Other")
    _remove(owner_email)
    _remove(other_email)
    allowed_existed = _account_exists(ALLOWED)
    allowed_usage = _usage_ids(ALLOWED)
    allowed_threads = _thread_ids(ALLOWED)
    allowed_session: uuid.UUID | None = None
    failed = FakeModel(error=RuntimeError(CAUSE))
    retry = FakeModel(reply=Reply("should-not-run", 3, 4, 7))
    try:
        owner, thread_id = _open_thread(monkeypatch, owner_email)
        _use_model(monkeypatch, failed)
        first = owner.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        assert first.status_code == 200
        before = _message_count(thread_id)
        usage = _usage_count(owner_email)
        other = _sign_in(monkeypatch, other_email)
        _use_model(monkeypatch, retry)
        refused = other.post(f"/threads/{thread_id}/retry")
        assert refused.status_code == 404
        assert refused.json() == {"error": "Not found"}
        admin, allowed_session = _allowed_client()
        admin_retry = admin.post(f"/threads/{thread_id}/retry")
        assert admin_retry.status_code == 404
        assert admin_retry.json() == {"error": "Not found"}
        assert _message_count(thread_id) == before
        assert _usage_count(owner_email) == usage
        assert retry.calls == 0
        assert retry.completed == 0
    finally:
        _remove(owner_email)
        _remove(other_email)
        _cleanup_allowed(allowed_existed, allowed_usage, allowed_threads, allowed_session)


def test_retry_without_a_failure_line_does_not_call_or_insert(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Plain")
    _remove(email)
    model = FakeModel(reply=Reply("fakereply", 1, 1, 2), chunks=("fakereply",))
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, model)
        empty = client.post(f"/threads/{thread_id}/retry")
        assert empty.status_code == 400
        assert empty.json() == {"error": NO_FAILURE}
        assert model.calls == 0
        assert model.completed == 0
        assert _message_count(thread_id) == 0
        sent = client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        assert sent.status_code == 200
        stored = _stored_messages(thread_id)
        calls = model.calls
        again = client.post(f"/threads/{thread_id}/retry")
        assert again.status_code == 400
        assert again.json() == {"error": NO_FAILURE}
        assert model.calls == calls
        assert model.completed == 0
        assert _stored_messages(thread_id) == stored
        assert _message_count(thread_id) == 2
    finally:
        _remove(email)


def _folio_id(email: str) -> str:
    """The id of the account's own Folio thread, the only one an account starts with."""
    with connect() as connection:
        return str(default_bot(connection, _account_id(email))[6])


def _account_id(email: str) -> uuid.UUID:
    with connect() as connection:
        row = connection.execute(
            "SELECT id FROM account WHERE email = %s",
            (email.lower(),),
        ).fetchone()
    assert row is not None
    return row[0]


def _thread_summary(thread_id: str) -> str | None:
    with connect() as connection:
        row = connection.execute(
            "SELECT summary FROM thread WHERE id = %s",
            (thread_id,),
        ).fetchone()
    assert row is not None
    return row[0]


def _usage_full(email: str) -> list[tuple]:
    with connect() as connection:
        rows = connection.execute(
            """
            SELECT operation, provider, model, input_tokens, output_tokens,
                   total_tokens, message_id, run_id
            FROM usage
            WHERE email = %s
            ORDER BY at ASC, id ASC
            """,
            (email.lower(),),
        ).fetchall()
    return list(rows)


def _stamp_message(connection, message_id: uuid.UUID, when: datetime) -> None:
    connection.execute(
        "UPDATE message SET created_at = %s WHERE id = %s",
        (when, message_id),
    )


def _seed_long(email: str, thread_id: str, *, failure: bool) -> None:
    account_id = _account_id(email)
    thread = uuid.UUID(thread_id)
    base = datetime(2020, 1, 1, tzinfo=UTC)
    with connect() as connection:
        for index in range(11):
            person = insert_message(connection, account_id, thread, "person", "chat", f"p{index}")
            assert person is not None
            _stamp_message(connection, person[0], base + timedelta(seconds=index))
        for index in range(10):
            assistant = insert_message(
                connection, account_id, thread, "assistant", "chat", f"a{index}"
            )
            assert assistant is not None
            _stamp_message(connection, assistant[0], base + timedelta(seconds=100 + index))
        if not failure:
            return
        again = insert_message(connection, account_id, thread, "person", "chat", "again")
        assert again is not None
        _stamp_message(connection, again[0], base + timedelta(seconds=200))
        failed = insert_message(connection, account_id, thread, "assistant", "failure", FAILED)
        assert failed is not None
        _stamp_message(connection, failed[0], base + timedelta(seconds=201))


_FOLD = "Summarize the earlier messages so the next reply can continue."
_FOLDED = "earlier-folded-quill"
_SUMMARY_CAUSE = "summary-cause-ibex"


def _reply_blocks(last: str, *, oldest: int) -> list[tuple[str, str]]:
    blocks = [("person", f"p{index}") for index in range(oldest, 11)]
    blocks.extend(("assistant", f"a{index}") for index in range(10))
    blocks.append(("person", last))
    return blocks


def test_short_thread_sends_every_chat_message_and_skips_the_summary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Short")
    _remove(email)
    model = FakeModel(
        reply=Reply("visible-answer", 5, 6, 11),
        chunks=("visible-answer",),
        token_count=1,
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        account_id = _account_id(email)
        thread = uuid.UUID(thread_id)
        base = datetime(2020, 1, 1, tzinfo=UTC)
        with connect() as connection:
            earlier = insert_message(connection, account_id, thread, "person", "chat", "earlier")
            old = insert_message(connection, account_id, thread, "assistant", "chat", "old-reply")
            failure = insert_message(connection, account_id, thread, "assistant", "failure", FAILED)
            assert earlier is not None
            assert old is not None
            assert failure is not None
            _stamp_message(connection, earlier[0], base)
            _stamp_message(connection, old[0], base + timedelta(seconds=1))
            _stamp_message(connection, failure[0], base + timedelta(seconds=2))
        _use_model(monkeypatch, model)
        posted = client.post(f"/threads/{thread_id}/messages", json={"text": "now"})
        loaded = client.get(f"/threads/{thread_id}")
        assert posted.status_code == 200
        assert model.order == ["stream"]
        assert model.completed == 0
        assert model.seen == [
            (HARM, [("person", "earlier"), ("assistant", "old-reply"), ("person", "now")])
        ]
        assert _thread_summary(thread_id) is None
        body = _assert_thread(loaded.json())
        messages = body["messages"]
        assert isinstance(messages, list)
        assistant = next(item for item in messages if item["body"] == "visible-answer")
        assert isinstance(assistant, dict)
        assert _usage_full(email) == [
            (
                "chat",
                "openai",
                "gpt-6.1-sol",
                5,
                6,
                11,
                uuid.UUID(str(assistant["id"])),
                None,
            )
        ]
    finally:
        _remove(email)


def test_a_long_thread_writes_the_summary_before_the_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Long")
    _remove(email)
    model = FakeModel(
        reply=Reply("visible-answer", 5, 6, 11),
        chunks=("visible-answer",),
        summary_reply=Reply(_FOLDED, 7, 8, 15),
        overflow_text="p0",
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _seed_long(email, thread_id, failure=False)
        _use_model(monkeypatch, model)
        posted = client.post(f"/threads/{thread_id}/messages", json={"text": "p-new"})
        loaded = client.get(f"/threads/{thread_id}")
        assert posted.status_code == 200
        assert model.order == ["complete", "stream"]
        assert model.folded == [(_FOLD, [("person", "p0")])]
        assert model.seen == [(f"{HARM}\n{_FOLDED}", _reply_blocks("p-new", oldest=1))]
        assert _thread_summary(thread_id) == _FOLDED
        assert _FOLDED not in posted.text
        assert _FOLDED not in loaded.text
        _assert_thread(loaded.json())
        reply_id = next(row[0] for row in _message_rows(thread_id) if row[3] == "visible-answer")
        rows = _usage_full(email)
        assert len(rows) == 2
        summary_row = next(row for row in rows if row[6] is None)
        reply_row = next(row for row in rows if row[6] is not None)
        assert summary_row == ("chat", "openai", "gpt-6.1-sol", 7, 8, 15, None, None)
        assert reply_row == ("chat", "openai", "gpt-6.1-sol", 5, 6, 11, reply_id, None)
    finally:
        _remove(email)


def test_a_failed_summary_keeps_the_older_messages_and_one_failure_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Missed")
    _remove(email)
    model = FakeModel(
        error=RuntimeError(CAUSE),
        complete_error=RuntimeError(_SUMMARY_CAUSE),
        overflow_text="p0",
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _seed_long(email, thread_id, failure=False)
        _use_model(monkeypatch, model)
        posted = client.post(f"/threads/{thread_id}/messages", json={"text": "p-new"})
        loaded = client.get(f"/threads/{thread_id}")
        assert posted.status_code == 200
        assert _events(posted.text) == [{"failed": True}]
        assert model.order == ["complete", "stream"]
        assert model.seen == [(HARM, _reply_blocks("p-new", oldest=0))]
        assert _SUMMARY_CAUSE not in posted.text
        assert CAUSE not in posted.text
        assert _SUMMARY_CAUSE not in loaded.text
        assert _thread_summary(thread_id) is None
        stored = _stored_messages(thread_id)
        assert [row for row in stored if row[1] == "failure"] == [("assistant", "failure", FAILED)]
        assert _usage_full(email) == [
            ("chat", "openai", "gpt-6.1-sol", None, None, None, None, None)
        ]
    finally:
        _remove(email)


def test_retry_on_a_long_thread_writes_the_summary_before_the_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("RetryLong")
    _remove(email)
    model = FakeModel(
        reply=Reply("visible-answer", 5, 6, 11),
        chunks=("visible-answer",),
        summary_reply=Reply(_FOLDED, 7, 8, 15),
        overflow_text="p0",
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _seed_long(email, thread_id, failure=True)
        _use_model(monkeypatch, model)
        posted = client.post(f"/threads/{thread_id}/retry")
        loaded = client.get(f"/threads/{thread_id}")
        assert posted.status_code == 200
        assert model.order == ["complete", "stream"]
        assert model.folded == [(_FOLD, [("person", "p0")])]
        assert model.seen == [(f"{HARM}\n{_FOLDED}", _reply_blocks("again", oldest=1))]
        assert _thread_summary(thread_id) == _FOLDED
        assert _FOLDED not in posted.text
        assert _FOLDED not in loaded.text
        _assert_thread(loaded.json())
        reply_id = next(row[0] for row in _message_rows(thread_id) if row[3] == "visible-answer")
        rows = _usage_full(email)
        assert len(rows) == 2
        summary_row = next(row for row in rows if row[6] is None)
        reply_row = next(row for row in rows if row[6] is not None)
        assert summary_row == ("chat", "openai", "gpt-6.1-sol", 7, 8, 15, None, None)
        assert reply_row == ("chat", "openai", "gpt-6.1-sol", 5, 6, 11, reply_id, None)
        assert all(row[1] != "failure" for row in _stored_messages(thread_id))
    finally:
        _remove(email)


def _tool(name: str, arguments: dict[str, object], call_id: str = "c1") -> Reply:
    return Reply("", 5, 1, 6, (ToolCall(call_id, name, arguments),))


def _thread_name(client: TestClient, thread_id: str) -> str:
    loaded = client.get(f"/threads/{thread_id}")
    assert loaded.status_code == 200
    return str(loaded.json()["name"])


def test_agent_changes_its_job_with_a_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("Rename")
    _remove(email)
    model = ScriptedModel(
        script=(_tool("set_bot_job", {"bot": "Folio", "job": "Taxes"}), Reply("Renamed.", 7, 2, 9))
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, model)
        posted = client.post(f"/threads/{thread_id}/messages", json={"text": "call it Taxes"})
        assert _events(posted.text) == [
            {"tool": "set_bot_job"},
            {"text": "Renamed."},
            {"done": True},
        ]
        assert _bot_job(client) == "Taxes"
        assert _stored_messages(thread_id) == [
            ("person", "chat", "call it Taxes"),
            ("assistant", "chat", "Renamed."),
        ]
        assistant = _assistant_id(thread_id)
        usage = sorted(_usage_rows(email), key=lambda row: row[5])
        assert [row[3:] for row in usage] == [(5, 1, 6, assistant), (7, 2, 9, assistant)]
        assert {spec.name for spec in model.seen[0][1]} >= {"set_bot_job", "delete_thread"}
        offered = {spec.name for spec in model.seen[0][1]}
        assert offered & {"create_thread", "rename_thread"} == set()
        second = model.seen[1][0]
        assert second[-2].role == "assistant"
        assert second[-2].tool_calls[0].name == "set_bot_job"
        assert second[-1].role == "tool"
        assert second[-1].call_id == "c1"
        assert json.loads(second[-1].text)["ok"] is True
    finally:
        _remove(email)


def test_unknown_tool_and_bad_arguments_continue_the_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("BadTool")
    _remove(email)
    model = ScriptedModel(
        script=(
            _tool("drop_tables", {}, "c1"),
            _tool("set_bot_job", {"bot": "Folio"}, "c2"),
            Reply("Sorry.", 1, 1, 2),
        )
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, model)
        posted = client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        assert _events(posted.text)[-1] == {"done": True}
        assert json.loads(model.seen[1][0][-1].text)["code"] == "unknown"
        assert json.loads(model.seen[2][0][-1].text)["code"] == "invalid"
        assert _thread_name(client, thread_id) == "Folio"
        assert _bot_job(client) == ""
        assert _stored_messages(thread_id)[-1] == ("assistant", "chat", "Sorry.")
    finally:
        _remove(email)


def test_turn_stops_after_eight_tool_rounds(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("Rounds")
    _remove(email)
    model = ScriptedModel(
        reply="never",
        script=tuple(_tool("list_threads", {}, f"c{index}") for index in range(9)),
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, model)
        posted = client.post(f"/threads/{thread_id}/messages", json={"text": "loop"})
        events = _events(posted.text)
        assert events.count({"tool": "list_threads"}) == 8
        assert events[-2:] == [{"text": ROUNDS_REACHED}, {"done": True}]
        assert ROUNDS_REACHED == "I stopped after 8 tool steps."
        assert _stored_messages(thread_id)[-1] == ("assistant", "chat", ROUNDS_REACHED)
        assert len(model.seen) == 9
        assert _usage_count(email) == 9
    finally:
        _remove(email)


def test_agent_cannot_delete_its_own_thread_but_deletes_an_older_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("SelfDelete")
    _remove(email)
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        older = _extra_thread(email)
        model = ScriptedModel(
            script=(
                _tool("delete_thread", {}),
                _tool("delete_thread", {"thread_id": older}, "c2"),
                Reply("Deleted.", 1, 1, 2),
            )
        )
        _use_model(monkeypatch, model)
        posted = client.post(f"/threads/{thread_id}/messages", json={"text": "delete this"})
        assert _events(posted.text)[-1] == {"done": True}
        assert json.loads(model.seen[1][0][-1].text) == {
            "ok": False,
            "code": "current",
            "error": CURRENT_KEPT,
        }
        assert json.loads(model.seen[2][0][-1].text) == {"ok": True, "thread_id": older}
        assert client.get(f"/threads/{thread_id}").status_code == 200
        assert client.get(f"/threads/{older}").status_code == 404
        assert _stored_messages(thread_id) == [
            ("person", "chat", "delete this"),
            ("assistant", "chat", "Deleted."),
        ]
        # One usage row per model call, each tied to the reply, which stays with its thread.
        assistant = _assistant_id(thread_id)
        usage = sorted(_usage_rows(email), key=lambda row: row[5])
        assert [row[3:] for row in usage] == [
            (1, 1, 2, assistant),
            (5, 1, 6, assistant),
            (5, 1, 6, assistant),
        ]
        assert _thread_ids(email) == {uuid.UUID(thread_id)}
    finally:
        _remove(email)


class _HeldToolModel:
    def __init__(self, hold: threading.Event, arrived: threading.Event) -> None:
        self._hold = hold
        self._arrived = arrived
        self.calls = 0

    def count_tokens(self, prompt: str, blocks: list[Block]) -> int:
        return 1

    def complete(self, prompt: str, blocks: list[Block], tools=()) -> Reply:
        return Reply("", None, None, None)

    def stream(self, prompt: str, blocks: list[Block], tools=()):
        self.calls += 1
        outer = self

        class _Held:
            def __iter__(self):
                outer._arrived.set()
                outer._hold.wait()
                return iter(())

            def reply(self) -> Reply:
                return _tool("set_bot_job", {"bot": "Folio", "job": "Too late"})

        return _Held()


def test_no_tool_runs_after_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("StopTool")
    _remove(email)
    release = threading.Event()
    arrived = threading.Event()
    model = _HeldToolModel(release, arrived)
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, model)
        with client.stream(
            "POST",
            f"/threads/{thread_id}/messages",
            json={"text": "rename"},
        ) as response:
            assert arrived.wait(2)
            assert client.post(f"/threads/{thread_id}/stop").status_code == 204
            release.set()
            assert _next_event(response.iter_lines()) == {"done": True}
        assert _bot_job(client) == ""
        assert model.calls == 1
    finally:
        release.set()
        _remove(email)


def test_database_failure_inside_a_tool_fails_the_turn(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("ToolDown")
    _remove(email)
    model = ScriptedModel(script=(_tool("list_threads", {}), Reply("unreached", 1, 1, 2)))

    def broken(*args: object, **kwargs: object) -> dict[str, object]:
        raise psycopg.OperationalError(CAUSE)

    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, model)
        monkeypatch.setattr("app.operations.call", broken)
        started = time.monotonic()
        posted = client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        assert time.monotonic() - started < 5
        assert _events(posted.text)[-1] == {"failed": True}
        assert CAUSE not in posted.text
        assert _stored_messages(thread_id) == [
            ("person", "chat", "hello"),
            ("assistant", "failure", FAILED),
        ]
        assert [row[3:] for row in _usage_rows(email)] == [(5, 1, 6, None)]
        assert len(model.seen) == 1
    finally:
        _remove(email)


def test_delete_another_accounts_thread_is_404(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = _email("Owner")
    stranger = _email("Stranger")
    _remove(owner)
    _remove(stranger)
    try:
        owner_client, _ = _open_thread(monkeypatch, owner)
        # An older conversation, which its owner could delete.
        thread_id = _extra_thread(owner)
        other = _sign_in(monkeypatch, stranger)
        deleted = other.delete(f"/threads/{thread_id}")
        assert deleted.status_code == 404
        assert deleted.json() == {"error": "Not found"}
        assert other.delete("/threads/not-a-uuid").status_code == 404
        assert _thread_name(owner_client, thread_id) == "New thread"
    finally:
        _remove(owner)
        _remove(stranger)


def test_delete_returns_204_and_the_thread_is_gone(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("Delete")
    _remove(email)
    try:
        client, kept = _open_thread(monkeypatch, email)
        thread_id = _extra_thread(email)
        deleted = client.delete(f"/threads/{thread_id}")
        assert deleted.status_code == 204
        assert deleted.content == b""
        assert client.get(f"/threads/{thread_id}").status_code == 404
        listed = client.get("/threads").json()
        assert [item["id"] for item in listed] == [kept] == [_folio_id(email)]
        assert client.delete(f"/threads/{thread_id}").status_code == 404
    finally:
        _remove(email)


def test_delete_needs_a_session() -> None:
    client = TestClient(app)
    thread_id = str(uuid.uuid4())
    deleted = client.delete(f"/threads/{thread_id}")
    assert deleted.status_code == 401


def test_deleting_the_bot_while_the_reply_is_streaming(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("DeleteLive")
    _remove(email)
    release = threading.Event()
    arrived = threading.Event()
    model = FakeModel(
        reply=Reply("first second", 11, 12, 23),
        chunks=("first", " second"),
        holds=(None, release),
        arrived=arrived,
    )
    try:
        client = _sign_in(monkeypatch, email)
        # A bot's current thread goes only with the bot, and the last bot cannot go.
        made = client.post("/bots", json={"name": "Ann", "job": ""})
        assert made.status_code == 200
        bot_id = made.json()["id"]
        thread_id = made.json()["current_thread_id"]
        _use_model(monkeypatch, model)
        with client.stream(
            "POST",
            f"/threads/{thread_id}/messages",
            json={"text": "hello"},
        ) as response:
            lines = response.iter_lines()
            assert _next_event(lines) == {"text": "first"}
            assert arrived.wait(2)
            assert client.delete(f"/threads/{thread_id}").status_code == 409
            assert client.delete(f"/bots/{bot_id}").status_code == 204
            release.set()
            assert _next_event(lines) == {"done": True}
        assert _message_count(thread_id) == 0
        assert client.get(f"/threads/{thread_id}").status_code == 404
        assert _usage_rows(email) == [("chat", "openai", "gpt-6.1-sol", 1, 1, 2, None)]
        assert _usage_flags(email) == [(False, True)]
    finally:
        release.set()
        _remove(email)


def test_the_browser_may_send_patch_and_delete() -> None:
    client = TestClient(app)
    for method in ("PATCH", "DELETE"):
        allowed = client.options(
            "/threads/x",
            headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": method},
        )
        assert allowed.status_code == 200
        assert method in allowed.headers["access-control-allow-methods"]


def test_a_failed_save_still_writes_the_usage_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.turn as turn

    email = _email("SaveDown")
    _remove(email)
    model = ScriptedModel(script=(Reply("hello there", 5, 1, 6),))
    real = turn.insert_message

    def broken(connection, account_id, thread_id, role, kind, body, run_id=None):
        if role == "assistant":
            raise psycopg.OperationalError(CAUSE)
        return real(connection, account_id, thread_id, role, kind, body, run_id)

    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, model)
        monkeypatch.setattr("app.turn.insert_message", broken)
        posted = client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        assert _events(posted.text)[-1] == {"failed": True}
        assert CAUSE not in posted.text
        assert [row[3:] for row in _usage_rows(email)] == [(5, 1, 6, None)]
    finally:
        _remove(email)


def test_text_from_two_model_calls_is_separated(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("TwoTexts")
    _remove(email)
    model = ScriptedModel(
        script=(
            Reply(
                "I will rename it.",
                5,
                1,
                6,
                (ToolCall("c1", "list_threads", {}),),
            ),
            Reply("Done.", 7, 2, 9),
        )
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, model)
        posted = client.post(f"/threads/{thread_id}/messages", json={"text": "rename"})
        text = "".join(str(event["text"]) for event in _events(posted.text) if "text" in event)
        assert text == "I will rename it.\n\nDone."
        assert _stored_messages(thread_id)[-1] == (
            "assistant",
            "chat",
            "I will rename it.\n\nDone.",
        )
    finally:
        _remove(email)


def test_an_unreadable_tool_call_is_answered_and_logged(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    email = _email("Unreadable")
    _remove(email)
    broken = ToolCall("c1", "set_bot_job", {}, unreadable=True)
    model = ScriptedModel(script=(Reply("", 5, 1, 6, (broken,)), Reply("Sorry.", 1, 1, 2)))
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, model)
        with caplog.at_level("WARNING", logger="folio"):
            posted = client.post(f"/threads/{thread_id}/messages", json={"text": "rename"})
        assert _events(posted.text)[-1] == {"done": True}
        result = json.loads(model.seen[1][0][-1].text)
        assert result == {"ok": False, "code": "invalid", "error": "That input is not valid."}
        assert _bot_job(client) == ""
        assert any("set_bot_job" in record.getMessage() for record in caplog.records)
    finally:
        _remove(email)


def test_a_refused_tool_call_is_logged(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    email = _email("RefusedTool")
    _remove(email)
    model = ScriptedModel(script=(_tool("drop_tables", {}), Reply("Sorry.", 1, 1, 2)))
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, model)
        with caplog.at_level("WARNING", logger="folio"):
            client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        assert any(
            "drop_tables" in record.getMessage() and "unknown" in record.getMessage()
            for record in caplog.records
        )
    finally:
        _remove(email)


def test_a_failed_turn_is_logged_without_the_person_seeing_the_cause(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    email = _email("LoudFail")
    _remove(email)
    model = FakeModel(error=RuntimeError(CAUSE))
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, model)
        with caplog.at_level("ERROR", logger="folio"):
            posted = client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        assert _events(posted.text)[-1] == {"failed": True}
        assert CAUSE not in posted.text
        errors = [record for record in caplog.records if record.levelname == "ERROR"]
        assert len(errors) == 1
        assert errors[0].exc_info is not None
        assert thread_id in errors[0].getMessage()
    finally:
        _remove(email)


FOREIGN = "This request did not come from Folio."


def test_a_change_from_another_site_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("Origin")
    _remove(email)
    evil = {"Origin": "https://evil.example"}
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        older = _extra_thread(email)
        bot_id = client.get("/bots").json()[0]["id"]
        for response in (
            client.post("/bots", json={"name": "Owned", "job": ""}, headers=evil),
            client.patch(f"/bots/{bot_id}", json={"job": "Owned"}, headers=evil),
            client.delete(f"/bots/{bot_id}", headers=evil),
            client.delete(f"/threads/{older}", headers=evil),
            client.post("/display-name", json={"display_name": "Owned"}, headers=evil),
            client.delete("/account", headers=evil),
            client.post("/sign-out", headers=evil),
            client.post("/sign-in", json={"id_token": "token"}, headers=evil),
        ):
            assert response.status_code == 403
            assert response.json() == {"error": FOREIGN}
        assert _thread_name(client, thread_id) == "Folio"
        assert [(item["name"], item["job"]) for item in client.get("/bots").json()] == [
            ("Folio", "")
        ]
        # Folio's own thread and the older one made here.
        assert sorted(item["id"] for item in client.get("/threads").json()) == sorted(
            [thread_id, older]
        )
        assert client.get("/session").status_code == 200
    finally:
        _remove(email)


def test_a_change_from_the_site_itself_is_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("OwnOrigin")
    _remove(email)
    try:
        client, _ = _open_thread(monkeypatch, email)
        bot_id = client.get("/bots").json()[0]["id"]
        monkeypatch.setenv("FRONTEND_ORIGIN", "https://folio.example")
        for origin in ("http://localhost:3000", "https://folio.example", "http://testserver"):
            renamed = client.patch(
                f"/bots/{bot_id}",
                json={"job": "Mine"},
                headers={"Origin": origin},
            )
            assert renamed.status_code == 200
        # A proxy in front says which host the browser asked for.
        forwarded = client.patch(
            f"/bots/{bot_id}",
            json={"job": "Mine"},
            headers={"Origin": "https://preview.example", "X-Forwarded-Host": "preview.example"},
        )
        assert forwarded.status_code == 200
        assert client.patch(f"/bots/{bot_id}", json={"job": "Mine"}).status_code == 200
    finally:
        _remove(email)


def test_reading_is_not_refused_by_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("ReadOrigin")
    _remove(email)
    try:
        client = _sign_in(monkeypatch, email)
        read = client.get("/threads", headers={"Origin": "https://evil.example"})
        assert read.status_code == 200
        assert "access-control-allow-origin" not in read.headers
    finally:
        _remove(email)


def test_a_model_error_is_stored_as_missing_not_estimated(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("ErrorMissing")
    _remove(email)
    model = FakeModel(error=RuntimeError(CAUSE))
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, model)
        client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        assert _usage_flags(email) == [(True, False)]
    finally:
        _remove(email)


def test_a_measured_reply_is_not_estimated(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("Measured")
    _remove(email)
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, FakeModel(reply=Reply("ok", 3, 4, 7)))
        client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        assert _usage_flags(email) == [(False, False)]
    finally:
        _remove(email)


def test_a_stopped_reply_counts_toward_the_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("StopCap")
    _remove(email)
    release = threading.Event()
    arrived = threading.Event()
    model = FakeModel(
        reply=Reply("keptlater", 9, 9, 18),
        chunks=("kept", "later"),
        holds=(None, release),
        arrived=arrived,
        token_count=40,
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        with connect() as connection:
            connection.execute(
                "UPDATE email_limit SET token_cap = 80 WHERE email = %s", (email.lower(),)
            )
        _use_model(monkeypatch, model)
        with client.stream(
            "POST",
            f"/threads/{thread_id}/messages",
            json={"text": "hello"},
        ) as response:
            lines = response.iter_lines()
            assert _next_event(lines) == {"text": "kept"}
            assert arrived.wait(2)
            assert client.post(f"/threads/{thread_id}/stop").status_code == 204
            release.set()
            assert _next_event(lines) == {"done": True}
        # 40 counted in and 40 counted out reach the cap of 80.
        refused = client.post(f"/threads/{thread_id}/messages", json={"text": "again"})
        assert refused.status_code == 403
        assert refused.json() == {"error": CAPPED}
    finally:
        release.set()
        _remove(email)


class _PromptModel(ScriptedModel):
    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.prompts: list[str] = []

    def stream(self, prompt, blocks, tools=()):
        self.prompts.append(prompt)
        return super().stream(prompt, blocks, tools)


def _put_profile(email: str, body: str) -> None:
    from app.knowledge_file import PROFILE, put_file

    with connect() as connection:
        put_file(connection, _account_id(email), PROFILE, body, owner=None)


def test_the_profile_is_in_the_system_prompt_of_every_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Profile")
    _remove(email)
    model = _PromptModel(
        script=(_tool("list_threads", {}), Reply("Hi.", 1, 1, 2)),
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _put_profile(email, "Answer briefly.")
        _use_model(monkeypatch, model)
        posted = client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        assert _events(posted.text)[-1] == {"done": True}
        assert len(model.prompts) == 2
        for prompt in model.prompts:
            assert MEMORY in prompt
            assert prompt.endswith("The person's profile:\nAnswer briefly.")
    finally:
        _remove(email)


def test_the_profile_is_in_the_prompt_of_a_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("ProfileRetry")
    _remove(email)
    failing = FakeModel(error=RuntimeError(CAUSE))
    retrying = FakeModel(reply=Reply("Fine.", 1, 1, 2))
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _put_profile(email, "Answer briefly.")
        _use_model(monkeypatch, failing)
        client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        _use_model(monkeypatch, retrying)
        retried = client.post(f"/threads/{thread_id}/retry")
        assert _events(retried.text)[-1] == {"done": True}
        assert retrying.seen[0][0].endswith("The person's profile:\nAnswer briefly.")
    finally:
        _remove(email)


def test_a_turn_without_a_profile_sends_no_profile_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("NoProfile")
    _remove(email)
    model = _PromptModel(
        script=(_tool("delete_profile", {}), Reply("Gone.", 1, 1, 2)),
        reply="Plain.",
    )
    after = _PromptModel(reply="Plain.")
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, after)
        client.post(f"/threads/{thread_id}/messages", json={"text": "first"})
        assert MEMORY in after.prompts[0]
        assert "The person's profile:" not in after.prompts[0]
        _put_profile(email, "Answer briefly.")
        _use_model(monkeypatch, model)
        client.post(f"/threads/{thread_id}/messages", json={"text": "forget me"})
        # The prompt is fixed for the whole turn, so the profile stays until the next turn.
        assert "The person's profile:" in model.prompts[0]
        last = _PromptModel(reply="Plain.")
        _use_model(monkeypatch, last)
        client.post(f"/threads/{thread_id}/messages", json={"text": "again"})
        assert "The person's profile:" not in last.prompts[0]
    finally:
        _remove(email)


OWN_HEADING = "Your own notes about the person:"


def _bot_notes(email: str) -> tuple[uuid.UUID, uuid.UUID]:
    """Folio (the default bot, which owns a thread made by the old route) and a second bot."""
    from app.bot import create_bot

    with connect() as connection:
        account_id = _account_id(email)
        return default_bot(connection, account_id)[0], create_bot(connection, account_id, "Ann")[0]


def _put(email: str, name: str, body: str, owner: uuid.UUID | None = None) -> None:
    from app.knowledge_file import put_file

    with connect() as connection:
        put_file(connection, _account_id(email), name, body, owner)


def _stored_notes(email: str) -> set[tuple[str, uuid.UUID | None, str]]:
    with connect() as connection:
        rows = connection.execute(
            "SELECT name, bot_id, body FROM knowledge_file WHERE account_id = %s",
            (_account_id(email),),
        ).fetchall()
    return {(row[0], row[1], row[2]) for row in rows}


def test_the_bots_own_profile_is_in_the_chat_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("OwnProfile")
    _remove(email)
    model = _PromptModel(reply="Hi.")
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        folio, ann = _bot_notes(email)
        _put_profile(email, "Answer briefly.")
        _put(email, "profile.md", "own-profile-fern", folio)
        _put(email, "profile.md", "ann-profile-moss", ann)
        _use_model(monkeypatch, model)
        client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        prompt = model.prompts[0]
        assert "The person's profile:\nAnswer briefly.\n" + OWN_HEADING + "\nown-profile-fern" in (
            prompt
        )
        assert "ann-profile-moss" not in prompt
    finally:
        _remove(email)


def test_delete_profile_in_chat_forgets_own_and_shared_notes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.ability import create_ability

    email = _email("ForgetBoth")
    _remove(email)
    model = _PromptModel(script=(_tool("delete_profile", {}), Reply("Gone.", 1, 1, 2)))
    last = _PromptModel(reply="Plain.")
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        folio, ann = _bot_notes(email)
        _put_profile(email, "Answer briefly.")
        _put(email, "profile.md", "own-profile-fern", folio)
        _put(email, "profile.md", "ann-profile-moss", ann)
        _put(email, "ann.md", "ann-note-rush", ann)
        _put(email, "notes.md", "shared-note-reed")
        _put(email, "folio.md", "folio-note-sedge", folio)
        with connect() as connection:
            create_ability(connection, _account_id(email), "Tone", "Be brief.", folio)
            create_ability(connection, _account_id(email), "Shared", "Be kind.", owner=None)
        _use_model(monkeypatch, model)
        client.post(f"/threads/{thread_id}/messages", json={"text": "forget me"})
        _use_model(monkeypatch, last)
        client.post(f"/threads/{thread_id}/messages", json={"text": "again"})
        assert "The person's profile:" not in last.prompts[0]
        assert OWN_HEADING not in last.prompts[0]
        # Only Ann's own notes stay, and every ability stays.
        assert _stored_notes(email) == {
            ("profile.md", ann, "ann-profile-moss"),
            ("ann.md", ann, "ann-note-rush"),
        }
        with connect() as connection:
            kept = connection.execute(
                "SELECT count(*) FROM ability WHERE account_id = %s", (_account_id(email),)
            ).fetchone()
        assert kept == (2,)
    finally:
        _remove(email)


class _DeletingThread(_PromptModel):
    """Deletes the turn's thread when the turn starts, before any tool call."""

    def __init__(self, thread: list[str], **kwargs) -> None:
        super().__init__(**kwargs)
        self.thread = thread

    def stream(self, prompt, blocks, tools=()):
        if not self.prompts:
            with connect() as other:
                other.execute("DELETE FROM thread WHERE id = %s", (self.thread[0],))
        return super().stream(prompt, blocks, tools)


def test_a_thread_deleted_mid_turn_does_not_turn_writes_shared(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("VanishedThread")
    _remove(email)
    thread: list[str] = []
    model = _DeletingThread(
        thread,
        script=(
            _tool("write_knowledge", {"name": "x.md", "body": "private"}, "c1"),
            Reply("Done.", 1, 1, 2),
        ),
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        thread.append(thread_id)
        folio, _ = _bot_notes(email)
        _put(email, "shared.md", "shared-note-reed")
        _use_model(monkeypatch, model)
        client.post(f"/threads/{thread_id}/messages", json={"text": "note this"})
        assert _stored_notes(email) == {
            ("shared.md", None, "shared-note-reed"),
            ("x.md", folio, "private"),
        }
    finally:
        _remove(email)


def test_a_thread_deleted_mid_turn_still_forgets_as_the_bot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("VanishedForget")
    _remove(email)
    thread: list[str] = []
    model = _DeletingThread(
        thread, script=(_tool("delete_profile", {}, "c1"), Reply("Done.", 1, 1, 2))
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        thread.append(thread_id)
        folio, ann = _bot_notes(email)
        _put(email, "shared.md", "shared-note-reed")
        _put(email, "folio.md", "folio-note-sedge", folio)
        _put(email, "ann.md", "ann-note-rush", ann)
        _use_model(monkeypatch, model)
        client.post(f"/threads/{thread_id}/messages", json={"text": "forget me"})
        # Folio's own note goes too, which a call with no bot would leave.
        assert _stored_notes(email) == {("ann.md", ann, "ann-note-rush")}
    finally:
        _remove(email)


def test_the_agent_stores_a_fact_and_a_later_thread_can_read_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Remember")
    _remove(email)
    storing = ScriptedModel(
        script=(
            _tool(
                "write_knowledge",
                {"name": "travel.md", "body": "Passport expires in May 2027."},
            ),
            Reply("Noted.", 1, 1, 2),
        )
    )
    reading = ScriptedModel(
        script=(
            _tool("search_knowledge", {"query": "passport"}, "c1"),
            _tool("read_knowledge", {"name": "travel.md"}, "c2"),
            Reply("May 2027.", 1, 1, 2),
        )
    )
    try:
        client, first = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, storing)
        posted = client.post(f"/threads/{first}/messages", json={"text": "passport ends May 2027"})
        assert _events(posted.text) == [
            {"tool": "write_knowledge"},
            {"text": "Noted."},
            {"done": True},
        ]
        # A bot is one conversation, so the later turn is in the same thread.
        _use_model(monkeypatch, reading)
        asked = client.post(f"/threads/{first}/messages", json={"text": "when does it end?"})
        assert _events(asked.text)[-1] == {"done": True}
        found = json.loads(reading.seen[1][0][-1].text)
        assert found["matches"][0]["name"] == "travel.md"
        opened = json.loads(reading.seen[2][0][-1].text)
        assert opened["body"] == "Passport expires in May 2027."
    finally:
        _remove(email)


def test_the_read_limit_resets_on_the_next_turn(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.knowledge_file import put_file

    email = _email("ReadLimit")
    _remove(email)
    first_turn = ScriptedModel(
        script=(
            *(_tool("read_knowledge", {"name": f"f{n}.md"}, f"c{n}") for n in range(6)),
            Reply("Done.", 1, 1, 2),
        )
    )
    second_turn = ScriptedModel(
        script=(_tool("read_knowledge", {"name": "f5.md"}), Reply("Done.", 1, 1, 2))
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        with connect() as connection:
            for number in range(6):
                put_file(
                    connection, _account_id(email), f"f{number}.md", f"text {number}", owner=None
                )
        _use_model(monkeypatch, first_turn)
        client.post(f"/threads/{thread_id}/messages", json={"text": "read all"})
        refused = json.loads(first_turn.seen[6][0][-1].text)
        assert refused["ok"] is False
        assert refused["code"] == "limit"
        _use_model(monkeypatch, second_turn)
        client.post(f"/threads/{thread_id}/messages", json={"text": "read one"})
        assert json.loads(second_turn.seen[1][0][-1].text)["ok"] is True
    finally:
        _remove(email)


def test_a_refused_memory_call_is_logged(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    email = _email("MemoryLog")
    _remove(email)
    model = ScriptedModel(
        script=(_tool("read_knowledge", {"name": "no.md"}), Reply("Sorry.", 1, 1, 2))
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, model)
        with caplog.at_level("WARNING", logger="folio.turn"):
            client.post(f"/threads/{thread_id}/messages", json={"text": "read it"})
        assert any(
            "read_knowledge" in record.getMessage() and "not_found" in record.getMessage()
            for record in caplog.records
        )
    finally:
        _remove(email)


def _prompt_time_line(prompt: str) -> str:
    lines = [line for line in prompt.split("\n") if line.startswith("The time now is ")]
    assert len(lines) == 1
    return lines[0]


def test_the_prompt_carries_the_time_in_the_zone_the_browser_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Tokyo")
    _remove(email)
    model = _PromptModel(reply="Fine.")
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, model)
        posted = client.post(
            f"/threads/{thread_id}/messages",
            json={"text": "hello", "time_zone": "Asia/Tokyo"},
        )
        assert _events(posted.text)[-1] == {"done": True}
        assert _prompt_time_line(model.prompts[0]) == (
            "The time now is 2026-11-14T18:30+09:00. The person's time zone is Asia/Tokyo."
        )
        # The line sits after the memory instruction.
        assert model.prompts[0].index(MEMORY) < model.prompts[0].index("The time now is ")
    finally:
        _remove(email)


@pytest.mark.parametrize("sent", ["Not/AZone", "", "../etc/passwd", 7, None, ["UTC"]])
def test_a_bad_zone_gives_utc_and_no_error(monkeypatch: pytest.MonkeyPatch, sent: object) -> None:
    email = _email("BadZone")
    _remove(email)
    model = _PromptModel(reply="Fine.")
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, model)
        posted = client.post(
            f"/threads/{thread_id}/messages", json={"text": "hello", "time_zone": sent}
        )
        assert posted.status_code == 200
        assert _events(posted.text)[-1] == {"done": True}
        assert _prompt_time_line(model.prompts[0]) == TIME_LINE
    finally:
        _remove(email)


def test_a_message_without_a_zone_uses_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("NoZone")
    _remove(email)
    model = _PromptModel(reply="Fine.")
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, model)
        client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        assert _prompt_time_line(model.prompts[0]) == TIME_LINE
    finally:
        _remove(email)


def test_a_retry_takes_the_zone_and_the_zone_is_not_stored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("RetryZone")
    _remove(email)
    failing = FakeModel(error=RuntimeError(CAUSE))
    retrying = _PromptModel(reply="Fine.")
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, failing)
        client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        _use_model(monkeypatch, retrying)
        retried = client.post(f"/threads/{thread_id}/retry", json={"time_zone": "Asia/Tokyo"})
        assert _events(retried.text)[-1] == {"done": True}
        assert "2026-11-14T18:30+09:00" in _prompt_time_line(retrying.prompts[0])
        with connect() as connection:
            stored = connection.execute(
                "SELECT count(*) FROM message WHERE thread_id = %s AND body LIKE %s",
                (thread_id, "%Asia/Tokyo%"),
            ).fetchone()
        assert stored == (0,)
    finally:
        _remove(email)


def test_the_prompt_time_moves_with_the_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("Clock")
    _remove(email)
    first = _PromptModel(reply="One.")
    second = _PromptModel(reply="Two.")
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, first)
        client.post(f"/threads/{thread_id}/messages", json={"text": "one"})
        monkeypatch.setattr("app.turn._now", lambda: NOW + timedelta(days=1, minutes=5))
        _use_model(monkeypatch, second)
        client.post(f"/threads/{thread_id}/messages", json={"text": "two"})
        assert "2026-11-14T09:30+00:00" in _prompt_time_line(first.prompts[0])
        assert "2026-11-15T09:35+00:00" in _prompt_time_line(second.prompts[0])
    finally:
        _remove(email)


def test_the_agent_creates_a_schedule_in_this_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("Schedule")
    _remove(email)
    when = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    model = ScriptedModel(
        script=(
            _tool(
                "write_schedule",
                {
                    "task": "Three things to focus on",
                    "when_text": "every weekday at 09:00, UTC",
                    "next_run_at": when,
                },
            ),
            Reply("Done.", 7, 2, 9),
        )
    )
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, model)
        posted = client.post(f"/threads/{thread_id}/messages", json={"text": "every weekday"})
        assert _events(posted.text)[-1] == {"done": True}
        with connect() as connection:
            rows = connection.execute(
                "SELECT thread_id::text, task, when_text FROM schedule WHERE account_id = %s",
                (_account_id(email),),
            ).fetchall()
        assert rows == [(thread_id, "Three things to focus on", "every weekday at 09:00, UTC")]
    finally:
        _remove(email)


def _make_dead_run(email: str, thread_id: str) -> None:
    from app import scheduled
    from app.run import create_run
    from app.schedule import create_schedule

    account_id = _account_id(email)
    with connect() as connection:
        made = create_schedule(
            connection,
            account_id,
            uuid.UUID(thread_id),
            "task",
            "daily",
            datetime.now(UTC) + timedelta(hours=1),
            bot_id=default_bot(connection, account_id)[0],
        )
        assert made is not None
        run = create_run(
            connection,
            account_id,
            uuid.UUID(thread_id),
            made[0],
            "schedule",
            "task",
            bot_id=bot_for_thread(connection, account_id, uuid.UUID(thread_id))[0],
        )
    assert run is not None
    outcomes = [
        scheduled.execute(run[0], FakeModel(error=RuntimeError(CAUSE)))
        for _ in range(scheduled.MAX_ATTEMPTS)
    ]
    assert outcomes[-1] == "dead"


def _make_no_next_time_line(email: str, thread_id: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from app import scheduled
    from app.schedule import create_schedule

    monkeypatch.setattr("app.scheduled.enqueue", lambda run_id: None)
    account_id = _account_id(email)
    with connect() as connection:
        made = create_schedule(
            connection,
            account_id,
            uuid.UUID(thread_id),
            "task",
            "daily",
            datetime.now(UTC) + timedelta(hours=1),
            bot_id=default_bot(connection, account_id)[0],
        )
        assert made is not None
        # A schedule fires into its bot's current thread, so this thread is made that one.
        connection.execute(
            "UPDATE bot SET current_thread_id = %s WHERE id = %s", (thread_id, made[8])
        )
        connection.execute(
            "UPDATE schedule SET next_run_at = now() - interval '1 minute' WHERE id = %s",
            (made[0],),
        )
    scheduled.tick(FakeModel(complete_error=RuntimeError(CAUSE)))


@pytest.mark.parametrize("line", ["dead", "no_next_time"])
def test_a_schedule_line_does_not_offer_a_retry(monkeypatch: pytest.MonkeyPatch, line: str) -> None:
    from app.scheduled import FAILED_LINE, NO_NEXT_LINE

    email = _email("LineRetry")
    _remove(email)
    after = FakeModel(reply=Reply("never", 1, 1, 2))
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        if line == "dead":
            _make_dead_run(email, thread_id)
        else:
            _make_no_next_time_line(email, thread_id, monkeypatch)
        loaded = client.get(f"/threads/{thread_id}").json()["messages"]
        assert [m["body"] for m in loaded] == [FAILED_LINE if line == "dead" else NO_NEXT_LINE]
        assert loaded[0]["kind"] == "result"
        _use_model(monkeypatch, after)
        again = client.post(f"/threads/{thread_id}/retry")
        assert again.status_code == 400
        assert again.json() == {"error": NO_FAILURE}
        assert after.calls == 0 and after.completed == 0
    finally:
        _remove(email)


def test_a_real_failed_reply_still_retries_after_a_schedule_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("LineThenRetry")
    _remove(email)
    failing = FakeModel(error=RuntimeError(CAUSE))
    retrying = FakeModel(reply=Reply("Fine.", 1, 1, 2))
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        _use_model(monkeypatch, failing)
        client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        _make_dead_run(email, thread_id)
        _use_model(monkeypatch, retrying)
        retried = client.post(f"/threads/{thread_id}/retry")
        assert retried.status_code == 200
        assert _events(retried.text)[-1] == {"done": True}
        assert retrying.calls == 1
    finally:
        _remove(email)


def _latest_of(client: TestClient, thread_id: str) -> object:
    listed = client.get("/threads")
    assert listed.status_code == 200
    items = [item for item in listed.json() if item["id"] == thread_id]
    assert len(items) == 1
    assert set(items[0]) == {
        "id",
        "name",
        "created_at",
        "working",
        "working_since",
        "working_kind",
        "latest_message_at",
        "bot_id",
    }
    return items[0]["latest_message_at"]


def test_the_thread_list_says_when_a_thread_last_received_a_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.run import create_run
    from app.schedule import create_schedule
    from app.scheduled import execute

    email = _email("Latest")
    _remove(email)
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        assert _latest_of(client, thread_id) is None

        _use_model(monkeypatch, FakeModel(reply=Reply("Hi.", 1, 1, 2)))
        client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        with connect() as connection:
            newest = connection.execute(
                "SELECT max(created_at) FROM message WHERE thread_id = %s", (thread_id,)
            ).fetchone()
        assert newest is not None
        first = _latest_of(client, thread_id)
        assert first == newest[0].isoformat()

        account_id = _account_id(email)
        with connect() as connection:
            made = create_schedule(
                connection,
                account_id,
                uuid.UUID(thread_id),
                "task",
                "daily",
                datetime.now(UTC) + timedelta(hours=1),
                bot_id=default_bot(connection, account_id)[0],
            )
            assert made is not None
            run = create_run(
                connection,
                account_id,
                uuid.UUID(thread_id),
                made[0],
                "schedule",
                "task",
                bot_id=bot_for_thread(connection, account_id, uuid.UUID(thread_id))[0],
            )
        assert run is not None
        assert execute(run[0], ScriptedModel(reply="Result.")) == "ready"
        second = _latest_of(client, thread_id)
        assert isinstance(first, str) and isinstance(second, str)
        assert datetime.fromisoformat(second) > datetime.fromisoformat(first)
        # The other routes keep their shape.
        assert set(client.get(f"/threads/{thread_id}").json()) == {
            "id",
            "name",
            "created_at",
            "bot_id",
            "messages",
        }
    finally:
        _remove(email)


def test_the_latest_message_time_never_shows_another_accounts_threads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mine = _email("LatestMine")
    theirs = _email("LatestTheirs")
    _remove(mine)
    _remove(theirs)
    try:
        client, my_thread = _open_thread(monkeypatch, mine)
        other, their_thread = _open_thread(monkeypatch, theirs)
        _use_model(monkeypatch, FakeModel(reply=Reply("Hi.", 1, 1, 2)))
        other.post(f"/threads/{their_thread}/messages", json={"text": "hello"})
        ids = {item["id"] for item in client.get("/threads").json()}
        assert ids == {my_thread} == {_folio_id(mine)}
        assert their_thread != my_thread
        assert _latest_of(client, my_thread) is None
    finally:
        _remove(mine)
        _remove(theirs)


def test_the_agent_list_threads_result_is_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.operations import Context, call

    email = _email("AgentList")
    _remove(email)
    try:
        _, folio = _open_thread(monkeypatch, email)
        thread_id = _extra_thread(email)
        with connect() as connection:
            result = call(
                connection,
                _account_id(email),
                Context(None, bot_id=default_bot(connection, _account_id(email))[0]),
                "list_threads",
                {},
            )
        assert result["ok"] is True
        made = result["threads"]
        assert [set(item) for item in made] == [{"id", "name", "created_at"}] * 2
        assert sorted(item["id"] for item in made) == sorted([thread_id, folio])
    finally:
        _remove(email)


def test_a_new_thread_gets_a_title_after_its_first_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("Title")
    _remove(email)
    try:
        client, thread_id = _open_thread(monkeypatch, email)
        # A bot's thread is named after the bot; a thread still named "New thread" gets a title.
        with connect() as connection:
            connection.execute("UPDATE thread SET name = 'New thread' WHERE id = %s", (thread_id,))
        monkeypatch.setattr("app.turn.name_thread", real_name_thread)
        _use_model(
            monkeypatch, FakeModel(reply=Reply("Heat pumps", 1, 1, 2), chunks=("Heat pumps",))
        )
        posted = client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
        assert posted.status_code == 200
        deadline = time.monotonic() + 5
        name = "New thread"
        while name == "New thread" and time.monotonic() < deadline:
            name = client.get(f"/threads/{thread_id}").json()["name"]
            time.sleep(0.05)
        assert name == "Heat pumps"
    finally:
        _remove(email)


def test_a_bad_model_config_is_logged_and_chat_reports_down(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from app.model import ModelError

    email = _email("BadConfig")
    _remove(email)
    cause = "the light tier uses anthropic, but its API key is not set"

    def broken() -> None:
        raise ModelError(cause)

    try:
        client, thread_id = _open_thread(monkeypatch, email)
        monkeypatch.setattr("app.main.open_model", broken)
        with caplog.at_level("ERROR", logger="folio.api"):
            posted = client.post(f"/threads/{thread_id}/messages", json={"text": "hello"})
            retried = client.post(f"/threads/{thread_id}/retry")
        assert posted.status_code == 503
        assert posted.json() == {"status": "down"}
        assert retried.status_code == 503
        assert retried.json() == {"status": "down"}
        logged = [record.getMessage() for record in caplog.records if record.name == "folio.api"]
        assert sum(cause in line for line in logged) == 2
    finally:
        _remove(email)


OLDER = "This is an older conversation. Continue in the bot's current conversation."
CURRENT_KEPT = "A bot's current conversation cannot be deleted. Delete the bot instead."


def _older_threads(email: str) -> tuple[str, str, str]:
    """Folio's current thread and two older threads of Folio."""
    from app.thread import create_thread

    account_id = _account_id(email)
    with connect() as connection:
        folio = default_bot(connection, account_id)
        second = create_thread(
            connection, account_id, "Old trip", bot_id=default_bot(connection, account_id)[0]
        )
        older = create_thread(connection, account_id, "Older Folio", folio[0])
    return str(folio[6]), str(second[0]), str(older[0])


def test_a_message_to_an_older_conversation_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.turn import run_turn

    email = _email("Older")
    _remove(email)
    model = FakeModel(reply=Reply("fresh", 1, 1, 2))
    try:
        client = _sign_in(monkeypatch, email)
        current, second, older = _older_threads(email)
        account_id = _account_id(email)
        with connect() as connection:
            for thread_id in (second, older):
                insert_message(
                    connection, account_id, uuid.UUID(thread_id), "assistant", "failure", FAILED
                )
        before = {thread_id: _stored_messages(thread_id) for thread_id in (second, older)}
        _use_model(monkeypatch, model)
        for thread_id in (second, older):
            posted = client.post(f"/threads/{thread_id}/messages", json={"text": "older-text"})
            retried = client.post(f"/threads/{thread_id}/retry")
            assert posted.status_code == 409
            assert posted.json() == {"error": OLDER}
            assert retried.status_code == 409
            assert retried.json() == {"error": OLDER}
        session = client.cookies.get("session")
        assert session is not None
        with connect() as connection:
            direct = run_turn(
                connection, uuid.UUID(session), account_id, uuid.UUID(older), "hi", model
            )
        assert direct == OLDER
        assert {thread_id: _stored_messages(thread_id) for thread_id in (second, older)} == before
        assert model.calls == 0
        assert model.completed == 0
        assert _usage_count(email) == 0
        # The bot's current conversation still takes a message.
        posted = client.post(f"/threads/{current}/messages", json={"text": "hello"})
        assert posted.status_code == 200
        assert _stored_messages(current) == [
            ("person", "chat", "hello"),
            ("assistant", "chat", "fresh"),
        ]
    finally:
        _remove(email)


def test_the_current_thread_cannot_be_deleted_but_an_older_one_can(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.operations import Context, call

    email = _email("KeepCurrent")
    _remove(email)
    try:
        client = _sign_in(monkeypatch, email)
        current, second, older = _older_threads(email)
        refused = client.delete(f"/threads/{current}")
        assert refused.status_code == 409
        assert refused.json() == {"error": CURRENT_KEPT}
        account_id = _account_id(email)
        with connect() as connection:
            by_tool = call(
                connection,
                account_id,
                Context(uuid.UUID(current), bot_id=default_bot(connection, account_id)[0]),
                "delete_thread",
                {},
            )
            by_id = call(
                connection,
                account_id,
                Context(None, bot_id=default_bot(connection, account_id)[0]),
                "delete_thread",
                {"thread_id": current},
            )
        assert by_tool == {"ok": False, "code": "current", "error": CURRENT_KEPT}
        assert by_id == {"ok": False, "code": "current", "error": CURRENT_KEPT}
        assert _thread_ids(email) == {uuid.UUID(current), uuid.UUID(second), uuid.UUID(older)}
        deleted = client.delete(f"/threads/{second}")
        assert deleted.status_code == 204
        with connect() as connection:
            gone = call(
                connection,
                account_id,
                Context(uuid.UUID(current), bot_id=default_bot(connection, account_id)[0]),
                "delete_thread",
                {"thread_id": older},
            )
        assert gone == {"ok": True, "thread_id": older}
        assert _thread_ids(email) == {uuid.UUID(current)}
        assert _folio_id(email) == current
    finally:
        _remove(email)


def test_post_threads_is_gone(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("NoPost")
    _remove(email)
    try:
        client = _sign_in(monkeypatch, email)
        before = _thread_ids(email)
        current = _folio_id(email)
        created = client.post("/threads")
        named = client.post("/threads", json={"name": "Trip"})
        renamed = client.patch(f"/threads/{current}", json={"name": "Trip"})
        assert created.status_code == 405
        assert named.status_code == 405
        assert renamed.status_code == 405
        assert _thread_ids(email) == before == {uuid.UUID(current)}
        assert _thread_name(client, current) == "Folio"
    finally:
        _remove(email)


def test_the_thread_list_says_each_threads_bot(monkeypatch: pytest.MonkeyPatch) -> None:
    email = _email("ThreadBot")
    _remove(email)
    try:
        client = _sign_in(monkeypatch, email)
        current, second, older = _older_threads(email)
        made = client.post("/bots", json={"name": "Ann", "job": ""})
        assert made.status_code == 200
        ann = made.json()
        folio = client.get("/bots").json()[0]["id"]
        listed = {item["id"]: item["bot_id"] for item in client.get("/threads").json()}
        assert listed == {
            current: folio,
            second: folio,
            older: folio,
            ann["current_thread_id"]: ann["id"],
        }
    finally:
        _remove(email)


def test_the_thread_route_answers_the_true_kinds_of_inline_lines(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _email("TrueKinds")
    _remove(email)
    try:
        client = _sign_in(monkeypatch, email)
        current = _folio_id(email)
        account_id = _account_id(email)
        with connect() as connection:
            for role, kind, body, peer in (
                ("person", "handoff_in", "From Ann.", "Ann"),
                ("assistant", "handoff_out", "To Ann.", "Ann"),
                ("assistant", "heartbeat", "Woke to check the inbox.", None),
                ("person", "chat", "hello", None),
            ):
                connection.execute(
                    """
                    INSERT INTO message (account_id, thread_id, role, kind, body, peer_name)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (account_id, current, role, kind, body, peer),
                )
        loaded = client.get(f"/threads/{current}")
        assert loaded.status_code == 200
        shown = [
            (item["role"], item["kind"], item["body"], item["peer_name"])
            for item in loaded.json()["messages"]
        ]
        assert sorted(shown) == sorted(
            [
                ("person", "handoff_in", "From Ann.", "Ann"),
                ("assistant", "handoff_out", "To Ann.", "Ann"),
                ("assistant", "heartbeat", "Woke to check the inbox.", None),
                ("person", "chat", "hello", None),
            ]
        )
    finally:
        _remove(email)
