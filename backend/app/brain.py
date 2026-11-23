import base64
import uuid
from collections.abc import Sequence

from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from app.catalog import CATALOG, DEFAULT_TIERS, TIERS, CatalogError, ModelSpec, Tier, tier_specs
from app.model import (
    Block,
    FakeModel,
    Image,
    Model,
    ModelError,
    ModelSet,
    Reply,
    TextStream,
    ToolCall,
    ToolSpec,
    provider_key,
    provider_key_name,
)
from app.runtime import on_cloud_run

_Message = SystemMessage | HumanMessage | AIMessage | ToolMessage


class NotConfiguredModel:
    """Stands in on Cloud Run when no model key is set. Every call fails, so the person sees it."""

    def __init__(self, spec: ModelSpec, missing: Sequence[str]) -> None:
        self.provider = spec.provider
        self.model_id = spec.model_id
        self.context_tokens = spec.context_tokens
        self.label = spec.label
        self._message = f"The model is not set up on this server (missing {', '.join(missing)})."

    def complete(self, prompt: str, blocks: list[Block], tools: Sequence[ToolSpec] = ()) -> Reply:
        raise ModelError(self._message)

    def count_tokens(self, prompt: str, blocks: list[Block]) -> int:
        raise ModelError(self._message)

    def stream(
        self, prompt: str, blocks: list[Block], tools: Sequence[ToolSpec] = ()
    ) -> TextStream:
        raise ModelError(self._message)


def open_model_for(spec: ModelSpec) -> Model:
    kwargs = dict(spec.init_kwargs)
    if spec.provider == "xai":
        # The xAI package reads XAI_API_KEY by itself, so the key Folio holds is passed in.
        kwargs["api_key"] = provider_key("xai")
    chat = init_chat_model(f"{spec.provider}:{spec.model_id}", **kwargs)
    return LangChainBrain(chat, spec)


def _not_configured() -> NotConfiguredModel:
    specs = tier_specs()
    missing = sorted({provider_key_name(spec.provider) for spec in specs.values()})
    return NotConfiguredModel(specs["standard"], missing)


def check_models() -> dict[Tier, ModelSpec] | None:
    # Reads the tier mapping and the keys without building a client. None means no mapped
    # provider has a key: development runs on fake models, and on Cloud Run every call fails.
    try:
        specs = tier_specs()
    except CatalogError as error:
        raise ModelError(str(error)) from None
    keyed = {spec.provider: provider_key(spec.provider) is not None for spec in specs.values()}
    if not any(keyed.values()):
        return None
    for tier in TIERS:
        provider = specs[tier].provider
        if not keyed[provider]:
            raise ModelError(f"the {tier} tier uses {provider}, but its API key is not set")
    return specs


def open_model_set() -> ModelSet:
    specs = check_models()
    if specs is None:
        # A canned reply is fine on a laptop. On Cloud Run it would pass for a real answer.
        if on_cloud_run():
            return ModelSet.single(_not_configured())
        return ModelSet.single(FakeModel(reply="Noted."))
    return ModelSet(
        strong=open_model_for(specs["strong"]),
        standard=open_model_for(specs["standard"]),
        light=open_model_for(specs["light"]),
    )


class LangChainBrain:
    def __init__(self, chat: object, spec: ModelSpec | None = None) -> None:
        chosen = spec if spec is not None else CATALOG[DEFAULT_TIERS["strong"]]
        self._chat = chat
        self.provider = chosen.provider
        self.model_id = chosen.model_id
        self.context_tokens = chosen.context_tokens
        self.label = chosen.label

    def complete(
        self,
        prompt: str,
        blocks: list[Block],
        tools: Sequence[ToolSpec] = (),
    ) -> Reply:
        try:
            message = self._bound(tools).invoke(self._messages(prompt, blocks))  # type: ignore[attr-defined]
        except ModelError:
            raise
        except Exception as error:
            raise ModelError(str(error)) from None
        return _reply(message, _text(message))

    def stream(
        self,
        prompt: str,
        blocks: list[Block],
        tools: Sequence[ToolSpec] = (),
    ) -> "_ChatStream":
        try:
            chat = self._bound(tools)
        except ModelError:
            raise
        except Exception as error:
            raise ModelError(str(error)) from None
        return _ChatStream(chat, self._messages(prompt, blocks))

    def _bound(self, tools: Sequence[ToolSpec]) -> object:
        if not tools:
            return self._chat
        return self._chat.bind_tools(  # type: ignore[attr-defined]
            [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.schema,
                    },
                }
                for tool in tools
            ]
        )

    def count_tokens(self, prompt: str, blocks: list[Block]) -> int:
        text = "\n".join([prompt, *(block.text for block in blocks)])
        try:
            counted = self._chat.get_num_tokens(text)  # type: ignore[attr-defined]
        except ModelError:
            raise
        except Exception as error:
            raise ModelError(str(error)) from None
        if counted is None:
            raise ModelError("token count is missing")
        return int(counted)

    def _messages(
        self,
        prompt: str,
        blocks: list[Block],
    ) -> list[_Message]:
        messages: list[_Message] = [SystemMessage(content=prompt)]
        pending: list[Image] = []
        for block in blocks:
            if block.role != "tool":
                # Every tool result must stay directly after the call that asked for it, so
                # images wait until the run of tool results ends.
                _flush_images(messages, pending)
            if block.role == "person":
                messages.append(HumanMessage(content=block.text))
            elif block.role == "assistant":
                messages.append(
                    AIMessage(
                        content=block.text,
                        tool_calls=[
                            {
                                "id": call.id,
                                "name": call.name,
                                "args": call.arguments,
                                "type": "tool_call",
                            }
                            for call in block.tool_calls
                        ],
                    )
                )
            elif block.role == "tool":
                messages.append(ToolMessage(content=block.text, tool_call_id=block.call_id or ""))
                pending.extend(block.images)
            else:
                raise ValueError("block role is not allowed")
        _flush_images(messages, pending)
        return messages


def _flush_images(messages: list[_Message], pending: list[Image]) -> None:
    if not pending:
        return
    content: list[str | dict] = [
        {"type": "text", "text": "The image from the file that was just read:"}
    ]
    content.extend(
        {
            "type": "image",
            "base64": base64.b64encode(image.data).decode("ascii"),
            "mime_type": image.media_type,
        }
        for image in pending
    )
    messages.append(HumanMessage(content=content))
    pending.clear()


class _ChatStream:
    def __init__(
        self,
        chat: object,
        messages: list[_Message],
    ) -> None:
        self._chat = chat
        self._messages = messages
        self._total: object = None
        self._parts: list[str] = []
        self._usage = Reply("", None, None, None)
        self._done = False

    def __iter__(self):
        try:
            chunks = self._chat.stream(self._messages)  # type: ignore[attr-defined]
        except ModelError:
            raise
        except Exception as error:
            raise ModelError(str(error)) from None
        try:
            for chunk in chunks:
                # A tool call arrives in pieces, so the pieces are added before it is read.
                self._total = chunk if self._total is None else self._total + chunk  # type: ignore[operator]
                text = _text(chunk)
                if text != "":
                    self._parts.append(text)
                    yield text
                if getattr(chunk, "usage_metadata", None) is not None:
                    self._usage = _reply(chunk, "".join(self._parts))
        except ModelError:
            raise
        except Exception as error:
            raise ModelError(str(error)) from None
        self._done = True

    def reply(self) -> Reply:
        text = "".join(self._parts)
        if not self._done:
            return Reply(text, None, None, None)
        return Reply(
            text,
            self._usage.input_tokens,
            self._usage.output_tokens,
            self._usage.total_tokens,
            _tool_calls(self._total),
        )


def _tool_calls(message: object) -> tuple[ToolCall, ...]:
    calls: list[ToolCall] = []
    for attribute, unreadable in (("tool_calls", False), ("invalid_tool_calls", True)):
        raw = getattr(message, attribute, None)
        if not isinstance(raw, list):
            continue
        for item in raw:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            if not isinstance(name, str) or name == "":
                continue
            arguments = item.get("args")
            calls.append(
                ToolCall(
                    # The tool result must name its call, so a call without an id is given one.
                    id=str(item.get("id") or f"call_{uuid.uuid4().hex}"),
                    name=name,
                    arguments=dict(arguments) if isinstance(arguments, dict) else {},
                    unreadable=unreadable,
                )
            )
    return tuple(calls)


def _text(message: object) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for item in content:
        if isinstance(item, str):
            parts.append(item)
            continue
        if not isinstance(item, dict):
            continue
        kind = item.get("type")
        if kind in ("thinking", "reasoning"):
            continue
        text = item.get("text")
        if isinstance(text, str):
            parts.append(text)
    return "".join(parts)


def _reply(message: object, text: str) -> Reply:
    meta = getattr(message, "usage_metadata", None)
    calls = _tool_calls(message)
    if meta is None:
        return Reply(text, None, None, None, calls)
    return Reply(
        text,
        _count(meta, "input_tokens"),
        _count(meta, "output_tokens"),
        _count(meta, "total_tokens"),
        calls,
    )


def _count(meta: object, name: str) -> int | None:
    if isinstance(meta, dict):
        if name not in meta:
            return None
        value = meta[name]
    else:
        if not hasattr(meta, name):
            return None
        value = getattr(meta, name)
    if value is None:
        return None
    return int(value)
