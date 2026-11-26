# Architecture

About 25 people, with room for a few hundred. One region: `us-central1`.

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
  api -->|"wrap key"| kms
  api -->|"handoff runs"| runs
  api -->|"research runs"| researchq
  scheduler -->|"every minute"| worker
  worker -->|"schedule, handoff and heartbeat runs"| runs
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

- Chat returns on the API request.
- Three services put runs on Cloud Tasks. The API puts handoff runs on `folio-runs` and research runs on `folio-research`. The worker puts the runs that the tick starts (schedules, heartbeat acts, recovered runs) and the handoffs that a run sends on `folio-runs`, and research runs on `folio-research`. The research service takes its runs from `folio-research`. Each queue tries a task up to four times and runs at most three at once.
- A dead provider is retried three times after the first attempt. The failed run then stays in the `run` table with its status and attempt count. Cloud Tasks has no dead letter queue.
- A scheduled run reads the public web with a plain request through the proxy. A research run reads it with Chrome in the research service.
- A file prefix belongs to one account. The platform holds the model keys.
- Vercel hosts the web app. Google Cloud holds data, jobs, keys, and the API. Terraform describes the Google Cloud resources. The website is the piece hosted outside Google Cloud.
- Firebase Authentication holds the sign-in. Postgres holds the account. The database major is PostgreSQL 18. The API runs on Python 3.13.
- GitHub Actions runs the checks and deploys the worker, the API, and the research service to Cloud Run after each merge to main, in that order, after the migration job. Vercel builds the website from its GitHub connection. The browser calls one origin, and the website forwards `/api/*` to the API. The API reaches Cloud SQL on a private IP over Direct VPC egress, and verifies Firebase sign-ins with its own Google identity. Terraform in `infra/` describes Google Cloud and is applied by a person.

## Harness

The agent has tools and memory. The loop is LangGraph. The brain is a LangChain chat model, chosen per call from three tiers (strong, standard, light) that configuration maps to a model catalog. The model chooses the tool, the memory, and the words. Code runs a gate before the tool. The model does not decide that a gate passed.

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

- A gate is identity, authorization, the account, allowed ids, the schema, a repeated delivery, the source of a fact, and the caps and confirmations already written.
- The tools are file list, read, write and delete, Drive-copy read, web search, public page read, knowledge search and edit, abilities, schedules, research and reports, bot management, and `message_bot`. A send on a website is not built.
- Research is its own LangGraph graph of three nodes: plan, research, and write. The strong tier plans (for a scheduled run, and for a chat run whose model left out the optional plan) and writes the report, the standard tier searches and decides, and the light tier writes page digests. Each model call writes a usage record with its own provider and model.
- Memory is the knowledge files, the abilities, and the bot's conversation. Knowledge search matches words and opens at most five files. A bot's own `profile.md` and the shared one are included in every call.

## Bots

- The `bot` table holds the account's bots. A thread, schedule, run, report, usage row, note, and ability carries `bot_id`, and a row with no bot in the notes and abilities is shared. A foreign key on `(bot_id, account_id)` keeps a bot's rows in its account.
- A bot is one continuous conversation. `bot.current_thread_id` points at it, and it is the bot's only thread. `GET /threads` lists those threads, one per bot.
- A handoff is two message rows, one in each conversation, and a `handoff` run for the receiving bot put on the existing run queue. The worker runs it as it runs a schedule. A send holds the account row and then both bot rows, so the per-bot and account-wide counts (at most 8 open, 60 an hour) are exact.
- The heartbeat is on the existing every-minute tick. The tick fires due schedules, frees stuck runs, requeues unqueued runs, and then wakes due bots one at a time until 40 seconds after the tick started. A wake is a light-tier call. An act is a `heartbeat` run on the queue.
- A run's kind decides its tools. A `handoff` or `heartbeat` run is not offered the operations that delete or share, and writes only its bot's own notes and abilities (`LIMIT_AUTONOMOUS_RUNS` in `operations.py`). A schedule run has every operation a run has.
- A chat turn's history holds the chat lines, the handoff lines, the `result` and `heartbeat` lines, and the plan card lines (shown as their plain text), within the same token budget.

## The interface

- The website is the Next.js app. It calls `/api/*` only. The theme is a per-browser choice stored under the key `folio-theme` (`light`, `dark`, or `system`). A script in the page head sets `data-theme` on the page before the first paint, and the colour tokens for both themes are in `frontend/app/globals.css`. Light is the default, and the device setting is read only for `system`. The API never sees the theme.
- The work card polls `GET /threads/{id}/activity` every 5 seconds. The route returns whether a run is in flight in that thread, its kind, when it started, and the `run_activity` lines of that run. Only a research run writes `run_activity` rows, so a handoff, heartbeat, or scheduled run has a card with no steps. `POST /threads/{id}/stop` stops a reply that is streaming on a request and does not reach a queued run.
- A report is read with `GET /reports` and `GET /reports/{id}`, downloaded with `GET /reports/{id}/download` as Markdown, PDF, or DOCX (the PDF and DOCX are built when asked and not stored), saved to Drive with `POST /reports/{id}/drive`, and deleted with `DELETE /reports/{id}`. A file is deleted with `DELETE /files/{id}`. Neither delete touches Drive.
- Google Drive uses the narrow `drive.file` permission. The Files page asks `GET /integrations/drive/token` for a short-lived token for Google's picker, and `POST /integrations/drive/import` copies the one picked file. Only the routes behind the person's session write to Drive.

## The research plan card

- A `plan_card` message holds the card's plain text, and a row in `plan_card` holds the A2UI card, its status (`open` or `answered`), and the answer. The thread view adds the card and its state (`open`, `answered` or `stale`) to that message only.
- The `show_research_plan` operation is offered in a chat turn only. A standard-tier call composes the card from the plan the chat model drafted, `plan_card.py` validates it against the allow list and limits, and one repair call is made before the plain text fallback. The call is counted in usage and respects the cap.
- `POST /threads/{id}/cards/{message_id}/answer` checks the values against the stored card, claims the card with one conditional update, and runs a normal turn with the confirmed plan as the person's message, in one transaction. `start_research` uses the confirmed plan while that answer is the person's latest message.
- The frontend validates the card again (`frontend/lib/a2ui/card.ts`) and loads the card code only when a thread holds a card. The two validators read the same fixtures. Details: `docs/design/a2ui.md`.
- `GET /bots` is a plain read. Only a bot without a current thread (its thread has been deleted) takes the repair path that locks rows.
- Privacy between bots is enforced by the queries. A read of notes or abilities takes the bot id and returns only that bot's own rows and the shared ones.
- Every thread and every schedule has a bot (`bot_id` is NOT NULL), and every module function that reads or writes notes, abilities or schedules takes the bot. A run, report or usage row keeps a null `bot_id` only after its bot is deleted. The sign-up creates the bot "Folio", `POST /bots` creates others, and the last bot of an account cannot be deleted, so an account always has one. The routes for notes, abilities and schedules need `?bot=`. The migration holds table definitions and constraints only, with no backfill, and is safe to run again. The order of a deploy is in `infra/README.md`.
