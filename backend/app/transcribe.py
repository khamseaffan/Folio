import os
import time
import uuid
from dataclasses import dataclass
from typing import Protocol

import httpx
import psycopg

from app.model import ModelError
from app.runtime import on_cloud_run
from app.turn import _CAPPED, _STOPPED, _limit
from app.usage import record_usage, tokens_for_email

PROVIDER = "assemblyai"
MODEL_ID = "assemblyai-stt-3-7"
MAX_WAIT_SECONDS = 90

MAX_AUDIO_BYTES = 10 * 1024 * 1024
AUDIO_TYPES = ("audio/webm", "audio/mp4", "audio/ogg", "audio/wav", "audio/mpeg")

NO_AUDIO = "No recording arrived. Record again."
TOO_LONG = "That recording is too large. Record a shorter one."
BAD_AUDIO_TYPE = "That recording format is not supported."
NOT_SET_UP = "Voice input is not set up on this server."
FAILED = "The recording could not be turned into text. Try again."

_KEY_ENV = "ASSEMBLYAI_API_KEY"
_BASE_URL = "https://api.assemblyai.com"


@dataclass(frozen=True)
class Transcript:
    text: str
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None


class Transcriber(Protocol):
    provider: str
    model_id: str

    def transcribe(self, audio: bytes, content_type: str) -> Transcript: ...


class FakeTranscriber:
    def __init__(
        self,
        text: str = "",
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        total_tokens: int | None = None,
        error: Exception | None = None,
    ) -> None:
        self.provider = PROVIDER
        self.model_id = MODEL_ID
        self.heard: list[tuple[bytes, str]] = []
        self._text = text
        self._usage = (input_tokens, output_tokens, total_tokens)
        self._error = error

    def transcribe(self, audio: bytes, content_type: str) -> Transcript:
        self.heard.append((audio, content_type))
        if self._error is not None:
            raise self._error
        return Transcript(self._text, *self._usage)


class AssemblyAITranscriber:
    def __init__(self, client: httpx.Client, poll_seconds: float = 1.0) -> None:
        self._client = client
        self._poll_seconds = poll_seconds
        self.provider = PROVIDER
        self.model_id = MODEL_ID

    def transcribe(self, audio: bytes, content_type: str) -> Transcript:
        try:
            return self._run(audio)
        except ModelError:
            raise
        except Exception as error:
            # The message can carry the request URL or headers, so only the type is kept.
            raise ModelError(f"AssemblyAI request failed: {type(error).__name__}") from None

    def _run(self, audio: bytes) -> Transcript:
        uploaded = self._client.post("/v2/upload", content=audio)
        uploaded.raise_for_status()
        started = self._client.post(
            "/v2/transcript",
            json={
                "audio_url": uploaded.json()["upload_url"],
                "speech_models": [MODEL_ID],
                "language_detection": True,
            },
        )
        started.raise_for_status()
        transcript_id = started.json()["id"]
        deadline = time.monotonic() + MAX_WAIT_SECONDS
        while time.monotonic() < deadline:
            polled = self._client.get(f"/v2/transcript/{transcript_id}")
            polled.raise_for_status()
            body = polled.json()
            if body.get("status") == "completed":
                text = body.get("text")
                # AssemblyAI bills by audio length and returns no token counts.
                return Transcript(text.strip() if isinstance(text, str) else "", None, None, None)
            if body.get("status") == "error":
                raise ModelError("AssemblyAI could not transcribe the recording")
            time.sleep(self._poll_seconds)
        raise ModelError("AssemblyAI took too long")


def _key() -> str | None:
    key = os.environ.get(_KEY_ENV, "").strip()
    return key if key != "" else None


class NotConfigured(Exception):
    pass


def open_transcriber() -> Transcriber:
    key = _key()
    if key is None:
        # A canned transcript is fine on a laptop. On Cloud Run it would pass for what was said.
        if on_cloud_run():
            raise NotConfigured
        return FakeTranscriber(text="This is a test transcript.")
    client = httpx.Client(
        base_url=_BASE_URL,
        headers={"authorization": key},
        timeout=httpx.Timeout(30.0),
    )
    return AssemblyAITranscriber(client)


def base_type(content_type: str | None) -> str | None:
    if content_type is None:
        return None
    base = content_type.split(";", 1)[0].strip().lower()
    return base if base in AUDIO_TYPES else None


@dataclass(frozen=True)
class Refused:
    status: int
    message: str


def gate(connection: psycopg.Connection, email: str) -> Refused | None:
    token_cap, stopped = _limit(connection, email.lower())
    if stopped:
        return Refused(403, _STOPPED)
    if tokens_for_email(connection, email) >= token_cap:
        return Refused(403, _CAPPED)
    return None


def record(
    connection: psycopg.Connection,
    account_id: uuid.UUID,
    email: str,
    transcriber: Transcriber,
    result: Transcript | None,
) -> None:
    # The account can be deleted while the model works. The row is kept for the email.
    present = connection.execute(
        "SELECT id FROM account WHERE id = %s",
        (account_id,),
    ).fetchone()
    record_usage(
        connection,
        account_id if present is not None else None,
        email,
        "transcription",
        transcriber.provider,
        transcriber.model_id,
        result.input_tokens if result is not None else None,
        result.output_tokens if result is not None else None,
        result.total_tokens if result is not None else None,
    )
