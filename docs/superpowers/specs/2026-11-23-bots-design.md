# Bots

Project 2 of 3. Project 1 (research graph and model tiers) is built and open as a stack of PRs. Project 3 is the bot interface polish and the A2UI question. This document covers project 2 only.

## Intent

Folio is one assistant per account with many threads. The person wants real bots they create, like the named agents in Grok Bot: each has a job, keeps its own notes about the person, works while the person is away, and hands work to the other bots. The person should see that work inside the bot's own conversation. Today the product feels like a chat with an agent inside it. It should feel like a team of agents.

## Goals

- A bot is a first-class object the person creates: a name, a job in plain words, its own conversation, its own notes, its own schedules.
- A bot is one continuous conversation, not a list of threads.
- Each bot keeps its own notes and abilities about the person. Today's account-wide notes and abilities become a shared pool that every bot reads. A note is private to one bot or shared with all.
- Any of the person's bots can message any other. The message is a visible event in both bots' threads and wakes the receiving bot.
- A bot can work while the person is away: on its own schedules, on handoffs from other bots, and on an optional heartbeat (off by default). A heartbeat wake first runs a cheap light-tier check that decides to act or to sleep.
- Handoffs and heartbeats are bounded in code, so they cannot run up cost or loop.
- Existing data survives: every account gets a default bot called "Folio" that owns everything that exists today.
- The app is usable with bots, even if plain: the sidebar lists bots, a "+" creates one, and a bot's thread shows handoffs, heartbeat wakes, and schedule runs as simple inline lines.

## Non-goals

- Bot avatars and visual identity, the Activity and Library side panel, and the A2UI decision. These are project 3.
- A bot creating another bot. Only the person creates bots.
- Choosing a model per bot. The person still sees which model runs and cannot choose it.
- Sharing a bot with other people, or bots across accounts.
- New outside integrations beyond Google Drive.
- Per-bot usage caps. The usage cap stays one cap for the account.

## Anti-goals

- A handoff loop, a chain, or heartbeats that run up cost.
- A bot acting on a website without the person's confirmation. The existing rule stays.
- A bot reading another bot's private notes by any route.
- Losing the person's existing notes, abilities, files, threads, schedules, or reports.
- Code running before the database migration breaks the live services during a rollout.

## Constraints that stay

From `docs/product/`: a run that works while the person is away does not stop to ask a question, and a send on a website needs the person's confirmation, which an away bot cannot give, so that send waits. The token cap and the admin stop apply to every call, including handoffs and heartbeats. The research limits are unchanged. Model tiers from project 1 apply: heartbeat checks use the light tier, and a bot's chat turn uses the standard tier. Reports, files, Drive, settings, and sessions stay account-wide. The person cannot choose a model.

## Approaches considered

**A. A new `bot` table, with a `bot_id` on everything a bot owns (chosen).** Existing rows are backfilled to the default bot. A handoff is a message plus a queued run on the existing queue. The heartbeat reuses the every-minute tick. Private notes are enforced by queries. The largest change: about 11 backend modules touch `thread_id`, and 32 test files mention threads.

**B. A bot is a flagged thread.** Smaller migration, but one table plays two roles, and private notes tied to threads break for old history.

**C. A bot is a persona over the single account agent.** Quickest, but private notes become a convention, and handoff and heartbeat fit badly.

A was chosen by the person.

## Decisions the person made

- A bot is one continuous conversation (not many threads).
- Each bot keeps its own notes about the person, and notes can be shared between bots. Today's account-wide notes stay as the shared pool.
- Any bot can message any bot. Only the person creates bots.
- Heartbeat is included, optional per bot, off by default, with a light-tier wake-or-sleep decision.
- Existing threads stay as readable history under the default bot, called "Folio", in an "Older conversations" list. New messages start the bot's single continuous thread.
- Project 2 includes a plain working interface. Polish is project 3.

## Design (my calls unless marked above)

### Data

- `bot`: id, account_id, name (1 to 40 characters, unique per account ignoring case), job (text), heartbeat_every_minutes (null means off; allowed values 30, 60, 180, 360, 720, 1440), heartbeat_next_at, created_at. An account always has at least one bot. At most 20 bots per account.
- `thread.bot_id`, and `bot.current_thread_id`. A bot's conversation is its current thread. Every other thread of that bot is an older conversation: readable and deletable, not writable. No index enforces one thread per bot, so the existing frontend keeps working until the interface step of this project.
- `knowledge_file.bot_id` and `ability.bot_id`: null means shared. File names are unique per owner, so the unique key becomes account, owner (null counts as the shared owner), name.
- `schedule.bot_id`, `report.bot_id` (a tag; a report outlives its bot with the tag cleared), `run.bot_id`, `usage.bot_id` (nullable, for later per-bot totals).
- `run.from_bot_id` and `run.depth` for handoffs, and a `run.kind` for handoff and heartbeat runs. New message kinds for inline events: handoff received, handoff sent, heartbeat acted, with a nullable `message.peer_name` (the other bot's name at the time, so it survives a rename or delete). The message kind and run kind checks are changed idempotently.
- Everything new is nullable or defaulted so the old code keeps working against the new schema while a deploy rolls out, because the migration job runs first. The backfill is idempotent.

### Notes and abilities

- A bot reads its own notes plus the shared ones, and every result says whose it is. A bot never reads or lists another bot's private notes through any operation.
- Each bot also has its own `profile.md`, always included in its calls like the shared one, capped at 8,000 characters. The shared `profile.md` keeps its 20,000 limit.
- A bot saves a new note to its own notes, unless the person says to share it (share, or make private again, as operations).
- Deleting a bot deletes its private notes, abilities, schedules, and threads. Shared notes stay. Reports stay with their tag cleared.

### Conversation and prompts

- A chat turn knows the bot: its name, its job, its own profile, the shared profile, and the names and one-line jobs of the other bots, so it can hand work over.
- A schedule fires into its bot's conversation. Existing schedules are repointed to Folio and its current thread.

### Handoff

- A `message_bot` operation, available to every bot in chat, schedules, handoffs, and heartbeats, names the target bot and gives the text. It writes an inline event in both threads and queues a run for the receiving bot through the existing queue.
- The receiving bot works in its own thread, with the handoff text shown as a message from the sender. It can reply with `message_bot` and the answer to the person lands in its thread.
- Limits in code, with plain refusals back to the model: a chain at most 3 deep, at most 5 handoffs sent per run, at most 20 handoffs received per bot per hour, and a bot cannot message itself. A handoff is refused when the account is at its cap or stopped. A handoff that needs a website confirmation waits for the person.

### Heartbeat

- The every-minute tick also finds bots whose heartbeat is due. For each, a light-tier call gets the bot's job, its profile, the tail of its thread, and its upcoming schedules, and chooses between sleeping and acting on a stated task.
- A quiet wake writes no message, only a usage record with the operation `heartbeat`. An act wake writes an inline event and starts a normal run in the bot's thread.
- Caps: at most 6 acting wakes per bot per day. A wake is skipped while the bot already has a run working, while the account is at its cap, or when it is stopped.
- Away rules apply: no questions, and a send on a website waits for the person.

### Migration

- Each account gets a default bot, "Folio", with an empty job. Every existing thread, note, ability, schedule, report, and run is backfilled to it. Its existing threads become older conversations, and a fresh current thread is created and set as its current thread. New accounts get Folio on creation.
- The default bot can be renamed. The last bot of an account cannot be deleted.

### Interface in this project

- The sidebar lists bots (a status mark while a run works) and a "+". The "+" asks for a name and a job. The person can also create, rename, or delete a bot by telling any bot, the way threads work today; a bot never does this on its own. A bot's settings have the heartbeat setting and delete. Folio shows an "Older conversations" list.
- A bot's thread shows handoff, heartbeat, and schedule lines as plain inline text.
- The profile panel lists a bot's own notes and the shared ones, with a "shared" mark.
- Reports shows the bot that wrote each report. Files, Integrations, and Settings are unchanged.

### After the rollout (cleanup)

The rollout keeps temporary compatibility code so the live services and the old frontend work while the new version deploys: nullable `bot_id` columns, defaults that mean "no bot given", backfill and adoption steps in the migrations, and a fallback to the default bot for a legacy thread. This is expand-then-contract. The contract step is part of the work, not a favor for later: once everything is deployed, the migration job has run, no row lacks its bot, and no old service receives traffic, a follow-up change removes all of it. Each shim is marked in the code with `COMPAT(bots)` and listed in the plan, so none is forgotten. The same follow-up removes the still-true deferred findings of project 1. This cleanup ships separately and after the rollout, never in the same release, because it would break a rollout still in progress.

## Left to the builder

- API routes and their shapes. The module split, and how to sequence the work into reviewable steps (the suggested order: schema and backfill, notes ownership, bot conversation and prompts, schedules and reports and runs, handoff, heartbeat, plain interface).
- Exact error texts, and how the heartbeat tick is added to the existing tick without slowing it.
- Tests that must exist: private notes are unreadable by another bot through every operation (list, search, read, write, share, delete); handoff depth, rate, and self-message limits; heartbeat caps and skips; the backfill runs twice safely and loses nothing; old code works on the migrated schema.

## Open rule (my default, for the person to confirm or change)

`docs/product/abilities.md` says an ability runs while the person is away only as part of a schedule. With handoffs and heartbeats, a bot works away in two more ways. My default: a handoff run and an acting heartbeat run may use the bot's own abilities and the shared ones, the same as a schedule run. The rule on confirming a send does not change.

## Open numbers (my defaults, for the person to confirm or change)

20 bots per account, name 40 characters, bot `profile.md` 8,000 characters, chain depth 3, 5 handoffs sent per run, 20 handoffs received per bot per hour, 8 handoff runs queued or working per account, 60 handoffs per account per hour, 6 acting heartbeat wakes per bot per day, heartbeat choices from every 30 minutes to every day.
