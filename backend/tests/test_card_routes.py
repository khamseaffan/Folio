import json
import threading
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from app import card_store
from app.bot import default_bot
from app.db import connect
from app.main import app
from app.message import insert_message, list_messages
from app.model import FakeModel
from app.plan_card import initial_values, parse_card, render_answer
from app.sign_in_proof import VerifiedSignIn
from app.thread import create_thread
from fastapi.testclient import TestClient

GOOD = json.loads(
    (Path(__file__).resolve().parents[2] / "frontend/lib/a2ui/fixtures/good-plan.json").read_text()
)
CARD = parse_card(GOOD)
VALUES = {**initial_values(CARD), "depth": ["deep"], "q2inc": False, "notes": "Add the UK"}


@pytest.fixture(autouse=True)
def _no_titles(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.turn.name_thread", lambda *args, **kwargs: None)


def _sign_in(monkeypatch: pytest.MonkeyPatch, email: str) -> TestClient:
    uid = str(uuid.uuid4())

    def verify(id_token: str) -> VerifiedSignIn:
        return VerifiedSignIn(firebase_uid=uid, email=email)

    monkeypatch.setattr("app.main.verify_allowed_sign_in", verify)
    client = TestClient(app)
    assert client.post("/sign-in", json={"id_token": "token"}).status_code == 200
    return client


def _account(email: str) -> uuid.UUID:
    with connect() as connection:
        row = connection.execute("SELECT id FROM account WHERE email = %s", (email,)).fetchone()
    assert row is not None
    return row[0]


def _drop(email: str) -> None:
    with connect() as connection:
        connection.execute(
            "DELETE FROM session WHERE account_id IN (SELECT id FROM account WHERE email = %s)",
            (email,),
        )
        connection.execute("DELETE FROM account WHERE email = %s", (email,))
        connection.execute("DELETE FROM usage WHERE email = %s", (email,))
        connection.execute("DELETE FROM email_limit WHERE email = %s", (email,))


class Who:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.email = f"cardroute-{uuid.uuid4().hex}@example.com"
        self.client = _sign_in(monkeypatch, self.email)
        self.account_id = _account(self.email)
        with connect() as connection:
            bot = default_bot(connection, self.account_id)
            self.thread_id: uuid.UUID = bot[6]

    def card(self, thread_id: uuid.UUID | None = None) -> uuid.UUID:
        with connect() as connection:
            stored = card_store.insert_card(
                connection, self.account_id, thread_id or self.thread_id, "Plan text", GOOD
            )
        assert stored is not None
        return stored[0]

    def answer(self, message_id: uuid.UUID, values: object = VALUES, thread_id=None):
        return self.client.post(
            f"/threads/{thread_id or self.thread_id}/cards/{message_id}/answer",
            json={"values": values},
        )

    def messages(self, thread_id: uuid.UUID | None = None) -> list[dict]:
        found = self.client.get(f"/threads/{thread_id or self.thread_id}")
        assert found.status_code == 200
        return found.json()["messages"]


@pytest.fixture
def who(monkeypatch: pytest.MonkeyPatch) -> Iterator[Who]:
    made = Who(monkeypatch)
    yield made
    _drop(made.email)


@pytest.fixture
def other(monkeypatch: pytest.MonkeyPatch) -> Iterator[Who]:
    made = Who(monkeypatch)
    yield made
    _drop(made.email)


def _model(monkeypatch: pytest.MonkeyPatch, reply: str = "Started.") -> FakeModel:
    model = FakeModel(reply=reply)
    monkeypatch.setattr("app.main.open_model", lambda: model)
    return model


def test_a_card_message_carries_its_card_and_no_other_message_does(who):
    who.card()
    with connect() as connection:
        insert_message(connection, who.account_id, who.thread_id, "person", "chat", "later words")
    lines = who.messages()
    card_line = next(line for line in lines if line["kind"] == "plan_card")
    assert card_line["body"] == "Plan text"
    assert card_line["card"] == {"payload": GOOD, "state": "stale", "values": None}
    for line in lines:
        if line["kind"] != "plan_card":
            assert set(line) == {"id", "role", "kind", "body", "created_at", "peer_name"}


def test_an_open_card_is_open_in_the_view(who):
    who.card()
    line = who.messages()[0]
    assert line["card"]["state"] == "open" and line["card"]["values"] is None


def test_confirming_runs_a_turn_with_the_confirmed_plan_as_a_person_message(who, monkeypatch):
    model = _model(monkeypatch)
    card_id = who.card()

    response = who.answer(card_id)

    assert response.status_code == 200
    assert '"done": true' in response.text.replace('"done":true', '"done": true')
    lines = who.messages()
    person = [line for line in lines if line["role"] == "person"]
    assert len(person) == 1
    assert person[0]["body"] == render_answer(CARD, VALUES)
    assert "Add the UK" in person[0]["body"] and "Include question 2: no" in person[0]["body"]
    card_line = next(line for line in lines if line["kind"] == "plan_card")
    assert card_line["card"]["state"] == "answered"
    assert card_line["card"]["values"] == VALUES
    # The model saw the plan text and then the confirmed answer as ordinary lines.
    blocks = model.seen[0][0]
    assert blocks[0].role == "assistant" and blocks[0].text == "Plan text"
    assert blocks[-1].role == "person" and blocks[-1].text == render_answer(CARD, VALUES)


def test_a_second_submit_is_refused_and_starts_no_turn(who, monkeypatch):
    model = _model(monkeypatch)
    card_id = who.card()
    assert who.answer(card_id).status_code == 200
    calls = len(model.seen)

    again = who.answer(card_id)

    assert again.status_code == 409
    assert len(model.seen) == calls
    assert len([m for m in who.messages() if m["role"] == "person"]) == 1


def test_two_answers_at_once_start_exactly_one_turn(who, monkeypatch):
    model = _model(monkeypatch)
    card_id = who.card()
    codes: list[int] = []
    gate = threading.Barrier(2)

    def send() -> None:
        gate.wait()
        codes.append(who.answer(card_id).status_code)

    threads = [threading.Thread(target=send) for _ in range(2)]
    for item in threads:
        item.start()
    for item in threads:
        item.join()

    assert sorted(codes) == [200, 409]
    assert len([m for m in who.messages() if m["role"] == "person"]) == 1
    assert len(model.seen) >= 1


def test_a_stale_card_cannot_be_answered(who, monkeypatch):
    model = _model(monkeypatch)
    card_id = who.card()
    with connect() as connection:
        insert_message(connection, who.account_id, who.thread_id, "person", "chat", "No wait")

    assert who.answer(card_id).status_code == 409
    assert model.seen == []


def test_another_accounts_card_is_a_404(who, other, monkeypatch):
    model = _model(monkeypatch)
    card_id = who.card()

    # Through the other account's own thread, and through the owner's thread id.
    assert other.answer(card_id).status_code == 404
    assert other.answer(card_id, thread_id=who.thread_id).status_code == 404
    assert other.client.get(f"/threads/{who.thread_id}").status_code == 404
    assert model.seen == []
    assert who.messages()[0]["card"]["state"] == "open"


def test_an_unknown_card_or_a_bad_id_is_a_404(who, monkeypatch):
    _model(monkeypatch)
    assert who.answer(uuid.uuid4()).status_code == 404
    response = who.client.post(
        f"/threads/{who.thread_id}/cards/not-an-id/answer", json={"values": VALUES}
    )
    assert response.status_code == 404


@pytest.mark.parametrize(
    "values",
    [
        {**VALUES, "depth": ["bogus"]},
        {**VALUES, "extra": "x"},
        {k: v for k, v in VALUES.items() if k != "notes"},
        {**VALUES, "q1": "<b>x</b>"},
        "text",
        None,
    ],
)
def test_bad_values_are_refused_and_the_card_stays_open(who, monkeypatch, values):
    model = _model(monkeypatch)
    card_id = who.card()

    assert who.answer(card_id, values).status_code == 400
    assert model.seen == []
    assert who.messages()[0]["card"]["state"] == "open"


def test_a_turn_that_cannot_start_leaves_the_card_open(who, monkeypatch):
    model = _model(monkeypatch)
    # A thread that is not the bot's current conversation takes no message.
    with connect() as connection:
        old = create_thread(
            connection, who.account_id, name=None, bot_id=default_bot(connection, who.account_id)[0]
        )[0]
    card_id = who.card(old)

    assert who.answer(card_id, thread_id=old).status_code == 409
    assert model.seen == []
    assert who.messages(old)[0]["card"]["state"] == "open"
    with connect() as connection:
        assert len(list_messages(connection, who.account_id, old)) == 1


def test_a_capped_account_leaves_the_card_open(who, monkeypatch):
    model = _model(monkeypatch)
    card_id = who.card()
    with connect() as connection:
        connection.execute("UPDATE email_limit SET token_cap = 0 WHERE email = %s", (who.email,))

    assert who.answer(card_id).status_code == 403
    assert model.seen == []
    assert who.messages()[0]["card"]["state"] == "open"


def test_a_signed_out_request_is_refused(who):
    card_id = who.card()
    response = TestClient(app).post(
        f"/threads/{who.thread_id}/cards/{card_id}/answer", json={"values": VALUES}
    )
    assert response.status_code == 401
