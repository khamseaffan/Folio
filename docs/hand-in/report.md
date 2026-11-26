# Folio: hand-in report

Live site: https://folio.khamseaffan.com (invite only). Report date: 2026-11-25.

Folio is a private AI assistant that I built from scratch. This report follows the seven sections in `Goal.md`. Each section says what I chose, why, and when I would change it. Extra highlights are in the Appendix.

## How to read the states

I use three states and no others.

| State | Meaning |
| --- | --- |
| **Live** | Built, and I have used it on the live site. |
| **Tested only** | Built, and covered by automated tests that use fakes for outside services. I have not yet tried it on the live site. The live check is listed in Appendix A. |
| **Not built** | Not in the product. Section 4 says why. |

Facts used in this report:

- 1,351 backend tests pass and 17 are skipped, out of 1,368. The 17 need Chrome, which the CI browser job provides. I ran the suite with `uv run pytest -q` on 2026-11-25.
- The frontend has lint, a type check, a build and 31 unit tests (`npm test`), which cover how the chat messages are read and how the research plan card is validated. The type check, the lint and the 31 tests pass. It has no tests of the screens and no end to end tests. This is a known gap.

## 1. Service overview

Folio is an assistant for one person at a time. Each account is private. You sign in, talk to it, and it keeps notes about you and can work while you are away.

### What it does

| Feature | State |
| --- | --- |
| Accounts: sign in with Google or an email link, sign out, delete the account | Live |
| Chat with bots, one continuous conversation each, replies that stream, a stop button, no limit on message length | Live |
| The Team design: a "Your team" sidebar with a face and a status line for each bot, handoff and heartbeat cards, a serif reading card for long answers, an empty state for each bot, a row of bot chips on a phone, and two designed themes with a graphite dark palette | Live |
| A Light, Dark or System switch in Settings. Light is the default and the choice stays in the browser | Tested only |
| Several bots per account: create, rename, give a job, delete. Each has its own notes and abilities, and shares a pool with the others | Live (the sidebar and a second bot) |
| Handoff: a bot sends a message to another bot (`message_bot`) and the other bot answers in its own conversation | Live (Folio to a second bot, which answered) |
| Heartbeat: a bot wakes on its own at a chosen interval, and a cheap check decides to sleep or act | Tested only |
| Older conversations of a bot stay readable and cannot take new messages | Tested only |
| Memory: a profile and knowledge notes in Markdown, and "abilities" (ways of working the assistant remembers) | Live |
| Deep research: a graph that plans, reads and writes, and a report with a numbered source list. A work card shows which bot works, who asked, the current step, up to four earlier steps, the time and, on a research step, the model | Live for a research run. The handoff and heartbeat variants are in Appendix A. |
| Reports screen: a list, a reading page with linked citations and an "On this page" outline, Download as Markdown, PDF or DOCX, Save to Drive, and Delete after a confirmation | Tested only |
| The research plan as a card the person edits and confirms, made from an allow-listed A2UI catalog, with a plain text fallback | Tested with fake models only (the check is in Appendix A) |
| Model tiers (strong, standard, light) that an administrator maps to OpenAI, Anthropic or xAI models | OpenAI defaults live. Anthropic and xAI mappings tested only |
| Schedules: you say when, in the chat, and a worker runs the task | Live |
| A scheduled task can start a research run (one at a time per bot conversation) | Tested only |
| Files: upload, list and download, and the model reading an upload | Live |
| Files: the assistant writes task files | Tested only |
| Delete buttons for reports and files, each with a confirmation | Tested only |
| Voice input: microphone to text | Live |
| Google Drive: connect on the Integrations page, "Import from Google Drive" on the Files page, one file you pick, stored as a read-only copy that the assistant reads | Live |
| Report export: download as PDF or DOCX | Live |
| Save a report to a Folio folder in Drive | Built and tested with fakes. Not yet tried live. |
| The web for scheduled tasks, with a small budget | Tested only |
| An Integrations page (connect, disconnect, and a way to Files) | Tested only |
| A privacy page | Live |

### The interface

The interface is built to read as a team of agents, and the product ships the Team direction from `docs/design/`.

- **Your team.** The sidebar lists the bots under "Your team". Each row has the bot's face, its name and a status line: "Working", "Ready", or when it wakes. A phone shows the bots as a row of chips above the conversation, and a working bot says so.
- **Cards between the messages.** A handoff and a heartbeat wake are cards with the faces of the bots they name. A long answer is a serif reading card. The research plan is a card the person edits and confirms.
- **An empty state for each bot.** A new conversation shows the bot's face, its name and its job, and whether its heartbeat is on.
- **A work card.** While a run works, a card above the message box shows the bot, what it is doing, who asked (you, another bot, its heartbeat or a schedule), the time, the current step and up to four earlier ones. Only research writes steps. A handoff, heartbeat or scheduled run shows its request or "Working on it.", with no steps and no stop control. A research run can be cancelled by telling the bot. The Stop button reaches only a reply that is streaming.
- **Two themes.** Light and Dark are each designed, and Dark is a neutral graphite. Settings has a Light, Dark or System choice. Light is the default, the choice stays in the browser, and the device setting applies only for System.
- **Reports and Files.** The Reports screen is a list and a reading page, with a Download menu (Markdown, PDF, DOCX), a Save to Drive menu and a Delete button that asks first. Files has upload, "Import from Google Drive" and a Delete button that asks first. A delete never touches a copy in Drive. On a phone the report list and the report take turns, with an "All reports" button.
- **Landing page.** One public page with the sign-in, an example team of three bots and an example report.

### Who can use it

- Only `khamseaffan@gmail.com` and any `@sakana.ai` address can create an account. Any other email is refused at sign-in.
- Sign-in is Google or a one-time email link. There are no passwords.
- A session ends after 24 hours of no activity. An account has at most two sessions. A third sign-in ends the oldest.
- Deleting an account is immediate and cannot be undone. It removes your files, threads, notes, schedules, sessions and sign-in record. It keeps the usage rows and the token cap for that email, so deleting and re-creating an account does not give a fresh allowance.

### Expected users and how the system is sized

I expect **about 25 users, with room for a few hundred**, in one region (`us-central1`). These are estimates, not load test results.

| Part | Setting (from `infra/`) | Why |
| --- | --- | --- |
| API | 0 to 3 instances | Chat is short. Three is far more than 25 people need. |
| Worker (schedules, handoffs, heartbeats) | 0 to 2 instances. The queue runs at most 3 tasks at once. | These runs are rare and short. |
| Research service | 0 to 3 instances, one run per instance, 2 CPUs and 4 GiB each. The queue runs at most 3 at once. | Chrome needs memory. One run per instance keeps runs from fighting for it. |
| Database | PostgreSQL 18, smallest shared size (`db-f1-micro`), one zone, backups on | Cheap, and enough for 25 people. It is the first part to grow. |
| Files | 50 MB per file, 5 GB per account | A hard limit on storage per person. |
| Tokens | 10 million per email, by default | A hard limit on spend per person. |

In practice:

- Idle services cost nothing, because they scale to zero.
- The one research run I measured used about 650,000 tokens (about $1.60) and 7.5 minutes. It used one model for every call. Runs with tiers have not been measured, so the cost of a report is an estimate. At 650,000 tokens one email can run roughly 15 research reports before reaching 10 million tokens.
- Every bot of an account counts toward the same token cap. A heartbeat check is one light tier call per due bot, and a bot has at most 6 acting wakes in 24 hours.
- So heavy use is stopped by the token cap, not by running out of capacity. I can raise one email's cap by hand.

| Choice | Why | When I would change it |
| --- | --- | --- |
| Scale to zero, no warm instance | A warm instance costs money all month for 25 people. | Keep one instance warm once people complain about the slow first request. |
| One database zone, no failover | Failover roughly doubles the database cost. | Turn on high availability when users cannot lose an hour of work. |
| One region | Latency and cost are fine for this group. | Add a region only if users are far away or the service must survive a region outage. |

### Where I was creative

- **A small product with a hard budget.** Every limit (files, tokens, sources, pages, minutes) is a number in code or Terraform that a person can read and change. A personal assistant that browses the web and calls a paid model can spend money by accident. A visible limit is easier to trust than a promise.

## 2. Technology and architecture

### Pieces and reasons

| Piece | Choice | Why | When I would change it |
| --- | --- | --- | --- |
| Website | Next.js (React) on **Vercel** | Vercel is built for Next.js and gives a preview for every pull request. | Move it to Cloud Run if I need everything in one cloud or one bill. The change is small, because the website only calls `/api/*`. |
| API | Python 3.13, FastAPI, on Cloud Run | `Goal.md` asks for Python. Cloud Run scales to zero. | Add a warm instance when the first request is too slow. |
| Worker | Same image as the API, a second Cloud Run service, not public. It runs schedules, handoffs and heartbeats. | The API is public. A route that starts work for any account must not be reachable from the internet. | Not needed at this size. |
| Research service | Own image (API plus Chrome), a third Cloud Run service, not public | A browser that opens addresses chosen by strangers should be apart from the service that runs schedules. Chrome also needs more memory. | Raise memory or instances after measuring more runs. |
| Database | Cloud SQL, PostgreSQL 18, private address | One place for accounts, messages, runs and usage. No public address. | Add failover (Section 1). |
| Files | Cloud Storage, one private bucket, a folder per account | Files do not belong in a database. | None expected. |
| Queues and clock | Cloud Tasks (two queues, one for runs and one for research), Cloud Scheduler (every minute, which also wakes heartbeats) | Retries, a limit on runs at once, and a second delivery if a worker dies. | None expected. |
| Sign-in | Firebase Authentication, sign-in only | I did not want to write or store passwords. Accounts, sessions and limits stay in my own database. | Replace it only if the allowlist model changes. |
| Keys and secrets | Cloud KMS for integration tokens, Secret Manager for app secrets | Each fits a different job (Section 7). | None expected. |
| Model | LangChain chat models, three tiers, called from LangGraph. Chat and runs use a tool loop. Research is a graph of three nodes: plan, research loop and write. | LangChain hides the provider. LangGraph runs the loop and makes the research steps explicit. | See "Any LLM" below. |
| Search | Tavily | A simple search API that returns titles and addresses. | Swap it behind the same function if cost or quality changes. |
| Infrastructure | Terraform in `infra/` | `Goal.md` asks for IaC. | None. |
| CI and CD | GitHub Actions, Vercel | Section 5. | None. |

### Everything on Google Cloud except the website

The API, worker, research service, database, file storage, queues, scheduler, secrets and encryption keys all run on Google Cloud and are created with Terraform. Only the website runs on Vercel. This is deliberate.

- **Why:** Vercel suits Next.js and gives previews. The website holds no data and no secrets. It forwards `/api/*` to the API.
- **Trade-off:** One piece lives outside Google Cloud, so there are two places to look when something breaks and one more account to manage.
- **Trigger to move it:** If a reviewer or customer needs the whole service in one cloud, or if Vercel's cost passes what a small Cloud Run service would cost, I would move it to Cloud Run.

### How a request moves

```mermaid
flowchart LR
  person[Person] --> web["Website: Next.js on Vercel"]
  web -->|"/api/*"| api["API: Cloud Run"]
  api --> sql[("Cloud SQL")]
  api --> bucket[("Cloud Storage")]
  api --> kms["Cloud KMS"]
  api --> tasks["Cloud Tasks"]
  clock["Cloud Scheduler, every minute"] --> worker["Worker: Cloud Run"]
  tasks --> worker
  tasks --> research["Research service with Chrome"]
  worker --> sql
  research --> sql
  api --> model["Model provider"]
  worker --> model
  research --> model
```

- A short chat is answered on the API request, so a reply feels immediate.
- Research, scheduled runs, handoffs and heartbeat runs go on a queue and a worker picks them up. A report can take half an hour, and a request cannot wait that long.
- If a run fails, the queue tries again, up to 4 tries in all (`infra/worker.tf`, `infra/research.tf`). Then the run is marked dead in the database and the thread shows one line.
- Files go from the browser straight to the bucket with a signed address. The API never carries the bytes.

### "Any LLM" (`Goal.md`, functional requirement 1)

I want to be exact here.

- The model is reached through LangChain. The OpenAI, Anthropic and xAI packages are installed (`backend/pyproject.toml`).
- Folio uses three tiers: **strong**, **standard** and **light**. Each tier is one entry of a catalog of seven models: three OpenAI, two Anthropic (Sonnet 5.5 and Haiku 5.5) and two xAI (`grok-4.7` and `grok-4.3`). The catalog is in `backend/app/catalog.py`. Each entry has a provider, a model id, a context window and a price per token. Opus is left out because of its cost.
- An administrator maps a tier to an entry with an environment variable: `FOLIO_MODEL_STRONG`, `FOLIO_MODEL_STANDARD` and `FOLIO_MODEL_LIGHT`, with a value such as `anthropic:claude-sonnet-5-5`. A value outside the catalog stops the service at start with an error that names the variable. The service that fails to start does not take traffic, so the running revision keeps serving. In production the three values are the Terraform variables `model_strong`, `model_standard` and `model_light` in `infra/`. One `terraform apply` restarts the API, worker and research service with the new models. The keys for all three providers (OpenAI, Anthropic and xAI) are Secret Manager secrets that every service can read, so no other change is needed to move a tier to another provider.
- The defaults are OpenAI: `gpt-6.1-sol` (strong), `gpt-6.1-terra` (standard) and `gpt-6-luna` (light). Voice uses AssemblyAI, `assemblyai-stt-3-7`, set in `transcribe.py`.
- The tiers have jobs. Strong plans a research run and writes the report. Standard answers chat, runs scheduled, handoff and heartbeat tasks, and drives the research loop. Light writes the digest of each opened page and makes the heartbeat check (sleep or act).
- **There is no model picker in the app.** The person sees which model is working on each research step of the work card and cannot choose it. The agent does not choose either: a person with access to the infrastructure (me) picks the model for each tier, between OpenAI, Anthropic and xAI, with one Terraform variable per tier and an apply.
- Every usage row records the provider and the model of its call, and the expected cost uses that entry's price.
- The agent loop, the tools and the memory do not depend on the provider.

| Choice | Why | When I would change it |
| --- | --- | --- |
| Three tiers instead of one model | Reading twenty pages needs a cheap model, and planning and writing need a strong one. One tier per job keeps the bill and the quality where they matter. | Add a tier only if a new job needs a different cost and quality balance. |
| Models that I pay for, set by environment variable | Cost and behaviour stay predictable for 25 people. No one pastes in a key. | Build a picker when users ask for other models, or want to pay with their own key. |
| A fixed catalog | A typo in a model id fails at start, not in the middle of a reply. Prices are in one table. | Add an entry when a provider ships a model I want. |

The Anthropic and xAI paths are covered by tests with fakes and have not been run against the real providers. The OpenAI ids and prices for `gpt-6.1-terra` and `gpt-6-luna`, and all the prices in the catalog, come from third-party price pages and are listed as unverified in `docs/product/models.md`. Expected cost uses the short-context price, so it can be understated for a very long request.

### Where I was creative

- **Tiers by job, not by person.** The expensive model plans and writes. A cheap model digests each page and decides whether a bot should wake. The person never has to pick.
- **A harness where code sets limits and the model chooses words and tools.** The model decides what to say and which tool to call. Code decides what is allowed: which account, which addresses, how many pages, how many tokens. The model never decides that a limit has passed. A rule that only the model is asked to keep is not a limit.
- **The database is the only place that knows what is due.** Schedules are rows with a next time (Section 3).
- **Direct to bucket uploads.** A Cloud Run request body is limited to 32 MiB, and I allow 50 MB files. The API signs a short-lived address and the browser sends the file straight to the bucket. Unfinished uploads sit under `pending/` and the bucket deletes them after a day.
- **Path filtered CI that still keeps required checks green** (Section 5).

## 3. Additional features and ingenuity

`Goal.md` asks for two or more original features. I built two and added more.

### Feature 1: long-term memory (Live)

- Notes are Markdown files. Each bot has its own notes and there is a shared set. A bot never sees another bot's own notes, because the queries do not return them. A bot's own profile and the shared profile are read on every model call.
- A note is made in the bot's own set unless the person says it is for everyone. A bot can move a note between its own set and the shared set.
- The shared profile has a cap of 20,000 characters (about 5,000 tokens), and a bot's own profile has a cap of 8,000. The assistant is told when it is full and shortens it.
- Other notes are found by their words. One call opens at most five.
- You read notes in the Profile page and change them by telling the assistant.
- **Abilities** are ways of working that you teach in the chat and can remove in the chat.

| Choice | Why | When I would change it |
| --- | --- | --- |
| Plain Markdown notes, word search | Easy to read, edit and delete. No extra service. | Add an embedding index when people have hundreds of notes and word search misses them. |
| Profile cap of 20,000 characters | The profile is paid for on every message. Without a cap a huge profile could make every reply expensive or fail. | Raise it if people hit it often. |

### Feature 2: periodic autonomous execution (Live)

You say when, in the chat. There is no form. The assistant creates, changes and removes the schedule. It belongs to a bot, so deleting the bot deletes the schedule, and deleting a thread does not. A bot can also wake without a schedule (Feature 3).

How a run happens:

1. Cloud Scheduler calls the worker once a minute (the "tick").
2. The worker finds schedules whose next time has come.
3. For each one, the model works out the next time from the person's own words, their time zone and the current time. Code stores it.
4. One run is queued. The queue calls the worker, which does the task and writes one message in the thread.
5. A failed run is tried 4 times in all, then marked dead. The thread shows one line.
6. A run stuck as working for 90 minutes, or queued for 30 minutes, is marked dead by a later tick.

| Choice | Why | When I would change it |
| --- | --- | --- |
| The model works out the next time, code fires it | "Every other Friday" and "the first working day of the month" are questions of meaning. Code would need a grammar for each phrase. | Use a fixed cron form if the model gets times wrong in real use. |
| A one-minute tick, not one queued task per schedule | The database is then the only place that knows what is due. A lost queue task cannot end a schedule for ever. | Change the interval if one minute is too coarse or too busy. |
| A queue between the tick and the run | The tick must finish in seconds and a run can take minutes. The queue also gives retries and a limit on runs at once. | None expected. |
| A scheduled run cannot create, change or delete schedules | A task cannot multiply itself and spend the token cap overnight. | Allow it only with a clear count limit. |
| One result per run | The run row id is the queued task name. The result message and `delivered_at` are saved in one transaction, so a second delivery sees it and stops. | None expected. |

### Feature 3: a team of bots (Live for bots and handoff, tested only for the heartbeat)

A bot is a named member of the person's team with a job, one continuous conversation, its own notes and abilities, its own schedules and an optional heartbeat. Every account has a bot named Folio, and the last bot of an account cannot be deleted. An account has at most 20 bots, and a name is 1 to 40 characters and unique when case is ignored.

- **Handoff.** A bot sends text to another bot of the same account with `message_bot`. The receiving bot gets a run in its own conversation and replies the same way if it wants to. Both conversations show the message as a plain line. Only the text moves, never the sender's notes. The text reaches the receiving bot between markers, labeled as from another bot, so it cannot pass for the person. A message from a bot is never the person's approval.
- **Handoff limits in code.** A chain is at most 3 deep. A run or chat turn sends at most 5. A bot receives at most 20 an hour. An account has at most 8 waiting or running at once and at most 60 sent an hour. A message is 1 to 4,000 characters. A stopped account or one at its cap cannot send.
- **Heartbeat.** It is off by default. The person sets every 30 minutes, hourly, every 3, 6 or 12 hours, or daily. On each wake one light tier call sees the job, the bot's own notes, the end of its conversation and its schedules, and chooses to sleep or to act. A sleep writes nothing. An act writes the line "Woke up and decided to: ..." and starts a standard tier run. A bot has at most 6 acting wakes in 24 hours. A wake is skipped, and costs nothing, while the bot has a run or the account is at its cap or stopped. The tick starts no new wake 40 seconds after it began, and the bots it did not reach stay due.
- **Away rules.** A run started by a schedule, a handoff or a heartbeat never stops to ask a question. A handoff run and a heartbeat run cannot delete or share notes, abilities or threads, and write only the bot's own notes.
- **Older conversations.** A bot's other threads can be read and deleted. A message to one is refused.

| Choice | Why | When I would change it |
| --- | --- | --- |
| One continuous conversation per bot | The person never manages threads. A bot sees its own results and decisions in later turns, so it does not redo work. | Add search across old conversations (Section 4). |
| Handoff as plain text with caps on depth, count and rate | Bots that can message each other can also loop and spend the token cap. Each cap is a number the code enforces. | Raise a cap if real use hits it. |
| Heartbeat check on the cheapest tier, off by default, 6 acting wakes a day | A wake that usually chooses to sleep must cost almost nothing, and an unattended bot needs a hard ceiling. | Change the ceiling after I see real wake counts. |
| Handoff and heartbeat runs cannot delete or share | No person started the run, so it should not remove what a person wrote. This is a default the person has not decided on. | Allow it per bot if people ask. |

### More features beyond the mandatory list

| Feature | State | Reason |
| --- | --- | --- |
| The work card (which bot works, who asked, the current step, four earlier steps, the time, and the model on a research step) | Live for a research run | A 7 minute job needs a sign of life. |
| Report reading page, outline, export menus and delete | Tested only. The PDF and DOCX downloads are Live. | A report is the main thing a research run makes, so it gets a page made for reading. |
| Light, Dark and System theme | Tested only | A dark room and a bright room need different screens. |
| Research as a graph: plan, research loop, write, with the plan and the report on the strong tier | Live | A fixed plan step and a separate write step keep a run from drifting, and the cheap tiers do the reading. |
| The web for scheduled tasks: 6 searches, 8 pages, 5 minutes, fetched through the safe proxy without Chrome | Tested only | A "morning briefing" task needs the web, but a scheduled task should stay cheap. A task that needs many sources starts research instead. |
| The assistant can write Markdown, text, CSV and PDF files | Tested only | A task result is often a file. |
| Files the model can read: text, CSV, spreadsheets, PDF, images | Live | Reading is what makes uploads useful. |
| Token totals and file space in settings, a per-email cap and a stop. One cap covers all the bots of an account. | Tokens live. Files tested only. | Control of spend. |
| Integrations page (connect, disconnect) | Tested only | A later integration is another row with its own secret and tools. |

### Where I was creative

- **The research source list is a promise.** A page that was not opened is not a source. Titles and addresses come from the pages, not from the model, so a reader can trust every source.
- **A schedule's next time is worked out by the model but fired by code.**
- **The token cap also counts stopped replies.** A provider sends token counts only at the end of a reply, so a stopped reply has none. Folio counts what it sent and what arrived, and marks the row as estimated. Without this, someone could stop every reply and never reach the cap. Letting the reply finish unseen would give exact counts but spend tokens on text nobody reads.
- **Usage rows store missing as missing.** If the provider gives no count, the row says so. Zero looks like a fact, and it is not one.
- **Page digests.** Each opened page becomes a short digest written by a separate light tier call with no tools. The loop sends everything it has seen on every step, so twenty whole pages would make every later step heavy. The cost is that a fact the digest left out is not in the report.
- **Research limits from a measured run.** Up to 20 sources, 25 searches, 60 steps, 25 minutes of reading, 30 minutes in all. One real run, with one model for every call, opened 20 sources, used about 650,000 tokens (about $1.60) and 7.5 minutes. Later sources added less, because pages from one site repeated each other. No test has compared 10, 20 and 40 sources, so 20 is a reasoned start. It is one constant in `research.py`.

## 4. What I left out, and what I would do

For each item: why it is not built, and the trigger that would make me build it.

| Not built | Why | Trigger and plan |
| --- | --- | --- |
| A screen or a per-person or per-bot model choice | The administrator maps tiers by environment variable and the person sees the model on a research step but does not choose it. That is simpler and predictable. | Users ask for other models. Store the choice per account or bot. Every usage row already records the model. |
| Website sends with a confirmation card (browser actions that submit forms) | The riskiest feature, and not required. A wrong send cannot be undone. | A real task needs it. Show a card for that exact site and those fields, expire it in 24 hours, mark it used before sending. |
| OCR for scanned PDFs | A scanned PDF has no text, and Folio says so. OCR adds a service and cost. | Users upload scans often. Run OCR in the worker and record a usage row. |
| PDFs written by the assistant draw only Latin characters | The built-in fonts cover Latin-1. Other characters become a question mark. | Users write in other scripts. Embed a Unicode font. |
| Behaviour of the Grok and Anthropic tiers on real traffic | The paths are tested with fakes only. Tool calling through the xAI package has not been tried against the real API. | Before an administrator maps a tier to one of them, run one research report and one chat on it. |
| JavaScript heavy pages are read thinly by scheduled tasks | The worker has no Chrome, to stay small and cheap. Research uses Chrome and is fine. | Scheduled tasks often hit such pages. Send those pages to the research service. |
| Full export of an account | Not required. | A privacy request, or before opening to the public. Write one archive of notes, threads and files. |
| Organizations | One email is one private account. | A team wants to share notes. It needs a new ownership model, so it needs a design first. |
| Bots that create bots, sharing a bot between people | A bot never creates, renames or deletes a bot on its own, so a bot cannot multiply itself. | A team needs it. Cap the count and require the person's approval. |
| A stop control on the work card, and live steps for handoff, heartbeat and scheduled runs | Only research writes steps, and the stop route reaches only a streaming chat reply. A person cancels a research run by telling the bot. | A long handoff or heartbeat run needs watching. Have those runs write steps, and add a cancel route that works on a run row. |
| Searching Google Drive by the agent | Folio holds only the narrow `drive.file` permission and the person picks each file. | People keep many files in Drive. It needs a broader permission, so it needs a design first. |
| Search across old threads, and editing sent messages | Not required. | Users with long histories ask for it. |
| Code execution in a sandbox | A large security surface. | A task needs computation that tools cannot do. Use a separate sandbox service with no network. |
| A staging environment | One person, one pipeline. A merge to `main` deploys to the one live site. | A second developer joins, or a change needs a trial with real data. Add a second Terraform environment and deploy `main` there first. |
| Alerts, dashboards, an uptime check | Section 6. | Section 6. |
| Frontend screen tests and end to end tests | Time. The 31 unit tests cover message parsing and the plan card check, and nothing tests a screen. | Before the next feature with client logic. Start with a browser test of sign-in and chat. |
| A warm instance and database failover | Cost, a deliberate choice (Section 1). | Section 1. |

### Where I was creative

- I wrote the "not built" list as **triggers, not promises.** Each line says what would make it worth doing. This keeps the product small on purpose.

## 5. Quality assurance and testing

### The pipeline

- Changes reach `main` only by pull request. `main` is protected.
- Four checks must pass: **backend** (Ruff lint, then pytest against a real PostgreSQL 18), **frontend** (lint, type check, build), **terraform** (`fmt` and `validate`) and **docker** (builds the API and research images). A fifth job, **browser**, runs the real Chrome tests.
- A **change detection** job decides which checks have anything to check. A skipped job counts as passed, so a README-only change is still green. If the changed files cannot be listed, every check runs. A change to the workflow runs everything.
- **Pre-commit hooks** run Ruff, pytest, lint and type check before a commit.
- Large work is split into **stacked pull requests**, so each one is small enough to read.
- Each merge **deploys by itself** (`deploy.yml`): build the image, run the database migration, deploy the API, worker and research service, then check that `https://folio.khamseaffan.com/api/ready` answers. Only the newest commit on `main` is deployed. Vercel builds the website.
- Deploys sign in to Google with workload identity tied to this repository and the `main` branch. No deploy key is stored. I apply Terraform myself after I read the plan, so the pipeline never holds infrastructure admin power.

### How features are tested

- **Tests are written first** for features.
- **Every outside service has a fake**: the model, search, web pages, Google (Drive), Cloud KMS and the bucket. The suite is fast and free and runs on every pull request.
- A **real PostgreSQL** runs in CI, so database behaviour (transactions, locks, constraints) is tested for real.
- Limits are tested as rules, for example: a handoff chain deeper than 3 is refused, a bot cannot read another bot's own notes, a heartbeat skips while the bot has a run, a tier value outside the catalog stops the service at start, a second delivery does not write a second result, a deleted account removes its files, a missing usage count is stored as missing, a stopped reply counts toward the cap, and a private or metadata address is refused by the proxy.

| Choice | Why | When I would change it |
| --- | --- | --- |
| Fakes for outside services | Fast, free, and the same result every time. | Keep them. Add a small live test run on top. |
| Real Postgres in CI | A mock database hides the bugs that matter here, such as locks. | None. |
| One pipeline, merge deploys | One developer, small risk. | Add staging when a second developer joins (Section 4). |
| Required checks plus path filtering | Fast feedback, and no waiting on checks that cannot fail. | None. |

### Honest limits

- **Real outside services are not exercised in CI.** The model, Google Drive, voice transcription, Cloud KMS and the real bucket are tested with fakes. Appendix A lists what I still have to check by hand on the live site.
- **The frontend has 31 unit tests and no screen tests or end to end tests.** The tests cover how messages are read and how the plan card is checked. The screens have lint, a type check and a build. This is the weakest part of the test setup.
- **No load test has been run.** The sizing in Section 1 comes from settings and one measured research run.

### Where I was creative

- **Path filtered CI that still keeps required checks green.** A skipped job reports as passed, so a required check never blocks a change that has nothing to check. I did this to keep feedback fast without weakening the gate.
- **The test double for KMS refuses the wrong account.** The fake rejects a secret opened with a different context, so the account binding in Section 7 is exercised in tests, not assumed.

## 6. Monitoring and logging

### What exists today

| Part | What it does | State |
| --- | --- | --- |
| Application logs | The API, worker and research service write to Cloud Logging. A line names the account, run or operation. | Live |
| What logs leave out | Message text, notes, file contents, prompts, keys, cookies and magic links. Errors log the type of the error, not its text. | Live |
| Usage rows | One row for every model call, every search and every transcription: account, time, operation (`heartbeat` for a wake check), provider, model, tokens, expected cost. The provider and model are those of that call, so a research run shows its tiers. A missing count is stored as missing. | Live (voice and heartbeat: tested only) |
| Failed-runs record | A scheduled or research run that fails 4 times is marked `dead` in the `run` table with its task and attempt count. The thread shows one line. | Live |
| Health routes | `/health` (the service is up) and `/ready` (the database answers, else 503). The deploy workflow calls `/api/ready` after each deploy. | Live |
| Cloud Run's own metrics | Requests, errors, latency and instance counts, from Google. | Live |
| Alert policies, an uptime check, a dashboard | `infra/` has no monitoring resources. | Not built |

Known gap: calls to Cloud KMS have no usage row.

### What is not built, and the design

Today nobody is paged. I find out about a problem by looking, or from a user. For 25 people I accepted this, to keep cost and moving parts down.

The design I would add in Terraform:

1. An **uptime check** on `https://folio.khamseaffan.com/api/ready`, every minute.
2. An **alert on error rate**: Cloud Run 5xx responses above a small share over 5 minutes.
3. An **alert on a dead run**: a log based metric on the log line "is dead after N attempts" written by `scheduled.py` and `research.py`.
4. A **notification channel**: email to me.

| Choice | Why | When I would change it |
| --- | --- | --- |
| Logs without message text | A log is read by more people than a thread is, and it lasts longer. | None. |
| Usage rows instead of an analytics product | The request log, the run row and the usage row answer "who spent what". | Add analytics when I need product questions answered. |
| No alerts yet | Time and cost for 25 people. | Build the four items when the first outside person depends on the site, or when a failure goes unnoticed for a day. |

### Where I was creative

- **A failed run is never silent.** Each run type ends in a visible line in the thread and a log line with the run id, so the person and I both see it.
- **Logs by account and run id, without content.** I can follow one run across services without reading anyone's messages.

## 7. Security

### What the code and infrastructure do

| Area | Measure |
| --- | --- |
| Who gets in | Allowlist (`khamseaffan@gmail.com` and `@sakana.ai`). No passwords. Google or a one-time link proves the address. |
| Sessions | Ended after 24 hours idle. At most two. The cookie is `HttpOnly` and `SameSite=Lax`. The page never receives a session id. The settings screen names a session by a hash. |
| Changes from other sites | Every `POST`, `PATCH`, `PUT` and `DELETE` is refused when its origin is not Folio. The check runs before any route. |
| Isolation | Every query is scoped to the account. Files live in a folder per account. A bot's own notes and abilities are scoped to the bot, so another bot of the same account does not get them. |
| Bots talking to bots | Text from another bot is shown to the receiving bot between markers, labeled as a bot's message, so it cannot pass for the person's words or approval. Depth, count and rate are capped in code. A run that no person started cannot delete or share notes, abilities or threads. |
| Spend limits | Token cap per email (10 million by default), a stop switch for me, 50 MB per file, 5 GB per account. |
| Integration tokens | The Google Drive token is encrypted with Cloud KMS. The account id is bound into the ciphertext, so a token copied to another account will not decrypt. Disconnecting removes the token. |
| App secrets | In Secret Manager. The AssemblyAI and Drive secrets go only to the API. The three model keys (OpenAI, Anthropic, xAI) go to the three services that call a model. |
| Database | Private address only, TLS required, generated password held in Secret Manager. |
| Files | One private bucket, public access blocked. Upload and download use signed addresses that expire in 30 minutes. |
| Reading web pages | The research browser goes through a proxy that refuses private addresses and the cloud metadata service. The proxy looks up each name once, checks every answer, and connects to an address it checked. The model can only open addresses it was shown in a search result or on a page it opened. Page text goes only to a call with no tools. Scheduled tasks fetch pages through the same proxy. |
| Deleting an account | Removes its files, rows, sessions and sign-in. |
| Service accounts | One per service, with only the roles it needs. The research service can read only the database URL, the three model keys and the search key. The worker and research services are not public. Only `folio-invoker` can call them. |
| Deploys | Workload identity, tied to this repository and the `main` branch. No stored key. |

### Choices and reasons

| Choice | Why | When I would change it |
| --- | --- | --- |
| Allowlist plus Firebase sign-in | I do not store passwords. Only people I invite can join. | Add an admin screen for the allowlist when invitations are frequent. |
| Proxy that connects to the address it checked | A check made before Chrome connects can be fooled by a name that answers differently the second time, or by a redirect to a private address. The metadata service holds tokens that reach our secrets. | None. |
| Per-account bound encryption | A leaked row cannot be used under another account. | Add more keys if I add integrations with different risk. |
| No static outbound address or Cloud NAT | Nothing outside Google Cloud needs to allow our address. | Add one if a partner asks for it. |

### Weak points I know about

- **A Drive import holds up to 50 MB in memory.** The download is counted as it streams and stops at the limit, but the bytes sit in memory before they are saved. The API runs on the default instance size, so several imports at once could be a problem.
- **KMS calls have no usage rows.** They are cheap but not recorded.
- **Page text and bot messages can contain instructions.** I reduced the risk (a digest call with no tools, only shown addresses, a proxy, labeled bot messages, no delete or share in unattended runs), but I cannot prove that a model will never follow a bad instruction. A heartbeat check reads the end of a conversation, which can hold page text or another bot's message. The limits are what keep the damage small.
- **The model keys are given to three services.** The API, the worker and the research service each hold the OpenAI, Anthropic and xAI keys. A bug in any of them could leak one into a log. Model errors strip known keys from their text (`model.py`), but this is a place to watch.
- **The heartbeat is the one feature that spends tokens with no person present.** It is off by default and capped at 6 acting wakes per bot per day, and the account token cap still applies. I have not run it on the live site.
- **Alerts are not built.** A slow problem would be noticed by me, not by a system.
- **The database is on the smallest shared size.** A burst could slow everyone down.
- **No external security test.** Nobody else has tested the service.

### Where I was creative

- **A harness with code gates.** The model picks the words and the tool. Code checks the account, the address, the budget and the schema before a tool runs. For bots, code also checks depth, count, rate and who is allowed to delete.
- **The research source list is a promise**, so a bad page cannot add a fake source.
- **The proxy connects to the address it checked.**
- **Account-bound encryption** and **no session id in the page.**

## Appendix

### A. Live checks

**Checked on the live site:** sign-in, chat, a research run, bots in the sidebar, a handoff from Folio to a second bot called Voyager, which answered, the Team design with its graphite dark palette, voice input (the transcribed text appears in the message box), uploading and downloading a file, the model reading uploaded files, and downloading a report as PDF and as DOCX.

**Not yet checked on the live site.** These items are built and tested with fakes. The Result column is for me to fill in.

| What | How to check | Result |
| --- | --- | --- |
| Heartbeat | Turn on a heartbeat for a bot, wait for a wake, and confirm a sleep writes nothing and an act writes "Woke up and decided to: ..." and starts a run. Check a usage row with the operation `heartbeat`. | to fill in |
| A bot creates a schedule in the chat | Ask a bot to schedule a task, then confirm the run happens and the result lands in that bot's thread. | Checked on the live site: schedules run and the result lands in the thread. |
| Older conversations are read-only | Open an older thread of a bot, confirm it can be read and a message to it is refused. | to fill in |
| Anthropic tier | Map one tier to an Anthropic model, send one chat and run one report, and check the usage rows name that model. | to fill in |
| xAI (Grok) tier | The same check with a Grok model, including tool calls. | to fill in |
| Ask a question about an uploaded file of each kind (text, CSV, spreadsheet, PDF, image) | Upload on the Files page, then ask in chat. Confirm the answer uses the file. Done for the kinds I tried. The other kinds are to fill in. | partly done |
| Upload a 50 MB file, then a file over the limit | The first works. The second is refused with a clear line. | to fill in |
| Ask the assistant to write a Markdown, CSV and PDF file | The file appears in Files and downloads. | to fill in |
| Voice usage row | Voice works on the live site. Still check one usage row for transcription and that no audio is kept. | to fill in |
| Connect Google Drive | Integrations page, grant access. | Checked on the live site: it connects. |
| Import from Google Drive | Files page, "Import from Google Drive", pick one file in Google's picker, see a read-only copy marked "Imported from Drive", and ask the assistant about it. | Checked on the live site: the file imports and the assistant reads it. |
| Save a report to Drive | Reports screen, Save to Drive, As DOCX and As PDF. Confirm the Folio folder, that the DOCX opens as a Google Doc, and that the link works. | to fill in |
| Disconnect Google Drive | Disconnect, confirm the token row is gone, and that a later import asks again. | to fill in |
| Scheduled task that uses the web | Schedule a task such as "every morning, find news on a topic". Confirm the result cites pages and the usage rows show the searches. | to fill in |
| A schedule that starts a research run | Schedule a task that asks for a report. Confirm one run starts and a second is not started while it works. | to fill in |
| The work card | Start research and confirm the card shows the bot, "Asked by you", the time, the current step, earlier steps and the model. Then trigger a handoff and a heartbeat run and confirm the card shows the request or wake line, no steps, and no stop control. | to fill in |
| The Reports screen | Open a finished report. Confirm the reading page, the linked citations, the "On this page" outline on a report with three or more headings, the Show more button on a long question, and the "All reports" button on a phone. Download Markdown, PDF and DOCX. | to fill in |
| Delete a report and delete a file | Delete each with its confirmation. Confirm the row goes, the byte count falls, and a copy in Drive stays. | to fill in |
| The theme switch | In Settings choose Dark, Light and System. Reload and confirm the choice stays and no flash of the other theme shows. Change the device setting while System is chosen. | to fill in |
| Research plan card | Ask for a report. Confirm a card appears with the plan and questions, change a line and press Confirm, and confirm the run starts with the plan you confirmed and the card then shows as answered. Reply in the chat instead and confirm the card shows as replaced. | to fill in |
| Delete an account that has files | Create an account, upload a file, delete the account, confirm the bucket folder is empty. | to fill in |
| The privacy page | Open `/privacy` while signed out. | to fill in |

### B. How to run it

See [README.md](../../README.md), section "Run it locally". It covers the API, the worker, the research service and the website.

### C. Requirements from `Goal.md` and where each is met

| `Goal.md` line | Section | State |
| --- | --- | --- |
| Functional: instruct any LLM in conversation and receive responses | 1, 2 | Live with the OpenAI defaults. Three tiers map to OpenAI, Anthropic or xAI by configuration and deploy (Anthropic and xAI tested only). No picker. |
| Functional: deep research reports | 1, 3 | Live |
| Functional: create, log in, log out and delete own account | 1, 7 | Live (delete with files: Appendix A) |
| Functional: inputs other than text, voice | 1 | Live |
| Functional: inputs other than text, files | 1 | Live |
| Functional: inputs other than text, Google Drive | 1 | Live for connecting, importing a file and reading it. Saving a report to Drive is tested only. |
| Functional: two or more original features, long-term memory | 3 | Live |
| Functional: two or more original features, periodic autonomous execution | 3 | Live for schedules. Heartbeat tested only. |
| Functional: two or more original features, a team of bots with handoff | 3 | Live. Heartbeat tested only. |
| Non-functional: usable as a web application | 1, 2 | Live |
| Non-functional: access only for specific users | 1, 7 | Live |
| Non-functional: expected number of users and production-ready design | 1 | Live. About 25 users, room for a few hundred. Failover and alerts not built. |
| Technical: Python backend | 2 | Live |
| Technical: React or React-based frontend | 2 | Live (Next.js) |
| Technical: Google Cloud with IaC | 2 | Live. Only the website runs on Vercel. |
| Technical: continuous QA with CI | 5 | Live |
| Technical: automated deployment with CD | 5 | Live |
| Optional: extra features and UX | 1, 3 | Live or tested only, as listed. The Team design is Live. The theme switch is tested only. |
| Optional: innovation in the development process | 5, Appendix D | Live |
| Report: service overview | 1 | Done |
| Report: technology and architecture | 2 | Done |
| Report: additional features and ingenuity | 3 | Done |
| Report: parts omitted and the policy to implement them | 4 | Done |
| Report: quality assurance and testing strategy | 5 | Done |
| Report: monitoring and logging design | 6 | Done. Alerts not built, design given. |
| Report: security measures | 7 | Done |
| Report: creativity and reasons in each section | 1 to 7 | Done |
| Report: other highlights in an appendix | Appendix D | Done |
| Deliverable: URL of the web application | Top of this report | https://folio.khamseaffan.com |
| Deliverable: report | This file | `docs/hand-in/report.md` |
| Deliverable: source code on GitHub (private is fine) | Not part of this report | The repository is private. **Still to do:** add the reviewers as collaborators after submission. |

### D. Other highlights

- **One author, end to end.** The product, the infrastructure, the pipeline and this report are by one person. The design is written in `docs/decisions.md`, `docs/architecture.md` and `docs/product/`.
- **Decisions come before code.** `AGENTS.md` requires evidence before a change to records or storage, and a discussion before any new fixed rule. Code limits are the exception, not the habit.
- **Limits are numbers.** Every limit in this report is a constant or a Terraform setting, so a reviewer can find it and change it.
- **Cost is measured.** Every billable call writes a usage row. I used one measured research run to set the research limits.
- **The code and `infra/` are the truth.** A few design pages describe a dead letter queue and confirmation cards. Neither is built. A failed run stays as a `dead` row in the `run` table, and a send on a website does not exist. This report follows the code.
- **The tier catalog is one file.** `backend/app/catalog.py` holds every model, its context window and its price, so a reviewer can check the cost figures in one place.
