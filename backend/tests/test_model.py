import importlib.util
import threading

import pytest
from app.brain import LangChainBrain
from app.loop import LOOP, ask
from app.model import (
    Block,
    FakeModel,
    ModelError,
    ModelSet,
    Reply,
    ToolCall,
    ToolSpec,
    open_model,
    open_models,
)
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage


class _Chat:
    def __init__(
        self,
        message: AIMessage,
        tokens: int | None = 6,
        chunks: list[AIMessageChunk] | None = None,
        error: BaseException | None = None,
    ) -> None:
        self.message = message
        self.tokens = tokens
        self.chunks = chunks if chunks is not None else []
        self.error = error
        self.sent: list[object] = []

    def invoke(self, messages: list[object]) -> AIMessage:
        self.sent.append(messages)
        if self.error is not None and not self.chunks:
            raise self.error
        return self.message

    def stream(self, messages: list[object]):
        self.sent.append(messages)
        if self.error is not None:
            raise self.error
        yield from self.chunks

    def get_num_tokens(self, text: str) -> int | None:
        if self.tokens is None:
            raise RuntimeError("token count is missing")
        return self.tokens


def _blocks() -> list[Block]:
    return [
        Block(role="person", text="hello"),
        Block(role="assistant", text="hi"),
    ]


def test_fake_returns_configured_reply_and_scripted_count() -> None:
    model = FakeModel(reply="hello", token_count=4)
    blocks = _blocks()
    assert model.complete("system", blocks) == Reply(
        text="hello",
        input_tokens=None,
        output_tokens=None,
        total_tokens=None,
    )
    assert model.count_tokens("system", blocks) == 4
    assert FakeModel().count_tokens("system", []) == 1
    counted = FakeModel(reply="hello", input_tokens=2, output_tokens=3, total_tokens=5)
    assert counted.complete("system", blocks) == Reply(
        text="hello",
        input_tokens=2,
        output_tokens=3,
        total_tokens=5,
    )
    zeros = FakeModel(reply="z", input_tokens=0, output_tokens=0, total_tokens=0)
    assert zeros.complete("system", []) == Reply(
        text="z",
        input_tokens=0,
        output_tokens=0,
        total_tokens=0,
    )


def test_block_role_must_be_person_or_assistant() -> None:
    with pytest.raises(ValueError):
        Block(role="user", text="no")  # type: ignore[arg-type]


_KEYS = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GROK_AI_API_KEY")
_TIER_ENVS = ("FOLIO_MODEL_STRONG", "FOLIO_MODEL_STANDARD", "FOLIO_MODEL_LIGHT")


@pytest.fixture(autouse=True)
def _clean_model_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (*_KEYS, *_TIER_ENVS):
        monkeypatch.delenv(name, raising=False)


def _record_builds(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict[str, object]]]:
    calls: list[tuple[str, dict[str, object]]] = []

    def build(model: str, **kwargs: object) -> object:
        calls.append((model, kwargs))
        return object()

    monkeypatch.setattr("app.brain.init_chat_model", build)
    return calls


def test_model_set_single_uses_one_model_for_every_tier() -> None:
    model = FakeModel(reply="x")
    models = ModelSet.single(model)
    assert models.strong is model
    assert models.standard is model
    assert models.light is model


def test_for_tier_returns_the_tier_model() -> None:
    strong, standard, light = FakeModel(), FakeModel(), FakeModel()
    models = ModelSet(strong=strong, standard=standard, light=light)
    assert models.for_tier("strong") is strong
    assert models.for_tier("standard") is standard
    assert models.for_tier("light") is light


def test_open_model_set_builds_one_brain_per_tier(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic")
    monkeypatch.setenv("FOLIO_MODEL_LIGHT", "anthropic:claude-haiku-5-5")
    calls = _record_builds(monkeypatch)
    models = open_models()
    assert isinstance(models.strong, LangChainBrain)
    assert models.strong.provider == "openai"
    assert models.light.provider == "anthropic"
    assert models.light.model_id == "claude-haiku-5-5"
    assert models.light.label == "Haiku"
    assert "anthropic:claude-haiku-5-5" in [name for name, _ in calls]
    assert len(calls) == 3


def test_open_model_set_without_any_key_returns_fakes() -> None:
    models = open_models()
    assert isinstance(models.strong, FakeModel)
    assert isinstance(models.standard, FakeModel)
    assert isinstance(models.light, FakeModel)
    noted = models.strong.complete("prompt", [])
    assert noted.text == "Noted."
    assert list(models.strong.stream("prompt", [])) == ["Noted."]


def test_a_blank_key_counts_as_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "   ")
    monkeypatch.setenv("GEMINI_API_KEY", "other-key")
    assert isinstance(open_model(), FakeModel)


def test_open_model_set_with_one_missing_key_names_the_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    monkeypatch.setenv("FOLIO_MODEL_LIGHT", "anthropic:claude-haiku-5-5")
    _record_builds(monkeypatch)
    with pytest.raises(ModelError) as raised:
        open_models()
    assert "anthropic" in str(raised.value)
    assert "light" in str(raised.value)


def test_a_bad_tier_mapping_is_a_model_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FOLIO_MODEL_LIGHT", "openai:nothing")
    with pytest.raises(ModelError):
        open_models()


def test_open_model_is_the_standard_tier(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    _record_builds(monkeypatch)
    model = open_model()
    assert isinstance(model, LangChainBrain)
    assert model.model_id == "gpt-6.1-terra"


def test_open_model_with_a_key_does_not_call_the_api(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-value")
    calls = _record_builds(monkeypatch)
    model = open_model()
    assert isinstance(model, LangChainBrain)
    names = {name: kwargs for name, kwargs in calls}
    assert names["openai:gpt-6.1-sol"]["reasoning_effort"] == "medium"


def test_a_provider_no_tier_uses_needs_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic")
    _record_builds(monkeypatch)
    assert isinstance(open_models().strong, LangChainBrain)


def test_an_xai_tier_passes_the_key_as_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    monkeypatch.setenv("GROK_AI_API_KEY", "test-grok")
    monkeypatch.setenv("FOLIO_MODEL_STANDARD", "xai:grok-4.3")
    calls = _record_builds(monkeypatch)
    open_models()
    grok = [kwargs for name, kwargs in calls if name == "xai:grok-4.3"]
    assert len(grok) == 1
    assert grok[0]["api_key"] == "test-grok"


def test_langchain_sends_the_prompt_and_blocks() -> None:
    chat = _Chat(AIMessage(content="answer"))
    model = LangChainBrain(chat)
    reply = model.complete("system prompt", _blocks())
    counted = model.count_tokens("system prompt", _blocks())
    assert reply.text == "answer"
    assert counted == 6
    sent = chat.sent[0]
    assert sent[0].content == "system prompt"
    assert [type(item).__name__ for item in sent] == ["SystemMessage", "HumanMessage", "AIMessage"]
    assert sent[1].content == "hello"
    assert sent[2].content == "hi"


def test_usage_metadata_maps_provider_fields() -> None:
    message = AIMessage(
        content=[
            {"type": "thinking", "thinking": "hidden"},
            {"type": "text", "text": "answer"},
        ],
        usage_metadata={"input_tokens": 2, "output_tokens": 3, "total_tokens": 9},
    )
    model = LangChainBrain(_Chat(message))
    assert model.complete("system", _blocks()) == Reply(
        text="answer",
        input_tokens=2,
        output_tokens=3,
        total_tokens=9,
    )


def test_zero_counts_stay_zero() -> None:
    message = AIMessage(
        content="answer",
        usage_metadata={"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
    )
    model = LangChainBrain(_Chat(message, tokens=0))
    assert model.complete("system", _blocks()) == Reply(
        text="answer",
        input_tokens=0,
        output_tokens=0,
        total_tokens=0,
    )
    assert model.count_tokens("system", _blocks()) == 0


def test_missing_usage_is_none() -> None:
    model = LangChainBrain(_Chat(AIMessage(content="answer")))
    assert model.complete("system", _blocks()) == Reply(
        text="answer",
        input_tokens=None,
        output_tokens=None,
        total_tokens=None,
    )


def test_partial_usage_leaves_absent_fields_none() -> None:
    message = type("Message", (), {"content": "answer", "usage_metadata": {"input_tokens": 8}})()
    model = LangChainBrain(_Chat(message))
    assert model.complete("system", _blocks()) == Reply(
        text="answer",
        input_tokens=8,
        output_tokens=None,
        total_tokens=None,
    )


def test_missing_token_count_is_an_error() -> None:
    model = LangChainBrain(_Chat(AIMessage(content="answer"), tokens=None))
    with pytest.raises(ModelError):
        model.count_tokens("system", _blocks())


def test_model_error_cannot_contain_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-value")
    error = ModelError("failed with test-key-value in the text")
    assert "test-key-value" not in str(error)
    assert error.__cause__ is None


def test_the_loop_calls_the_model() -> None:
    model = FakeModel(reply="from-the-graph", input_tokens=1, output_tokens=2, total_tokens=3)
    reply = ask(model, "system", _blocks())
    assert reply.text == "from-the-graph"
    assert reply.input_tokens == 1
    assert "model" in LOOP.get_graph().nodes


def test_fake_stream_waits_between_chunks_and_leaves_missing_usage_none() -> None:
    gate = threading.Event()
    model = FakeModel(chunks=("left", "right"), pauses=(gate,))
    stream = model.stream("system", _blocks())
    found = iter(stream)
    assert next(found) == "left"
    holder: list[str] = []

    def pull() -> None:
        holder.append(next(found))

    worker = threading.Thread(target=pull)
    worker.start()
    worker.join(0.1)
    assert worker.is_alive()
    gate.set()
    worker.join(1)
    assert holder == ["right"]
    with pytest.raises(StopIteration):
        next(found)
    assert stream.reply() == Reply(
        text="leftright",
        input_tokens=None,
        output_tokens=None,
        total_tokens=None,
    )


def test_fake_stream_closed_early_does_not_invent_zero_usage() -> None:
    gate = threading.Event()
    model = FakeModel(
        chunks=("left", "right"),
        pauses=(gate,),
        input_tokens=4,
        output_tokens=5,
        total_tokens=9,
    )
    stream = model.stream("system", _blocks())
    found = iter(stream)
    assert next(found) == "left"
    found.close()
    reply = stream.reply()
    assert reply.text == "left"
    assert reply.input_tokens is None
    assert reply.output_tokens is None
    assert reply.total_tokens is None
    gate.set()


def test_fake_stream_keeps_a_finished_zero_count() -> None:
    model = FakeModel(chunks=("hi",), input_tokens=0, output_tokens=0, total_tokens=0)
    stream = model.stream("system", _blocks())
    assert list(stream) == ["hi"]
    assert stream.reply() == Reply(
        text="hi",
        input_tokens=0,
        output_tokens=0,
        total_tokens=0,
    )


def test_langchain_stream_keeps_text_and_usage() -> None:
    chunks = [
        AIMessageChunk(content="hel"),
        AIMessageChunk(
            content=[{"type": "thinking", "thinking": "hidden"}, {"type": "text", "text": "lo"}],
            usage_metadata={"input_tokens": 2, "output_tokens": 3, "total_tokens": 9},
        ),
    ]
    chat = _Chat(AIMessage(content="unused"), chunks=chunks)
    stream = LangChainBrain(chat).stream("system prompt", _blocks())
    assert list(stream) == ["hel", "lo"]
    assert stream.reply() == Reply(
        text="hello",
        input_tokens=2,
        output_tokens=3,
        total_tokens=9,
    )
    sent = chat.sent[0]
    assert sent[0].content == "system prompt"
    assert sent[1].content == "hello"
    assert sent[2].content == "hi"


def test_langchain_stream_missing_usage_is_none() -> None:
    chat = _Chat(AIMessage(content="answer"), chunks=[AIMessageChunk(content="answer")])
    stream = LangChainBrain(chat).stream("system", _blocks())
    assert list(stream) == ["answer"]
    assert stream.reply() == Reply(
        text="answer",
        input_tokens=None,
        output_tokens=None,
        total_tokens=None,
    )


def test_langchain_stream_zero_counts_stay_zero() -> None:
    chunk = AIMessageChunk(
        content="answer",
        usage_metadata={"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
    )
    stream = LangChainBrain(_Chat(AIMessage(content="answer"), chunks=[chunk])).stream(
        "system",
        _blocks(),
    )
    assert list(stream) == ["answer"]
    assert stream.reply() == Reply(
        text="answer",
        input_tokens=0,
        output_tokens=0,
        total_tokens=0,
    )


def test_langchain_stream_failure_hides_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-value")
    chat = _Chat(
        AIMessage(content="answer"),
        error=RuntimeError("authorization failed for test-key-value"),
    )
    with pytest.raises(ModelError) as caught:
        list(LangChainBrain(chat).stream("system", _blocks()))
    assert "test-key-value" not in str(caught.value)
    assert caught.value.__cause__ is None
    assert caught.value.__suppress_context__ is True


def test_provider_failure_hides_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-value")

    class _Failing:
        def invoke(self, messages: list[object]) -> AIMessage:
            raise RuntimeError("authorization failed for test-key-value")

        def get_num_tokens(self, text: str) -> int:
            return 1

    model = LangChainBrain(_Failing())
    with pytest.raises(ModelError) as caught:
        model.complete("system", _blocks())
    assert "test-key-value" not in str(caught.value)
    assert caught.value.__cause__ is None
    assert caught.value.__suppress_context__ is True


class _ToolChat(_Chat):
    def __init__(self, message: AIMessage, chunks: list[AIMessageChunk] | None = None) -> None:
        super().__init__(message, chunks=chunks)
        self.bound: list[object] = []

    def bind_tools(self, tools: list[object]) -> "_ToolChat":
        self.bound = list(tools)
        return self


_RENAME = ToolSpec(
    name="rename_thread",
    description="Rename a thread.",
    schema={"type": "object", "properties": {"name": {"type": "string"}}},
)


def test_block_allows_tool_role_with_call_id() -> None:
    block = Block(role="tool", text='{"ok": true}', call_id="c1")
    assert block.call_id == "c1"
    assert block.tool_calls == ()


def test_fake_model_plays_a_script_then_falls_back() -> None:
    call = ToolCall(id="c1", name="list_threads", arguments={})
    model = FakeModel(reply="done", script=(Reply("", 1, 1, 2, (call,)),))
    first = model.stream("p", [], (ToolSpec("list_threads", "d", {}),))
    assert list(first) == []
    assert first.reply().tool_calls == (call,)
    assert first.reply().total_tokens == 2
    second = model.stream("p", [])
    assert list(second) == ["done"]
    assert second.reply().tool_calls == ()
    assert model.seen[0][1][0].name == "list_threads"
    assert model.seen[1][1] == ()


def test_fake_model_script_text_streams_as_one_chunk() -> None:
    model = FakeModel(script=(Reply("Renamed.", 1, 1, 2),))
    assert list(model.stream("p", [])) == ["Renamed."]
    assert FakeModel(script=(Reply("Renamed.", 1, 1, 2),)).complete("p", []).text == "Renamed."


def test_brain_maps_tool_blocks_to_langchain_messages() -> None:
    chat = _ToolChat(AIMessage(content="ok"))
    call = ToolCall(id="c1", name="rename_thread", arguments={"name": "Tax"})
    LangChainBrain(chat).complete(
        "p",
        [
            Block(role="person", text="rename it"),
            Block(role="assistant", text="", tool_calls=(call,)),
            Block(role="tool", text='{"ok": true}', call_id="c1"),
        ],
    )
    sent = chat.sent[0]
    assert isinstance(sent[2], AIMessage)
    assert sent[2].tool_calls[0]["id"] == "c1"
    assert sent[2].tool_calls[0]["name"] == "rename_thread"
    assert sent[2].tool_calls[0]["args"] == {"name": "Tax"}
    assert isinstance(sent[3], ToolMessage)
    assert sent[3].tool_call_id == "c1"
    assert sent[3].content == '{"ok": true}'


def test_brain_binds_tools_and_reads_tool_calls() -> None:
    chat = _ToolChat(
        AIMessage(
            content="",
            tool_calls=[{"id": "c1", "name": "rename_thread", "args": {"name": "Tax"}}],
        )
    )
    reply = LangChainBrain(chat).complete("p", _blocks(), (_RENAME,))
    assert reply.tool_calls == (ToolCall("c1", "rename_thread", {"name": "Tax"}),)
    assert chat.bound == [
        {
            "type": "function",
            "function": {
                "name": "rename_thread",
                "description": "Rename a thread.",
                "parameters": _RENAME.schema,
            },
        }
    ]


def test_brain_does_not_bind_when_there_are_no_tools() -> None:
    chat = _ToolChat(AIMessage(content="ok"))
    LangChainBrain(chat).complete("p", _blocks())
    assert chat.bound == []


def test_brain_stream_joins_a_tool_call_that_arrives_in_pieces() -> None:
    chunks = [
        AIMessageChunk(
            content="",
            tool_call_chunks=[{"id": "c1", "name": "rename_thread", "args": '{"na', "index": 0}],
        ),
        AIMessageChunk(
            content="",
            tool_call_chunks=[{"id": None, "name": None, "args": 'me": "Tax"}', "index": 0}],
            usage_metadata={"input_tokens": 3, "output_tokens": 2, "total_tokens": 5},
        ),
    ]
    chat = _ToolChat(AIMessage(content=""), chunks=chunks)
    stream = LangChainBrain(chat).stream("p", _blocks(), (_RENAME,))
    assert list(stream) == []
    reply = stream.reply()
    assert reply.tool_calls == (ToolCall("c1", "rename_thread", {"name": "Tax"}),)
    assert reply.total_tokens == 5


def test_brain_keeps_a_tool_call_whose_arguments_cannot_be_read() -> None:
    chat = _ToolChat(
        AIMessage(
            content="",
            invalid_tool_calls=[
                {"id": "c9", "name": "rename_thread", "args": '{"name": ', "error": "bad json"}
            ],
        )
    )
    reply = LangChainBrain(chat).complete("p", _blocks(), (_RENAME,))
    assert len(reply.tool_calls) == 1
    call = reply.tool_calls[0]
    assert (call.id, call.name, call.arguments) == ("c9", "rename_thread", {})
    assert call.unreadable is True


def test_brain_gives_a_tool_call_an_id_when_the_provider_sent_none() -> None:
    chat = _ToolChat(
        AIMessage(content="", tool_calls=[{"id": None, "name": "list_threads", "args": {}}])
    )
    reply = LangChainBrain(chat).complete("p", _blocks(), (_RENAME,))
    assert reply.tool_calls[0].id != ""


def test_on_cloud_run_a_missing_key_fails_every_call(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("K_SERVICE", "folio-api")

    model = open_model()

    assert not isinstance(model, FakeModel)
    with pytest.raises(ModelError):
        model.complete("prompt", [])
    with pytest.raises(ModelError):
        list(model.stream("prompt", []))


def test_on_cloud_run_with_no_key_every_tier_fails_and_names_the_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("K_SERVICE", "folio-api")

    models = open_models()

    for tier in ("strong", "standard", "light"):
        model = models.for_tier(tier)
        assert not isinstance(model, FakeModel)
        with pytest.raises(ModelError) as raised:
            model.count_tokens("prompt", [])
        assert "OPENAI_API_KEY" in str(raised.value)
    assert models.standard.model_id == "gpt-6.1-terra"


@pytest.mark.parametrize("package", ["langchain_openai", "langchain_anthropic", "langchain_xai"])
def test_each_catalog_provider_package_is_installed(package: str) -> None:
    # The tests stub init_chat_model, so a missing package would only show on a real call.
    assert importlib.util.find_spec(package) is not None, (
        f"the model catalog offers a provider whose package is not installed: {package}"
    )


def test_check_models_passes_with_no_keys() -> None:
    from app.brain import check_models

    check_models()


def test_check_models_passes_with_every_mapped_key(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.brain import check_models

    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic")
    monkeypatch.setenv("FOLIO_MODEL_LIGHT", "anthropic:claude-haiku-5-5")
    calls = _record_builds(monkeypatch)
    check_models()
    assert calls == []


def test_check_models_refuses_a_value_not_in_the_catalog(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.brain import check_models

    monkeypatch.setenv("FOLIO_MODEL_STANDARD", "openai:nothing")
    with pytest.raises(ModelError) as raised:
        check_models()
    assert "FOLIO_MODEL_STANDARD" in str(raised.value)


def test_check_models_refuses_a_partly_keyed_mapping(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.brain import check_models

    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    monkeypatch.setenv("FOLIO_MODEL_STRONG", "xai:grok-4.7")
    calls = _record_builds(monkeypatch)
    with pytest.raises(ModelError) as raised:
        check_models()
    assert "xai" in str(raised.value)
    assert "strong" in str(raised.value)
    assert calls == []
