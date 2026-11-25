import inspect
import json
import types
from collections.abc import Iterator
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from app import operations
from app.google_drive import (
    NOT_CONNECTED,
    REPORT_FOLDER,
    DriveError,
    DriveReconnect,
    FakeDrive,
    HttpDrive,
)
from app.kms import FakeKms

# isort: split
from test_report_routes import _email, _make_report, _remove, _sign_in

ORIGIN = "https://folio.test"
DOC = "application/vnd.google-apps.document"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@pytest.fixture
def email() -> Iterator[str]:
    value = _email("report-drive")
    yield value
    _remove(value)


@pytest.fixture
def other() -> Iterator[str]:
    value = _email("report-drive-other")
    yield value
    _remove(value)


@pytest.fixture
def drive(monkeypatch: pytest.MonkeyPatch) -> FakeDrive:
    fake = FakeDrive()
    monkeypatch.setattr("app.main.open_drive", lambda: fake)
    monkeypatch.setenv("FRONTEND_ORIGIN", ORIGIN)
    return fake


@pytest.fixture(autouse=True)
def kms(monkeypatch: pytest.MonkeyPatch) -> FakeKms:
    fake = FakeKms()
    monkeypatch.setattr("app.main.open_kms", lambda: fake)
    return fake


def _connect(client) -> None:
    started = client.get("/integrations/drive/connect", follow_redirects=False)
    state = parse_qs(urlsplit(started.headers["location"]).query)["state"][0]
    done = client.get(
        "/integrations/drive/callback",
        params={"code": "good-code", "state": state},
        follow_redirects=False,
    )
    assert done.headers["location"].endswith("drive=connected")


def _save(client, report_id, fmt: str):
    return client.post(f"/reports/{report_id}/drive", json={"format": fmt})


def test_a_docx_save_makes_the_folio_folder_and_a_google_doc(monkeypatch, email, drive):
    client = _sign_in(monkeypatch, email)
    _connect(client)
    report = _make_report(email, "Heat pumps")

    response = _save(client, report[0], "docx")

    assert response.status_code == 201
    body = response.json()
    assert body["folder"] == REPORT_FOLDER == "Folio"
    assert body["name"] == "Heat pumps"
    assert body["url"].startswith("https://")
    assert [f["name"] for f in drive.folders.values()] == ["Folio"]
    (saved,) = drive.uploads
    assert saved["parent"] in drive.folders
    assert saved["convert_to"] == DOC and saved["content_type"] == DOCX
    assert saved["data"].startswith(b"PK")


def test_a_pdf_save_stays_a_pdf(monkeypatch, email, drive):
    client = _sign_in(monkeypatch, email)
    _connect(client)
    report = _make_report(email, "Heat pumps")

    response = _save(client, report[0], "pdf")

    assert response.status_code == 201 and response.json()["name"] == "Heat pumps.pdf"
    (saved,) = drive.uploads
    assert saved["convert_to"] is None and saved["content_type"] == "application/pdf"
    assert saved["data"].startswith(b"%PDF")


def test_the_second_save_reuses_the_folder(monkeypatch, email, drive):
    client = _sign_in(monkeypatch, email)
    _connect(client)
    report = _make_report(email)

    assert _save(client, report[0], "docx").status_code == 201
    assert _save(client, report[0], "pdf").status_code == 201

    assert len(drive.folders) == 1
    assert {u["parent"] for u in drive.uploads} == set(drive.folders)
    assert len(drive.uploads) == 2


def test_a_trashed_folder_is_not_reused(monkeypatch, email, drive):
    client = _sign_in(monkeypatch, email)
    _connect(client)
    report = _make_report(email)
    _save(client, report[0], "pdf")
    for folder in drive.folders.values():
        folder["trashed"] = True

    assert _save(client, report[0], "pdf").status_code == 201

    assert len(drive.folders) == 2


def test_a_save_without_drive_connected_says_to_connect(monkeypatch, email, drive):
    client = _sign_in(monkeypatch, email)
    report = _make_report(email)

    response = _save(client, report[0], "docx")

    assert response.status_code == 409 and response.json() == {"error": NOT_CONNECTED}
    assert drive.uploads == [] and drive.folders == {}


def test_a_revoked_or_expired_token_says_to_connect_again(monkeypatch, email, drive):
    client = _sign_in(monkeypatch, email)
    _connect(client)
    report = _make_report(email)
    drive.refresh_ok = False

    response = _save(client, report[0], "docx")

    assert response.status_code == 409
    assert "Connect it again" in response.json()["error"]
    assert drive.uploads == []


def test_a_token_refused_during_the_write_says_to_connect_again(monkeypatch, email, drive):
    client = _sign_in(monkeypatch, email)
    _connect(client)
    report = _make_report(email)
    drive.write_error = DriveReconnect("401")

    response = _save(client, report[0], "pdf")

    assert response.status_code == 409 and "Connect it again" in response.json()["error"]


def test_google_failing_is_a_plain_502(monkeypatch, email, drive):
    client = _sign_in(monkeypatch, email)
    _connect(client)
    report = _make_report(email)
    drive.write_error = DriveError("boom")

    response = _save(client, report[0], "pdf")

    assert response.status_code == 502
    assert "boom" not in response.text and "did not answer" in response.json()["error"]


def test_another_accounts_report_is_404_and_nothing_is_written(monkeypatch, email, other, drive):
    owner = _sign_in(monkeypatch, email)
    report = _make_report(email)
    stranger = _sign_in(monkeypatch, other)
    _connect(stranger)

    response = _save(stranger, report[0], "docx")

    assert response.status_code == 404 and response.json() == {"error": "Not found"}
    assert drive.uploads == [] and drive.folders == {}
    assert owner is not stranger


def test_bad_input_and_no_session(monkeypatch, email, drive):
    client = _sign_in(monkeypatch, email)
    _connect(client)
    report = _make_report(email)

    assert _save(client, report[0], "md").status_code == 400
    assert client.post(f"/reports/{report[0]}/drive", json={}).status_code == 400
    assert client.post(f"/reports/{report[0]}/drive", content=b"nope").status_code == 400
    assert _save(client, "not-an-id", "pdf").status_code == 404
    from app.main import app
    from fastapi.testclient import TestClient

    assert (
        TestClient(app).post(f"/reports/{report[0]}/drive", json={"format": "pdf"}).status_code
        == 401
    )
    assert drive.uploads == []


def test_a_file_over_the_multipart_limit_is_refused_with_a_plain_message(monkeypatch, email, drive):
    client = _sign_in(monkeypatch, email)
    _connect(client)
    report = _make_report(email)
    monkeypatch.setattr("app.main.report_export.export_pdf", lambda *_: b"%PDF" + b"0" * 6_000_000)

    response = _save(client, report[0], "pdf")

    assert response.status_code == 400 and "too long" in response.json()["error"]
    assert drive.uploads == []


def test_no_operation_can_write_to_drive():
    # The agent's operations, and every app module they import, never touch the Drive client or
    # the export. Only the HTTP route in main.py does, and it needs the person's own request.
    names = [name.lower() for name in operations.OPERATIONS]
    assert not [name for name in names if "drive" in name or "export" in name]
    modules = [operations] + [
        value
        for value in vars(operations).values()
        if isinstance(value, types.ModuleType) and value.__name__.startswith("app.")
    ]
    for module in modules:
        source = inspect.getsource(module)
        for forbidden in ("google_drive", "open_drive", "report_export", "upload/drive"):
            assert forbidden not in source, (module.__name__, forbidden)


def test_the_http_client_finds_or_creates_the_folder_and_uploads_once(monkeypatch):
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.method == "GET":
            return httpx.Response(200, json={"files": []})
        if request.headers["content-type"].startswith("application/json"):
            return httpx.Response(200, json={"id": "folder-1"})
        return httpx.Response(
            200, json={"id": "file-1", "name": "r", "webViewLink": "https://docs.google.com/x"}
        )

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        "app.google_drive.httpx.request",
        lambda method, url, **kw: httpx.Client(transport=transport).request(method, url, **kw),
    )
    http = HttpDrive("id", "secret", f"{ORIGIN}/cb")

    folder = http.ensure_folder("token", "Folio")
    saved = http.create_file("token", "My report", DOCX, b"PKdata", folder, DOC)

    assert folder == "folder-1" and saved.id == "file-1"
    assert saved.url == "https://docs.google.com/x"
    search, create, upload = calls
    assert "Folio" in search.url.params["q"] and "trashed = false" in search.url.params["q"]
    assert json.loads(create.content) == {
        "name": "Folio",
        "mimeType": "application/vnd.google-apps.folder",
    }
    assert upload.url.params["uploadType"] == "multipart"
    assert upload.headers["content-type"].startswith("multipart/related; boundary=")
    assert b'"mimeType": "' + DOC.encode() + b'"' in upload.content
    assert b'"parents": ["folder-1"]' in upload.content
    assert upload.headers["authorization"] == "Bearer token"


@pytest.mark.parametrize(
    ("status", "reason", "expected"),
    [(401, "authError", "reconnect"), (403, "insufficientPermissions", "reconnect"),
     (403, "storageQuotaExceeded", "full"), (500, "", "error")],
)  # fmt: skip
def test_the_http_client_sorts_write_failures(monkeypatch, status, reason, expected):
    from app.google_drive import DriveFull

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": {"errors": [{"reason": reason}]}})

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        "app.google_drive.httpx.request",
        lambda method, url, **kw: httpx.Client(transport=transport).request(method, url, **kw),
    )
    http = HttpDrive("id", "secret", f"{ORIGIN}/cb")

    expected_type = {"reconnect": DriveReconnect, "full": DriveFull, "error": DriveError}[expected]
    with pytest.raises(expected_type) as caught:
        http.create_file("token", "r", "application/pdf", b"%PDF", "folder-1", None)
    assert type(caught.value) is expected_type
