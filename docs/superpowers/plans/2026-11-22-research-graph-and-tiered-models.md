# Research graph and tiered models Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Research runs as a LangGraph graph with a planning step, and each step runs on a tier (strong, standard, light) that configuration maps to an OpenAI or Anthropic model.

**Architecture:** A small catalog lists supported models with their prices. Configuration maps three tiers to catalog entries, and a `ModelSet` hands each graph node the model for its tier. The research loop in `backend/app/research.py` becomes a three-node graph (plan, research, write) that keeps every code-enforced limit. In a chat the person confirms a plan before the run starts, so the run never pauses.

**Tech Stack:** Python 3.13, LangGraph, LangChain chat models (`langchain-openai`, `langchain-anthropic`), psycopg, pytest, ruff, Next.js and TypeScript for the banner.

**Spec:** `docs/superpowers/specs/2026-11-22-research-graph-and-tiered-models-design.md`. Also read `docs/product/research.md` and `docs/product/models.md`.

## Global Constraints

- Limits stay in code and unchanged: 20 sources, 25 searches, 60 steps, reading stops at 25 minutes, the run at 30 minutes.
- A run opens only an address that a search result or an opened page showed it. A separate call writes each page digest.
- A run does not stop to ask a question once started. The plan is confirmed before it starts.
- One usage record per model call (operation `research`, with the run id), carrying that call's own provider and model. One record per search.
- The person sees the running model and cannot choose it. No per-user model setting anywhere.
- Python runs through uv from `backend/`: `uv run pytest ...`, `uv run ruff check .`. Tests that touch the database need the local Postgres from the README.
- No em dashes in code, comments, docs, or commit messages. No AI or Claude attribution anywhere, including commit trailers. Commits are authored as the user.
- Do not push, deploy, or run Terraform. Infra edits in Task 8 are written but not applied.

## Review Focus

1. Only one provider key is set while the tiers map to both providers: fail at open with a plain error naming the provider and tier, never in the middle of a run (Task 2).
2. The graph recursion limit: LangGraph stops at 25 steps by default, but a run may take 60 research steps. A run that uses all 60 must still reach the write node (Task 7).
3. The usage cap, an admin stop, or a cancel arriving before the plan call: the run ends as it does today, with no plan call made after the verdict (Task 7).
4. The plan model call raises or returns nothing: a raise follows the existing retry path, an empty plan lets the run go on without a plan (Tasks 5 and 7).
5. A plan sent to `start_research` that is empty, over the length limit, or has a null character is refused as invalid, and a missing plan still starts a run (Task 3).

---

### Task 1: Model catalog and tier map

**Files:**
- Create: `backend/app/catalog.py`
- Test: `backend/tests/test_catalog.py`

**Interfaces:**
- Produces:
  - `Tier = Literal["strong", "standard", "light"]` and `TIERS: tuple[Tier, ...]`.
  - `ModelSpec` frozen dataclass: `provider: Literal["openai", "anthropic", "xai"]`, `model_id: str`, `label: str`, `context_tokens: int`, `input_price: Decimal`, `output_price: Decimal` (USD per token, short-context list price), `init_kwargs: Mapping[str, object]`.
  - `CATALOG: dict[str, ModelSpec]` keyed `"provider:model_id"`.
  - `DEFAULT_TIERS: dict[Tier, str]`.
  - `class CatalogError(Exception)`.
  - `tier_specs(env: Mapping[str, str] | None = None) -> dict[Tier, ModelSpec]`: reads `FOLIO_MODEL_STRONG`, `FOLIO_MODEL_STANDARD`, `FOLIO_MODEL_LIGHT` (value is a catalog key), falls back to `DEFAULT_TIERS`, uses `os.environ` when `env` is None.
  - `spec_for(provider: str, model_id: str) -> ModelSpec | None`.

- [ ] **Step 1: Write the failing tests** in `test_catalog.py`:
  - `test_default_tiers_use_catalog_entries`: every value in `DEFAULT_TIERS` is a key of `CATALOG`, and `tier_specs({})` returns a spec for each of the three tiers.
  - `test_env_overrides_one_tier`: `tier_specs({"FOLIO_MODEL_LIGHT": "anthropic:claude-haiku-5-5"})["light"].provider == "anthropic"` while `strong` is unchanged.
  - `test_unknown_model_is_refused`: `tier_specs({"FOLIO_MODEL_STRONG": "openai:nope"})` raises `CatalogError` and the message contains `FOLIO_MODEL_STRONG`.
  - `test_prices_are_per_token`: for each spec `0 < input_price < Decimal("0.0001")` and `output_price >= input_price`.
  - `test_spec_for`: `spec_for("openai", "gpt-6.1-sol")` is the catalog entry, `spec_for("openai", "x")` is None.
- [ ] **Step 2: Run to confirm failure.** `uv run pytest tests/test_catalog.py -v`. Expected: FAIL, `ModuleNotFoundError: app.catalog`.
- [ ] **Step 3: Implement `catalog.py`** with these entries (prices are per million tokens in the source and divided by 1,000,000 in code):

  | key | label | context | input / output | init_kwargs |
  | --- | --- | --- | --- | --- |
  | `openai:gpt-6.1-sol` | Sol | 1,050,000 | $2 / $10 | `reasoning_effort: "medium"` |
  | `openai:gpt-6.1-terra` | Terra | 1,050,000 | $1 / $5 | `reasoning_effort: "low"` |
  | `openai:gpt-6-luna` | Luna | 1,050,000 | $0.10 / $0.50 | `reasoning_effort: "low"` |
  | `anthropic:claude-sonnet-5-5` | Sonnet | 1,000,000 | $2 / $10 | none |
  | `anthropic:claude-haiku-5-5` | Haiku | 1,000,000 | $0.10 / $0.50 | none |

  | `xai:grok-4.7` | Grok 4.7 | 500,000 | $2 / $6 | none |
  | `xai:grok-4.3` | Grok 4.3 | 1,000,000 | $1.25 / $2.50 | none |

  The Grok rows come from `docs.x.ai/docs/models`; the pricing page `x.ai/api#pricing` returned a 403 to the fetch, so confirm the figures there. Above 200K tokens xAI bills all tokens at a higher rate ($4 / $12 for Grok 4.7, $2.50 / $5 for Grok 4.3). `grok-build-0.1` ($1 / $2) is left out because it is not a general text model by its name, and no Grok model is cheap enough to be a light tier here. No default tier uses Grok: it is available through `FOLIO_MODEL_*` only, for example `xai:grok-4.7`.

  Claude Opus 5.5 is deliberately not in the catalog: the person ruled it out. The Anthropic mapping is therefore strong and standard `anthropic:claude-sonnet-5-5`, light `anthropic:claude-haiku-5-5`, set through the `FOLIO_MODEL_*` variables. Do not add Opus later without asking.

  `DEFAULT_TIERS`: strong `openai:gpt-6.1-sol`, standard `openai:gpt-6.1-terra`, light `openai:gpt-6-luna`. Gpt-6 Astra is not in the catalog: sources list it as the premium and most expensive OpenAI tier, not a cheap one. Add a comment above the table that the figures come from third-party price pages and that a request above 272K tokens (OpenAI) or 100K tokens (Haiku) costs more, so expected cost can be understated.
- [ ] **Step 4: Confirm the OpenAI ids and prices before relying on the defaults.** Ask the person to confirm `gpt-6.1-terra` (one source calls it retired) and `gpt-6-luna` against OpenAI's pricing page or a models list call with their key. If terra is not available, set the `standard` default to `openai:gpt-6.1-sol` and say so in the commit message body. Do not guess.
- [ ] **Step 5: Run `uv run pytest tests/test_catalog.py -v` and `uv run ruff check .`.** Expected: PASS.
- [ ] **Step 6: Commit.** `git add backend/app/catalog.py backend/tests/test_catalog.py` then `git commit -m "Add a model catalog and a tier map"`.

---

### Task 2: ModelSet, per-tier models, and usage prices from the catalog

**Files:**
- Modify: `backend/app/model.py` (remove `MODEL_ID`, `THINKING`, `CONTEXT_TOKENS`; add `ModelSet`, `open_models`; `open_model` returns the standard tier)
- Modify: `backend/app/brain.py` (`open_brain` replaced; `LangChainBrain` takes a spec)
- Modify: `backend/app/usage.py` (prices from the catalog)
- Modify: `backend/app/turn.py:39-46` (`_who` fallback uses the strong spec)
- Test: `backend/tests/test_model.py`, `backend/tests/test_usage.py`

**Interfaces:**
- Consumes: Task 1 (`Tier`, `ModelSpec`, `tier_specs`, `spec_for`).
- Produces:
  - `ModelSet` frozen dataclass in `model.py`: fields `strong`, `standard`, `light` (each a `Model`); `for_tier(tier: Tier) -> Model`; `ModelSet.single(model: Model) -> ModelSet` (all three tiers the same object).
  - `brain.open_model_for(spec: ModelSpec) -> Model` (a `LangChainBrain` whose `provider`, `model_id`, `context_tokens`, and new `label` come from the spec).
  - `brain.open_model_set() -> ModelSet`.
  - `model.open_models() -> ModelSet` (calls `open_model_set`), and `model.open_model() -> Model` returns `open_models().standard`, so chat and scheduled runs use the standard tier (the person's decision, to keep everyday cost down).
  - `model.provider_key(provider: str) -> str | None`: reads `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or `GROK_AI_API_KEY` (the name already in the person's `.env`; it is not the `XAI_API_KEY` that the xAI package reads by itself), stripped, None when empty. For `xai`, `open_model_for` passes the key to `init_chat_model` as `api_key=`. Never read or print the `.env` file itself. `_KEY_ENVS` already lists the names that `_without_key` redacts, so keep it covering both.

- [ ] **Step 1: Write the failing tests.**
  - `test_model.py::test_model_set_single_uses_one_model_for_every_tier` and `::test_for_tier_returns_the_tier_model`.
  - `::test_open_model_set_builds_one_brain_per_tier`: set both key env vars with `monkeypatch`, patch `app.brain.init_chat_model` to record its arguments and return a stub, set `FOLIO_MODEL_LIGHT=anthropic:claude-haiku-5-5`. Assert the strong brain has `provider == "openai"`, the light brain has `provider == "anthropic"`, `model_id == "claude-haiku-5-5"`, `label == "Haiku"`, and `init_chat_model` was called with `"anthropic:claude-haiku-5-5"`.
  - `::test_open_model_set_without_any_key_returns_fakes`: no keys set, every tier is a `FakeModel`.
  - `::test_open_model_set_with_one_missing_key_names_the_provider` (Review Focus 1): only `OPENAI_API_KEY` set and light mapped to Anthropic, `open_model_set()` raises `ModelError` whose message contains `anthropic` and `light`.
  - `::test_open_model_is_the_standard_tier`.
  - `::test_a_provider_no_tier_uses_needs_no_key`: with the default mapping and only OpenAI and Anthropic keys set, no `GROK_AI_API_KEY` is needed and `open_model_set()` succeeds.
  - `::test_an_xai_tier_passes_the_key_as_api_key`: map `FOLIO_MODEL_STANDARD=xai:grok-4.3`, set `GROK_AI_API_KEY`, and assert the patched `init_chat_model` received `"xai:grok-4.3"` and `api_key` equal to the set value (compare in the test, never print it).
  - `test_usage.py::test_expected_cost_for_an_anthropic_model`: `record_usage(... "anthropic", "claude-haiku-5-5", 1000, 100, 1100)` stores `expected_cost == Decimal("1000") * Decimal("0.10") / 1_000_000 + Decimal("100") * Decimal("0.50") / 1_000_000`. Keep the existing OpenAI cost test passing.
- [ ] **Step 2: Run them and confirm they fail.** `uv run pytest tests/test_model.py tests/test_usage.py -v`.
- [ ] **Step 3a: Add the xAI package.** `uv add langchain-xai` in `backend/` (changes `pyproject.toml` and `uv.lock`), so `init_chat_model("xai:...")` works. Before any tier is mapped to Grok in real use, ask the person to run one live call with their key to confirm tool calling works through this package, since the docs page does not say.
- [ ] **Step 3: Implement.** `ModelSet` and the key helpers in `model.py`. In `brain.py`, `open_model_for` calls `init_chat_model(f"{spec.provider}:{spec.model_id}", **spec.init_kwargs)`. `open_model_set` reads `tier_specs()`, converts `CatalogError` to `ModelError`, and applies the key rule: no key for any mapped provider returns `ModelSet.single(FakeModel(reply="Noted."))` (today's development behavior); a key missing for only some providers raises `ModelError` naming the provider and the tier. In `usage.py` replace `_PRICES` with a lookup through `spec_for(provider, model)`. Remove the three constants and fix each import found by `grep -rn "MODEL_ID\|THINKING\|CONTEXT_TOKENS\|brain.PROVIDER" app tests`.
- [ ] **Step 4: Run `uv run pytest -q` and `uv run ruff check .`.** Expected: PASS everywhere. The suite is the proof that nothing else leaned on the removed constants.
- [ ] **Step 5: Commit.** `git commit -am "Give each tier its own model and read prices from the catalog"`.

---

### Task 3: The plan travels with the run

**Files:**
- Modify: `backend/migrations/run.sql` (add `ALTER TABLE run ADD COLUMN IF NOT EXISTS plan text;` next to the existing `started_at` line)
- Modify: `backend/app/run.py` (`RunRow` gets a 13th element `plan: str | None`, `_COLUMNS` ends with `, plan`, `create_run(..., task, plan=None)`)
- Modify: `backend/app/operations.py` (`_StartResearch.plan`, `_start_research`, the operation description at line ~902)
- Modify: `backend/app/turn.py:62-67` (`RESEARCH` prompt)
- Test: `backend/tests/test_run.py`, `backend/tests/test_research_operations.py`, and any test that asserts the `RESEARCH` text

**Interfaces:**
- Produces: `create_run(connection, account_id, thread_id, schedule_id, kind, task, plan: str | None = None) -> RunRow | None`; `RunRow[12]` is the plan; `_PLAN_LIMIT = 6000` in `operations.py`; `_StartResearch` has `plan: str | None = None`.

- [ ] **Step 1: Write the failing tests.**
  - `test_run.py::test_create_run_stores_the_plan` and `::test_create_run_without_a_plan_stores_none`.
  - `test_research_operations.py::test_start_research_passes_the_plan_to_the_run`.
  - `::test_start_research_without_a_plan_still_starts` (Review Focus 5).
  - `::test_start_research_refuses_a_bad_plan`: parametrize over `""` after strip, `"x" * 6001`, and `"a\x00b"`; each returns the `invalid` refusal.
- [ ] **Step 2: Run and confirm failure.** `uv run pytest tests/test_run.py tests/test_research_operations.py -v`.
- [ ] **Step 3: Implement** the column, the tuple element, and the operation. A plan that is an empty string after strip is treated as invalid, not as missing. Search for code that unpacks a whole `RunRow` (`grep -n "RunRow" app/*.py`) and fix any destructuring.
- [ ] **Step 4: Change the `RESEARCH` prompt.** After the person asks for a report: make sure the question is understood, draft a short plan of 3 to 6 sub-questions and a one-line outline of the report, show it, and ask whether to go ahead or change it. Only after they say go, call `start_research` with the question in full and the approved plan. Keep the lines that say to tell the person it started and that the report appears in Reports, and the line that says not to do the research in the chat. The scheduled-run prompt at `scheduled.py:59` stays as it is, so a scheduled run starts research with no plan.
- [ ] **Step 5: Run `uv run pytest -q`.** Expected: PASS.
- [ ] **Step 6: Commit.** `git commit -am "Let the chat start research with a plan the person confirmed"`.

---

### Task 4: Show the running model in the banner

**Files:**
- Modify: `backend/migrations/run_activity.sql` (add `ALTER TABLE run_activity ADD COLUMN IF NOT EXISTS model text;`)
- Modify: `backend/app/run_activity.py`, `backend/app/main.py:940-975`
- Modify: `frontend/lib/api.ts:303-340`, `frontend/app/folio-app.tsx` (the component that renders the activity lines)
- Test: `backend/tests/test_run_activity.py`, `backend/tests/test_activity_route.py`

**Interfaces:**
- Produces: `record_activity(connection, account_id, run_id, kind, text, url=None, model: str | None = None)`; `ActivityRow = tuple[datetime, str, str, str | None, str | None]` (the last is the model label); the route's `items` entries gain `"model"` (string or null); TypeScript `ActivityLine` gains `model: string | null`.

- [ ] **Step 1: Write the failing tests.** `test_run_activity.py::test_a_line_keeps_its_model_label` (record with `model="Haiku"`, list returns it). `::test_a_line_without_a_model_lists_none`. `test_activity_route.py::test_items_carry_the_model` asserts the JSON has `"model": "Haiku"` and null for a line that has none.
- [ ] **Step 2: Run and confirm failure.** `uv run pytest tests/test_run_activity.py tests/test_activity_route.py -v`.
- [ ] **Step 3: Implement the backend.** Add the column, the parameter, the extra selected column, and the route field. In `research.py`, widen the `Activity` protocol methods and `_NoActivity` and `_ActivityLog` to `searched(self, query, model=None)`, `read(self, title, url, model=None)`, `skipped(self, url, model=None)`, and pass `model` through to `record_activity`. Nothing supplies a label yet; Task 6 does.
- [ ] **Step 4: Implement the frontend.** `activityLineFrom` reads `model` (string or null, anything else is null, never a rejected line). The banner shows the model label after the current line, for example `Reading Page title · Haiku`, and nothing when it is null. Match the existing banner markup and style.
- [ ] **Step 5: Verify.** `uv run pytest -q`, then from `frontend/`: `npm run typecheck` and `npm run lint`. Expected: all pass.
- [ ] **Step 6: Commit.** `git commit -am "Show which model is running in the research banner"`.

---

### Task 5: The plan function

**Files:**
- Create: `backend/app/research_plan.py`
- Test: `backend/tests/test_research_plan.py`

**Interfaces:**
- Produces: `PLAN_CHARS = 6000`; `PLAN_PROMPT: str`; `make_plan(complete: Callable[[str, list[Block], tuple[ToolSpec, ...]], Reply], question: str) -> str`. `complete` has the same shape `digest_page` already takes. Returns trimmed Markdown with 3 to 6 sub-questions and a one-line outline, cut to `PLAN_CHARS`, or `""` when the reply is empty.

- [ ] **Step 1: Write the failing tests.** `test_make_plan_returns_the_reply_text` (FakeModel replies "1. A\n2. B"). `test_make_plan_cuts_a_long_reply_to_the_limit`. `test_make_plan_of_an_empty_reply_is_empty`. `test_make_plan_sends_the_question_and_no_tools` (read the question from `FakeModel.seen`, and assert the tools tuple is empty). `test_make_plan_strips_null_characters`.
- [ ] **Step 2: Run and confirm failure.** `uv run pytest tests/test_research_plan.py -v`.
- [ ] **Step 3: Implement `make_plan`.** The prompt asks for 3 to 6 sub-questions the research must answer, then one line on how the report will be organized, in the language of the question, no preamble. Reuse `clean` from `app/web.py` for control characters.
- [ ] **Step 4: Run the tests and ruff.** Expected: PASS.
- [ ] **Step 5: Commit.** `git commit -am "Add the research plan function"`.

---

### Task 6: Tiers inside research, still one loop

**Files:**
- Modify: `backend/app/research.py` (`_Research`, `run_research`, `execute_research`, `Recorder`, `_UsageRecorder`, `_digest`, `_last_call`)
- Modify: the run handler that calls `execute_research` (find it with `grep -rn "execute_research" app`) so a research run receives a `ModelSet` from `open_models` and every other run kind keeps `open_model`
- Modify: `backend/app/research_worker.py`
- Test: `backend/tests/test_research.py`, `test_research_execute.py`, `test_research_activity.py`, `test_worker.py`

**Interfaces:**
- Consumes: Task 2 `ModelSet`, `Model` attributes `provider`, `model_id`, `label`; Task 4 activity `model` argument; Task 5 `make_plan`.
- Produces:
  - `run_research(question, *, models: ModelSet, search, opener, control, recorder, memory, system_prompt, elapsed, activity=None, plan: str | None = None) -> Outcome`.
  - `execute_research(run, models: ModelSet, search=None, opener=None) -> str`.
  - `Recorder.model_call(reply: Reply | None, model: Model) -> None`; `_UsageRecorder(account_id, email, run_id)` takes no model and derives provider and model from the one it is told about with `_who(model)`.
  - `_Research._complete(tier: Tier, prompt, blocks, tools) -> Reply`.

- [ ] **Step 1: Write the failing tests.** In `test_research.py` add a `_Tagged(FakeModel)` helper that sets `provider`, `model_id`, and `label`, and a `_models(strong, standard, light)` helper. Then:
  - `test_the_research_loop_runs_on_the_standard_tier`.
  - `test_page_digests_run_on_the_light_tier`.
  - `test_the_final_report_call_runs_on_the_strong_tier` (drive the run to its limit so `_last_call` fires).
  - `test_each_model_call_is_recorded_with_its_own_model`: a recorder fake collects `(reply, model)` and the three tags appear.
  - `test_activity_lines_carry_the_tier_label`: search lines carry the standard label, read lines the light label (update the fake `Activity` classes in `test_research_activity.py` to accept `model`).
  - Update every existing `run_research(model=...)` call in the research tests to `models=ModelSet.single(...)`. Existing assertions must not be loosened.
- [ ] **Step 2: Run and confirm failure.** `uv run pytest tests/test_research.py tests/test_research_execute.py tests/test_research_activity.py -v`.
- [ ] **Step 3: Implement.** The loop model calls use `standard`, `digest_page` gets a `complete` bound to `light`, `_last_call` uses `strong`. `_complete` records through `recorder.model_call(reply, model)` as it does now, including the `None` case on a raise. Pass the standard label to `activity.searched` and the light label to `activity.read` and `activity.skipped`. Thread `models` through `execute_research` and the handler.
- [ ] **Step 4: Run the whole suite and ruff.** `uv run pytest -q && uv run ruff check .`. Expected: PASS.
- [ ] **Step 5: Commit.** `git commit -am "Run each research call on the tier that suits it"`.

---

### Task 7: Research as a LangGraph graph

**Files:**
- Modify: `backend/app/research.py` (`_Research.run`, the tool list, `_RESEARCH_LINE`, `_RESEARCH_NUDGE`, `_WHY`)
- Test: `backend/tests/test_research.py`, `backend/tests/test_research_execute.py`

**Interfaces:**
- Consumes: Task 5 `make_plan`, Task 6 `_complete(tier, ...)`.
- Produces:
  - A `StateGraph` with state `class _State(TypedDict, total=False)`: `reason: str`, `outcome: Outcome`.
  - Nodes `plan`, `research`, `write`. Edges: START to `plan`; `plan` to END when the state has an `outcome`, else to `research`; `research` to END on an `outcome`, to `write` when it set a `reason`, otherwise back to `research`; `write` to END.
  - `_DONE_SPEC = ToolSpec("finish_reading", ...)` with one string argument `reason`, replacing `submit_report` in the research loop's tool list. `submit_report` stays available to the write node only.
  - `_Research.run()` compiles the graph and invokes it with `config={"recursion_limit": MAX_STEPS + 10}`.

- [ ] **Step 1: Write the failing tests.**
  - `test_a_run_without_a_plan_makes_one_on_the_strong_tier`: the strong model's first call is the plan prompt; the standard model's first message contains the plan text.
  - `test_a_run_with_a_plan_does_not_plan_again`: no plan call on strong, and the standard model sees the given plan.
  - `test_finish_reading_goes_to_the_write_node`: standard calls `finish_reading`, strong's next call has only `submit_report`, and the outcome is `ready` with the strong model's report.
  - `test_the_standard_tier_cannot_submit`: `submit_report` is not in the tools the standard model is offered.
  - `test_a_run_of_sixty_steps_still_writes_the_report` (Review Focus 2): script 60 tool replies on the standard model, using a read-only knowledge tool that does not count against searches or sources, and expect a `ready` outcome with stop reason `steps`.
  - `test_a_cap_before_the_plan_makes_no_plan_call` and `test_a_cancel_before_the_plan_makes_no_plan_call` (Review Focus 3): the strong model's `seen` list is empty.
  - `test_an_empty_plan_lets_the_run_go_on` and `test_a_plan_call_that_raises_follows_the_retry_path` (Review Focus 4): `run_research` raises, `execute_research` returns `"retry"` through `_after_failure`.
  - `test_no_source_is_still_a_failed_run`: `finish_reading` with nothing opened gives `Outcome("failed", "no_source")`.
  - Existing limit tests (sources, searches, steps, time, capped) keep passing with their assertions unchanged except for the tool name the scripted model uses to end.
- [ ] **Step 2: Run and confirm failure.** `uv run pytest tests/test_research.py tests/test_research_execute.py -v`.
- [ ] **Step 3: Implement the graph.**
  - `plan` node: when `self.plan is None`, check the gate first (the same `_gate`, so cancel, cap, and time end the run before any call), then `make_plan` on the strong tier, store it in `self.plan`, and put it in the first person message as `question + "\n\nPlan to follow:\n" + plan` when non-empty.
  - `research` node: one pass of the current loop body (gate, one standard-tier call, the nudge rule, the tool calls with the per-tool gate). A `finish_reading` call sets `reason="enough"` and answers the tool call; a limit or two toolless replies set the reason as they do today.
  - `write` node: `self._finish(reason)`, which already makes the last call on the strong tier, falls back to the collected digests, and returns `failed` when nothing was opened. Add `"enough"` to `_WHY`, with no `_STOP_LINES` entry because that stop is the model's own call.
  - Update `_RESEARCH_LINE` so the model is told to call `finish_reading` when it has enough, and that someone else writes the report.
  - Remove the old `while True` loop and the `submitted` early return in the loop.
- [ ] **Step 4: Run the whole suite and ruff.** `uv run pytest -q && uv run ruff check .`. Expected: PASS.
- [ ] **Step 5: Commit.** `git commit -am "Make research a graph: plan, research, write"`.

---

### Task 8: Docs, infra, and final verification

**Files:**
- Modify: `docs/product/models.md`, `docs/product/research.md`, `docs/decisions.md`, `docs/architecture.md`, `README.md` (status table row for research and the mention of models)
- Modify (written, not applied): `infra/secrets.tf`, `infra/run.tf`, `infra/research.tf`, `infra/worker.tf`, `infra/README.md`

- [ ] **Step 1: Update the product docs.** `models.md`: replace "one platform model at a time" with the three tiers, the catalog, the `FOLIO_MODEL_*` configuration, that chat and scheduled runs use the standard tier, that the person sees the model and cannot choose it, and that usage rows carry each call's own provider and model. `research.md`: the plan step before a chat run, a scheduled run planning for itself, `finish_reading`, and the strong tier writing the report. `decisions.md` and `architecture.md`: the graph and the tier map. No em dashes.
- [ ] **Step 2: Write the infra change and stop.** Add an `anthropic-api-key` secret and a `grok-ai-api-key` secret beside `openai-api-key` in `secrets.tf`, with the same accessor grants and `ANTHROPIC_API_KEY` and `GROK_AI_API_KEY` env bindings in each service that has `OPENAI_API_KEY`, and a line in `infra/README.md` for adding each value by hand. Run `terraform fmt` and `terraform validate` only. Do not run `plan` against live state or `apply`. Ask the person before any live change.
- [ ] **Step 3: Verify everything.** From `backend/`: `uv run pytest -q` and `uv run ruff check .`. From `frontend/`: `npm run typecheck` and `npm run lint`. Expected: all pass. Then run a research run locally against the fake models and confirm in the activity route output that lines carry model labels and that the report has its sources.
- [ ] **Step 4: Report honestly.** State what was run and what was not: no live provider call is made unless the person supplies keys, the Anthropic path is untested against the real API until then, and the infra change is unapplied.
- [ ] **Step 5: Commit.** `git commit -am "Document the research graph and the tiers"`.

---

## Self-review notes

- Spec coverage: planning step (Tasks 5, 7), confirm in chat and no confirm for scheduled (Tasks 3, 7), graph with a tier per node (Tasks 6, 7), catalog and mapping (Tasks 1, 2), banner shows the model (Tasks 4, 6), usage per call (Task 6), limits unchanged (Task 7 tests), docs and Anthropic key (Task 8).
- Deliberate differences from the design doc, to be shown to the person: the chat model drafts the plan itself instead of calling a plan function, so a chat plan comes from the standard tier while a scheduled run's plan node uses the strong tier; page digests run inside the open tool on the light tier instead of as their own graph node, so parallel page reads are not in this plan; the graph has three nodes, plan, research, write.
