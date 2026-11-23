# Research graph and tiered models

Project 1 of 3. Project 2 is bots (named agents that hand work to each other and keep activity in their own thread). Project 3 is the interface for them, and whether A2UI belongs in it. Neither is designed here.

## Intent

Folio must stop spending its strongest model on every step. A research run today is one hand-written loop in `backend/app/research.py` that uses a single model, `gpt-6.1-sol`, for planning, searching, reading each page, and writing. Most of that work does not need the strongest model.

Folio must also stop being a chain of calls. Research should be a real LangGraph graph with a planning step, so the agent thinks before it searches and each step can run on the model that suits it. Bots will later be built on the same pieces.

## Goals

- Research starts with a planning step: sub-questions and an outline, drafted by the strongest tier.
- In a chat, the person sees the plan and says go before the run starts. A scheduled run drafts its plan itself and does not wait.
- Research is a LangGraph graph. Each node runs on a tier, not on a named model.
- Three tiers: strong, standard, light. An admin-controlled mapping turns each tier into a provider and a model, so the same graph runs on OpenAI or Anthropic.
- The person sees the model that is running now, in the progress banner. The person cannot choose it.
- Every model call still writes a usage record with its own provider, model, and token counts.

## Non-goals

- Bots, delegation between agents, and the bot interface (projects 2 and 3).
- A2UI.
- A settings screen for the admin to change the mapping. The first version reads it from configuration.
- Tiering inside the ordinary chat turn. A chat turn and a scheduled run use the standard tier as a whole (decided by the person). Only research uses all three tiers.
- Escalating a step to a stronger tier after a cheap-tier failure. Add it only if the light tier proves unreliable.
- A router model that picks a tier per step.

## Anti-goals

- A cheaper report that is quietly worse. The strongest tier plans and writes the report.
- The person picking a model, in any screen or by telling the agent.
- Two research code paths that drift apart. The old loop is removed, not kept beside the graph.
- Weakening the limits that code enforces today.

## Constraints that stay

From `docs/product/research.md` and `docs/product/models.md`:

- At most 20 sources, 25 searches, 60 steps. Reading stops at 25 minutes, the run at 30. Code enforces these, the model does not.
- A run can open only an address that a search result or an opened page showed it.
- A separate call reads each page and writes a digest. The run works from digests.
- A run does not stop to ask a question once it has started. The plan is confirmed before the run starts.
- The token cap and the admin stop still apply. A capped run writes its report from what it has read. A stopped run is cancelled at once.
- One usage record for each model call, with the operation `research` and the run id, and one record for each search.
- LangGraph is the loop and LangChain is the thin provider adapter. Provider packages for OpenAI, Anthropic, and Google are already dependencies.

## Approaches considered

**A. Fixed map (chosen).** Each graph node has a tier written in code. Configuration maps tiers to models. Predictable cost, easy to test. It cannot adapt to a hard page.

**B. A router model per step.** Adapts to difficulty. Adds a call and latency to every step, is hard to test, and a wrong pick is silent.

**C. Fixed map with escalation.** A cheap step retries on a stronger tier when it fails. Handles hard cases, but "failed" must be defined for every step and some retries cost more than starting strong.

A was chosen as the builder's pick, with C left as a later change. This choice was my call. The person agreed to the order of the three projects, not to A in words.

## Design

### Graph

```
plan -> search -> choose pages -> read page (digest) -> enough? -> write report
          ^                                               |
          +-----------------------------------------------+
```

| Node | Tier | Notes |
| --- | --- | --- |
| plan | strong | Sub-questions and outline. Skipped when an approved plan is passed in. |
| search and choose pages | standard | Picks queries and which results to open. |
| read page | light | One call per page, writes the digest. Pages can be read in parallel. |
| enough? | standard | The model's judgment that new pages mostly repeat. Code limits still apply. |
| write report | strong | One last call, also used when code stops the run. |

The code gates (cap, time, sources, searches, steps, cancel) are checked at the same points as today, as edges or checks inside the nodes. The builder chooses which.

### Plan and confirm

My call: the plan is made before the run starts, not by pausing a running graph.

- In a chat, the chat model (standard tier) drafts the plan itself, shows it in the thread, and the person says go or changes it. A plan made inside a scheduled run uses the strong tier. The run then starts with the approved plan as its input. The run never pauses, so `research.md` stays true and no graph checkpointer is needed across the queue and the worker.
- A scheduled run has nobody to answer. It runs the plan node as its first step and goes on.
- The plan is stored with the run so the report and the banner can refer to it.

### Tiers and models

- A small catalog lists each supported model with its provider, thinking control, context window, and published price. The three tiers map to catalog entries.
- Tier names in code are `strong`, `standard`, `light`. They do not say OpenAI or Anthropic.
- The mapping is read from configuration. A missing key for a mapped provider fails at start, with a plain error, not mid-run.
- The mapping needs `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` stored the way provider keys are stored today.
- `model.py` and `brain.py` currently hold one fixed model. They change so a graph node asks for a model by tier.

Expected models, to be confirmed with the person before the build:

| Tier | OpenAI | Anthropic |
| --- | --- | --- |
| strong | `gpt-6.1-sol` | Claude Sonnet 5.5 (Opus 5.5 is ruled out by the person) |
| standard | terra | Claude Sonnet 5.5 |
| light | astra | Claude Haiku 5.5 |

### Banner and usage

- The banner already shows what the run is reading. It also shows the model and tier of the step in progress, for example "Reading page 4 of 12 · Haiku".
- The usage recorder takes the provider and model of the call, not a global constant, so the usage view can split spend by tier model.

Grok (xAI) is in the catalog as `grok-4.7` and `grok-4.3`, read with the key `GROK_AI_API_KEY`. No default tier uses it. The admin can map a tier to it through configuration once tool calling is confirmed with a live call.

## Left to the builder

- The module layout. A new graph module with `execute_research` as the outer wrapper (retries, saving, closing the browser) is the likely shape.
- How the code gates sit in the graph.
- The size of the catalog and how configuration is loaded.
- How parallel page reads are limited, so they stay inside the per-account run limits.
- Migrating the current research tests to the graph without lowering what they check.

## Open for the person

- The exact OpenAI model ids and published prices for the terra and astra tiers.
- Whether the Anthropic ids above are the ones to use.
