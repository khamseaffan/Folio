import logging
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from zoneinfo import ZoneInfo

import psycopg

from app import handoff, operations
from app.bot import BotContext, bot_context, is_current_thread
from app.catalog import CATALOG, DEFAULT_TIERS
from app.db import connect
from app.knowledge_file import PROFILE, get_shared_file
from app.live import LiveReply, register, unregister
from app.loop import ask, stream_turn
from app.message import (
    MessageRow,
    delete_failure,
    insert_message,
    list_messages,
    update_message_body,
)
from app.model import Block, Model, Reply, ToolCall, ToolOutput
from app.session import set_last_active_at
from app.thread import ThreadRow, get_thread, rename_if_default, set_summary
from app.usage import record_usage, tokens_for_email

_STRONG = CATALOG[DEFAULT_TIERS["strong"]]
_log = logging.getLogger("folio.turn")


def _window(model: Model) -> int:
    context = getattr(model, "context_tokens", None)
    if isinstance(context, int):
        return context
    return _STRONG.context_tokens


def _who(model: Model) -> tuple[str, str]:
    provider = getattr(model, "provider", None)
    model_id = getattr(model, "model_id", None)
    if not isinstance(provider, str) or provider == "":
        provider = _STRONG.provider
    if not isinstance(model_id, str) or model_id == "":
        model_id = _STRONG.model_id
    return provider, model_id


_STOPPED = "A system admin has stopped your account. Contact khamseaffan@gmail.com."
_CAPPED = "You have reached the allowed usage limit."
_FAILED = "That didn't go through."
NO_FAILURE = "There is no failed reply."
OLDER = "This is an older conversation. Continue in the bot's current conversation."
_HARM = "A task that would cause physical harm stops and asks."
MEMORY = (
    "You have a memory of this person made of Markdown files. When they tell you something "
    "about themselves or how they want things done, store it as a short plain statement in the "
    "file whose name fits, without asking. Manner and working preferences go in profile.md. "
    "Before you answer something about the person that you cannot see here, search the files. "
    "You can open at most five files in one turn. When two stored facts disagree, tell the "
    "person, say which one you believe should go, and delete it only after they agree."
)
RESEARCH = (
    "When the person asks for a report that needs many sources, make sure you understand the "
    "question. If it is unclear, ask one short question first. Then draft a short plan of 3 to "
    "6 sub-questions and a one-line outline of the report, and call show_research_plan with the "
    "question written out in full, the plan as plain text, and up to four short questions you "
    "need answered first, such as the region or the period. It shows the person a card to edit "
    "and confirm, so say one short sentence that the plan is below and wait for the answer. If "
    "the result says no card was shown, write the plan out as text, ask whether to go ahead or "
    "change it, and wait. When the person confirms on the card, their message is the confirmed "
    "plan: call start_research with the question and that plan. If they write something else "
    "instead, follow what they wrote. After you start the research, tell the person it has "
    "started and say the report will appear in Reports when it is ready. Do not do the "
    "research yourself in the chat."
)
_FOLD = "Summarize the earlier messages so the next reply can continue."
DEFAULT_THREAD_NAME = "New thread"
_TITLE_PROMPT = (
    "Write a title for this conversation in 2 to 6 words, in the language the person used. "
    "Reply with the title only, with no quotes and no full stop."
)
_TITLE_CHARS = 60
# Enough of each side for the model to see what the conversation is about.
_TITLE_SAMPLE_CHARS = 1500
_KEPT = 10


@dataclass(frozen=True)
class TurnResult:
    body: str
    kind: str
    omitted: tuple[MessageRow, ...]


def _now() -> datetime:
    return datetime.now(UTC)


def _zone(name: str | None) -> tuple[str, tzinfo]:
    if name is not None:
        try:
            return name, ZoneInfo(name)
        except Exception:
            # An unknown or malformed name is the browser's problem, not a failed turn.
            pass
    return "UTC", UTC


def _time_line(time_zone: str | None) -> str:
    name, zone = _zone(time_zone)
    now = _now().astimezone(zone).isoformat(timespec="minutes")
    return f"The time now is {now}. The person's time zone is {name}."


OWN_PROFILE_HEADING = "Your own notes about the person:"
ROSTER_HEADING = "The other bots of the person:"
HANDOFF_SENTENCE = (
    "You can hand work to one of these bots with message_bot, and it works on it in its own "
    "conversation."
)
# The lines a model sees again in a later turn. A handoff line is shown as a labeled note. The
# result of a run (schedule, handoff, heartbeat, research) and a heartbeat line are the bot's own
# words, so it knows what it already did on its own. A plan card is shown as its plain text, the
# plan the bot offered. Failure and question lines stay out.
_HISTORY_KINDS = ("chat", "handoff_in", "handoff_out", "result", "heartbeat", "plan_card")


def _bot_context(
    connection: psycopg.Connection, account_id: uuid.UUID, bot_id: uuid.UUID
) -> BotContext | None:
    """The bot's prompt facts, or None when it is gone."""
    try:
        return bot_context(connection, account_id, bot_id)
    except LookupError:
        return None


def _system_prompt(
    display_name: str | None,
    summary: str | None,
    profile: str | None,
    time_zone: str | None = None,
    chat: bool = False,
    bot: BotContext | None = None,
) -> str:
    parts: list[str] = []
    if display_name is not None:
        parts.append(f"The person's name is {display_name}.")
    parts.append(_HARM)
    parts.append(MEMORY)
    if chat:
        # A scheduled run is told how to start research in its own run line instead, because it
        # cannot ask the person a question first.
        parts.append(RESEARCH)
    parts.append(_time_line(time_zone))
    if bot is not None:
        parts.append(f"Your name is {bot.name}.")
        if bot.job:
            parts.append("Your job:")
            parts.append(bot.job)
    if profile is not None:
        parts.append("The person's profile:")
        parts.append(profile)
    if bot is not None and bot.own_profile is not None:
        parts.append(OWN_PROFILE_HEADING)
        parts.append(bot.own_profile)
    if bot is not None and bot.others:
        parts.append(ROSTER_HEADING)
        parts.extend(f"- {name}: {job}" if job else f"- {name}" for name, job in bot.others)
        parts.append(HANDOFF_SENTENCE)
    if summary is not None:
        parts.append(summary)
    return "\n".join(parts)


def _as_blocks(messages: list[MessageRow]) -> list[Block]:
    blocks: list[Block] = []
    for message in messages:
        role = message[4]
        if message[5] == "handoff_in":
            blocks.append(Block(role="person", text=handoff.incoming_text(message[8], message[6])))
        elif message[5] == "handoff_out":
            # A person block, so the sent text is never taken for the bot's own words.
            blocks.append(Block(role="person", text=handoff.outgoing_text(message[8], message[6])))
        elif role == "person":
            blocks.append(Block(role="person", text=message[6]))
        elif role == "assistant":
            blocks.append(Block(role="assistant", text=message[6]))
    return blocks


def select_blocks(
    prompt: str,
    messages: list[MessageRow],
    model: Model,
    answering: uuid.UUID | None = None,
) -> tuple[list[Block], list[MessageRow]]:
    ordered = _chat_messages(messages, answering)
    persons = [message for message in ordered if message[4] == "person"]
    assistants = [message for message in ordered if message[4] == "assistant"]
    required_ids = {message[0] for message in persons[-_KEPT:]}
    required_ids.update(message[0] for message in assistants[-_KEPT:])
    older = [message for message in ordered if message[0] not in required_ids]
    chosen = set(required_ids)
    omitted: list[MessageRow] = []
    newest_first = list(reversed(older))
    for index, message in enumerate(newest_first):
        trial_ids = chosen | {message[0]}
        trial = [item for item in ordered if item[0] in trial_ids]
        if model.count_tokens(prompt, _as_blocks(trial)) <= _window(model):
            chosen.add(message[0])
        else:
            rejected = {item[0] for item in newest_first[index:]}
            omitted = [item for item in ordered if item[0] in rejected]
            break
    selected = [message for message in ordered if message[0] in chosen]
    return _as_blocks(selected), omitted


def _fold_prompt(summary: str | None) -> str:
    if summary is None:
        return _FOLD
    return f"{_FOLD}\n{summary}"


def _chat_messages(
    messages: list[MessageRow], answering: uuid.UUID | None = None
) -> list[MessageRow]:
    """The history lines in time order, with the person message being answered moved last.

    A result or heartbeat line (an assistant block) can be written after that message: by a run
    that finished after a failed turn, before its retry, or that committed while a turn started.
    A prompt must not end with an assistant block (on Anthropic it is a prefill the model
    continues or refuses), so such lines are shown just before the message being answered.
    """
    chat = [message for message in messages if message[5] in _HISTORY_KINDS]
    return sorted(chat, key=lambda message: (message[0] == answering, message[7], str(message[0])))


def _newest_that_fit(
    prompt: str,
    messages: list[MessageRow],
    model: Model,
) -> list[MessageRow]:
    ordered = list(messages)
    if model.count_tokens(prompt, _as_blocks(ordered)) <= _window(model):
        return ordered
    chosen: set[uuid.UUID] = set()
    for message in reversed(ordered):
        trial_ids = chosen | {message[0]}
        trial = [item for item in ordered if item[0] in trial_ids]
        if model.count_tokens(prompt, _as_blocks(trial)) <= _window(model):
            chosen.add(message[0])
    return [message for message in ordered if message[0] in chosen]


def _without(
    messages: list[MessageRow],
    drop_ids: set[uuid.UUID],
    answering: uuid.UUID | None = None,
) -> tuple[list[Block], list[MessageRow]]:
    ordered = _chat_messages(messages, answering)
    omitted = [message for message in ordered if message[0] in drop_ids]
    kept = [message for message in ordered if message[0] not in drop_ids]
    return _as_blocks(kept), omitted


def _cover(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    thread_id: uuid.UUID,
    email: str,
    display_name: str | None,
    summary: str | None,
    messages: list[MessageRow],
    model: Model,
    time_zone: str | None = None,
    *,
    bot_id: uuid.UUID,
    answering: uuid.UUID | None = None,
) -> tuple[str, list[Block], list[MessageRow]]:
    covered: set[uuid.UUID] = set()
    profile_file = get_shared_file(connection, account_id, PROFILE)
    profile = profile_file[3] if profile_file is not None else None
    bot = _bot_context(connection, account_id, bot_id)
    while True:
        prompt = _system_prompt(display_name, summary, profile, time_zone, chat=True, bot=bot)
        blocks, omitted = select_blocks(prompt, messages, model, answering)
        if all(message[0] in covered for message in omitted):
            return prompt, blocks, omitted
        fold_prompt = _fold_prompt(summary)
        included = _newest_that_fit(fold_prompt, omitted, model)
        fresh = [message for message in included if message[0] not in covered]
        if not fresh:
            # Leave out only messages this summary already covers.
            drop = {message[0] for message in omitted if message[0] in covered}
            kept, left_out = _without(messages, drop, answering)
            return prompt, kept, left_out
        try:
            folded = ask(model, fold_prompt, _as_blocks(included))
        except Exception:
            # The summary never reaches the person. A later reply failure keeps its line.
            ordered = _chat_messages(messages, answering)
            return prompt, _as_blocks(ordered), []
        set_summary(connection, account_id, thread_id, folded.text)
        record_usage(
            connection,
            account_id,
            email,
            "chat",
            *_who(model),
            folded.input_tokens,
            folded.output_tokens,
            folded.total_tokens,
            None,
            None,
            bot_id=bot_id,
        )
        covered.update(message[0] for message in included)
        summary = folded.text


def _account(connection: psycopg.Connection, account_id: uuid.UUID) -> tuple[str, str | None]:
    row = connection.execute(
        """
        SELECT email, display_name
        FROM account
        WHERE id = %s
        """,
        (account_id,),
    ).fetchone()
    if row is None:
        raise RuntimeError("account is missing")
    return row[0], row[1]


def _limit(connection: psycopg.Connection, email: str) -> tuple[int, bool]:
    row = connection.execute(
        """
        SELECT token_cap, stopped
        FROM email_limit
        WHERE email = %s
        """,
        (email,),
    ).fetchone()
    if row is None:
        raise RuntimeError("email limit is missing")
    return int(row[0]), bool(row[1])


@dataclass
class _Prepared:
    session_id: uuid.UUID
    account_id: uuid.UUID
    thread_id: uuid.UUID
    email: str
    prompt: str
    blocks: list[Block]
    omitted: list[MessageRow]
    model: Model
    # The thread's bot, found once when the turn starts and kept for every tool call, so a
    # thread deleted during the turn cannot turn the bot's writes shared.
    bot_id: uuid.UUID


@dataclass
class _Retry:
    prepared: _Prepared
    failure_id: uuid.UUID
    partial_id: uuid.UUID | None


def _open_turn(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    thread_id: uuid.UUID,
) -> tuple[ThreadRow, str, str | None] | str | None:
    thread = get_thread(connection, account_id, thread_id)
    if thread is None:
        return None
    # A bot is one conversation, so only its current thread takes a message.
    if not is_current_thread(connection, account_id, thread_id):
        return OLDER
    email, display_name = _account(connection, account_id)
    token_cap, stopped = _limit(connection, email)
    if stopped:
        return _STOPPED
    if tokens_for_email(connection, email) >= token_cap:
        return _CAPPED
    return thread, email, display_name


def _prepare(
    connection: psycopg.Connection,
    session_id: uuid.UUID,
    account_id: uuid.UUID,
    thread_id: uuid.UUID,
    text: str,
    model: Model,
    time_zone: str | None = None,
) -> _Prepared | str | None:
    opened = _open_turn(connection, account_id, thread_id)
    if not isinstance(opened, tuple):
        return opened
    thread, email, display_name = opened
    person = insert_message(connection, account_id, thread_id, "person", "chat", text)
    if person is None:
        return None
    set_last_active_at(connection, session_id, account_id)
    messages = list_messages(connection, account_id, thread_id)
    if messages is None:
        raise RuntimeError("thread is missing")
    owner = operations.thread_context(connection, account_id, thread_id)
    if owner is None:
        raise RuntimeError("thread is missing")
    bot_id = owner.bot_id
    prompt, blocks, omitted = _cover(
        connection,
        account_id,
        thread_id,
        email,
        display_name,
        thread[3],
        messages,
        model,
        time_zone,
        bot_id=bot_id,
        answering=person[0],
    )
    return _Prepared(
        session_id=session_id,
        account_id=account_id,
        thread_id=thread_id,
        email=email,
        prompt=prompt,
        blocks=blocks,
        omitted=omitted,
        model=model,
        bot_id=bot_id,
    )


def _fail(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    thread_id: uuid.UUID,
    email: str,
    omitted: list[MessageRow],
    model: Model,
    bot_id: uuid.UUID | None = None,
) -> TurnResult:
    stored = insert_message(
        connection,
        account_id,
        thread_id,
        "assistant",
        "failure",
        _FAILED,
    )
    if stored is None:
        raise RuntimeError("failure message was not stored")
    record_usage(
        connection,
        account_id,
        email,
        "chat",
        *_who(model),
        None,
        None,
        None,
        None,
        None,
        bot_id=bot_id,
    )
    return TurnResult(body=_FAILED, kind="failure", omitted=tuple(omitted))


def _tidy_title(raw: str) -> str:
    title = " ".join(raw.split()).strip("\"'\u201c\u201d\u2018\u2019 ").rstrip(".").strip()
    return title[:_TITLE_CHARS].rstrip()


def name_thread(
    account_id: uuid.UUID,
    thread_id: uuid.UUID,
    email: str,
    model: Model,
    said: str,
    reply: str,
    bot_id: uuid.UUID | None = None,
) -> None:
    """Give a new thread a short title from its first exchange. Never raises: a missing title is
    only a name left as it was."""
    try:
        with connect() as connection:
            row = get_thread(connection, account_id, thread_id)
            if row is None or row[2] != DEFAULT_THREAD_NAME:
                return
        sample = f"Person: {said[:_TITLE_SAMPLE_CHARS]}\n\nFolio: {reply[:_TITLE_SAMPLE_CHARS]}"
        titled = ask(model, _TITLE_PROMPT, [Block(role="person", text=sample)])
    except Exception:
        _log.warning("a title for thread %s could not be written", thread_id)
        return
    try:
        with connect() as connection:
            # The account can be deleted meanwhile. The row is kept for the email without it.
            present = connection.execute(
                "SELECT id FROM account WHERE id = %s", (account_id,)
            ).fetchone()
            record_usage(
                connection,
                account_id if present is not None else None,
                email,
                "chat",
                *_who(model),
                titled.input_tokens,
                titled.output_tokens,
                titled.total_tokens,
                None,
                None,
                titled.estimated,
                bot_id,
            )
            title = _tidy_title(titled.text)
            if title != "":
                rename_if_default(connection, account_id, thread_id, title, DEFAULT_THREAD_NAME)
    except Exception:
        _log.warning("the title for thread %s was not saved", thread_id)


def run_turn(
    connection: psycopg.Connection,
    session_id: uuid.UUID,
    account_id: uuid.UUID,
    thread_id: uuid.UUID,
    text: str,
    model: Model,
    time_zone: str | None = None,
) -> TurnResult | str | None:
    prepared = _prepare(connection, session_id, account_id, thread_id, text, model, time_zone)
    if not isinstance(prepared, _Prepared):
        return prepared
    try:
        reply = ask(model, prepared.prompt, prepared.blocks)
    except Exception:
        return _fail(
            connection,
            prepared.account_id,
            prepared.thread_id,
            prepared.email,
            prepared.omitted,
            prepared.model,
            prepared.bot_id,
        )
    assistant = insert_message(
        connection,
        prepared.account_id,
        prepared.thread_id,
        "assistant",
        "chat",
        reply.text,
    )
    if assistant is None:
        raise RuntimeError("assistant message was not stored")
    set_last_active_at(connection, prepared.session_id, prepared.account_id)
    record_usage(
        connection,
        prepared.account_id,
        prepared.email,
        "chat",
        *_who(prepared.model),
        reply.input_tokens,
        reply.output_tokens,
        reply.total_tokens,
        assistant[0],
        None,
        bot_id=prepared.bot_id,
    )
    return TurnResult(body=reply.text, kind="chat", omitted=tuple(prepared.omitted))


def _record(
    connection: psycopg.Connection,
    prepared: _Prepared,
    replies: list[Reply],
    message_id: uuid.UUID | None,
) -> None:
    # The account can be deleted during the turn. The row is kept for the email without it.
    present = connection.execute(
        "SELECT id FROM account WHERE id = %s",
        (prepared.account_id,),
    ).fetchone()
    account_id = prepared.account_id if present is not None else None
    # A turn that never reached the model still leaves one row, with its counts missing.
    for reply in replies or [Reply("", None, None, None)]:
        record_usage(
            connection,
            account_id,
            prepared.email,
            "chat",
            *_who(prepared.model),
            reply.input_tokens,
            reply.output_tokens,
            reply.total_tokens,
            message_id,
            None,
            reply.estimated,
            prepared.bot_id,
        )


def _thread_gone(connection: psycopg.Connection, prepared: _Prepared) -> bool:
    return get_thread(connection, prepared.account_id, prepared.thread_id) is None


def _save(
    prepared: _Prepared,
    text: str,
    replies: list[Reply],
    failed: bool,
    stopped: bool,
) -> None:
    with connect() as connection:
        if _thread_gone(connection, prepared):
            # The agent or the person deleted the thread during the turn.
            _record(connection, prepared, replies, None)
            return
        if failed and text == "":
            stored = insert_message(
                connection,
                prepared.account_id,
                prepared.thread_id,
                "assistant",
                "failure",
                _FAILED,
            )
            if stored is None:
                raise RuntimeError("failure message was not stored")
            _record(connection, prepared, replies, None)
            return
        message_id: uuid.UUID | None = None
        assistant: MessageRow | None = None
        if text != "" or not stopped:
            assistant = insert_message(
                connection,
                prepared.account_id,
                prepared.thread_id,
                "assistant",
                "chat",
                text,
            )
            if assistant is not None:
                message_id = assistant[0]
                set_last_active_at(connection, prepared.session_id, prepared.account_id)
        if failed:
            failure = insert_message(
                connection,
                prepared.account_id,
                prepared.thread_id,
                "assistant",
                "failure",
                _FAILED,
            )
            if failure is None:
                raise RuntimeError("failure message was not stored")
            if assistant is not None:
                # now() is one timestamp for the transaction, so the line would tie the partial.
                connection.execute(
                    """
                    UPDATE message
                    SET created_at = %s + interval '1 microsecond'
                    WHERE id = %s
                      AND account_id = %s
                    """,
                    (assistant[7], failure[0], prepared.account_id),
                )
        _record(connection, prepared, replies, message_id)


def _failed_turn(
    messages: list[MessageRow],
) -> tuple[uuid.UUID, uuid.UUID | None, uuid.UUID] | None:
    """The failure line, the partial reply (if any) and the person message of the failed turn."""
    ordered = sorted(messages, key=lambda message: (message[7], str(message[0])))
    failure_id: uuid.UUID | None = None
    for message in ordered:
        if message[5] == "failure":
            failure_id = message[0]
    if failure_id is None:
        return None
    partial_id: uuid.UUID | None = None
    person_id: uuid.UUID | None = None
    for message in ordered:
        if message[0] == failure_id:
            break
        if message[4] == "person" and message[5] == "chat":
            person_id = message[0]
            partial_id = None
        elif person_id is not None and message[4] == "assistant" and message[5] == "chat":
            partial_id = message[0]
    if person_id is None:
        return None
    return failure_id, partial_id, person_id


def _prepare_retry(
    connection: psycopg.Connection,
    session_id: uuid.UUID,
    account_id: uuid.UUID,
    thread_id: uuid.UUID,
    model: Model,
    time_zone: str | None = None,
) -> _Retry | str | None:
    opened = _open_turn(connection, account_id, thread_id)
    if not isinstance(opened, tuple):
        return opened
    thread, email, display_name = opened
    messages = list_messages(connection, account_id, thread_id)
    if messages is None:
        raise RuntimeError("thread is missing")
    owner = operations.thread_context(connection, account_id, thread_id)
    if owner is None:
        raise RuntimeError("thread is missing")
    bot_id = owner.bot_id
    failed = _failed_turn(messages)
    if failed is None:
        return NO_FAILURE
    failure_id, partial_id, person_id = failed
    context = [message for message in messages if partial_id is None or message[0] != partial_id]
    prompt, blocks, omitted = _cover(
        connection,
        account_id,
        thread_id,
        email,
        display_name,
        thread[3],
        context,
        model,
        time_zone,
        bot_id=bot_id,
        answering=person_id,
    )
    prepared = _Prepared(
        session_id=session_id,
        account_id=account_id,
        thread_id=thread_id,
        email=email,
        prompt=prompt,
        blocks=blocks,
        omitted=omitted,
        model=model,
        bot_id=bot_id,
    )
    return _Retry(prepared=prepared, failure_id=failure_id, partial_id=partial_id)


def _place_failure_after(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    failure_id: uuid.UUID,
    partial_at: object,
) -> None:
    # now() is one timestamp for the transaction, so the line would tie the partial.
    connection.execute(
        """
        UPDATE message
        SET created_at = %s + interval '1 microsecond'
        WHERE id = %s
          AND account_id = %s
          AND kind = 'failure'
        """,
        (partial_at, failure_id, account_id),
    )


def _save_retry(
    retry: _Retry,
    text: str,
    replies: list[Reply],
    failed: bool,
    stopped: bool,
) -> None:
    prepared = retry.prepared
    with connect() as connection:
        message_id: uuid.UUID | None = None
        if _thread_gone(connection, prepared):
            _record(connection, prepared, replies, None)
            return
        if text == "" and (failed or stopped):
            _record(connection, prepared, replies, None)
            return
        if retry.partial_id is None:
            stored = insert_message(
                connection,
                prepared.account_id,
                prepared.thread_id,
                "assistant",
                "chat",
                text,
            )
        else:
            stored = update_message_body(
                connection,
                prepared.account_id,
                prepared.thread_id,
                retry.partial_id,
                text,
            )
        if stored is None:
            raise RuntimeError("assistant message was not stored")
        message_id = stored[0]
        if failed:
            if retry.partial_id is None:
                _place_failure_after(
                    connection,
                    prepared.account_id,
                    retry.failure_id,
                    stored[7],
                )
        else:
            delete_failure(
                connection,
                prepared.account_id,
                prepared.thread_id,
                retry.failure_id,
            )
            set_last_active_at(connection, prepared.session_id, prepared.account_id)
        _record(connection, prepared, replies, message_id)


def _write_reply(
    live: LiveReply,
    model: Model,
    prepared: _Prepared,
    persist: Callable[[str, list[Reply], bool, bool], None],
    after: Callable[[str], None] | None = None,
) -> None:
    parts: list[str] = []
    failed = False
    replies: list[Reply] = []
    turn = operations.Turn(opened=set())
    context = operations.Context(prepared.thread_id, turn, bot_id=prepared.bot_id)

    def call_tool(call: ToolCall) -> ToolOutput:
        if call.unreadable:
            result = {"ok": False, "code": "invalid", "error": operations.BAD_INPUT}
        else:
            with connect() as connection:
                result = operations.call(
                    connection,
                    prepared.account_id,
                    context,
                    call.name,
                    call.arguments,
                )
        if result.get("ok") is not True:
            _log.warning(
                "tool call refused: %s (%s%s) in thread %s",
                call.name,
                result.get("code"),
                ", arguments unreadable" if call.unreadable else "",
                prepared.thread_id,
            )
        return operations.encode(result)

    try:
        for event in stream_turn(
            model,
            prepared.prompt,
            prepared.blocks,
            live.stop,
            operations.agent_tools(),
            call_tool,
        ):
            if not isinstance(event, dict):
                continue
            text = event.get("text")
            if isinstance(text, str) and text != "":
                parts.append(text)
                live.publish({"text": text})
            tool = event.get("tool")
            if isinstance(tool, str):
                live.publish({"tool": tool})
            usage = event.get("usage")
            if isinstance(usage, Reply):
                replies.append(usage)
    except Exception:
        failed = True
        _log.exception("chat turn failed in thread %s", prepared.thread_id)
    stopped = live.stop.is_set()
    try:
        persist("".join(parts), replies, failed, stopped)
    except Exception:
        failed = True
        _log.exception("saving the chat turn failed in thread %s", prepared.thread_id)
        # The save rolled back as a whole. The calls were still made, so their rows are written.
        try:
            with connect() as connection:
                _record(connection, prepared, replies, None)
        except Exception:
            _log.exception(
                "usage rows were not written for %d model calls in thread %s",
                len(replies),
                prepared.thread_id,
            )
    if failed:
        live.publish({"failed": True})
    else:
        live.publish({"done": True})
        if after is not None and not stopped and parts:
            # The person already has the whole reply. The request stays open a moment longer so
            # this small extra call runs while the service still has its processor.
            try:
                after("".join(parts))
            except Exception:
                _log.exception("work after the reply failed in thread %s", prepared.thread_id)
    live.finish()
    unregister(prepared.account_id, prepared.thread_id, live)


def _start(
    connection: psycopg.Connection,
    prepared: _Prepared,
    model: Model,
    persist: Callable[[str, list[Reply], bool, bool], None],
    after: Callable[[str], None] | None = None,
) -> LiveReply:
    # The reply thread can emit a chunk before this request transaction closes.
    connection.commit()
    live = LiveReply()
    register(prepared.account_id, prepared.thread_id, live)
    try:
        threading.Thread(
            target=_write_reply,
            args=(live, model, prepared, persist, after),
            name="folio-reply",
        ).start()
    except Exception:
        unregister(prepared.account_id, prepared.thread_id, live)
        raise
    return live


def start_reply(
    connection: psycopg.Connection,
    session_id: uuid.UUID,
    account_id: uuid.UUID,
    thread_id: uuid.UUID,
    text: str,
    model: Model,
    time_zone: str | None = None,
) -> LiveReply | str | None:
    prepared = _prepare(connection, session_id, account_id, thread_id, text, model, time_zone)
    if not isinstance(prepared, _Prepared):
        return prepared

    def persist(text: str, replies: list[Reply], failed: bool, stopped: bool) -> None:
        _save(prepared, text, replies, failed, stopped)

    def after(reply: str) -> None:
        name_thread(
            prepared.account_id,
            prepared.thread_id,
            prepared.email,
            model,
            text,
            reply,
            prepared.bot_id,
        )

    return _start(connection, prepared, model, persist, after)


def start_retry(
    connection: psycopg.Connection,
    session_id: uuid.UUID,
    account_id: uuid.UUID,
    thread_id: uuid.UUID,
    model: Model,
    time_zone: str | None = None,
) -> LiveReply | str | None:
    prepared = _prepare_retry(connection, session_id, account_id, thread_id, model, time_zone)
    if not isinstance(prepared, _Retry):
        return prepared

    def persist(text: str, replies: list[Reply], failed: bool, stopped: bool) -> None:
        _save_retry(prepared, text, replies, failed, stopped)

    return _start(connection, prepared.prepared, model, persist)
