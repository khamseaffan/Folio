# Decisions

`Goal.md` is the requirement list. This file holds the product decisions beyond that list. Every line in `Goal.md` holds.

## Product

- The product is for ongoing personal use. The submission checklist is the floor.
- Chat with memory, research reports, scheduled runs, and files plus Drive are all required.
- The two original features are long-term memory and the scheduled run.
- What is built (the MVP) and what is not (the MLP) are listed in `docs/product/mvp-mlp.md`.

## Interface

- The product reads as a team of agents. The direction is Team: a "Your team" sidebar with a face and a status line for each bot, handoff and heartbeat cards, a serif reading card for long answers, an empty state for each bot, and a row of bot chips on a phone. The gallery of the three directions that were weighed is `docs/design/directions.html`.
- There are two designed themes, not one palette swapped. Light is the default, because a person who has not chosen should get the same screen on every device. Dark is a neutral graphite, so the page does not glare and the accent does not vibrate.
- Light: paper `#faf8ff`, raised `#ffffff`, ink `#231f33`, accent violet `#5b3fd9`, with white text on the accent.
- Dark: paper `#1b1c1f`, raised `#26272b`, ink `#dcdde0`, accent `#9aa7f0`, with `#1b1c1f` text on the accent.
- Four bot colours, each a pale fill with a dark ink in Light and a dark fill with a pale ink in Dark. Text is Figtree, and reading surfaces are Newsreader. The tokens are in `frontend/app/globals.css`, and text pairs are held to 4.5 to 1 and control edges to 3 to 1.
- The theme is a per-browser choice (Light, Dark, or System), stored in the browser and not on the account. It is a display preference, so it needs no row and no route, and another browser starts in Light. System is the only choice that reads the device setting. A script in the page head applies the choice before the first paint, so there is no flash of the other theme.
- A card the code can build is a typed React component: the work card, and later the confirmation card. A2UI is used only for a card a model composes where code cannot know the layout, which today is the research plan card. A model never writes progress, and it never writes what a confirmation shows, because then a model would decide what the person is shown before they agree. The reasons are in `docs/design/a2ui.md`.
- The work card tells the person which bot works, who asked, the current step, up to four earlier steps, and the time, and it names the model on a research step. It has a slot for a confirmation card. It shows live steps only for research, because only research writes them, and it has no stop control. A person cancels a research run by telling the bot, and the Stop button reaches only a reply that is streaming. Giving the other runs steps and a stop is a later change that needs a cancel route that works on a run row (`docs/product/later.md`).

## People

- A person on the allowlist creates an account by signing in. The allowlist, sign-in, and sessions are in `docs/product/access.md`.
- Each person has a private account.
- An account has bots. A bot is a name, a job, and one continuous conversation, with its own notes, abilities, schedules, and an optional heartbeat. Detail is in `docs/product/bots.md`.
- The person changes product records by telling the agent in the chat. The direct controls are in `docs/product/control.md`.
- The screens are chat, reports, files, a profile panel, integrations, and settings. Detail is in `docs/product/screens.md`.
- A new account asks for a display name. The agent uses that name. Detail is in `docs/product/access.md`.
- A short chat and a long chat look the same. The thread summary is ready before a call leaves an older message out. Detail is in `docs/product/conversations.md`.
- A failed chat reply keeps the person's message. The thread says "That didn't go through." Try again sends that same message once more. Detail is in `docs/product/failure.md`.
- Memory, files, Drive, research, and scheduled runs are not shared across accounts. Bots of one account share a pool of notes and abilities that a bot moves its own into on purpose.

## Models

- The platform holds the provider keys.
- Folio has three model tiers, strong, standard, and light, each mapped to an entry in a model catalog by `FOLIO_MODEL_STRONG`, `FOLIO_MODEL_STANDARD`, and `FOLIO_MODEL_LIGHT`. The defaults are `gpt-6.1-sol`, `gpt-6.1-terra`, and `gpt-6-luna`, all OpenAI. The catalog also holds Anthropic and xAI models. Chat and scheduled runs use the standard tier to keep everyday cost down. Research uses all three. The admin sets the mapping in configuration. The person cannot choose a model and only sees the running model on the research steps of the work card. A settings screen is not built. Tools, memory, and the loop stay the same. Detail is in `docs/product/models.md`.
- The call goes through a LangChain chat model inside the LangGraph loop. The website does not call the model.
- Each email stops at 10 million recorded total tokens unless that cap is raised. The cap and the stop stay with the email after the account is deleted. The person sees tokens and the file byte count.

## Harness

- The loop is LangGraph, in the API and the worker. The agent has tools and memory.
- The brain is a LangChain chat model. The admin maps each tier to a provider and a model. The graph, the tools, and the memory stay the same.
- The model chooses the tool, the memory, and the words. Code runs a gate before the tool. The model does not decide that a gate passed.
- OpenClaw and Hermes are not the core. Google ADK is not the loop. The Vercel AI SDK does not call the model.
- Chat runs in the API request. It reads `profile.md`, the thread window, and files it looks up.
- An ability is a way of working the agent remembers for that account. Detail is in `docs/product/abilities.md`.
- Research runs on the worker and writes one report. It is a LangGraph graph of three nodes, plan, research, and write, and each node runs on the tier that suits it: strong plans and writes, standard searches and decides, light digests pages. The model ends reading with the `finish_reading` tool. Code enforces the limits. Detail is in `docs/product/research.md`.
- A scheduled run uses the same worker. It runs the task the person described and writes a message or a report. Detail is in `docs/product/schedules.md`.
- The worker drives the browser. Detail is in `docs/product/browser.md`.
- A scheduled run, a handoff run, and a heartbeat run never stop to ask a question. A scheduled run does not send email or write to Drive. It may open the web when the task needs it. A send on a website runs only after the person confirms that exact send. Detail is in `docs/product/confirmations.md`.

## Bots

- The `bot` table holds a bot. A thread, schedule, run, report, usage row, note, and ability carries a `bot_id`. A note or ability with no bot is shared. A bot's deletion removes its threads, schedules, own notes, and own abilities, and clears the tag on reports, runs, and usage.
- A bot is one continuous conversation through `bot.current_thread_id`. The person does not make threads. Every other thread of a bot is an older conversation: readable, deletable, and not continued.
- A handoff is a message line in each bot's conversation and a queued `handoff` run for the receiver on the existing queue. The limits are in code and are listed in `docs/product/bots.md`.
- The heartbeat runs on the existing once-a-minute tick, after the schedules and the recovery of stuck runs, within a 40 second budget counted from the start of the tick. The check uses the light tier, and an acting run uses the standard tier.
- A bot's chat history includes the result of every run in its conversation (schedule, handoff, heartbeat, research) and the heartbeat lines, as the bot's own words, so it knows what it already did on its own. Failure and question lines stay out. The person message being answered or retried is always the last block, so a result written after it is shown just before it and no prompt ends with an assistant block (on Anthropic that would be a prefill).
- An account's handoffs are bounded as a whole as well as per bot, because every account shares one run queue: at most 8 handoff runs queued or working, and at most 60 created in an hour.
- Privacy between bots is enforced by the queries that read notes and abilities, not by the model.
- The migrations hold only the final table definitions. No compatibility code for an older shape exists.

### Stored shapes

A bot's other threads stay as older conversations, readable and deletable, because they hold real history. They are not writable. `schedule.thread_id` is an optional column that a thread's deletion clears, because a schedule fires into the bot's current thread. `run.bot_id`, `report.bot_id` and `usage.bot_id` are nullable, because deleting a bot clears the tag and keeps those rows.

### Deploying

The order, and the short windows during a rolling deploy, are in `infra/README.md` under "Deploying".

### Open question

A scheduled run has operations that cannot be undone: `delete_knowledge`, `delete_profile`, `delete_ability`, `delete_thread`, `share_note`, `make_note_private`, `share_ability`, `make_ability_private`, `message_bot`, and `start_research`. `delete_file` and `delete_schedule` are chat-only, so no run has them. The only rule that a run's task is not the person's approval is in the prompt. The confirmed send on a website is not built, so no run has code that stops a destructive operation for the person's approval.

Whether to withhold the destructive operations from runs is for the person to decide. Today the rule is narrow and covers the two kinds of run no person starts:

- A `handoff` run and a `heartbeat` run are not offered, and are refused as unknown, `delete_profile`, `delete_knowledge`, `delete_ability`, `delete_thread`, `share_note`, `make_note_private`, `share_ability`, and `make_ability_private`.
- In those runs `write_knowledge`, `append_knowledge`, `edit_knowledge`, and `write_ability` change only the bot's own notes and abilities. A shared write, or a change to a shared note or ability, is refused. Shared notes can still be read.
- A scheduled run keeps every operation: the person set its task in the chat.
- The prompts say it too: the handoff rule says never to copy the bot's own notes into a message to another bot unless the person asked, a received message is shown between begin and end markers on one JSON line in the run and in later turns, and a heartbeat task says it came from an automatic check over text that can include web pages and other bots' messages.

To revert it, set `LIMIT_AUTONOMOUS_RUNS = False` in `backend/app/operations.py`. Handoff and heartbeat runs then get exactly what a scheduled run gets. The prompt wording stays.

## Inputs

- Voice is speech turned into a chat message. Detail is in `docs/product/voice.md`.
- A Drive import is read-only and private.
- A Drive import is a copy from that moment. Later Drive edits wait for another import. Detail is in `docs/product/drive.md`.
- Folio asks Google only for the narrow `drive.file` permission. It reaches the files the person picks and the files Folio saves, and the agent cannot search or list Drive. The person picks each file in Google's picker. A broader permission would let a bot read files nobody chose, and it would bring a heavier review by Google.
- A report leaves Folio as a download in Markdown, PDF, or DOCX, or as a save to a folder called "Folio" in the person's My Drive. The DOCX is converted on upload and opens as a Google Doc, and the PDF stays a PDF. Only the person's click saves, so the agent, a schedule, and a run cannot write to Drive. The PDF and DOCX are built when asked and not stored, so the row stays the one copy of the text.
- A Delete button for a report or a file runs the same operation as telling the agent to delete it. It asks first and says that a copy in Google Drive stays in Drive. No delete touches Drive, because Folio holds only the copy it made and does not own the original.

## Data

- Postgres is the source of truth for the account and everything after sign-in. Reads and writes use the primary. The database major is PostgreSQL 18. The record rules are in `docs/product/records.md`.
- A dependency is not pinned to an older major. The API runs on Python 3.13.
- Firebase Authentication holds the sign-in. A typed email with no inbox proof is not a sign-in.
- The queue delivers at least once. A queued run is its own row, and its id is the job id. The report or the message points at that run. A queued run retries a dead provider three times after the first attempt, then the failed run stays in the `run` table as the record for developers, because Cloud Tasks has no dead letter queue. Detail is in `docs/product/records.md` and `docs/product/failure.md`.
- A file is visible after the bytes are stored and the database row commits. Upload and task-file bytes are counted per account. The model reads the opened file. A file that fits is sent whole. A file that does not fit is read in successive parts in that same run. Folio keeps no embedding index. Detail is in `docs/product/files.md`.
- A report's question, its text, how the run stopped, its source list, and its ready status commit together.
- Memory rows commit with the chat turn that created them.
- A schedule, a handoff run, and a heartbeat run are tagged with their bot, and the usage of each counts toward the one account cap.

## Security

- An account requires an allowlisted email.
- Firebase Authentication holds the sign-in. The account stores no password. Session rules are in `docs/product/access.md`.
- Every row and file prefix has an owner.
- A request that changes something is refused when it names an origin that is not the website. The check runs before any route.
- The page is never given a session id. A session in the settings screen is named by a hash of its id.
- Model keys and integration secrets are envelope-encrypted with Cloud KMS.
- Secret Manager holds app secrets only.
- Cloud SQL has a private IP.
- Scheduler and Cloud Tasks call Cloud Run with Google identity tokens.
- Deleting an account is immediate and cannot be restored. It removes the Firebase sign-in, sessions, rows, files, the integration secrets, browser cookies, and schedules. It leaves the usage rows for that email. It does not remove the platform model keys.

## Capacity

- About 25 people, with room for a few hundred.
- One region, `us-central1`. Cloud SQL regional failover is for outage, not for reads.
- A second live region is out of scope.
- If the database primary is lost: minutes of data loss, minutes to fail over.
- While Postgres is unavailable, the app stops and shows that the system is down.

## Build

Folio has five stages plus a deployment pipeline. Each stage below states what it delivers.

- Stage 1 is the account. An allowed email signs in through Firebase, a session exists, and ending it is logging out.
- Stage 2 is the chat turn. One thread, one reply, and one usage row. The thread summary follows that turn, before a call leaves an older message out.
- Stage 2.5 is the CI/CD pipeline. The site is live at https://folio.khamseaffan.com. A pull request runs four checks. A merge deploys the website through Vercel and the worker, the API, and the research service through GitHub Actions. Terraform is applied by a person after a plan review, so CI holds no infrastructure-admin power. See `docs/superpowers/specs/2026-11-13-deployment-design.md`.
- Stage 3 is files and memory.
- Stage 4 is research and schedules. These are the first jobs on the queue.
- Stage 5 is one Drive copy, dictation, token totals, and the public page. The browser task and the send on a website are not built (`docs/product/browser.md`).
- Bots, handoff, the heartbeat, and the model tiers follow the five stages. They are described in `docs/product/bots.md` and `docs/product/models.md`.
- No further stage is planned.

## Hand-in

- Deliverables stay those in `Goal.md`: live URL, report, GitHub.
- The report is `docs/hand-in/report.md`.
- The report's omissions section covers only work beyond `Goal.md`.
