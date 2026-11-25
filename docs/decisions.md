# Decisions

`Goal.md` is the requirement list. This file is what we added. Every line in `Goal.md` still stands.

## Product

- The product is for ongoing personal use. The submission checklist is the floor.
- Chat with memory, research reports, scheduled runs, and files plus Drive are all required.
- The two original features are long-term memory and the scheduled run.
- This version and the later version are listed in `docs/product/mvp-mlp.md`.

## Color

The colors are a cherry blossom morning in front of Mount Fuji.

- Ink is `#243140`. Muted text is `#6e7d8c`.
- Snow is `#f4f1ef`. Sky is `#d7e4ee`. Petal is `#f6d5d8`.
- Fuji is `#3d5872`. It is the mountain and the solid button. Text on the button is `#f7f4f1`.
- Blossom is `#d98996`. An error is `#9b4454`.

## People

- A person on the allowlist creates an account by signing in. The allowlist, sign-in, and sessions are in `docs/product/access.md`.
- Each person has a private account.
- An account has bots. A bot is a name, a job, and one continuous conversation, with its own notes, abilities, schedules, and an optional heartbeat. Detail is in `docs/product/bots.md`.
- The person changes product records by telling the agent in the chat. The direct controls are in `docs/product/control.md`.
- Day one screens are chat, reports, files, a profile panel, and settings. Detail is in `docs/product/screens.md`.
- A new account asks for a display name. The agent uses that name. Detail is in `docs/product/access.md`.
- A short chat and a long chat look the same. The thread summary is ready before a call leaves an older message out. Detail is in `docs/product/conversations.md`.
- A failed chat reply keeps the person's message. The thread says "That didn't go through." Try again sends that same message once more. Detail is in `docs/product/failure.md`.
- Memory, files, Drive, research, and scheduled runs are not shared across accounts. Bots of one account share a pool of notes and abilities that a bot moves its own into on purpose.

## Models

- The platform holds the provider keys.
- Folio has three model tiers, strong, standard, and light, each mapped to an entry in a model catalog by `FOLIO_MODEL_STRONG`, `FOLIO_MODEL_STANDARD`, and `FOLIO_MODEL_LIGHT`. The defaults are `gpt-6.1-sol`, `gpt-6.1-terra`, and `gpt-6-luna`, all OpenAI. The catalog also holds Anthropic and xAI models. Chat and scheduled runs use the standard tier to keep everyday cost down. Research uses all three. The admin sets the mapping in configuration. The person cannot choose a model and only sees the running model in the research banner. A settings screen is not built. Tools, memory, and the loop stay the same. Detail is in `docs/product/models.md`.
- The call goes through a LangChain chat model inside the LangGraph loop. The website does not call the model.
- Each email stops at 10 million recorded total tokens unless that cap is raised. The cap and the stop stay with the email after the account is deleted. The person sees tokens and the file byte count.

## Harness

- The loop is LangGraph, in the API and the worker. The agent has tools and memory.
- The brain is a LangChain chat model. The admin maps each tier to a provider and a model. The graph, the tools, and the memory stay the same.
- The model chooses the tool, the memory, and the words. Code runs a gate before the tool. The model does not decide that a gate passed.
- OpenClaw and Hermes are not the core. Google ADK is not the loop. The Vercel AI SDK does not call the model.
- Chat runs in the API request. It reads `profile.md`, the thread window, and files it looks up.
- An ability is a way of working the agent remembers for that account. Detail is in `docs/product/abilities.md`.
- Research runs on the worker and writes one report. It is a LangGraph graph of three nodes, plan, research, and write, and each node runs on the tier that suits it: strong plans and writes, standard searches and decides, light digests pages. The model ends reading with the `finish_reading` tool. The limits in code are unchanged. Detail is in `docs/product/research.md`.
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
- The bots rollout was expand then contract. The migration first added the columns, filled them in and kept the old shapes working. After the rollout was live, a separate change removed that compatibility code, and the migrations now hold only the final table definitions.

### Rollout cleanup (done)

The compatibility code of the bots rollout was removed once everything was deployed, the migration job had run, no thread or schedule lacked a bot in the live database, and no old service received traffic. What stayed, and why: older conversations (a bot's other threads) stay readable and deletable, because they hold real history; they are not writable. `schedule.thread_id` stays as an optional column that a thread's deletion clears. `run.bot_id`, `report.bot_id` and `usage.bot_id` stay nullable, because deleting a bot clears the tag and keeps those rows.

### Deploying bots

The order, and the short windows during a rolling deploy, are in `infra/README.md` under "Deploying bots".

### Open question

A scheduled run still has operations that cannot be undone: `delete_knowledge`, `delete_profile`, `delete_ability`, `delete_thread`, `share_note`, `make_note_private`, `share_ability`, `make_ability_private`, `message_bot`, and `start_research`. `delete_file` and `delete_schedule` are chat-only, so no run has them. The only rule that a run's task is not the person's approval is in the prompt. The confirmed send on a website is not built, so no run has code that stops a destructive operation for the person's approval.

Whether to withhold the destructive operations from runs is for the person to decide. Until they do, it is implemented narrowly, for the two kinds of run no person starts:

- A `handoff` run and a `heartbeat` run are not offered, and are refused as unknown, `delete_profile`, `delete_knowledge`, `delete_ability`, `delete_thread`, `share_note`, `make_note_private`, `share_ability`, and `make_ability_private`.
- In those runs `write_knowledge`, `append_knowledge`, `edit_knowledge`, and `write_ability` change only the bot's own notes and abilities. A shared write, or a change to a shared note or ability, is refused. Shared notes can still be read.
- A scheduled run is unchanged: the person set its task in the chat.
- The prompts say it too: the handoff rule says never to copy the bot's own notes into a message to another bot unless the person asked, a received message is shown between begin and end markers on one JSON line in the run and in later turns, and a heartbeat task says it came from an automatic check over text that can include web pages and other bots' messages.

To revert it, set `LIMIT_AUTONOMOUS_RUNS = False` in `backend/app/operations.py`. Handoff and heartbeat runs then get exactly what a scheduled run gets. The prompt wording stays.

## Inputs

- Voice is speech turned into a chat message. Detail is in `docs/product/voice.md`.
- A Drive import is read-only and private.
- A Drive import is a copy from that moment. Later Drive edits wait for another import. Detail is in `docs/product/drive.md`.

## Data

- Postgres is the source of truth for the account and everything after sign-in. Reads and writes use the primary. The database major is PostgreSQL 18. The record rules are in `docs/product/records.md`.
- A dependency is not pinned to an older major. The API runs on Python 3.13.
- Firebase Authentication holds the sign-in. Stage 1 uses that sign-in. A typed email with no inbox proof is not a sign-in.
- The queue delivers at least once. A queued run is its own row, and its id is the job id. The report or the message points at that run. A queued run retries a dead provider three times after the first attempt, then the failed run stays on a dead letter queue. Detail is in `docs/product/records.md` and `docs/product/failure.md`.
- A file is visible after the bytes are stored and the database row commits. Upload and task-file bytes are counted per account. The model reads the opened file. A file that fits is sent whole. A file that does not fit is read in successive parts in that same run. This version keeps no embedding index. Detail is in `docs/product/files.md`.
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

The local build has five stages. The deployment pipeline is stage 2.5.

- Stage 1 is an account on this machine. An allowed email signs in through Firebase, a session exists, and ending it is logging out.
- Stage 2 is one chat turn. One thread, one reply, and one usage row. The thread summary follows that turn, before a call leaves an older message out.
- Stage 2.5 is the CI/CD pipeline. It is built. The site is live at https://folio.khamseaffan.com. A pull request runs four checks. A merge deploys the website through Vercel and the API through GitHub Actions. Terraform is applied by a person after a plan review, so CI holds no infrastructure-admin power. See `docs/superpowers/specs/2026-11-13-deployment-design.md`.
- Stage 3 is files and memory.
- Stage 4 is research and a schedule. These are the first jobs on the queue.
- Stage 5 is one Drive copy, then the browser, then dictation, token totals, and the public page.
- Stages after these five are still to be studied.

## Hand-in

- Deliverables stay those in `Goal.md`: live URL, report, GitHub.
- The draft report is `docs/hand-in/report.md`.
- The report's omissions section covers only work beyond `Goal.md`.
