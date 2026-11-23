import os
import threading
from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Literal, Protocol

from app.catalog import Tier

_PROVIDER_KEYS = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "xai": "GROK_AI_API_KEY",
}
_KEY_ENVS = (*_PROVIDER_KEYS.values(), "GEMINI_API_KEY", "GOOGLE_API_KEY")


class ModelError(Exception):
    def __init__(self, message: str) -> None:
        # A provider error can repeat the request, and the request carries the key.
        super().__init__(_without_key(message))


def _without_key(message: str) -> str:
    cleaned = message
    for name in _KEY_ENVS:
        raw = os.environ.get(name)
        if raw is None:
            continue
        secret = raw.strip()
        if secret == "":
            continue
        cleaned = cleaned.replace(secret, "redacted")
        if raw != secret:
            cleaned = cleaned.replace(raw, "redacted")
    return cleaned


def provider_key_name(provider: str) -> str:
    return _PROVIDER_KEYS[provider]


def provider_key(provider: str) -> str | None:
    name = _PROVIDER_KEYS.get(provider)
    if name is None:
        return None
    raw = os.environ.get(name)
    if raw is None:
        return None
    key = raw.strip()
    if key == "":
        return None
    return key


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    schema: dict[str, object]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, object]
    # The provider sent arguments that are not readable JSON. The call is answered, never run.
    unreadable: bool = False


@dataclass(frozen=True)
class Image:
    media_type: str
    data: bytes


@dataclass(frozen=True)
class ToolOutput:
    text: str
    images: tuple[Image, ...] = ()


@dataclass(frozen=True)
class Block:
    role: Literal["person", "assistant", "tool"]
    text: str
    tool_calls: tuple[ToolCall, ...] = ()
    call_id: str | None = None
    # Shown to the model after a tool result. A tool message carries text only on some providers.
    images: tuple[Image, ...] = ()

    def __post_init__(self) -> None:
        if self.role not in ("person", "assistant", "tool"):
            raise ValueError("block role is not allowed")


@dataclass(frozen=True)
class Reply:
    text: str
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    tool_calls: tuple[ToolCall, ...] = ()
    # The provider sent no counts, so these were counted here.
    estimated: bool = False


class TextStream(Protocol):
    def __iter__(self) -> Iterator[str]: ...

    def reply(self) -> Reply: ...


class Model(Protocol):
    def complete(
        self,
        prompt: str,
        blocks: list[Block],
        tools: Sequence[ToolSpec] = (),
    ) -> Reply: ...

    def count_tokens(self, prompt: str, blocks: list[Block]) -> int: ...

    def stream(
        self,
        prompt: str,
        blocks: list[Block],
        tools: Sequence[ToolSpec] = (),
    ) -> TextStream: ...


class _FakeStream:
    def __init__(
        self,
        chunks: tuple[str, ...],
        pauses: tuple[threading.Event, ...],
        usage: Reply,
    ) -> None:
        self._chunks = chunks
        self._pauses = pauses
        self._usage = usage
        self._parts: list[str] = []
        self._done = False

    def __iter__(self) -> Iterator[str]:
        for index, chunk in enumerate(self._chunks):
            if index > 0 and index - 1 < len(self._pauses):
                self._pauses[index - 1].wait()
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
        return Reply(
            text="".join(self._chunks),
            input_tokens=self._usage.input_tokens,
            output_tokens=self._usage.output_tokens,
            total_tokens=self._usage.total_tokens,
            tool_calls=self._usage.tool_calls,
        )


class FakeModel:
    def __init__(
        self,
        reply: str = "",
        token_count: int = 1,
        chunks: tuple[str, ...] | None = None,
        pauses: tuple[threading.Event, ...] = (),
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        total_tokens: int | None = None,
        script: tuple[Reply, ...] = (),
    ) -> None:
        self._script = list(script)
        self.seen: list[tuple[list[Block], tuple[ToolSpec, ...]]] = []
        self._reply = reply
        self._token_count = token_count
        self._chunks = chunks
        self._pauses = pauses
        self._input_tokens = input_tokens
        self._output_tokens = output_tokens
        self._total_tokens = total_tokens

    def _next(self, blocks: list[Block], tools: Sequence[ToolSpec]) -> Reply | None:
        self.seen.append((list(blocks), tuple(tools)))
        if self._script:
            return self._script.pop(0)
        return None

    def complete(
        self,
        prompt: str,
        blocks: list[Block],
        tools: Sequence[ToolSpec] = (),
    ) -> Reply:
        scripted = self._next(blocks, tools)
        if scripted is not None:
            return scripted
        return Reply(
            text=self._reply,
            input_tokens=self._input_tokens,
            output_tokens=self._output_tokens,
            total_tokens=self._total_tokens,
        )

    def count_tokens(self, prompt: str, blocks: list[Block]) -> int:
        return self._token_count

    def stream(
        self,
        prompt: str,
        blocks: list[Block],
        tools: Sequence[ToolSpec] = (),
    ) -> _FakeStream:
        scripted = self._next(blocks, tools)
        if scripted is not None:
            chunks = (scripted.text,) if scripted.text != "" else ()
            return _FakeStream(chunks, (), scripted)
        if self._chunks is None:
            chunks = (self._reply,) if self._reply != "" else ()
        else:
            chunks = self._chunks
        usage = Reply(
            text="",
            input_tokens=self._input_tokens,
            output_tokens=self._output_tokens,
            total_tokens=self._total_tokens,
        )
        return _FakeStream(chunks, self._pauses, usage)


@dataclass(frozen=True)
class ModelSet:
    strong: Model
    standard: Model
    light: Model

    def for_tier(self, tier: Tier) -> Model:
        if tier == "strong":
            return self.strong
        if tier == "standard":
            return self.standard
        return self.light

    @staticmethod
    def single(model: Model) -> "ModelSet":
        return ModelSet(strong=model, standard=model, light=model)


def open_models() -> ModelSet:
    from app.brain import open_model_set

    return open_model_set()


def open_model() -> Model:
    # Chat and scheduled runs use the standard tier to keep everyday cost down.
    return open_models().standard


@asynccontextmanager
async def check_at_start(app: object) -> AsyncIterator[None]:
    # A bad tier mapping or a partly keyed one fails the start, so the old revision keeps serving.
    from app.brain import check_models

    check_models()
    yield
