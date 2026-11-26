# Models

The platform holds the provider keys. A person does not bring, store, or replace a key.

The keys stay envelope-encrypted with Cloud KMS.

Folio uses three tiers of model: strong, standard, and light. Each tier is one entry in a catalog of models. The catalog holds OpenAI models, Anthropic models (Sonnet 5.5 and Haiku 5.5), and xAI models (`grok-4.7` and `grok-4.3`). Opus 5.5 is left out on purpose, because of its cost. A Grok model is never a default. Each entry has its provider, its model id, its context window, and its published price per token.

The admin maps a tier to a catalog entry with an environment variable on the service: `FOLIO_MODEL_STRONG`, `FOLIO_MODEL_STANDARD`, and `FOLIO_MODEL_LIGHT`. The value is `provider:model_id`. Spaces around the value are ignored, and an empty value means the default. A value that is not in the catalog stops the service at start with a plain error that names the variable, so the new revision does not serve and the old one keeps serving. The defaults are:

| Tier | Default | Used for |
| --- | --- | --- |
| Strong | `openai:gpt-6.1-sol` | Planning a scheduled research run, and writing the report |
| Standard | `openai:gpt-6.1-terra` | Chat, scheduled runs, handoff runs, acting heartbeat runs, and the search and decisions inside research |
| Light | `openai:gpt-6-luna` | The digest of each page a research run opens, and the heartbeat check that chooses to sleep or act |

The keys are `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, and `GROK_AI_API_KEY`. When none of the providers the tiers map to has a key, a development run uses fake models. On Cloud Run the service still starts, but every model call fails with a plain error that names the missing key, so a canned reply never passes for a real answer. When a key is missing for only some of those providers, the service stops at start with a plain error that names the provider and the tier. The chat service, the schedule worker, and the research service each check this when they start. If a model still cannot be opened for a chat message, the error is logged without any key and the person sees that Folio is down.

The person sees the model that is running in the work card during a research run, on each step it shows. The person cannot choose it. Admin control is configuration only. No settings screen or route changes the model or the provider.

Expected cost uses the published price of the entry that made the call. The prices come from third-party price pages and use the short-context list price. A request above the long-context threshold costs more, so the expected cost can be understated.

The call goes through a LangChain chat model. LangGraph is the loop in the Python API and the worker. The website does not call the model. The graph, the tools, and the memory stay the same when a tier is mapped to another provider or model. Google ADK is not the loop. The Vercel AI SDK does not call the model.

Every model call writes a usage record: the account email, the time, the provider and the model of that call (a research run's calls can differ by tier), the input tokens, the output tokens, the total tokens, and the expected cost of that provider and model. When the provider returns no usage, the record says the usage is missing. A reply that was stopped is the exception: the provider sends no counts for it, so Folio counts the text it sent and the text that arrived, stores those counts, and marks the record as estimated. An estimated record counts toward the cap. The reason is in `docs/superpowers/specs/2026-11-13-stopped-reply-usage-design.md`. A browser task's page text and screenshots are part of those calls. A transcription is one of those calls. A chat turn counts only through the tokens on its usage record.

A research run writes its usage as it goes: one record for each model call, with the operation `research` and the run id, and one record for each web search. A search record has no token counts and carries the expected cost of one search. It does not count toward the token cap, because the cap counts tokens. A record is written when its call ends, so a run that crashes keeps its usage and the cap sees it while the run works.

The person sees that account's recorded input tokens, output tokens, and total tokens in settings, and the file byte count in `docs/product/files.md`. The expected cost is not shown to them. Detail of the screens is in `docs/product/screens.md`.

The usage records carry the provider, the model and the expected cost, so the split of one email's total by provider and model is a query on the `usage` table. No screen shows it.

The token cap and the stop belong to the email. The default cap is 10 million total tokens. The cap does not reset. The cap is the sum of recorded total tokens for that email, including rows kept after the account was deleted. A record whose usage is missing adds nothing. An estimated record adds its counts. The owner raises the cap or sets the stop on the `email_limit` row in the database. Deleting the account leaves the usage rows, the cap, and the stop. A new account for that email keeps them.

Every bot of an account counts toward the same cap. A heartbeat check is a usage record with the operation `heartbeat`, and a check that fails is recorded with no counts. The model is the same for every bot.

An account may have more than one run at a time while its recorded total is inside its token cap and its file count is inside 5 GB.

Reaching the cap stops the account. That account sees the line "You have reached the allowed usage limit." The line has no usage figures. When an email is stopped, that account sees the line "A system admin has stopped your account. Contact khamseaffan@gmail.com." The stop stays with the email. The current call is aborted. The partial reply is kept. Queued runs do not start. A stopped account cannot start a chat turn, a research run, or a scheduled run.

## Unverified

These were not confirmed against a live source or a live call, and they are not claims to rely on:

- The OpenAI ids and prices for `gpt-6.1-terra` and `gpt-6-luna`. One source calls `gpt-6.1-terra` retired.
- The Grok prices. The x.ai pricing page returned 403, so the figures come from docs.x.ai. Grok tool calling through `langchain-xai` has not been tried.
- The Anthropic path has not been run against the real API.
- Every price comes from a third-party price page, not the provider's own.
