import json
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any, Literal

import psycopg
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app import ability, bot, handoff, knowledge_file, live, report, schedule, thread
from app import file as stored_file
from app import queue as run_queue
from app import run as run_table
from app.file_reader import ReadRefused, open_stored
from app.model import Image, ToolOutput, ToolSpec
from app.storage import open_storage
from app.text_pdf import make_pdf

NOT_FOUND = "Thread not found."
CURRENT_KEPT = "A bot's current conversation cannot be deleted. Delete the bot instead."
BAD_INPUT = "That input is not valid."
UNKNOWN = "Unknown operation."
NO_FILE = "File not found."
NO_STORED_FILE = "That uploaded file was not found."
NO_ABILITY = "Ability not found."
BAD_FILE_NAME = "A file name is 1 to 80 characters."
BAD_TEXT = "That text cannot be stored."
NO_SCHEDULE = "Schedule not found."
BAD_TIME = "Give the next time as a date and time with a time zone, in the future."
BAD_TASK = "A schedule needs a task and the words for when."
NO_REPORT = "Report not found."
NO_RUN = "Run not found."
BAD_REPORT_NAME = "A report name is 1 to 80 characters."
BAD_QUESTION = "A research question is 1 to 2,000 characters."
BAD_PLAN = "A research plan is 1 to 6,000 characters."
NOT_AVAILABLE = "Research is not available right now."
RESEARCH_BUSY = "A research run is already working in this thread."
TOO_MANY = "This turn has already opened five files."
PROFILE_TOO_LONG = (
    "profile.md can hold at most 20,000 characters. Shorten it, or move facts into another file."
)
BOT_PROFILE_TOO_LONG = (
    "Your own profile.md can hold at most 8,000 characters. Shorten it, or move facts into "
    "another file."
)
SHARED_NAME_TAKEN = "A shared note with that name already exists, so this one cannot be shared."
OWN_NAME_TAKEN = (
    "You already have your own note with that name, so this one cannot be made private."
)
NO_BOT_FOUND = "No bot has that name."
BOT_REFUSALS = {
    "bad_name": f"A bot name is 1 to {bot.NAME_LIMIT} characters.",
    "bad_job": f"A bot's job can be at most {bot.JOB_LIMIT:,} characters.",
    "name_taken": "Another bot already has that name.",
    "limit": f"An account can have at most {bot.MAX_BOTS} bots.",
    "bad_heartbeat": "A heartbeat is every 30, 60, 180, 360, 720, or 1440 minutes, or off.",
    "last_bot": "The last bot cannot be deleted.",
}
DELETE_SELF = (
    "You cannot delete yourself from your own chat. Ask the person to do it from another "
    "bot's chat or in the app."
)
OWN_ONLY = (
    "A run started by another bot or by your heartbeat can change only your own notes and "
    "abilities, not the shared ones."
)
READ_LIMIT = 5
PROFILE_LIMIT = 20_000

# Runs no person started: one bot's message to another, or a bot's own heartbeat. Their task
# can come from text the person never saw (a web page in a result, another bot's message), so
# the operations that delete or share are withheld from them and they write only the bot's own
# notes and abilities. A decision the person has not made yet (docs/decisions.md): set this to
# False and handoff and heartbeat runs get exactly what a schedule run gets again.
LIMIT_AUTONOMOUS_RUNS = True
AUTONOMOUS_KINDS = frozenset({"handoff", "heartbeat"})

_NAME_LIMIT = 80
_SCHEDULE_TEXT_LIMIT = 2_000
_QUESTION_LIMIT = 2_000
_PLAN_LIMIT = 6_000
_log = logging.getLogger("folio.operations")

Result = dict[str, Any]


@dataclass
class Turn:
    # Names of the knowledge files read in this chat turn, without profile.md.
    opened: set[str] = field(default_factory=set)
    # Messages sent to other bots in this turn, so the per-turn cap applies to a chat turn.
    handoffs: int = 0


@dataclass(frozen=True)
class Context:
    thread_id: uuid.UUID | None
    # None for a route call, which has no turn to limit.
    turn: Turn | None = None
    # True when a scheduled run, and not a person in the chat, is calling.
    in_run: bool = False
    # The bot whose notes and abilities the call reads and writes, besides the shared ones.
    bot_id: uuid.UUID = field(kw_only=True)
    # The run that is calling, found when it started. None in a chat turn or a route call.
    run: run_table.RunRow | None = None
    # The kind of the calling run (schedule, handoff, heartbeat). None in a chat turn or a route.
    run_kind: str | None = None


def _autonomous_kind(run_kind: str | None) -> bool:
    """True when a run no person started is calling and those runs are limited."""
    return LIMIT_AUTONOMOUS_RUNS and run_kind in AUTONOMOUS_KINDS


def _autonomous(context: Context) -> bool:
    return _autonomous_kind(context.run_kind)


def thread_context(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    thread_id: uuid.UUID,
    turn: Turn | None = None,
) -> Context | None:
    """A Context for work in a thread, acting as the thread's bot. None when the thread is gone."""
    found = bot.bot_for_thread(connection, account_id, thread_id)
    if found is None:
        return None
    return Context(thread_id, turn, bot_id=found[0])


@dataclass(frozen=True)
class Operation:
    name: str
    description: str
    input: type[BaseModel]
    run: Callable[[psycopg.Connection, uuid.UUID, Context, Any], Result]
    agent: bool
    # Left out of a scheduled run, so a task cannot make more schedules.
    chat_only: bool = False
    # Left out of a handoff or heartbeat run: it deletes or shares, which no person asked for.
    autonomous_denied: bool = False


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _NoInput(_Input):
    pass


class _DeleteThread(_Input):
    thread_id: uuid.UUID | None = None


class _CreateBot(_Input):
    name: str
    job: str


class _RenameBot(_Input):
    bot: str
    name: str


class _SetBotJob(_Input):
    bot: str
    job: str


class _SetHeartbeat(_Input):
    bot: str
    # Required, so that a missing value is not read as "turn it off".
    every_minutes: int | None


class _BotName(_Input):
    bot: str


class _MessageBot(_Input):
    bot: str
    text: str


class _ReadKnowledge(_Input):
    name: str


class _SearchKnowledge(_Input):
    query: str


class _WriteKnowledge(_Input):
    name: str
    body: str
    shared: bool = False


class _AppendKnowledge(_Input):
    name: str
    text: str


class _EditKnowledge(_Input):
    name: str
    find: str
    replace: str


class _WriteAbility(_Input):
    ability_id: uuid.UUID | None = None
    name: str
    body: str
    shared: bool = False


class _DeleteAbility(_Input):
    ability_id: uuid.UUID


class _WriteSchedule(_Input):
    schedule_id: uuid.UUID | None = None
    task: str
    when_text: str
    next_run_at: str


class _DeleteSchedule(_Input):
    schedule_id: uuid.UUID


class _StartResearch(_Input):
    question: str
    plan: str | None = None


class _ShowResearchPlan(_Input):
    question: str
    plan: str
    clarifying: list[str] = Field(default_factory=list, max_length=4)


class _CancelResearch(_Input):
    run_id: uuid.UUID


class _RenameReport(_Input):
    report_id: uuid.UUID
    name: str


class _DeleteReport(_Input):
    report_id: uuid.UUID


class _FileId(_Input):
    file_id: uuid.UUID


class _ReadFile(_Input):
    file_id: uuid.UUID
    part: int = Field(default=1, ge=1)


def _refused(code: str, error: str) -> Result:
    return {"ok": False, "code": code, "error": error}


def _item(row: thread.ThreadRow) -> dict[str, str]:
    return {"id": str(row[0]), "name": row[2], "created_at": row[4].isoformat()}


def _clean(raw: str) -> bool:
    # Postgres text cannot hold a null character, and a lone surrogate cannot be encoded.
    if "\x00" in raw:
        return False
    try:
        raw.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _too_long(name: str, body: str, owner: uuid.UUID | None) -> Result | None:
    """The refusal for a profile.md over its limit: a bot's own is smaller than the shared one."""
    if name != knowledge_file.PROFILE:
        return None
    if owner is not None and len(body) > knowledge_file.BOT_PROFILE_CHARS:
        return _refused("limit", BOT_PROFILE_TOO_LONG)
    if len(body) > PROFILE_LIMIT:
        return _refused("limit", PROFILE_TOO_LONG)
    return None


def _name(raw: str) -> str | None:
    name = raw.strip()
    if len(name) < 1 or len(name) > _NAME_LIMIT or not _clean(name):
        return None
    return name


def _list_threads(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _NoInput,
) -> Result:
    rows = thread.list_threads(connection, account_id)
    return {"ok": True, "threads": [_item(row) for row in rows]}


def _delete_thread(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _DeleteThread,
) -> Result:
    thread_id = given.thread_id or context.thread_id
    if thread_id is None:
        return _refused("not_found", NOT_FOUND)
    if thread.get_thread(connection, account_id, thread_id) is None:
        return _refused("not_found", NOT_FOUND)
    # A bot is one conversation: its current thread goes only with the bot itself.
    if bot.is_current_thread(connection, account_id, thread_id):
        return _refused("current", CURRENT_KEPT)
    live.stop_reply(account_id, thread_id)
    if not thread.delete_thread(connection, account_id, thread_id):
        return _refused("not_found", NOT_FOUND)
    return {"ok": True, "thread_id": str(thread_id)}


def bot_item(row: bot.BotRow) -> dict[str, object]:
    return {
        "id": str(row[0]),
        "name": row[2],
        "job": row[3],
        "heartbeat_every_minutes": row[4],
    }


def bot_refusal(error: bot.BotError) -> Result:
    code = "invalid" if error.code in ("bad_name", "bad_job", "bad_heartbeat") else error.code
    return _refused(code, BOT_REFUSALS[error.code])


def _named_bot(
    connection: psycopg.Connection, account_id: uuid.UUID, name: str
) -> bot.BotRow | None:
    return bot.get_bot_by_name(connection, account_id, name)


def _list_bots(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _NoInput,
) -> Result:
    rows = bot.list_bots(connection, account_id)
    return {"ok": True, "bots": [bot_item(row) for row in rows]}


def _create_bot(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _CreateBot,
) -> Result:
    try:
        created = bot.create_bot(connection, account_id, given.name, given.job)
    except bot.BotError as error:
        return bot_refusal(error)
    return {"ok": True, "bot": bot_item(created)}


def _rename_bot(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _RenameBot,
) -> Result:
    found = _named_bot(connection, account_id, given.bot)
    if found is None:
        return _refused("not_found", NO_BOT_FOUND)
    try:
        renamed = bot.rename_bot(connection, account_id, found[0], given.name)
    except bot.BotError as error:
        return bot_refusal(error)
    if renamed is None:
        return _refused("not_found", NO_BOT_FOUND)
    return {"ok": True, "bot": bot_item(renamed)}


def _set_bot_job(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _SetBotJob,
) -> Result:
    found = _named_bot(connection, account_id, given.bot)
    if found is None:
        return _refused("not_found", NO_BOT_FOUND)
    try:
        changed = bot.set_job(connection, account_id, found[0], given.job)
    except bot.BotError as error:
        return bot_refusal(error)
    if changed is None:
        return _refused("not_found", NO_BOT_FOUND)
    return {"ok": True, "bot": bot_item(changed)}


def _set_heartbeat(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _SetHeartbeat,
) -> Result:
    found = _named_bot(connection, account_id, given.bot)
    if found is None:
        return _refused("not_found", NO_BOT_FOUND)
    try:
        changed = bot.set_heartbeat(connection, account_id, found[0], given.every_minutes)
    except bot.BotError as error:
        return bot_refusal(error)
    if changed is None:
        return _refused("not_found", NO_BOT_FOUND)
    return {"ok": True, "bot": bot_item(changed)}


def _delete_bot(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _BotName,
) -> Result:
    found = _named_bot(connection, account_id, given.bot)
    if found is None:
        return _refused("not_found", NO_BOT_FOUND)
    if found[0] == context.bot_id:
        # Deleting itself would delete the thread this reply is being written in.
        return _refused("invalid", DELETE_SELF)
    try:
        deleted = bot.delete_bot(connection, account_id, found[0])
    except bot.BotError as error:
        return bot_refusal(error)
    if not deleted:
        return _refused("not_found", NO_BOT_FOUND)
    return {"ok": True, "bot": found[2]}


def _handoff_code(sentence: str) -> str:
    if sentence in (handoff.SELF, handoff.BAD_TEXT, handoff.NO_SENDER):
        return "invalid"
    if sentence == handoff.UNKNOWN_BOT:
        return "not_found"
    return "limit"


def _message_bot(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _MessageBot,
) -> Result:
    sender = bot.get_bot(connection, account_id, context.bot_id)
    target = _named_bot(connection, account_id, given.bot)
    if sender is None:
        return _refused("invalid", handoff.NO_SENDER)
    if target is None:
        return _refused("not_found", handoff.UNKNOWN_BOT)
    sent_in_turn = context.turn.handoffs if context.turn is not None else 0
    outcome = handoff.send(
        connection, account_id, sender, target, given.text, context.run, sent_in_turn=sent_in_turn
    )
    if isinstance(outcome, str):
        return _refused(_handoff_code(outcome), outcome)
    if context.turn is not None:
        context.turn.handoffs += 1
    return {
        "ok": True,
        "bot": target[2],
        "note": (
            f"The message was delivered to {target[2]}. {target[2]} will work on it in its own "
            "conversation, and its answer appears there for the person, not here."
        ),
    }


def _owner(owner: uuid.UUID | None) -> str:
    # The viewer only ever sees its own rows and the shared ones, so this is the whole story.
    return "shared" if owner is None else "own"


def _file_result(row: knowledge_file.KnowledgeRow) -> Result:
    return {"ok": True, "name": row[2], "byte_size": row[4]}


def _list_knowledge(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _NoInput,
) -> Result:
    rows = knowledge_file.list_files(connection, account_id, context.bot_id)
    return {
        "ok": True,
        "files": [
            {
                "name": row[2],
                "byte_size": row[4],
                "updated_at": row[6].isoformat(),
                "owner": _owner(row[7]),
            }
            for row in rows
        ],
    }


def _search_knowledge(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _SearchKnowledge,
) -> Result:
    if not _clean(given.query):
        return _refused("invalid", BAD_TEXT)
    found = knowledge_file.search_with_owner(
        connection, account_id, given.query, context.bot_id, limit=READ_LIMIT
    )
    return {
        "ok": True,
        "matches": [
            {"name": name, "snippet": snippet, "owner": _owner(owner)}
            for name, snippet, owner in found
        ],
    }


def _read_knowledge(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _ReadKnowledge,
) -> Result:
    name = _name(given.name)
    if name is None:
        return _refused("invalid", BAD_FILE_NAME)
    row = knowledge_file.get_file(connection, account_id, name, context.bot_id)
    if row is None:
        return _refused("not_found", NO_FILE)
    turn = context.turn
    if turn is not None and name != knowledge_file.PROFILE and name not in turn.opened:
        if len(turn.opened) >= READ_LIMIT:
            return _refused("limit", TOO_MANY)
        turn.opened.add(name)
    return {"ok": True, "name": row[2], "body": row[3], "owner": _owner(row[7])}


def _write_knowledge(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _WriteKnowledge,
) -> Result:
    name = _name(given.name)
    if name is None:
        return _refused("invalid", BAD_FILE_NAME)
    if not _clean(given.body):
        return _refused("invalid", BAD_TEXT)
    if _autonomous(context) and given.shared:
        return _refused("not_allowed", OWN_ONLY)
    # The flag picks the pool: the bot's own notes, or the shared ones.
    owner = None if given.shared else context.bot_id
    refused = _too_long(name, given.body, owner)
    if refused is not None:
        return refused
    return _file_result(knowledge_file.put_file(connection, account_id, name, given.body, owner))


def _append_knowledge(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _AppendKnowledge,
) -> Result:
    name = _name(given.name)
    if name is None:
        return _refused("invalid", BAD_FILE_NAME)
    if not _clean(given.text):
        return _refused("invalid", BAD_TEXT)
    existing = knowledge_file.get_file(connection, account_id, name, context.bot_id, lock=True)
    # The note the bot sees by name, its own first; a missing note becomes the bot's own.
    owner = existing[7] if existing is not None else context.bot_id
    if _autonomous(context) and owner is None:
        return _refused("not_allowed", OWN_ONLY)
    body = given.text
    if existing is not None and existing[3] != "":
        joiner = "" if existing[3].endswith("\n") else "\n"
        body = existing[3] + joiner + given.text
    refused = _too_long(name, body, owner)
    if refused is not None:
        return refused
    return _file_result(knowledge_file.put_file(connection, account_id, name, body, owner))


def _edit_knowledge(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _EditKnowledge,
) -> Result:
    name = _name(given.name)
    if name is None:
        return _refused("invalid", BAD_FILE_NAME)
    if not (_clean(given.find) and _clean(given.replace)):
        return _refused("invalid", BAD_TEXT)
    row = knowledge_file.get_file(connection, account_id, name, context.bot_id, lock=True)
    if row is None:
        return _refused("not_found", NO_FILE)
    if _autonomous(context) and row[7] is None:
        return _refused("not_allowed", OWN_ONLY)
    count = row[3].count(given.find) if given.find != "" else 0
    if count != 1:
        return _refused(
            "invalid",
            f"The text to find appears {count} times in the file. It must appear exactly once.",
        )
    body = row[3].replace(given.find, given.replace)
    refused = _too_long(name, body, row[7])
    if refused is not None:
        return refused
    return _file_result(knowledge_file.put_file(connection, account_id, name, body, row[7]))


def _delete_knowledge(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _ReadKnowledge,
) -> Result:
    name = _name(given.name)
    if name is None:
        return _refused("invalid", BAD_FILE_NAME)
    # The note the bot sees by name, its own first, and never another bot's.
    row = knowledge_file.get_file(connection, account_id, name, context.bot_id, lock=True)
    if row is None or not knowledge_file.delete_file(connection, account_id, name, row[7]):
        return _refused("not_found", NO_FILE)
    return {"ok": True, "name": name}


def _delete_profile(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _NoInput,
) -> Result:
    # The person's "forget what you know about me": every note the bot can see and write, its
    # own and the shared ones. Other bots' own notes and every ability stay.
    own = knowledge_file.delete_owned(connection, account_id, context.bot_id)
    shared = knowledge_file.delete_shared(connection, account_id)
    return {"ok": True, "deleted": own + shared, "own": own, "shared": shared}


def _share_note(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _ReadKnowledge,
) -> Result:
    name = _name(given.name)
    if name is None:
        return _refused("invalid", BAD_FILE_NAME)
    try:
        moved = knowledge_file.share_file(connection, account_id, name, context.bot_id)
    except knowledge_file.NoteConflict:
        return _refused("conflict", SHARED_NAME_TAKEN)
    if not moved:
        return _refused("not_found", NO_FILE)
    return {"ok": True, "name": name, "owner": "shared"}


def _make_note_private(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _ReadKnowledge,
) -> Result:
    name = _name(given.name)
    if name is None:
        return _refused("invalid", BAD_FILE_NAME)
    try:
        moved = knowledge_file.unshare_file(connection, account_id, name, context.bot_id)
    except knowledge_file.NoteConflict:
        return _refused("conflict", OWN_NAME_TAKEN)
    if not moved:
        return _refused("not_found", NO_FILE)
    return {"ok": True, "name": name, "owner": "own"}


def _list_abilities(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _NoInput,
) -> Result:
    rows = ability.list_abilities(connection, account_id, context.bot_id)
    return {
        "ok": True,
        "abilities": [
            {"id": str(row[0]), "name": row[2], "body": row[3], "owner": _owner(row[6])}
            for row in rows
        ],
    }


def _write_ability(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _WriteAbility,
) -> Result:
    name = _name(given.name)
    if name is None:
        return _refused("invalid", BAD_FILE_NAME)
    if not _clean(given.body):
        return _refused("invalid", BAD_TEXT)
    own_only = _autonomous(context)
    if given.ability_id is None:
        if own_only and given.shared:
            return _refused("not_allowed", OWN_ONLY)
        owner = None if given.shared else context.bot_id
        row = ability.create_ability(connection, account_id, name, given.body, owner)
    else:
        # An existing ability keeps its owner; share or make private moves it.
        updated = ability.update_ability(
            connection,
            account_id,
            given.ability_id,
            name,
            given.body,
            context.bot_id,
            own_only=own_only,
        )
        if updated is None:
            if own_only and ability.is_shared(connection, account_id, given.ability_id):
                return _refused("not_allowed", OWN_ONLY)
            return _refused("not_found", NO_ABILITY)
        row = updated
    return {"ok": True, "ability": {"id": str(row[0]), "name": row[2]}}


def _delete_ability(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _DeleteAbility,
) -> Result:
    if not ability.delete_ability(connection, account_id, given.ability_id, context.bot_id):
        return _refused("not_found", NO_ABILITY)
    return {"ok": True, "ability_id": str(given.ability_id)}


def _share_ability(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _DeleteAbility,
) -> Result:
    if not ability.share_ability(connection, account_id, given.ability_id, context.bot_id):
        return _refused("not_found", NO_ABILITY)
    return {"ok": True, "ability_id": str(given.ability_id), "owner": "shared"}


def _make_ability_private(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _DeleteAbility,
) -> Result:
    if not ability.unshare_ability(connection, account_id, given.ability_id, context.bot_id):
        return _refused("not_found", NO_ABILITY)
    return {"ok": True, "ability_id": str(given.ability_id), "owner": "own"}


def _schedule_text(raw: str) -> str | None:
    text = raw.strip()
    if len(text) < 1 or len(text) > _SCHEDULE_TEXT_LIMIT or not _clean(text):
        return None
    return text


def _future_time(raw: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(raw.strip())
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    if parsed <= datetime.now(UTC):
        return None
    return parsed


def _schedule_item(row: schedule.ScheduleRow) -> dict[str, str | None]:
    return {
        "id": str(row[0]),
        "task": row[3],
        "when_text": row[4],
        "next_run_at": row[5].isoformat() if row[5] is not None else None,
    }


def _list_schedules(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _NoInput,
) -> Result:
    rows = schedule.list_schedules(connection, account_id, context.bot_id)
    return {
        "ok": True,
        "schedules": [
            {**_schedule_item(row), "thread_id": str(row[2]) if row[2] is not None else None}
            for row in rows
        ],
    }


def _write_schedule(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _WriteSchedule,
) -> Result:
    task = _schedule_text(given.task)
    when_text = _schedule_text(given.when_text)
    if task is None or when_text is None:
        return _refused("invalid", BAD_TASK)
    next_run_at = _future_time(given.next_run_at)
    if next_run_at is None:
        return _refused("invalid", BAD_TIME)
    if given.schedule_id is None:
        if context.thread_id is None:
            return _refused("not_found", NOT_FOUND)
        row = schedule.create_schedule(
            connection, account_id, context.thread_id, task, when_text, next_run_at, context.bot_id
        )
        if row is None:
            return _refused("not_found", NOT_FOUND)
    else:
        row = schedule.update_schedule(
            connection, account_id, given.schedule_id, task, when_text, next_run_at, context.bot_id
        )
        if row is None:
            return _refused("not_found", NO_SCHEDULE)
    return {"ok": True, "schedule": _schedule_item(row)}


def _delete_schedule(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _DeleteSchedule,
) -> Result:
    if not schedule.delete_schedule(connection, account_id, given.schedule_id, context.bot_id):
        return _refused("not_found", NO_SCHEDULE)
    return {"ok": True, "schedule_id": str(given.schedule_id)}


CARD_SHOWN = (
    "The person now sees the plan as a card in the chat. They change it there, or reply in the "
    "chat, and the card is replaced by what they write. Say one short sentence that the plan "
    "is below and stop. Do not call start_research until they answer."
)
CARD_NOT_SHOWN = (
    "No card could be shown. Write the plan to the person as plain text: the numbered "
    "sub-questions and the one-line outline. Ask your clarifying questions, and ask whether to "
    "go ahead or change it. Call start_research only after they say go."
)


def _show_research_plan(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _ShowResearchPlan,
) -> Result:
    """Show the plan as a card the person edits and confirms. Never blocks research: whatever goes
    wrong (the model, the rules, the database), the result says to write the plan as text."""
    # Imported here because turn imports this module.
    from app import card_compose, card_store, turn
    from app.model import open_models
    from app.plan_card import render_fallback
    from app.usage import record_usage

    question = given.question.strip()
    plan = given.plan.strip()
    clarifying = [item.strip() for item in given.clarifying if item.strip() != ""]
    if len(question) < 1 or len(question) > _QUESTION_LIMIT or not _clean(question):
        return _refused("invalid", BAD_QUESTION)
    if len(plan) < 1 or len(plan) > _PLAN_LIMIT or not _clean(plan):
        return _refused("invalid", BAD_PLAN)
    if any(len(item) > 200 or not _clean(item) for item in clarifying):
        return _refused("invalid", BAD_INPUT)
    if context.thread_id is None:
        return _refused("not_found", NOT_FOUND)
    if thread.get_thread(connection, account_id, context.thread_id) is None:
        return _refused("not_found", NOT_FOUND)
    shown: Result = {"ok": True, "shown": False, "note": CARD_NOT_SHOWN}
    try:
        email, _ = turn._account(connection, account_id)
        cap, stopped = turn._limit(connection, email)
        if stopped or turn.tokens_for_email(connection, email) >= cap:
            return shown
        # The standard tier, like the chat itself. The call counts against the usage cap.
        model = open_models().standard
        composed = card_compose.compose(model.complete, question, plan, clarifying)
        for reply in composed.replies:
            record_usage(
                connection,
                account_id,
                email,
                "chat",
                *turn._who(model),
                reply.input_tokens,
                reply.output_tokens,
                reply.total_tokens,
                None,
                None,
                reply.estimated,
                context.bot_id,
            )
        if composed.card is None or composed.payload is None:
            _log.warning(
                "plan card was not made in thread %s: %s", context.thread_id, composed.reason
            )
            return shown
        # A savepoint, so a failed write cannot abort the usage rows written above.
        with connection.transaction():
            stored = card_store.insert_card(
                connection,
                account_id,
                context.thread_id,
                render_fallback(composed.card),
                composed.payload,
            )
        if stored is None:
            return shown
    except Exception as error:
        _log.warning("plan card failed in thread %s: %s", context.thread_id, type(error).__name__)
        return shown
    return {"ok": True, "shown": True, "note": CARD_SHOWN}


def _confirmed_plan(
    connection: psycopg.Connection, account_id: uuid.UUID, thread_id: uuid.UUID
) -> str | None:
    """The plan confirmed on a card, or None. A card that cannot be read never blocks research."""
    from app import card_store

    try:
        # A savepoint, so a failed read cannot abort the rest of the call.
        with connection.transaction():
            confirmed = card_store.confirmed_plan(connection, account_id, thread_id)
    except Exception as error:
        _log.warning("confirmed plan not read in thread %s: %s", thread_id, type(error).__name__)
        return None
    if confirmed is None or len(confirmed) > _PLAN_LIMIT:
        return None
    return confirmed


def _start_research(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _StartResearch,
) -> Result:
    # Imported here because turn imports this module.
    from app import turn

    question = given.question.strip()
    if len(question) < 1 or len(question) > _QUESTION_LIMIT or not _clean(question):
        return _refused("invalid", BAD_QUESTION)
    # A run's own model cannot hand over a plan, so a scheduled run always plans on the strong tier.
    plan = None if given.plan is None or context.in_run else given.plan.strip()
    if plan is not None and (len(plan) < 1 or len(plan) > _PLAN_LIMIT or not _clean(plan)):
        return _refused("invalid", BAD_PLAN)
    if context.thread_id is None:
        return _refused("not_found", NOT_FOUND)
    if thread.get_thread(connection, account_id, context.thread_id) is None:
        return _refused("not_found", NOT_FOUND)
    if not context.in_run:
        # The plan the person confirmed on a card is the plan, whatever the model passed, for as
        # long as that answer is the last thing they said. A run makes its own plan.
        confirmed = _confirmed_plan(connection, account_id, context.thread_id)
        if confirmed is not None:
            plan = confirmed
    # A schedule that fires often must not pile research runs up while the cap is far away.
    # A person in the chat is not held by this.
    if context.in_run and run_table.research_in_flight(connection, account_id, context.thread_id):
        return _refused("busy", RESEARCH_BUSY)
    email, _ = turn._account(connection, account_id)
    cap, stopped = turn._limit(connection, email)
    if stopped:
        return _refused("limit", turn._STOPPED)
    if turn.tokens_for_email(connection, email) >= cap:
        return _refused("limit", turn._CAPPED)
    row = run_table.create_run(
        connection,
        account_id,
        context.thread_id,
        None,
        "research",
        question,
        plan,
        bot_id=context.bot_id,
    )
    if row is None:
        return _refused("not_found", NOT_FOUND)
    # The worker may pick the run up the moment it is on the queue, from its own connection.
    connection.commit()
    try:
        run_queue.enqueue(row[0], "research")
    except run_queue.QueueNotConfigured:
        _log.error("research run %s could not be put on a queue: not configured", row[0])
        run_table.finish_working(connection, row[0], "failed", 0, "queued")
        connection.commit()
        return _refused("unavailable", NOT_AVAILABLE)
    except Exception as error:
        # The tick puts a queued run back on its queue after two minutes.
        _log.error("research run %s was not put on the queue: %s", row[0], type(error).__name__)
    return {"ok": True, "run": {"id": str(row[0]), "question": question, "status": "queued"}}


def _cancel_research(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _CancelResearch,
) -> Result:
    if not run_table.cancel_run(connection, account_id, given.run_id):
        return _refused("not_found", NO_RUN)
    return {"ok": True, "run_id": str(given.run_id)}


def _list_research_runs(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _NoInput,
) -> Result:
    rows = run_table.list_in_flight(connection, account_id, "research")
    return {
        "ok": True,
        "runs": [
            {
                "id": str(row[0]),
                "question": row[6],
                "status": row[5],
                "created_at": row[10].isoformat(),
            }
            for row in rows
        ],
    }


def _list_reports(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _NoInput,
) -> Result:
    rows = report.list_reports(connection, account_id)
    return {
        "ok": True,
        "reports": [
            {
                "id": str(row[0]),
                "name": row[4],
                "question": row[5],
                "created_at": row[11].isoformat(),
            }
            for row in rows
        ],
    }


def _rename_report(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _RenameReport,
) -> Result:
    name = _name(given.name)
    if name is None:
        return _refused("invalid", BAD_REPORT_NAME)
    renamed = report.rename_report(connection, account_id, given.report_id, name)
    if renamed is None:
        return _refused("not_found", NO_REPORT)
    return {"ok": True, "report": {"id": str(renamed[0]), "name": renamed[4]}}


def _delete_report(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _DeleteReport,
) -> Result:
    if not report.delete_report(connection, account_id, given.report_id):
        return _refused("not_found", NO_REPORT)
    return {"ok": True, "report_id": str(given.report_id)}


def _list_files(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _NoInput,
) -> Result:
    rows = stored_file.list_files(connection, account_id)
    return {
        "ok": True,
        "files": [
            {
                "id": str(row[0]),
                "name": row[3],
                "kind": row[2],
                "type": row[4],
                "size": row[5],
            }
            for row in rows
        ],
    }


def _read_file(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _ReadFile,
) -> Result:
    row = stored_file.get_file(connection, account_id, given.file_id)
    if row is None:
        return _refused("not_found", NO_STORED_FILE)
    try:
        opened = open_stored(open_storage(), stored_file.stored_path(row), row[4], given.part)
    except ReadRefused as refused:
        return _refused(refused.code, str(refused))
    result: Result = {"ok": True, "name": row[3], "part": opened.part, "parts": opened.parts}
    if opened.images:
        result["note"] = "The image follows in the next message."
        result["images"] = list(opened.images)
    else:
        result["text"] = opened.text
    if opened.note is not None:
        result["note"] = opened.note
    return result


def _delete_stored_file(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _FileId,
) -> Result:
    if not stored_file.delete_file(connection, open_storage(), account_id, given.file_id):
        return _refused("not_found", NO_STORED_FILE)
    return {"ok": True, "file_id": str(given.file_id)}


def encode(result: Result) -> ToolOutput:
    # Images cannot be written as JSON, so they travel beside the text the model reads.
    images = tuple(image for image in result.get("images", []) if isinstance(image, Image))
    text = {key: value for key, value in result.items() if key != "images"}
    return ToolOutput(json.dumps(text), images)


class _WriteFile(_Input):
    name: str
    content: str
    format: Literal["md", "txt", "csv", "pdf"]


_FILE_TYPES = {
    "md": "text/markdown",
    "txt": "text/plain",
    "csv": "text/csv",
    "pdf": "application/pdf",
}


def _write_file(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    given: _WriteFile,
) -> Result:
    name = _name(given.name)
    if name is None:
        return _refused("invalid", BAD_FILE_NAME)
    if not _clean(given.content):
        return _refused("invalid", BAD_TEXT)
    if not name.lower().endswith(f".{given.format}"):
        name = f"{name}.{given.format}"
    data = make_pdf(given.content) if given.format == "pdf" else given.content.encode("utf-8")
    try:
        row = stored_file.create_task_file(
            connection, open_storage(), account_id, name, _FILE_TYPES[given.format], data
        )
    except stored_file.FileRefused as refused:
        limit = str(refused) in (stored_file.TOO_BIG, stored_file.FILES_FULL)
        return _refused("limit" if limit else "invalid", str(refused))
    return {"ok": True, "file_id": str(row[0]), "name": row[3]}


OPERATIONS: dict[str, Operation] = {
    operation.name: operation
    for operation in (
        Operation(
            "message_bot",
            "Send a message to another of the person's bots, named by its name, to hand it work "
            "or to answer it. The other bot works on it in its own conversation, and its answer "
            "appears there, not here. Write everything it needs in the text, at most 4,000 "
            "characters: it cannot see your notes or this conversation. At most 5 messages in "
            "one turn or run.",
            _MessageBot,
            _message_bot,
            True,
        ),
        Operation(
            "list_bots",
            "List the person's bots with their names, jobs, and heartbeats.",
            _NoInput,
            _list_bots,
            True,
        ),
        Operation(
            "create_bot",
            "Create a new bot with a name of 1 to 40 characters and a job in plain words. Only "
            "do it when the person asks. An account has at most 20 bots.",
            _CreateBot,
            _create_bot,
            True,
            True,
        ),
        Operation(
            "rename_bot",
            "Rename a bot, named by its current name, to a new name of 1 to 40 characters.",
            _RenameBot,
            _rename_bot,
            True,
            True,
        ),
        Operation(
            "set_bot_job",
            "Change the job of a bot, named by its name. The job is in plain words.",
            _SetBotJob,
            _set_bot_job,
            True,
            True,
        ),
        Operation(
            "set_heartbeat",
            "Set how often a bot, named by its name, wakes by itself, in minutes: 30, 60, 180, "
            "360, 720, or 1440. Give null to turn the heartbeat off.",
            _SetHeartbeat,
            _set_heartbeat,
            True,
            True,
        ),
        Operation(
            "delete_bot",
            "Delete a bot, named by its name, with its conversation, schedules, and own notes. "
            "It cannot be restored. Only do it when the person asks. The last bot cannot be "
            "deleted, and a bot cannot delete itself.",
            _BotName,
            _delete_bot,
            True,
            True,
        ),
        Operation(
            "list_threads",
            "List the person's threads with their ids and names: each bot's current "
            "conversation and the older conversations.",
            _NoInput,
            _list_threads,
            True,
        ),
        Operation(
            "delete_thread",
            "Delete an older conversation with its messages. It cannot be restored. A bot's "
            "current conversation cannot be deleted.",
            _DeleteThread,
            _delete_thread,
            True,
            autonomous_denied=True,
        ),
        Operation(
            "list_knowledge",
            "List the knowledge files you can see with their sizes and update times: your own "
            "and the shared ones. Each says its owner, own or shared. A name can appear twice, "
            "once as your own and once shared.",
            _NoInput,
            _list_knowledge,
            True,
        ),
        Operation(
            "search_knowledge",
            "Search the knowledge files you can see, your own and the shared ones. A file "
            "matches when it contains any of the words or its name does. Returns up to five "
            "files, best match first, each with its owner (own or shared) and a short piece of "
            "the matching text. If nothing is found, try other words before saying something "
            "is not stored.",
            _SearchKnowledge,
            _search_knowledge,
            True,
        ),
        Operation(
            "read_knowledge",
            "Read the whole text of one knowledge file. When you have your own file and a "
            "shared one of the same name, your own is read. At most five different files can "
            "be opened in one turn.",
            _ReadKnowledge,
            _read_knowledge,
            True,
        ),
        Operation(
            "write_knowledge",
            "Create a knowledge file, or replace all of its text. Use it for a new file or to "
            "reorganise one. The file is your own unless shared is true, which writes the "
            "shared file other bots see too; share only when the person asks. Your own "
            "profile.md can hold at most 8,000 characters, the shared profile.md at most 20,000.",
            _WriteKnowledge,
            _write_knowledge,
            True,
        ),
        Operation(
            "append_knowledge",
            "Add text to the end of a knowledge file: your own when you have one of that name, "
            "else the shared one. Creates your own file when neither exists.",
            _AppendKnowledge,
            _append_knowledge,
            True,
        ),
        Operation(
            "edit_knowledge",
            "Replace one piece of text in a knowledge file with another: your own when you have "
            "one of that name, else the shared one. The text to find must appear exactly once "
            "in the file.",
            _EditKnowledge,
            _edit_knowledge,
            True,
        ),
        Operation(
            "delete_knowledge",
            "Delete one knowledge file: your own when you have one of that name, else the "
            "shared one. It cannot be restored.",
            _ReadKnowledge,
            _delete_knowledge,
            True,
            autonomous_denied=True,
        ),
        Operation(
            "delete_profile",
            "Forget what you know about the person: delete every knowledge file of yours and "
            "every shared knowledge file, profile.md included. Other bots' own files and all "
            "abilities stay. The answer says how many went from your own (own) and from the "
            "shared ones (shared). It cannot be restored.",
            _NoInput,
            _delete_profile,
            True,
            autonomous_denied=True,
        ),
        Operation(
            "share_note",
            "Make one of your own knowledge files shared, so other bots see it too. Only when "
            "the person asks.",
            _ReadKnowledge,
            _share_note,
            True,
            autonomous_denied=True,
        ),
        Operation(
            "make_note_private",
            "Make a shared knowledge file your own, so other bots no longer see it. Only when "
            "the person asks.",
            _ReadKnowledge,
            _make_note_private,
            True,
            autonomous_denied=True,
        ),
        Operation(
            "list_abilities",
            "List the abilities you can see, your own and the shared ones, with their ids, "
            "names, text, and owner (own or shared).",
            _NoInput,
            _list_abilities,
            True,
        ),
        Operation(
            "write_ability",
            "Create an ability, or replace the one with the given id. An ability is a way of "
            "working the person wants you to follow. A new ability is your own unless shared "
            "is true; an existing one keeps its owner.",
            _WriteAbility,
            _write_ability,
            True,
        ),
        Operation(
            "delete_ability",
            "Delete one ability by its id.",
            _DeleteAbility,
            _delete_ability,
            True,
            autonomous_denied=True,
        ),
        Operation(
            "share_ability",
            "Make one of your own abilities shared, by its id, so other bots follow it too. "
            "Only when the person asks.",
            _DeleteAbility,
            _share_ability,
            True,
            autonomous_denied=True,
        ),
        Operation(
            "make_ability_private",
            "Make a shared ability your own, by its id, so other bots no longer follow it. Only "
            "when the person asks.",
            _DeleteAbility,
            _make_ability_private,
            True,
            autonomous_denied=True,
        ),
        Operation(
            "list_schedules",
            "List the person's schedules with their ids, tasks, the words for when, the next "
            "time, and the thread each belongs to.",
            _NoInput,
            _list_schedules,
            True,
        ),
        Operation(
            "write_schedule",
            "Create a schedule, or replace the one with the given id. A schedule is work this "
            "bot does by itself at a time the person names. A new schedule belongs to this bot "
            "and fires into this bot's conversation, where it writes the result. Put the "
            "person's time "
            "zone into when_text, for example 'every weekday at 09:00, America/New_York'. "
            "Give next_run_at as the next time it should run, in ISO 8601 with an offset, "
            "in the future.",
            _WriteSchedule,
            _write_schedule,
            True,
            True,
        ),
        Operation(
            "delete_schedule",
            "Delete one schedule by its id. It cannot be restored.",
            _DeleteSchedule,
            _delete_schedule,
            True,
            True,
        ),
        Operation(
            "show_research_plan",
            "Show the person your draft research plan as a card they edit and confirm, instead of "
            "as text. Pass the question written out in full, the plan as plain text (3 to 6 "
            "numbered sub-questions and a one-line outline), and up to four short questions you "
            "need the person to answer first. Only in a conversation with the person.",
            _ShowResearchPlan,
            _show_research_plan,
            True,
            True,
        ),
        Operation(
            "start_research",
            "Start a research run for the question, written out in full. Folio searches the "
            "web, reads pages, and writes one report with its sources, which appears in "
            "Reports when it is ready. It can take up to 30 minutes. Pass plan only when the "
            "person approved one in the chat: the sub-questions and report outline, as plain text.",
            _StartResearch,
            _start_research,
            True,
            False,
        ),
        Operation(
            "cancel_research",
            "Cancel one research run that is waiting or working, by its id. No report is "
            "written for a cancelled run.",
            _CancelResearch,
            _cancel_research,
            True,
            True,
        ),
        Operation(
            "list_research_runs",
            "List the research runs that are waiting or working, with their ids and questions.",
            _NoInput,
            _list_research_runs,
            True,
            True,
        ),
        Operation(
            "list_reports",
            "List the person's reports with their ids, names, questions, and times.",
            _NoInput,
            _list_reports,
            True,
            True,
        ),
        Operation(
            "rename_report",
            "Give a report a new name of 1 to 80 characters.",
            _RenameReport,
            _rename_report,
            True,
            True,
        ),
        Operation(
            "delete_report",
            "Delete one report with its source list. It cannot be restored.",
            _DeleteReport,
            _delete_report,
            True,
            True,
        ),
        Operation(
            "list_files",
            "List the files the person uploaded or that Folio saved for them. Each has an id, a "
            "name, a kind (upload, task, or drive_copy), a type, and a size in bytes. Use it to "
            "find the id of a file before reading or deleting it.",
            _NoInput,
            _list_files,
            True,
        ),
        Operation(
            "read_file",
            "Open one of the person's files by its id. A text, Markdown, CSV, spreadsheet, or "
            "PDF file comes back as text, and a photo or picture comes back as the image. A "
            "long file comes back in parts of equal size: the answer says which part you "
            "have and how many parts there are, so ask for part 2, 3, and so on until you "
            "have read what you need. The first part is the default.",
            _ReadFile,
            _read_file,
            True,
        ),
        Operation(
            "delete_file",
            "Delete one of the person's files by its id, so it is gone for good. Messages that "
            "mention the file stay. Only delete a file when the person asks you to.",
            _FileId,
            _delete_stored_file,
            True,
            True,
        ),
        Operation(
            "write_file",
            "Write a file for the person to download from the Files page. Use it ONLY when the "
            "person's task needs a file as its result, such as a document, a table, or a PDF. "
            "A reply that stays in the thread writes no file, so answer in the thread when a "
            "message is enough. The format is md (Markdown), txt (plain text), csv, or pdf. "
            "For pdf, give plain or Markdown-like text and it is laid out for you. The name gets "
            "the right extension if it has none. A file is at most 50 MB, and all files of the "
            "person together at most 5 GB. Returns the file id and name.",
            _WriteFile,
            _write_file,
            True,
            False,
        ),
    )
}


def call(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    context: Context,
    name: str,
    arguments: dict[str, object],
    in_run: bool = False,
    run_kind: str | None = None,
) -> Result:
    if run_kind is not None:
        context = replace(context, run_kind=run_kind)
    operation = OPERATIONS.get(name)
    if operation is None or (in_run and operation.chat_only):
        return _refused("unknown", UNKNOWN)
    if operation.autonomous_denied and _autonomous(context):
        # Refused the same as an operation that does not exist, since it was never offered.
        return _refused("unknown", UNKNOWN)
    if in_run:
        context = replace(context, in_run=True)
    try:
        given = operation.input.model_validate(arguments)
    except ValidationError:
        return _refused("invalid", BAD_INPUT)
    return operation.run(connection, account_id, context, given)


def agent_tools(in_run: bool = False, run_kind: str | None = None) -> list[ToolSpec]:
    limited = _autonomous_kind(run_kind)
    return [
        ToolSpec(operation.name, operation.description, operation.input.model_json_schema())
        for operation in OPERATIONS.values()
        if operation.agent
        and not (in_run and operation.chat_only)
        and not (limited and operation.autonomous_denied)
    ]
