import uuid
from collections.abc import Iterator

import pytest
from app import bot
from app import run as run_table
from app.db import connect
from app.main import app
from app.session import apply as apply_session
from app.sign_in_proof import VerifiedSignIn
from fastapi.testclient import TestClient

SHAPE = {"id", "name", "job", "heartbeat_every_minutes", "current_thread_id", "working"}


def _remove(email: str) -> None:
    stored = email.lower()
    with connect() as connection:
        apply_session(connection)
        connection.execute("DELETE FROM usage WHERE email = %s", (stored,))
        connection.execute(
            "DELETE FROM session WHERE account_id IN (SELECT id FROM account WHERE email = %s)",
            (stored,),
        )
        connection.execute("DELETE FROM account WHERE email = %s", (stored,))
        connection.execute("DELETE FROM email_limit WHERE email = %s", (stored,))


def _sign_in(monkeypatch: pytest.MonkeyPatch, email: str) -> TestClient:
    uid = str(uuid.uuid4())

    def verify(id_token: str) -> VerifiedSignIn:
        return VerifiedSignIn(firebase_uid=uid, email=email)

    monkeypatch.setattr("app.main.verify_allowed_sign_in", verify)
    client = TestClient(app)
    assert client.post("/sign-in", json={"id_token": "token"}).status_code == 200
    return client


def _account_id(email: str) -> uuid.UUID:
    with connect() as connection:
        row = connection.execute(
            "SELECT id FROM account WHERE email = %s", (email.lower(),)
        ).fetchone()
    assert row is not None
    return row[0]


@pytest.fixture
def email() -> Iterator[str]:
    made = f"botroutes.{uuid.uuid4()}@Example.com"
    yield made
    _remove(made)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, email: str) -> TestClient:
    return _sign_in(monkeypatch, email)


def test_bots_route_lists_folio_first(client, email):
    first = client.get("/bots")
    assert first.status_code == 200
    listed = first.json()
    assert len(listed) == 1
    assert set(listed[0]) == SHAPE
    assert listed[0]["name"] == "Folio"
    assert listed[0]["job"] == ""
    assert listed[0]["heartbeat_every_minutes"] is None
    assert listed[0]["working"] is False
    assert listed[0]["current_thread_id"] is not None
    client.post("/bots", json={"name": "Scout", "job": "Find things"})
    names = [item["name"] for item in client.get("/bots").json()]
    assert names == ["Folio", "Scout"]


def test_bots_route_repairs_a_missing_current_thread_and_commits_it(client, email):
    account = _account_id(email)
    with connect() as connection:
        folio = bot.default_bot(connection, account)
        connection.execute("DELETE FROM thread WHERE id = %s", (folio[6],))
    listed = client.get("/bots").json()
    assert listed[0]["current_thread_id"] is not None
    assert listed[0]["current_thread_id"] != str(folio[6])
    with connect() as connection:
        assert str(bot.default_bot(connection, account)[6]) == listed[0]["current_thread_id"]


def test_a_normal_poll_reads_the_bots_without_a_row_lock(client, email, monkeypatch):
    client.post("/bots", json={"name": "Scout", "job": "Find things"})

    def locked(*args, **kwargs):
        raise AssertionError("the poll took the repair path, which locks rows")

    # Both repair steps take a FOR UPDATE lock (the account row, then the bot row).
    monkeypatch.setattr("app.main.ensure_default_bot", locked)
    monkeypatch.setattr("app.bot._with_current_thread", locked)
    monkeypatch.setattr("app.main.bot_current_thread", locked)

    answered = client.get("/bots")

    assert answered.status_code == 200
    assert [item["name"] for item in answered.json()] == ["Folio", "Scout"]
    assert all(item["current_thread_id"] is not None for item in answered.json())


def test_bots_route_makes_folio_for_an_account_with_no_bot(client, email):
    account = _account_id(email)
    with connect() as connection:
        connection.execute("DELETE FROM bot WHERE account_id = %s", (account,))

    listed = client.get("/bots").json()

    assert [item["name"] for item in listed] == ["Folio"]
    assert listed[0]["current_thread_id"] is not None
    with connect() as connection:
        stored = connection.execute(
            "SELECT name, current_thread_id FROM bot WHERE account_id = %s", (account,)
        ).fetchall()
    assert [(row[0], str(row[1])) for row in stored] == [("Folio", listed[0]["current_thread_id"])]


def test_a_route_without_a_bot_repairs_an_account_with_no_bot(client, email):
    account = _account_id(email)
    with connect() as connection:
        connection.execute("DELETE FROM bot WHERE account_id = %s", (account,))

    knowledge = client.get("/knowledge")

    assert knowledge.status_code == 200
    assert knowledge.json() == []
    with connect() as connection:
        names = [row[2] for row in bot.list_bots(connection, account)]
    assert names == ["Folio"]


def test_deleting_a_legacy_thread_repairs_an_account_with_no_bot(client, email):
    from app import thread

    account = _account_id(email)
    with connect() as connection:
        connection.execute("DELETE FROM bot WHERE account_id = %s", (account,))
        legacy = thread.create_thread(connection, account, "Old", None)

    deleted = client.delete(f"/threads/{legacy[0]}")

    assert deleted.status_code == 204
    with connect() as connection:
        assert thread.get_thread(connection, account, legacy[0]) is None
        names = [row[2] for row in bot.list_bots(connection, account)]
    assert names == ["Folio"]


def test_bots_route_needs_a_session(monkeypatch):
    anonymous = TestClient(app)
    assert anonymous.get("/bots").status_code == 401
    assert anonymous.post("/bots", json={"name": "x", "job": ""}).status_code == 401
    assert anonymous.patch(f"/bots/{uuid.uuid4()}", json={"name": "x"}).status_code == 401
    assert anonymous.delete(f"/bots/{uuid.uuid4()}").status_code == 401


def test_create_bot_route(client, email):
    made = client.post("/bots", json={"name": " Scout ", "job": "Find things"})
    assert made.status_code == 200
    body = made.json()
    assert set(body) == SHAPE
    assert body["name"] == "Scout"
    assert body["job"] == "Find things"
    assert body["current_thread_id"] is not None
    assert body["working"] is False
    with connect() as connection:
        found = bot.get_bot_by_name(connection, _account_id(email), "scout")
    assert found is not None
    assert str(found[0]) == body["id"]


def test_create_bot_route_refusals(client):
    cases = [
        ({"name": "", "job": ""}, 400),
        ({"name": "x" * 41, "job": ""}, 400),
        ({"name": "ok", "job": 5}, 400),
        ({"name": "ok", "extra": 1}, 400),
        ({"job": "no name"}, 400),
        ({"name": "folio", "job": ""}, 409),
    ]
    for body, status in cases:
        refused = client.post("/bots", json=body)
        assert refused.status_code == status, body
        assert isinstance(refused.json()["error"], str)
    assert client.post("/bots", content=b"not json").status_code == 400
    assert [item["name"] for item in client.get("/bots").json()] == ["Folio"]


def test_create_bot_route_stops_at_the_limit(client):
    for number in range(bot.MAX_BOTS - 1):
        assert client.post("/bots", json={"name": f"bot {number}", "job": ""}).status_code == 200
    refused = client.post("/bots", json={"name": "one too many", "job": ""})
    assert refused.status_code == 409
    assert "20" in refused.json()["error"]
    assert len(client.get("/bots").json()) == bot.MAX_BOTS


def test_patch_bot_route_renames_sets_the_job_and_the_heartbeat(client):
    made = client.post("/bots", json={"name": "Scout", "job": ""}).json()
    patched = client.patch(
        f"/bots/{made['id']}",
        json={"name": "Ranger", "job": "Watch prices", "heartbeat_every_minutes": 60},
    )
    assert patched.status_code == 200
    body = patched.json()
    assert set(body) == SHAPE
    assert (body["name"], body["job"], body["heartbeat_every_minutes"]) == (
        "Ranger",
        "Watch prices",
        60,
    )
    only_job = client.patch(f"/bots/{made['id']}", json={"job": "Other"}).json()
    assert (only_job["name"], only_job["job"], only_job["heartbeat_every_minutes"]) == (
        "Ranger",
        "Other",
        60,
    )
    off = client.patch(f"/bots/{made['id']}", json={"heartbeat_every_minutes": None})
    assert off.status_code == 200
    assert off.json()["heartbeat_every_minutes"] is None


def test_patch_bot_route_refusals_change_nothing(client):
    made = client.post("/bots", json={"name": "Scout", "job": "keep"}).json()
    url = f"/bots/{made['id']}"
    assert client.patch(url, json={"name": "folio"}).status_code == 409
    assert client.patch(url, json={"name": ""}).status_code == 400
    assert client.patch(url, json={}).status_code == 400
    assert client.patch(url, json={"nope": 1}).status_code == 400
    assert client.patch(url, json={"job": 7}).status_code == 400
    assert client.patch(url, content=b"[]").status_code == 400
    # A rename that is refused must not apply the job given with it.
    assert client.patch(url, json={"name": "folio", "job": "lost"}).status_code == 409
    after = [item for item in client.get("/bots").json() if item["id"] == made["id"]][0]
    assert (after["name"], after["job"]) == ("Scout", "keep")


def test_heartbeat_value_outside_the_choices_is_refused(client):
    made = client.post("/bots", json={"name": "Scout", "job": ""}).json()
    url = f"/bots/{made['id']}"
    for bad in (45, 0, -30, 1441, "60", True, 60.5):
        refused = client.patch(url, json={"heartbeat_every_minutes": bad})
        assert refused.status_code == 400, bad
        assert "minutes" in refused.json()["error"]
    for good in (30, 60, 180, 360, 720, 1440):
        assert client.patch(url, json={"heartbeat_every_minutes": good}).status_code == 200
    # The job given with a bad heartbeat is not applied.
    assert client.patch(url, json={"job": "lost", "heartbeat_every_minutes": 45}).status_code == 400
    after = [item for item in client.get("/bots").json() if item["id"] == made["id"]][0]
    assert after["job"] == ""
    assert after["heartbeat_every_minutes"] == 1440


def test_delete_bot_route(client, email):
    made = client.post("/bots", json={"name": "Scout", "job": ""}).json()
    thread_id = made["current_thread_id"]
    gone = client.delete(f"/bots/{made['id']}")
    assert gone.status_code == 204
    assert gone.content == b""
    assert [item["name"] for item in client.get("/bots").json()] == ["Folio"]
    assert client.get(f"/threads/{thread_id}").status_code == 404
    assert client.delete(f"/bots/{made['id']}").status_code == 404


def test_deleting_the_last_bot_is_refused(client):
    folio = client.get("/bots").json()[0]
    refused = client.delete(f"/bots/{folio['id']}")
    assert refused.status_code == 409
    assert "last" in refused.json()["error"]
    assert [item["id"] for item in client.get("/bots").json()] == [folio["id"]]


def test_a_working_bot_shows_working_and_deleting_it_cancels_the_run(client, email):
    account = _account_id(email)
    made = client.post("/bots", json={"name": "Scout", "job": ""}).json()
    with connect() as connection:
        queued = run_table.create_run(
            connection, account, uuid.UUID(made["current_thread_id"]), None, "research", "q",
            None, uuid.UUID(made["id"]),
        )  # fmt: skip
        assert queued is not None
        run_table.start_attempt(connection, queued[0])
    working = {item["name"]: item["working"] for item in client.get("/bots").json()}
    assert working == {"Folio": False, "Scout": True}
    assert client.delete(f"/bots/{made['id']}").status_code == 204
    with connect() as connection:
        rows = connection.execute(
            "SELECT status FROM run WHERE account_id = %s", (account,)
        ).fetchall()
    assert rows == [("cancelled",)]


def test_a_queued_run_of_an_untagged_thread_counts_as_its_bots_work(client, email):
    account = _account_id(email)
    made = client.post("/bots", json={"name": "Scout", "job": ""}).json()
    with connect() as connection:
        run_table.create_run(
            connection, account, uuid.UUID(made["current_thread_id"]), None, "research", "q"
        )
    working = {item["name"]: item["working"] for item in client.get("/bots").json()}
    assert working == {"Folio": False, "Scout": True}


def test_another_accounts_bot_is_404(monkeypatch, client, email):
    mine = client.get("/bots").json()[0]
    other_email = f"botroutes.other.{uuid.uuid4()}@Example.com"
    try:
        other = _sign_in(monkeypatch, other_email)
        theirs = other.post("/bots", json={"name": "Secret", "job": "private"}).json()
        url = f"/bots/{theirs['id']}"
        for response in (
            client.patch(url, json={"name": "Taken"}),
            client.patch(url, json={"job": "x"}),
            client.patch(url, json={"heartbeat_every_minutes": 30}),
            client.delete(url),
        ):
            assert response.status_code == 404
            assert response.json() == {"error": "Bot not found."}
        assert [item["name"] for item in client.get("/bots").json()] == ["Folio"]
        still = [item for item in other.get("/bots").json() if item["id"] == theirs["id"]]
        assert [(item["name"], item["job"], item["heartbeat_every_minutes"]) for item in still] == [
            ("Secret", "private", None)
        ]
        assert mine["id"] != theirs["id"]
    finally:
        _remove(other_email)


def test_a_malformed_bot_id_is_404(client):
    for raw in ("not-a-uuid", "123", "00000000-0000-0000-0000-00000000000g"):
        assert client.patch(f"/bots/{raw}", json={"name": "x"}).status_code == 404
        assert client.delete(f"/bots/{raw}").status_code == 404
    assert client.patch(f"/bots/{uuid.uuid4()}", json={"name": "x"}).status_code == 404
    assert client.delete(f"/bots/{uuid.uuid4()}").status_code == 404


@pytest.mark.parametrize("char", ["\n", "\r", "\t", "\x0b", "\x0c", "\x85", "\u2028", "\u2029"])
def test_the_bot_routes_refuse_a_name_with_a_line_break(client, char):
    refused = client.post("/bots", json={"name": f"a{char}b", "job": ""})
    assert refused.status_code == 400
    made = client.post("/bots", json={"name": "Scout", "job": ""}).json()
    patched = client.patch(f"/bots/{made['id']}", json={"name": f"a{char}b"})
    assert patched.status_code == 400
    assert [item["name"] for item in client.get("/bots").json()] == ["Folio", "Scout"]


def test_renaming_a_bot_renames_its_current_thread_only(client, email):
    from datetime import UTC, datetime, timedelta

    from app.schedule import create_schedule
    from app.thread import create_thread

    made = client.post("/bots", json={"name": "Scout", "job": ""}).json()
    folio = client.get("/bots").json()[0]
    account_id = _account_id(email)
    with connect() as connection:
        older = create_thread(connection, account_id, "Old Scout talk", uuid.UUID(made["id"]))
        scheduled = create_schedule(
            connection,
            account_id,
            uuid.UUID(made["current_thread_id"]),
            "check prices",
            "daily",
            datetime.now(UTC) + timedelta(hours=1),
        )
    assert scheduled is not None

    renamed = client.patch(f"/bots/{made['id']}", json={"name": "Ranger"})

    assert renamed.status_code == 200
    with connect() as connection:
        names = dict(
            connection.execute(
                "SELECT id, name FROM thread WHERE account_id = %s", (account_id,)
            ).fetchall()
        )
    assert names == {
        uuid.UUID(made["current_thread_id"]): "Ranger",
        older[0]: "Old Scout talk",
        uuid.UUID(folio["current_thread_id"]): "Folio",
    }
    shown = {item["id"]: item["thread_name"] for item in client.get("/schedules").json()}
    assert shown == {str(scheduled[0]): "Ranger"}
    # A refused rename changes no thread name.
    client.post("/bots", json={"name": "Taken", "job": ""})
    refused = client.patch(f"/bots/{made['id']}", json={"name": "taken"})
    assert refused.status_code == 409
    with connect() as connection:
        again = dict(
            connection.execute(
                "SELECT id, name FROM thread WHERE account_id = %s AND bot_id = %s",
                (account_id, made["id"]),
            ).fetchall()
        )
    assert again == {uuid.UUID(made["current_thread_id"]): "Ranger", older[0]: "Old Scout talk"}


def test_schedules_route_lists_a_parked_schedule_with_no_bot_and_no_thread(client, email):
    account_id = _account_id(email)
    with connect() as connection:
        parked = connection.execute(
            """
            INSERT INTO schedule (account_id, thread_id, bot_id, task, when_text, next_run_at)
            VALUES (%s, NULL, NULL, 'orphan', 'daily', NULL)
            RETURNING id
            """,
            (account_id,),
        ).fetchone()[0]

    response = client.get("/schedules")

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": str(parked),
            "task": "orphan",
            "when_text": "daily",
            "next_run_at": None,
            "thread_id": "",
            "thread_name": "",
        }
    ]
