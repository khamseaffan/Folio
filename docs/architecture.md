# Architecture

This document is for a developer who wants to know how Folio is put together. Folio is designed for about 25 people, with room for a few hundred, in one region (`us-central1`).

## The system

```mermaid
flowchart LR
  person[Person]
  firebase["Firebase Authentication"]
  drive["Google Drive"]
  webapp["Next.js on Vercel"]
  api["Cloud Run API"]
  sql["Cloud SQL"]
  storage["Cloud Storage"]
  kms["Cloud KMS"]
  runs["Cloud Tasks folio-runs"]
  researchq["Cloud Tasks folio-research"]
  scheduler["Cloud Scheduler tick"]
  worker["Cloud Run worker"]
  research["Cloud Run research service"]
  model["Model providers"]
  publicweb["Public web"]

  person -->|HTTPS| webapp
  person -->|sign in| firebase
  webapp -->|sign in| firebase
  webapp -->|calls| api
  drive -->|"read-only import"| api
  api -->|"report saved by the person"| drive
  api -->|"read and write"| sql
  api -->|"file bytes"| storage
  api -->|"encrypt Drive token"| kms
  api -->|"handoff runs"| runs
  api -->|"research runs"| researchq
  scheduler -->|"every minute"| worker
  worker -->|"schedule and handoff runs"| runs
  worker -->|"research runs"| researchq
  runs -->|"deliver, retry"| worker
  researchq -->|"deliver, retry"| research
  api -->|"chat turn"| model
  worker -->|model| model
  research -->|model| model
  worker -->|"search and page fetch"| publicweb
  research -->|"search and Chrome"| publicweb
  worker -->|"save result"| sql
  research -->|"save report"| sql
```

- **Chat** is answered on the API request.
- **Queues.** The API and the worker put runs on Cloud Tasks. The API queues handoff runs on `folio-runs` and research runs on `folio-research`. The worker queues the runs the tick starts (schedules and recovered runs) and the handoffs a run sends on `folio-runs`, and research runs on `folio-research`. The research service takes its runs from `folio-research`. Each queue tries a task up to four times and runs three at once.
- **Dead providers.** A dead model provider is retried three times after the first attempt. The failed run then stays in the `run` table with its status and attempt count. Cloud Tasks has no dead letter queue.
- **Reading the web.** A scheduled run reads a page with a plain request through the proxy. A research run reads it with Chrome in the research service.
- **Files and keys.** A file path belongs to one account. The platform holds the model keys.
- **Hosting.** Vercel hosts the website. Google Cloud holds the data, jobs, keys and API, and Terraform in `infra/` describes it. A person applies Terraform.
- **Sign-in and data.** Firebase Authentication holds the sign-in, and PostgreSQL 18 holds the account. The API runs on Python 3.13.
- **Deploys.** After a merge to `main`, when that commit is still the tip, GitHub Actions runs the migration job and deploys the worker, the API and the research service, in that order. Vercel builds the website from its GitHub connection.
- **Network.** The browser calls one origin, and the website forwards `/api/*` to the API. The API reaches Cloud SQL on a private address and verifies Firebase sign-ins with its own Google identity.

## The agent harness

The agent has tools and memory. The loop is LangGraph. The model is a LangChain chat model, chosen for each call from three tiers (strong, standard, light) that configuration maps to a model catalog. The model chooses the tool, the memory and the words. Code runs a gate before the tool, and the model never decides that a gate passed.

```mermaid
flowchart LR
  person[Person]
  loop[Loop]
  model[Model]
  gates[Code gates]
  tools[Tools]
  memory[Memory]

  person --> loop
  loop --> model
  model -->|tool and words| loop
  loop --> gates
  gates -->|allowed| tools
  tools --> loop
  memory --> loop
  loop --> memory
```

- **Gates.** A gate is identity, authorization, the account, allowed ids, the schema, a repeated delivery, the source of a fact, and the caps and confirmations written in the product docs.
- **Tools.** File list, read, write and delete. Reading a Drive copy. Web search and public page reading. Searching and editing knowledge. Abilities. Schedules. Research and reports. Bot management. `message_bot`. There is no tool for sending on a website.
- **Research** is its own LangGraph graph of three steps: plan, research and write. The strong tier plans (for a scheduled run, and for a chat run whose agent left out the optional plan) and writes the report. The standard tier searches and decides. The light tier writes page digests. Each model call writes a usage record with its own provider and model.
- **Memory** is the knowledge files, the abilities and the bot's conversation. Knowledge search matches words and opens at most five files. A bot's own `profile.md` and the shared one are included in every call.

## Bots

- The `bot` table holds the account's bots. A thread, schedule, run, report, usage row, note and ability carries `bot_id`. A note or ability with no bot is shared. A foreign key on `(bot_id, account_id)` keeps a bot's rows in its account.
- A bot is one continuous conversation. `bot.current_thread_id` points at it, and it is the bot's only thread. `GET /threads` lists those threads, one per bot. `GET /bots` is a plain read. Only a bot whose thread was deleted takes the repair path that locks rows.
- A handoff is two message rows, one in each conversation, plus a `handoff` run for the receiving bot on `folio-runs`. The worker runs it as it runs a schedule. A send locks the account row and then both bot rows, so the counts are exact: a bot receives at most 20 an hour, and an account has at most 8 open and 60 an hour.
- The every-minute tick starts due schedules, frees stuck runs and queues runs that were never queued.
- A run's kind decides its tools. A `handoff` run is not offered the operations that delete or share, and writes only its bot's own notes and abilities (`LIMIT_AUTONOMOUS_RUNS` in `operations.py`). A schedule run has every operation a run has.
- A chat turn's history holds the chat lines, the handoff lines, the `result` lines and the plan card lines (as plain text), within the same token budget.
- Privacy between bots is enforced by the queries. A read of notes or abilities takes the bot id and returns only that bot's own rows and the shared ones.
- Every thread and every schedule has a bot (`bot_id` is NOT NULL). A run, report or usage row keeps a null `bot_id` only after its bot is deleted. Sign-up creates the bot "Folio", `POST /bots` creates others, and the last bot of an account cannot be deleted. The routes for notes, abilities and schedules need `?bot=`.
- The migration holds table definitions and constraints only, with no backfill, and is safe to run again. The deploy order is in [infra/README.md](../infra/README.md).

## The interface

- The website is the Next.js app. It calls `/api/*` only.
- **Theme.** A per-browser choice stored under the key `folio-theme` (`light`, `dark` or `system`). A script in the page head sets `data-theme` before the first paint. The color tokens for both themes are in `frontend/app/globals.css`. Light is the default, and the device setting is read only for `system`. The API never sees the theme.
- **Work card.** It asks `GET /threads/{id}/activity` every 5 seconds. The route returns whether a run is in flight in that thread, its kind, when it started and its `run_activity` lines. Only a research run writes `run_activity` rows, so a handoff or scheduled run has a card with no steps. `POST /threads/{id}/stop` stops a reply that is streaming on a request and does not reach a queued run.
- **Reports.** `GET /reports` and `GET /reports/{id}` read them. `GET /reports/{id}/download` downloads Markdown, PDF or DOCX, and the PDF and DOCX are built when asked and not stored. `POST /reports/{id}/drive` saves to Drive, and `DELETE /reports/{id}` deletes. A file is deleted with `DELETE /files/{id}`. Neither delete touches Drive.
- **Drive.** It uses the narrow `drive.file` permission. The Files page asks `GET /integrations/drive/token` for a short-lived token for Google's picker, and `POST /integrations/drive/import` copies the one picked file. Only routes behind the person's session write to Drive.

## The research plan card

- A `plan_card` message holds the card's plain text. A row in the `plan_card` table holds the A2UI card, its status (`open` or `answered`) and the answer. The conversation view adds the card and its state (`open`, `answered` or `stale`) to that message only.
- The `show_research_plan` operation is offered in a chat turn only. A standard-tier call composes the card from the plan the chat model drafted. `plan_card.py` checks it against the allow list and limits, and one repair call is made before the plain text fallback. The call counts in usage and respects the cap.
- `POST /threads/{id}/cards/{message_id}/answer` checks the values against the stored card, claims the card with one conditional update, and runs a normal turn with the confirmed plan as the person's message, in one transaction. `start_research` uses the confirmed plan while that answer is the person's latest message.
- The frontend checks the card again (`frontend/lib/a2ui/card.ts`) and loads the card code only when a conversation holds a card. The two checks read the same fixtures. [docs/design/a2ui.md](design/a2ui.md) has the details.
