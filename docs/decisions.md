# Decisions

[Goal.md](../Goal.md) is the requirement list. This file records the product decisions beyond it. Every line in `Goal.md` holds.

## Product

- Folio is for ongoing personal use. The submission checklist is the minimum.
- Chat, deep research, accounts, and inputs other than text are the requirements.
- Beyond that list, the product has long-term memory, abilities, a team of bots with handoff, schedules, a model picked per job, and a research plan the person confirms.
- [docs/product/mvp-mlp.md](product/mvp-mlp.md) lists what exists and what is planned.

## Interface

- **A team of agents.** The product reads as a team: a "Your team" sidebar with a face and a status line for each bot, a handoff line in each conversation, a serif reading card for long answers, an empty state for each bot, and a row of bot chips on a phone. [design/directions.html](design/directions.html) shows the three directions that were weighed.
- **Two themes.** Light and Dark are each designed, not one palette swapped. Light is the default, so a person who has not chosen sees the same screen on every device. Dark is a neutral graphite, so the page does not glare and the accent does not vibrate. The colors are in `frontend/app/globals.css`. Text pairs keep a 4.5 to 1 contrast and control edges 3 to 1.
- **Theme is a browser setting.** It is Light, Dark or System, stored in the browser and not on the account. It is a display preference, so it needs no database row and no route. A script in the page head applies it before the first paint, so there is no flash.
- **Cards.** A card that code can build is a typed React component, such as the work card. A2UI is used only for a card that a model composes where code cannot know the layout, which is the research plan card. A model never writes progress, and never writes what a confirmation shows, because then a model would decide what the person is shown before they agree. [design/a2ui.md](design/a2ui.md) has the reasons.
- **The work card** tells the person which bot works, who asked, the current step, up to four earlier steps and the time. On a research step it names the model. It shows live steps only for research, because only research writes them. It has no stop control. The person cancels research by telling the bot. Steps and a stop for other runs need a cancel route that works on a run, and do not exist yet.

## People

- A person on the allowlist creates an account by signing in. [product/access.md](product/access.md) has the rules.
- An account has bots. A bot is a name, a job and one continuous conversation, with its own notes, abilities and schedules. [product/bots.md](product/bots.md) has the details.
- The person changes records by telling the agent in the chat. The direct controls are in [product/control.md](product/control.md).
- A new account asks for a display name, and the agent uses it.
- A short chat and a long chat look the same. The summary of older messages is ready before a call leaves an older message out.
- A failed chat reply keeps the person's message, shows "That didn't go through." and offers Try again.
- Memory, files, Drive, research and schedules are never shared across accounts. Bots of one account share a pool of notes and abilities, and a bot moves one into it only on purpose.

## Models

- The platform holds the provider keys.
- Folio has three tiers: strong, standard and light. The owner maps each tier to a model in a catalog of OpenAI, Anthropic and xAI models, in configuration. Chat and scheduled runs use the standard tier to keep everyday cost down. Research uses all three.
- The person cannot choose a model. The work card shows which one runs a research step. There is no settings screen for models.
- The model is called through LangChain inside a LangGraph loop. The website never calls a model. Tools, memory and the loop stay the same when a tier moves to another model.
- Each email has a usage cap, and the cap stays with the email after the account is deleted. [product/models.md](product/models.md) has the details.

## The agent harness

- The agent has tools and memory. The model chooses the tool, the memory and the words. Code runs a gate before a tool, and the model never decides that a gate passed.
- The loop is LangGraph, in the API and the worker. OpenClaw and Hermes are not the core, Google ADK is not the loop, and the Vercel AI SDK does not call the model.
- Chat runs inside the API request. It reads the profile, the recent messages and any files it looks up.
- Research runs on its own service as a graph of three steps: plan, research and write. Each step uses the tier that suits it. The model ends reading with the `finish_reading` tool, and code enforces the limits. [product/research.md](product/research.md)
- A scheduled run uses the worker. It does the task the person described and writes a message or a report. [product/schedules.md](product/schedules.md)
- A scheduled run and a handoff run never stop to ask a question. A scheduled run does not send email or write to Drive. It may open the web when the task needs it. There is no tool for sending on a website. [product/confirmations.md](product/confirmations.md)

## Bots

- A bot is one continuous conversation. The person does not create conversations, and the app has no list of them. The sidebar lists bots, and choosing one opens its conversation. A conversation goes only with its bot.
- A handoff is a message line in each bot's conversation plus a queued run for the receiver, on the queue that schedules already use. The limits are in [product/bots.md](product/bots.md).
- An account has at most 8 handoffs waiting or running, and creates at most 60 in an hour. Handoffs go on `folio-runs`.
- A bot's history includes the result of every run in its conversation, as the bot's own words, so it knows what it already did alone. Failure and question lines stay out. The message being answered is always last, so a prompt never ends with an assistant message.
- Privacy between bots is enforced by the database queries, not by the model.
- A bot's deletion removes its conversation, schedules, own notes and own abilities, and clears the bot's name on reports, runs and usage records.
- The migrations hold the table definitions and are safe to run again. They do not backfill. A constraint that still allows the removed heartbeat operation is replaced only after no usage row has it.

### Open question: runs that nobody started

A scheduled run has operations that cannot be undone: deleting notes or abilities, sharing them, sending a handoff message and starting research. The rule that a run's task is not the person's approval is only in the prompt, because sending on a website does not exist yet.

Whether to withhold these operations from every run is for the owner to decide. Today the rule covers only handoff runs, which no person starts:

- A handoff run is not offered the operations that delete or share notes and abilities.
- It writes only the bot's own notes and abilities and can still read the shared ones.
- A scheduled run keeps every operation, because the person set its task in the chat.
- The prompt says to never copy the bot's own notes into a handoff message unless the person asked. A received message is shown between begin and end markers.

To turn the rule off, set `LIMIT_AUTONOMOUS_RUNS = False` in `backend/app/operations.py`. Handoff runs then get what a scheduled run gets.

## Inputs

- Voice becomes text in the message box. [product/voice.md](product/voice.md)
- A Drive import is a private, read-only copy made at that moment. Later edits in Drive wait for another import.
- Folio asks Google only for the narrow `drive.file` permission. It reaches the files the person picks and the files Folio saves. The agent cannot search or list Drive. A broader permission would let a bot read files nobody chose.
- A report leaves Folio as a download in Markdown, PDF or Word, or as a save to a "Folio" folder in the person's Drive. Only the person's click saves, so the agent and schedules cannot write to Drive. The PDF and Word copies are built when asked and not stored, so the database row is the one copy of the text.
- A Delete button for a report or a file does what telling the agent to delete does. It asks first and says that a copy in Google Drive stays in Drive. No delete touches Drive, because Folio holds only the copy it made.

## Data

- PostgreSQL is the source of truth for the account and everything after sign-in. The API runs on Python 3.13, and dependencies are not pinned to older major versions.
- Firebase Authentication holds the sign-in. A typed email with no proof from its inbox is not a sign-in.
- The queue delivers at least once, so a queued run is its own row and its id is the job id. A dead model provider is retried three times, then the failed run stays in the `run` table as the record for developers, because Cloud Tasks has no dead letter queue. [product/failure.md](product/failure.md)
- A file is visible after its bytes are stored and its row is saved. The model reads the opened file. Folio keeps no search index of files. [product/files.md](product/files.md)
- A report's question, text, stop note, sources and ready status are saved together.
- Memory rows are saved with the chat turn that created them.
- Schedule and handoff runs carry their bot, and their usage counts toward the one account cap.

## Security

- An account needs an allowlisted email, and Firebase holds the sign-in. Folio stores no password.
- Every row and file path has an owner.
- A request that changes something is refused when it names an origin other than the website. The check runs before any route.
- The page never sees a session id. The settings screen names a session by a hash of its id.
- Model keys and the Drive client secret are in Secret Manager. The Drive refresh token is encrypted with Cloud KMS, and the account is bound into the ciphertext.
- The database has a private address.
- Cloud Scheduler and Cloud Tasks call Cloud Run with Google identity tokens.
- Deleting an account is immediate and cannot be undone. It leaves only the usage records for that email.

## Scale

Folio is designed for about 25 people, with room for a few hundred, in one region (`us-central1`). A second live region is out of scope. The database is zonal, with backups on and no standby. There is no automatic failover. While the database is down, the app stops and says so.

## How it is built and delivered

- Accounts and sign-in come first, then the chat turn and its summary, then files and memory, then research and schedules, then one Drive copy, dictation, token totals and the public page. Bots, handoff and the model tiers follow.
- A pull request runs the checks for the paths it changes: backend lint and tests, frontend lint, typecheck and production build, Terraform format and validate, both image builds, and the browser test. A merge to `main` deploys the worker, the API and the research service through GitHub Actions when that commit is still the tip. Vercel builds the website from its GitHub connection. A person applies Terraform after reading the plan, so CI holds no infrastructure admin power. [superpowers/specs/2026-11-13-deployment-design.md](superpowers/specs/2026-11-13-deployment-design.md)
- What is planned next is in [product/mvp-mlp.md](product/mvp-mlp.md). Ideas that are not planned are in [product/later.md](product/later.md).

## Hand-in

- The deliverables are those in `Goal.md`: the live URL, the report and the GitHub repository.
- The report is [hand-in/report.md](hand-in/report.md). Its omissions section covers only work beyond `Goal.md`.
