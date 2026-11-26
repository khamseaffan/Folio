import logging
import os
import secrets
import uuid
from urllib.parse import urlsplit

import psycopg
from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app import (
    ability,
    card_store,
    knowledge_file,
    operations,
    report,
    report_export,
    report_source,
    run,
    schedule,
    transcribe,
)
from app.account import (
    delete_account,
    ensure_account,
    load_account,
    load_firebase_uid,
    set_display_name,
)
from app.bot import (
    HEARTBEAT_CHOICES,
    BotError,
    BotRow,
    bot_for_thread,
    create_bot,
    delete_bot,
    get_bot,
    list_bots,
    rename_bot,
    set_heartbeat,
    set_job,
)
from app.bot import current_thread as bot_current_thread
from app.db import connect, database_ready
from app.file import (
    ACCOUNT_LIMIT_BYTES,
    MAX_UPLOAD_BYTES,
    TOO_BIG,
    FileRefused,
    add_drive_copy,
    begin_upload,
    byte_count,
    complete_upload,
    delete_account_bytes,
    get_file,
    list_files,
)
from app.file import (
    delete_file as delete_stored_file,
)
from app.google_drive import (
    CANNOT_OPEN,
    DRIVE_DOWN,
    DRIVE_FULL,
    GOOGLE_DOC,
    MAX_SAVE_BYTES,
    NOT_CONNECTED,
    RECONNECT,
    REPORT_FOLDER,
    DriveError,
    DriveFull,
    DriveMissing,
    DriveReconnect,
    DriveTooBig,
    GoogleDrive,
    open_drive,
    plan_copy,
    save_in_folder,
    valid_file_id,
)
from app.integration import (
    GOOGLE_DRIVE,
    load_integration,
    remove_integration,
    save_integration,
)
from app.kms import open_kms
from app.live import LiveReply, stop_account, stop_reply
from app.message import MessageRow, list_messages
from app.model import ModelError, check_at_start, open_model
from app.plan_card import CardRejected, check_values, parse_card, render_answer
from app.run_activity import list_activity
from app.session import (
    end_account_session,
    end_session,
    list_open_sessions,
    open_session,
    session_handle,
    start_session,
)
from app.sign_in_proof import (
    NOT_ALLOWED,
    NOT_PROVEN,
    SignInError,
    delete_firebase_user,
    verify_allowed_sign_in,
)
from app.storage import open_storage
from app.thread import ThreadRow, get_thread, list_threads_with_latest
from app.transcribe import open_transcriber
from app.turn import NO_FAILURE, OLDER, start_reply, start_retry
from app.usage import token_totals_for_email

app = FastAPI(lifespan=check_at_start)

_CONTINUE = "Sign in to continue."
_NAME = "Enter a name, up to 40 characters."
_NOT_FOUND = "Not found"
_MESSAGE = "Enter a message."
_CARD_ANSWER = "Answer the card with its values."
_CARD_CLOSED = "This card can no longer be answered."
_NOT_DELETED = "The account could not be deleted. Try again."
_FOREIGN = "This request did not come from Folio."
_LOCAL_ORIGIN = "http://localhost:3000"
_log = logging.getLogger("folio.api")


class _BrowserOrigins:
    # Checked on each request so FRONTEND_ORIGIN is current. A wildcard is never a member.

    def __contains__(self, origin: object) -> bool:
        if not isinstance(origin, str) or origin == "*":
            return False
        if origin == _LOCAL_ORIGIN:
            return True
        configured = os.environ.get("FRONTEND_ORIGIN", "").strip()
        if not configured or configured == "*":
            return False
        return origin == configured


app.add_middleware(
    CORSMiddleware,
    allow_origins=_BrowserOrigins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
)


_CHANGING = {"POST", "PUT", "PATCH", "DELETE"}


def _from_folio(origin: str, headers: dict[str, str]) -> bool:
    if origin in _BrowserOrigins():
        return True
    host = urlsplit(origin).netloc.lower()
    if host == "":
        return False
    # The site forwards /api to this service, so the browser's own host arrives in a header.
    forwarded = headers.get("x-forwarded-host", "").split(",")[0].strip().lower()
    return host in (forwarded, headers.get("host", "").strip().lower())


class _OwnOrigin:
    # A browser names the page a change comes from. A change from another site is refused
    # before any route runs, so the session cookie cannot be used by a page that is not Folio.

    def __init__(self, inner: ASGIApp) -> None:
        self._inner = inner

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] in _CHANGING:
            headers = {
                key.decode("latin-1").lower(): value.decode("latin-1")
                for key, value in scope["headers"]
            }
            origin = headers.get("origin")
            if origin is not None and not _from_folio(origin, headers):
                _log.warning("refused %s %s from origin %s", scope["method"], scope["path"], origin)
                await _error(403, _FOREIGN)(scope, receive, send)
                return
        await self._inner(scope, receive, send)


app.add_middleware(_OwnOrigin)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready(response: Response) -> dict[str, str]:
    if database_ready():
        return {"status": "ok"}
    response.status_code = 503
    return {"status": "down"}


def _down() -> JSONResponse:
    return JSONResponse(status_code=503, content={"status": "down"})


def _error(status_code: int, message: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"error": message})


def _https(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    # Behind Cloud Run the app sees plain http and the proxy says what the browser used.
    forwarded = request.headers.get("x-forwarded-proto", "")
    return forwarded.split(",")[0].strip().lower() == "https"


def _store_session(response: Response, request: Request, session_id: uuid.UUID) -> None:
    response.set_cookie(
        key="session",
        value=str(session_id),
        path="/",
        httponly=True,
        samesite="Lax",
        secure=_https(request),
    )


def _clear_session(response: Response, request: Request) -> None:
    response.delete_cookie(
        key="session",
        path="/",
        httponly=True,
        samesite="Lax",
        secure=_https(request),
    )


def _session_id(request: Request) -> uuid.UUID | None:
    raw = request.cookies.get("session")
    if raw is None or raw == "":
        return None
    try:
        return uuid.UUID(raw)
    except ValueError:
        return None


async def _submitted_name(request: Request) -> str | None:
    try:
        body = await request.json()
    except Exception:
        return None
    if not isinstance(body, dict):
        return None
    raw = body.get("display_name")
    if not isinstance(raw, str):
        return None
    name = raw.strip()
    if len(name) < 1 or len(name) > 40:
        return None
    return name


async def _id_token(request: Request) -> str | None:
    try:
        body = await request.json()
    except Exception:
        return None
    if not isinstance(body, dict):
        return None
    token = body.get("id_token")
    if not isinstance(token, str) or token.strip() == "":
        return None
    return token


@app.post("/sign-in")
async def sign_in(request: Request) -> Response:
    id_token = await _id_token(request)
    if id_token is None:
        return _error(401, NOT_PROVEN)
    try:
        verified = verify_allowed_sign_in(id_token)
    except SignInError as error:
        message = str(error)
        if message == NOT_ALLOWED:
            return _error(403, NOT_ALLOWED)
        if message == "":
            return _error(401, NOT_PROVEN)
        return _error(401, message)
    try:
        account_id = ensure_account(verified.firebase_uid, verified.email)
        session_id = start_session(account_id)
        email, display_name = load_account(account_id)
    except Exception:
        return _down()
    response = JSONResponse(content={"email": email, "display_name": display_name})
    _store_session(response, request, session_id)
    return response


@app.post("/sign-out", status_code=204)
def sign_out(request: Request) -> Response:
    raw = request.cookies.get("session")
    if raw:
        session_id = _session_id(request)
        if session_id is not None:
            try:
                end_session(session_id)
            except Exception:
                return _down()
    response = Response(status_code=204)
    _clear_session(response, request)
    return response


@app.get("/session")
def get_session(request: Request) -> Response:
    session_id = _session_id(request)
    if session_id is None:
        return _error(401, _CONTINUE)
    try:
        account_id = open_session(session_id)
    except Exception:
        return _down()
    if account_id is None:
        return _error(401, _CONTINUE)
    try:
        email, display_name = load_account(account_id)
    except Exception:
        return _down()
    return JSONResponse(content={"email": email, "display_name": display_name})


@app.post("/display-name")
async def post_display_name(request: Request) -> Response:
    session_id = _session_id(request)
    if session_id is None:
        return _error(401, _CONTINUE)
    try:
        account_id = open_session(session_id)
    except Exception:
        return _down()
    if account_id is None:
        return _error(401, _CONTINUE)
    display_name = await _submitted_name(request)
    if display_name is None:
        return _error(400, _NAME)
    try:
        saved = set_display_name(account_id, session_id, display_name)
    except Exception:
        return _down()
    if saved is None:
        return _error(401, _CONTINUE)
    email, stored_name = saved
    return JSONResponse(content={"email": email, "display_name": stored_name})


def _open_account(request: Request) -> tuple[uuid.UUID, uuid.UUID] | JSONResponse:
    session_id = _session_id(request)
    if session_id is None:
        return _error(401, _CONTINUE)
    try:
        account_id = open_session(session_id)
    except Exception:
        return _down()
    if account_id is None:
        return _error(401, _CONTINUE)
    return session_id, account_id


@app.get("/sessions")
def get_sessions(request: Request) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    session_id, account_id = opened
    try:
        rows = list_open_sessions(account_id)
    except Exception:
        return _down()
    return JSONResponse(
        content=[
            {
                "id": row[0],
                "created_at": row[1].isoformat(),
                "last_active_at": row[2].isoformat(),
                "current": row[0] == session_handle(session_id),
            }
            for row in rows
        ]
    )


@app.post("/sessions/{target_id}/end")
def end_account_session_route(request: Request, target_id: str) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    session_id, account_id = opened
    if len(target_id) != 64 or set(target_id) - set("0123456789abcdef"):
        return _error(404, _NOT_FOUND)
    try:
        ended = end_account_session(account_id, target_id)
    except Exception:
        return _down()
    if not ended:
        return _error(404, _NOT_FOUND)
    response = Response(status_code=204)
    if target_id == session_handle(session_id):
        _clear_session(response, request)
    return response


@app.get("/usage")
def get_usage(request: Request) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    try:
        email, _ = load_account(account_id)
        with connect() as connection:
            totals = token_totals_for_email(connection, email)
    except Exception:
        return _down()
    return JSONResponse(
        content={
            "input_tokens": totals[0],
            "output_tokens": totals[1],
            "total_tokens": totals[2],
        }
    )


@app.delete("/account", status_code=204)
def remove_account(request: Request) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    stop_account(account_id)
    try:
        firebase_uid = load_firebase_uid(account_id)
    except Exception:
        return _down()
    try:
        # The bytes go first: once the account row is gone nothing says whose they were.
        with connect() as connection:
            delete_account_bytes(open_storage(), account_id, connection)
    except Exception as error:
        _log.error("account %s files could not be removed: %s", account_id, type(error).__name__)
        return _error(502, _NOT_DELETED)
    if firebase_uid is not None:
        try:
            delete_firebase_user(firebase_uid)
        except SignInError:
            return _error(502, _NOT_DELETED)
    try:
        delete_account(account_id)
    except Exception:
        return _down()
    # A turn started from another tab during the Firebase call is stopped as well.
    stop_account(account_id)
    response = Response(status_code=204)
    _clear_session(response, request)
    return response


def _parse_uuid(raw: str) -> uuid.UUID | None:
    # For any id in a path: a thread, a bot, a file, a report.
    try:
        return uuid.UUID(raw)
    except ValueError:
        return None


async def _message_text(request: Request) -> str | None:
    try:
        body = await request.json()
    except Exception:
        return None
    if not isinstance(body, dict):
        return None
    text = body.get("text")
    if not isinstance(text, str):
        return None
    return text


async def _time_zone(request: Request) -> str | None:
    try:
        body = await request.json()
    except Exception:
        return None
    if not isinstance(body, dict):
        return None
    zone = body.get("time_zone")
    return zone if isinstance(zone, str) else None


def _thread_item(row: ThreadRow) -> dict[str, str]:
    return {
        "id": str(row[0]),
        "name": row[2],
        "created_at": row[4].isoformat(),
    }


def _message_item(row: MessageRow) -> dict[str, str | None]:
    # A handoff or heartbeat line keeps its true kind and role; peer_name is the other bot's
    # name at the time, and null on every other line.
    return {
        "id": str(row[0]),
        "role": row[4],
        "kind": row[5],
        "body": row[6],
        "created_at": row[7].isoformat(),
        "peer_name": row[8],
    }


def _thread_view(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    thread_id: uuid.UUID,
) -> dict[str, object] | None:
    thread = get_thread(connection, account_id, thread_id)
    if thread is None:
        return None
    messages = list_messages(connection, account_id, thread_id)
    if messages is None:
        return None
    owner = bot_for_thread(connection, account_id, thread_id)
    if owner is None:
        return None
    item = _thread_item(thread)
    cards = card_store.list_cards(connection, account_id, thread_id)
    states = card_store.card_states(messages, cards)
    shown: list[dict[str, object]] = []
    for message in messages:
        line: dict[str, object] = dict(_message_item(message))
        card = cards.get(message[0])
        if message[5] == "plan_card" and card is not None:
            # Only a card message carries this. The body is the plan as plain text.
            line["card"] = {"payload": card[0], "state": states[message[0]], "values": card[2]}
        shown.append(line)
    return {
        "id": item["id"],
        "name": item["name"],
        "created_at": item["created_at"],
        "bot_id": str(owner[0]),
        "messages": shown,
    }


def _operate(
    account_id: uuid.UUID,
    thread_id: uuid.UUID,
    name: str,
    arguments: dict[str, object],
) -> dict[str, object] | JSONResponse:
    """Run an operation for the route, acting as the bot the thread belongs to."""
    try:
        with connect() as connection:
            context = operations.thread_context(connection, account_id, thread_id)
            if context is None:
                return _error(404, _NOT_FOUND)
            result = operations.call(connection, account_id, context, name, arguments)
    except Exception:
        return _down()
    if result.get("ok") is True:
        return result
    if result.get("code") == "not_found":
        return _error(404, _NOT_FOUND)
    if result.get("code") == "current":
        return _error(409, str(result.get("error")))
    return _error(400, str(result.get("error")))


class _NoSuchBot(Exception):
    pass


def _viewer(
    connection: psycopg.Connection, account_id: uuid.UUID, raw: str | None
) -> tuple[uuid.UUID, str]:
    """The bot named by ?bot= and its name. A bot of another account is no bot at all."""
    parsed = _parse_uuid(raw) if raw is not None else None
    found = get_bot(connection, account_id, parsed) if parsed is not None else None
    if found is None:
        raise _NoSuchBot
    return found[0], found[2]


def _owner_label(owner: uuid.UUID | None, bot_name: str) -> str:
    # The viewer sees only its own rows and the shared ones, so an owner is the viewer's bot.
    return "shared" if owner is None else bot_name


@app.get("/knowledge")
def get_knowledge(request: Request, bot: str | None = None) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    try:
        with connect() as connection:
            viewer, bot_name = _viewer(connection, account_id, bot)
            rows = knowledge_file.list_files(connection, account_id, viewer)
    except _NoSuchBot:
        return _error(404, _NOT_FOUND)
    except Exception:
        return _down()
    return JSONResponse(
        content=[
            {
                "id": str(row[0]),
                "name": row[2],
                "byte_size": row[4],
                "updated_at": row[6].isoformat(),
                "owner": _owner_label(row[7], bot_name),
                # A bot can be named "shared", so the pool is told by this, not by the label.
                "shared": row[7] is None,
            }
            for row in rows
        ]
    )


@app.get("/knowledge/{file_id}")
def get_knowledge_file(request: Request, file_id: str, bot: str | None = None) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    parsed = _parse_uuid(file_id)
    if parsed is None:
        return _error(404, _NOT_FOUND)
    try:
        with connect() as connection:
            viewer, bot_name = _viewer(connection, account_id, bot)
            row = knowledge_file.get_file_by_id(connection, account_id, parsed, viewer)
    except _NoSuchBot:
        return _error(404, _NOT_FOUND)
    except Exception:
        return _down()
    if row is None:
        return _error(404, _NOT_FOUND)
    return JSONResponse(
        content={
            "id": str(row[0]),
            "name": row[2],
            "body": row[3],
            "byte_size": row[4],
            "updated_at": row[6].isoformat(),
            "owner": _owner_label(row[7], bot_name),
            "shared": row[7] is None,
        }
    )


@app.get("/abilities")
def get_abilities(request: Request, bot: str | None = None) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    try:
        with connect() as connection:
            viewer, bot_name = _viewer(connection, account_id, bot)
            rows = ability.list_abilities(connection, account_id, viewer)
    except _NoSuchBot:
        return _error(404, _NOT_FOUND)
    except Exception:
        return _down()
    return JSONResponse(
        content=[
            {
                "id": str(row[0]),
                "name": row[2],
                "body": row[3],
                "updated_at": row[5].isoformat(),
                "owner": _owner_label(row[6], bot_name),
                "shared": row[6] is None,
            }
            for row in rows
        ]
    )


_NO_BOT = "Bot not found."
_BOT_KEYS = {"name", "job", "heartbeat_every_minutes"}


def _bot_view(row: BotRow, working: set[uuid.UUID]) -> dict[str, object]:
    return {
        **operations.bot_item(row),
        "current_thread_id": str(row[6]) if row[6] is not None else None,
        "working": row[0] in working,
    }


def _bot_error(error: BotError) -> JSONResponse:
    refusal = operations.bot_refusal(error)
    status = 400 if refusal["code"] == "invalid" else 409
    return _error(status, str(refusal["error"]))


async def _bot_body(request: Request) -> dict[str, object] | None:
    try:
        body = await request.json()
    except Exception:
        return None
    if not isinstance(body, dict):
        return None
    return body


@app.get("/bots")
def get_bots(request: Request) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    try:
        with connect() as connection:
            # Every tab polls this, so the usual answer is a plain read with no row lock. Only a
            # bot without a current thread (its thread was deleted) takes the repair path, which
            # locks rows and writes, and this connection commits it.
            rows = list_bots(connection, account_id)
            if any(row[6] is None for row in rows):
                for row in rows:
                    bot_current_thread(connection, account_id, row[0])
                rows = list_bots(connection, account_id)
            working = run.bots_in_flight(connection, account_id)
    except Exception:
        return _down()
    return JSONResponse(content=[_bot_view(row, working) for row in rows])


@app.post("/bots")
async def post_bot(request: Request) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    body = await _bot_body(request)
    name = body.get("name") if body is not None else None
    job = body.get("job", "") if body is not None else None
    if body is None or set(body) - {"name", "job"} or not isinstance(name, str):
        return _error(400, operations.BOT_REFUSALS["bad_name"])
    if not isinstance(job, str):
        return _error(400, operations.BOT_REFUSALS["bad_job"])
    try:
        with connect() as connection:
            created = create_bot(connection, account_id, name, job)
    except BotError as error:
        return _bot_error(error)
    except Exception:
        return _down()
    return JSONResponse(content=_bot_view(created, set()))


@app.patch("/bots/{bot_id}")
async def patch_bot(request: Request, bot_id: str) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    parsed = _parse_uuid(bot_id)
    if parsed is None:
        return _error(404, _NO_BOT)
    body = await _bot_body(request)
    if body is None or not body or set(body) - _BOT_KEYS:
        return _error(400, "Give a name, a job, or a heartbeat to change.")
    name, job = body.get("name"), body.get("job")
    if "name" in body and not isinstance(name, str):
        return _error(400, operations.BOT_REFUSALS["bad_name"])
    if "job" in body and not isinstance(job, str):
        return _error(400, operations.BOT_REFUSALS["bad_job"])
    every = body.get("heartbeat_every_minutes")
    if (
        every is not None
        and "heartbeat_every_minutes" in body
        and (
            isinstance(every, bool) or not isinstance(every, int) or every not in HEARTBEAT_CHOICES
        )
    ):
        return _error(400, operations.BOT_REFUSALS["bad_heartbeat"])
    try:
        # One transaction: when a change is refused, none of them is kept.
        with connect() as connection:
            if get_bot(connection, account_id, parsed) is None:
                return _error(404, _NO_BOT)
            row: BotRow | None = None
            if isinstance(name, str):
                row = rename_bot(connection, account_id, parsed, name)
            if isinstance(job, str):
                row = set_job(connection, account_id, parsed, job)
            if "heartbeat_every_minutes" in body:
                row = set_heartbeat(
                    connection, account_id, parsed, every if isinstance(every, int) else None
                )
            if row is None:
                return _error(404, _NO_BOT)
            working = run.bots_in_flight(connection, account_id)
    except BotError as error:
        return _bot_error(error)
    except Exception:
        return _down()
    return JSONResponse(content=_bot_view(row, working))


@app.delete("/bots/{bot_id}")
def delete_bot_route(request: Request, bot_id: str) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    parsed = _parse_uuid(bot_id)
    if parsed is None:
        return _error(404, _NO_BOT)
    try:
        with connect() as connection:
            deleted = delete_bot(connection, account_id, parsed)
    except BotError as error:
        return _bot_error(error)
    except Exception:
        return _down()
    if not deleted:
        return _error(404, _NO_BOT)
    return Response(status_code=204)


@app.get("/threads")
def get_threads(request: Request) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    try:
        with connect() as connection:
            rows = list_threads_with_latest(connection, account_id)
            working = run.in_flight_since(connection, account_id)
    except Exception:
        return _down()
    return JSONResponse(
        content=[
            {
                "id": str(row[0]),
                "name": row[1],
                "created_at": row[2].isoformat(),
                "bot_id": str(row[4]),
                "working": row[0] in working,
                "working_since": working[row[0]][0].isoformat() if row[0] in working else None,
                "working_kind": working[row[0]][1] if row[0] in working else None,
                "latest_message_at": row[3].isoformat() if row[3] is not None else None,
            }
            for row in rows
        ]
    )


@app.get("/schedules")
def get_schedules(request: Request, bot: str | None = None) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    try:
        with connect() as connection:
            viewer, _ = _viewer(connection, account_id, bot)
            rows = schedule.list_schedules(connection, account_id, viewer)
    except _NoSuchBot:
        return _error(404, _NOT_FOUND)
    except Exception:
        return _down()
    return JSONResponse(
        content=[
            {
                "id": str(row[0]),
                "task": row[3],
                "when_text": row[4],
                "next_run_at": row[5].isoformat() if row[5] is not None else None,
            }
            for row in rows
        ]
    )


_FILE_BAD = "Choose a file to upload."


def _file_item(row: tuple) -> dict[str, object]:
    return {
        "id": str(row[0]),
        "name": row[3],
        "kind": row[2],
        "content_type": row[4],
        "byte_size": row[5],
        "created_at": row[7].isoformat(),
    }


@app.get("/files")
def get_files(request: Request) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    try:
        with connect() as connection:
            rows = list_files(connection, account_id)
            used = byte_count(connection, account_id)
    except Exception:
        return _down()
    return JSONResponse(
        content={
            "files": [_file_item(row) for row in rows],
            "used_bytes": used,
            "limit_bytes": ACCOUNT_LIMIT_BYTES,
        }
    )


@app.post("/files")
async def post_file(request: Request) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    try:
        body = await request.json()
    except Exception:
        return _error(400, _FILE_BAD)
    name = body.get("name") if isinstance(body, dict) else None
    size = body.get("size") if isinstance(body, dict) else None
    if not isinstance(name, str) or isinstance(size, bool) or not isinstance(size, int):
        return _error(400, _FILE_BAD)
    try:
        with connect() as connection:
            begun = begin_upload(connection, open_storage(), account_id, name, size)
    except FileRefused as refused:
        return _error(400, str(refused))
    except Exception:
        return _down()
    return JSONResponse(
        status_code=201,
        content={
            "id": str(begun.file_id),
            "upload": {
                "url": begun.url,
                "method": "PUT",
                "headers": {"Content-Type": begun.content_type},
            },
        },
    )


@app.post("/files/{file_id}/complete")
def post_file_complete(request: Request, file_id: str) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    parsed = _parse_uuid(file_id)
    if parsed is None:
        return _error(404, _NOT_FOUND)
    try:
        with connect() as connection:
            row = complete_upload(connection, open_storage(), account_id, parsed)
    except FileRefused as refused:
        return _error(400, str(refused))
    except Exception:
        return _down()
    if row is None:
        return _error(404, _NOT_FOUND)
    return JSONResponse(content=_file_item(row))


@app.get("/files/{file_id}/download")
def download_file(request: Request, file_id: str) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    parsed = _parse_uuid(file_id)
    if parsed is None:
        return _error(404, _NOT_FOUND)
    try:
        with connect() as connection:
            row = get_file(connection, account_id, parsed)
        if row is None:
            return _error(404, _NOT_FOUND)
        path = f"accounts/{account_id}/files/{row[0]}/{row[3]}"
        address = open_storage().download_url(path, row[3])
    except Exception:
        return _down()
    return RedirectResponse(address, status_code=302)


@app.delete("/files/{file_id}", status_code=204)
def delete_file_route(request: Request, file_id: str) -> Response:
    # The same function the chat operation calls, so the bucket object and the byte count behave
    # alike. Knowledge files belong to the Profile and have their own route.
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    parsed = _parse_uuid(file_id)
    if parsed is None:
        return _error(404, _NOT_FOUND)
    try:
        with connect() as connection:
            deleted = delete_stored_file(connection, open_storage(), account_id, parsed)
    except Exception:
        return _down()
    if not deleted:
        return _error(404, _NOT_FOUND)
    return Response(status_code=204)


@app.get("/reports")
def get_reports(request: Request) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    try:
        with connect() as connection:
            rows = report.list_reports(connection, account_id)
            names = report.bot_names(connection, account_id)
    except Exception:
        return _down()
    return JSONResponse(
        content=[
            {
                "id": str(row[0]),
                "name": row[4],
                "question": row[5],
                "created_at": row[11].isoformat(),
                "bot_name": names.get(row[12]) if row[12] is not None else None,
            }
            for row in rows
        ]
    )


def _load_report(
    request: Request, report_id: str
) -> tuple[report.ReportRow, list[report_source.SourceRow], str | None] | JSONResponse:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    parsed = _parse_uuid(report_id)
    if parsed is None:
        return _error(404, _NOT_FOUND)
    try:
        with connect() as connection:
            row = report.get_report(connection, account_id, parsed)
            sources = (
                report_source.list_sources(connection, account_id, parsed)
                if row is not None
                else []
            )
            names = report.bot_names(connection, account_id) if row is not None else {}
    except Exception:
        return _down()
    if row is None:
        return _error(404, _NOT_FOUND)
    return row, sources, names.get(row[12]) if row[12] is not None else None


@app.get("/reports/{report_id}")
def get_report(request: Request, report_id: str) -> Response:
    loaded = _load_report(request, report_id)
    if isinstance(loaded, JSONResponse):
        return loaded
    row, sources, bot_name = loaded
    return JSONResponse(
        content={
            "id": str(row[0]),
            "name": row[4],
            "question": row[5],
            "body": row[6],
            "stop_note": row[7],
            "created_at": row[11].isoformat(),
            "bot_name": bot_name,
            "sources": [
                {"position": item[0], "kind": item[1], "title": item[2], "url": item[3],
                 "used_for": item[4]}
                for item in sources
            ],
        }
    )  # fmt: skip


_REPORT_FORMATS = {
    "md": ("text/markdown; charset=utf-8", "md"),
    "pdf": ("application/pdf", "pdf"),
    "docx": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "docx",
    ),
}
_BAD_FORMAT = "Choose Markdown, PDF or DOCX."


def _report_file(row: report.ReportRow, sources: list[report_source.SourceRow], fmt: str) -> bytes:
    if fmt == "pdf":
        return report_export.export_pdf(row, sources)
    if fmt == "docx":
        return report_export.export_docx(row, sources)
    return report.render_download(row, sources).encode("utf-8")


@app.get("/reports/{report_id}/download")
def download_report(request: Request, report_id: str, format: str = "md") -> Response:
    # A plain def route runs on the thread pool, so building a long PDF does not block the loop.
    loaded = _load_report(request, report_id)
    if isinstance(loaded, JSONResponse):
        return loaded
    if format not in _REPORT_FORMATS:
        return _error(400, _BAD_FORMAT)
    row, sources, _ = loaded
    media_type, extension = _REPORT_FORMATS[format]
    try:
        content = _report_file(row, sources, format)
    except Exception as failure:
        _log.warning("report export failed: %s", type(failure).__name__)
        return _error(500, "The report could not be made into a file. Try again.")
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": (
                f'attachment; filename="{report.download_filename(row[4], extension)}"'
            )
        },
    )


_SAVE_FORMATS = {
    # The Word file is converted by Google on upload, so it is a Google Doc with no extension.
    "docx": (_REPORT_FORMATS["docx"][0], "", GOOGLE_DOC),
    "pdf": (_REPORT_FORMATS["pdf"][0], ".pdf", None),
}
_BAD_SAVE_FORMAT = "Choose DOCX or PDF."
_TOO_LONG_FOR_DRIVE = "This report is too long to save to Drive in one go. Download it instead."


def _save_report_to_drive(request: Request, account_id: uuid.UUID, report_id: str, fmt: str):
    loaded = _load_report(request, report_id)
    if isinstance(loaded, JSONResponse):
        return loaded
    row, sources, _ = loaded
    access = _drive_access(account_id, RECONNECT)
    if isinstance(access, JSONResponse):
        return access
    drive, token, _ = access
    content_type, suffix, convert_to = _SAVE_FORMATS[fmt]
    title = " ".join(row[4].split())[:100] or "Report"
    try:
        data = _report_file(row, sources, fmt)
        if len(data) > MAX_SAVE_BYTES:
            return _error(400, _TOO_LONG_FOR_DRIVE)
        saved = save_in_folder(drive, token, title + suffix, content_type, data, convert_to)
    except DriveReconnect:
        return _error(409, RECONNECT)
    except DriveFull:
        return _error(400, DRIVE_FULL)
    except DriveError:
        return _error(502, DRIVE_DOWN)
    except Exception as failure:
        _log.warning("report save failed: %s", type(failure).__name__)
        return _down()
    return JSONResponse(
        status_code=201,
        content={
            "file_id": saved.id,
            "name": saved.name,
            "url": saved.url,
            "folder": REPORT_FOLDER,
        },
    )


@app.post("/reports/{report_id}/drive")
async def post_report_drive(request: Request, report_id: str) -> Response:
    # Only this route, behind the person's own session, writes to Drive. No operation the agent
    # can call reaches it.
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    try:
        body = await request.json()
    except Exception:
        return _error(400, _BAD_SAVE_FORMAT)
    fmt = body.get("format") if isinstance(body, dict) else None
    if not isinstance(fmt, str) or fmt not in _SAVE_FORMATS:
        return _error(400, _BAD_SAVE_FORMAT)
    return await run_in_threadpool(_save_report_to_drive, request, account_id, report_id, fmt)


@app.delete("/reports/{report_id}", status_code=204)
def delete_report_route(request: Request, report_id: str) -> Response:
    # A report row exists only once its run has finished, so there is no half-written report to
    # protect. A copy saved to Google Drive is not touched. The sources go with the report, and a
    # bot's tag is on the report, so both leave with it.
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    parsed = _parse_uuid(report_id)
    if parsed is None:
        return _error(404, _NOT_FOUND)
    try:
        with connect() as connection:
            deleted = report.delete_report(connection, account_id, parsed)
    except Exception:
        return _down()
    if not deleted:
        return _error(404, _NOT_FOUND)
    return Response(status_code=204)


@app.delete("/threads/{thread_id}")
def delete_thread(request: Request, thread_id: str) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    parsed_thread = _parse_uuid(thread_id)
    if parsed_thread is None:
        return _error(404, _NOT_FOUND)
    result = _operate(account_id, parsed_thread, "delete_thread", {"thread_id": thread_id})
    if isinstance(result, JSONResponse):
        return result
    return Response(status_code=204)


@app.get("/threads/{thread_id}")
def read_thread(request: Request, thread_id: str) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    parsed = _parse_uuid(thread_id)
    if parsed is None:
        return _error(404, _NOT_FOUND)
    try:
        with connect() as connection:
            view = _thread_view(connection, account_id, parsed)
    except Exception:
        return _down()
    if view is None:
        return _error(404, _NOT_FOUND)
    return JSONResponse(content=view)


@app.get("/threads/{thread_id}/activity")
def thread_activity(request: Request, thread_id: str) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    parsed = _parse_uuid(thread_id)
    if parsed is None:
        return _error(404, _NOT_FOUND)
    try:
        with connect() as connection:
            if get_thread(connection, account_id, parsed) is None:
                return _error(404, _NOT_FOUND)
            busy = run.in_flight_run(connection, account_id, parsed)
            lines = list_activity(connection, account_id, busy[0]) if busy is not None else []
    except Exception:
        return _down()
    return JSONResponse(
        content={
            "working": busy is not None,
            "kind": busy[1] if busy is not None else None,
            "since": busy[2].isoformat() if busy is not None else None,
            "items": [
                {"at": at.isoformat(), "kind": kind, "text": text, "url": url, "model": model}
                for at, kind, text, url, model in lines
            ],
        }
    )


@app.post("/threads/{thread_id}/messages")
async def post_message(request: Request, thread_id: str) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    session_id, account_id = opened
    parsed = _parse_uuid(thread_id)
    if parsed is None:
        return _error(404, _NOT_FOUND)
    text = await _message_text(request)
    if text is None:
        return _error(400, _MESSAGE)
    time_zone = await _time_zone(request)
    try:
        with connect() as connection:
            started = start_reply(
                connection,
                session_id,
                account_id,
                parsed,
                text,
                open_model(),
                time_zone,
            )
    except ModelError as error:
        # The message names the tier and provider, and a key in it is already redacted.
        _log.error("the model could not be opened: %s", error)
        return _down()
    except Exception:
        return _down()
    if started == OLDER:
        return _error(409, OLDER)
    if isinstance(started, str):
        return _error(403, started)
    if started is None:
        return _error(404, _NOT_FOUND)
    return StreamingResponse(
        started.events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


@app.post("/threads/{thread_id}/cards/{message_id}/answer")
async def answer_card(request: Request, thread_id: str, message_id: str) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    session_id, account_id = opened
    parsed = _parse_uuid(thread_id)
    card_id = _parse_uuid(message_id)
    if parsed is None or card_id is None:
        return _error(404, _NOT_FOUND)
    try:
        body = await request.json()
    except Exception:
        body = None
    if not isinstance(body, dict) or not isinstance(body.get("values"), dict):
        return _error(400, _CARD_ANSWER)
    zone = body.get("time_zone")
    time_zone = zone if isinstance(zone, str) else None
    try:
        with connect() as connection:
            row = card_store.get_card(connection, account_id, parsed, card_id)
            if row is None:
                return _error(404, _NOT_FOUND)
            try:
                card = parse_card(row[0])
            except CardRejected:
                return _error(409, _CARD_CLOSED)
            if row[1] != "open":
                return _error(409, _CARD_CLOSED)
            try:
                values = check_values(card, body["values"])
            except CardRejected:
                return _error(400, _CARD_ANSWER)
            text = render_answer(card, values)
            # One statement decides: of two answers at once, one wins. The claim and the person
            # message are one transaction, so a turn that cannot start leaves the card open.
            if not card_store.claim(connection, account_id, parsed, card_id, values, text):
                return _error(409, _CARD_CLOSED)
            started = start_reply(
                connection, session_id, account_id, parsed, text, open_model(), time_zone
            )
            if not isinstance(started, LiveReply):
                connection.rollback()
    except ModelError as error:
        _log.error("the model could not be opened: %s", error)
        return _down()
    except Exception:
        return _down()
    if started == OLDER:
        return _error(409, OLDER)
    if isinstance(started, str):
        return _error(403, started)
    if started is None:
        return _error(404, _NOT_FOUND)
    return StreamingResponse(
        started.events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


@app.post("/threads/{thread_id}/retry")
async def retry_message(request: Request, thread_id: str) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    session_id, account_id = opened
    parsed = _parse_uuid(thread_id)
    if parsed is None:
        return _error(404, _NOT_FOUND)
    time_zone = await _time_zone(request)
    try:
        with connect() as connection:
            started = start_retry(
                connection,
                session_id,
                account_id,
                parsed,
                open_model(),
                time_zone,
            )
    except ModelError as error:
        # The message names the tier and provider, and a key in it is already redacted.
        _log.error("the model could not be opened: %s", error)
        return _down()
    except Exception:
        return _down()
    if started == NO_FAILURE:
        return _error(400, NO_FAILURE)
    if started == OLDER:
        return _error(409, OLDER)
    if isinstance(started, str):
        return _error(403, started)
    if started is None:
        return _error(404, _NOT_FOUND)
    return StreamingResponse(
        started.events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


@app.post("/threads/{thread_id}/stop", status_code=204)
def stop_message(request: Request, thread_id: str) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    parsed = _parse_uuid(thread_id)
    if parsed is None:
        return _error(404, _NOT_FOUND)
    try:
        with connect() as connection:
            thread = get_thread(connection, account_id, parsed)
    except Exception:
        return _down()
    if thread is None:
        return _error(404, _NOT_FOUND)
    stop_reply(account_id, parsed)
    return Response(status_code=204)


async def _audio_bytes(request: Request) -> bytes | None:
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > transcribe.MAX_AUDIO_BYTES:
        return None
    audio = bytearray()
    async for chunk in request.stream():
        audio.extend(chunk)
        if len(audio) > transcribe.MAX_AUDIO_BYTES:
            return None
    return bytes(audio)


@app.post("/voice/transcribe")
async def post_transcribe(request: Request) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    content_type = transcribe.base_type(request.headers.get("content-type"))
    if content_type is None:
        return _error(400, transcribe.BAD_AUDIO_TYPE)
    audio = await _audio_bytes(request)
    if audio is None:
        return _error(413, transcribe.TOO_LONG)
    if audio == b"":
        return _error(400, transcribe.NO_AUDIO)
    try:
        email, _ = load_account(account_id)
        with connect() as connection:
            refused = transcribe.gate(connection, email)
    except Exception:
        return _down()
    if refused is not None:
        return _error(refused.status, refused.message)
    try:
        transcriber = open_transcriber()
    except transcribe.NotConfigured:
        _log.error("voice is not configured: ASSEMBLYAI_API_KEY is missing")
        return _error(503, transcribe.NOT_SET_UP)
    result = None
    try:
        result = await run_in_threadpool(transcriber.transcribe, audio, content_type)
    except Exception as error:
        _log.warning("transcription failed: %s", type(error).__name__)
    try:
        with connect() as connection:
            transcribe.record(connection, account_id, email, transcriber, result)
    except Exception:
        return _down()
    if result is None:
        return _error(502, transcribe.FAILED)
    return JSONResponse(content={"text": result.text})


_DRIVE_STATE = "drive_state"
_DRIVE_STATE_SECONDS = 600
_DRIVE_PICK = "Choose a file in Google Drive."


def _frontend() -> str:
    return os.environ.get("FRONTEND_ORIGIN", "").strip().rstrip("/")


def _drive_done(request: Request, outcome: str) -> Response:
    response = RedirectResponse(f"{_frontend()}/?drive={outcome}", status_code=302)
    response.delete_cookie(
        key=_DRIVE_STATE, path="/", httponly=True, samesite="lax", secure=_https(request)
    )
    return response


@app.get("/integrations")
def get_integrations(request: Request) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    try:
        with connect() as connection:
            saved = load_integration(connection, account_id, GOOGLE_DRIVE)
    except Exception:
        return _down()
    return JSONResponse(
        content={
            "drive": {
                "connected": saved is not None,
                "label": saved[1] if saved is not None else None,
                "picker_api_key": os.environ.get("DRIVE_PICKER_API_KEY", ""),
                "app_id": os.environ.get("DRIVE_APP_ID", ""),
            }
        }
    )


@app.get("/integrations/drive/connect")
def drive_connect(request: Request) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    try:
        state = secrets.token_urlsafe(32)
        address = open_drive().consent_url(state)
    except Exception:
        return _drive_done(request, "failed")
    response = RedirectResponse(address, status_code=302)
    response.set_cookie(
        key=_DRIVE_STATE,
        value=state,
        max_age=_DRIVE_STATE_SECONDS,
        path="/",
        httponly=True,
        samesite="lax",
        secure=_https(request),
    )
    return response


@app.get("/integrations/drive/callback")
def drive_callback(request: Request, code: str = "", state: str = "", error: str = "") -> Response:
    # Google sends the browser here, so the person is known by the session cookie alone.
    expected = request.cookies.get(_DRIVE_STATE, "")
    session_id = _session_id(request)
    if (
        error != ""
        or code == ""
        or expected == ""
        or not secrets.compare_digest(expected.encode(), state.encode())
        or session_id is None
    ):
        return _drive_done(request, "failed")
    try:
        account_id = open_session(session_id)
        if account_id is None:
            return _drive_done(request, "failed")
        granted = open_drive().exchange_code(code)
        secret = open_kms().encrypt(granted.refresh_token.encode(), account_id.bytes)
        with connect() as connection:
            save_integration(connection, account_id, GOOGLE_DRIVE, secret, granted.email)
    except Exception as failure:
        _log.warning("drive connect failed: %s", type(failure).__name__)
        return _drive_done(request, "failed")
    return _drive_done(request, "connected")


def _drive_access(
    account_id: uuid.UUID, reconnect_message: str = NOT_CONNECTED
) -> tuple[GoogleDrive, str, int] | JSONResponse:
    """A short-lived access token minted from the stored refresh token."""
    try:
        with connect() as connection:
            saved = load_integration(connection, account_id, GOOGLE_DRIVE)
        if saved is None:
            return _error(409, NOT_CONNECTED)
        drive = open_drive()
        refresh = open_kms().decrypt(saved[0], account_id.bytes).decode()
        token, expires = drive.refresh(refresh)
    except DriveReconnect:
        return _error(409, reconnect_message)
    except DriveError:
        return _error(502, DRIVE_DOWN)
    except Exception as failure:
        _log.warning("drive token failed: %s", type(failure).__name__)
        return _down()
    return drive, token, expires


@app.get("/integrations/drive/token")
def drive_token(request: Request) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    access = _drive_access(account_id)
    if isinstance(access, JSONResponse):
        return access
    return JSONResponse(
        content={"access_token": access[1], "expires_in": access[2]},
        headers={"Cache-Control": "no-store"},
    )


def _import_drive_file(account_id: uuid.UUID, drive_file_id: str) -> Response:
    access = _drive_access(account_id)
    if isinstance(access, JSONResponse):
        return access
    drive, token, _ = access
    try:
        meta = drive.metadata(token, drive_file_id)
        name, content_type, export_as = plan_copy(meta, MAX_UPLOAD_BYTES)
        data = drive.fetch(token, drive_file_id, export_as, MAX_UPLOAD_BYTES)
        with connect() as connection:
            row = add_drive_copy(connection, open_storage(), account_id, name, content_type, data)
    except FileRefused as refused:
        return _error(400, str(refused))
    except DriveTooBig:
        return _error(400, TOO_BIG)
    except DriveMissing:
        return _error(400, CANNOT_OPEN)
    except DriveReconnect:
        return _error(409, NOT_CONNECTED)
    except DriveError:
        return _error(502, DRIVE_DOWN)
    except Exception:
        return _down()
    return JSONResponse(status_code=201, content=_file_item(row))


@app.post("/integrations/drive/import")
async def post_drive_import(request: Request) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    try:
        body = await request.json()
    except Exception:
        return _error(400, _DRIVE_PICK)
    drive_file_id = body.get("file_id") if isinstance(body, dict) else None
    if not isinstance(drive_file_id, str) or not valid_file_id(drive_file_id):
        return _error(400, _DRIVE_PICK)
    return await run_in_threadpool(_import_drive_file, account_id, drive_file_id)


@app.delete("/integrations/drive", status_code=204)
def drive_disconnect(request: Request) -> Response:
    opened = _open_account(request)
    if isinstance(opened, JSONResponse):
        return opened
    _, account_id = opened
    try:
        with connect() as connection:
            saved = load_integration(connection, account_id, GOOGLE_DRIVE)
    except Exception:
        return _down()
    if saved is not None:
        try:
            refresh = open_kms().decrypt(saved[0], account_id.bytes).decode()
            open_drive().revoke(refresh)
        except Exception as failure:
            # The person asked to disconnect. A token Google would not revoke is still dropped.
            _log.warning("drive revoke failed: %s", type(failure).__name__)
    try:
        with connect() as connection:
            remove_integration(connection, account_id, GOOGLE_DRIVE)
    except Exception:
        return _down()
    return Response(status_code=204)
