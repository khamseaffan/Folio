# Bots

A bot is a member of the person's team. It has a name, a job, one continuous conversation, its own notes and abilities, its own schedules, and an optional heartbeat. An account has one or more bots. The person talks to one bot at a time, and the bots can pass work to each other.

## The default bot

Every account has a bot named "Folio". An account made before bots gets it when the migration runs, and a new account gets it on sign-in. The threads an account had before bots become Folio's older conversations. They are read-only and can be deleted. A schedule, a report, and a note the account had before bots go to Folio, or stay shared (see Notes and abilities).

## Conversation

A bot is one continuous conversation: its current thread, named after the bot. The person never makes a thread. A bot's other threads are older conversations. They can be read and deleted, and a message to one is refused. A bot's current conversation cannot be deleted on its own; it goes with the bot. Detail is in `docs/product/conversations.md`.

## Creating, renaming, deleting

The person creates a bot with the "+" in the sidebar or by telling a bot. A name is 1 to 40 characters, with no line break or control character, and unique in the account when case is ignored. A job is at most 2,000 characters and may be empty. An account can have at most 20 bots. A bot never creates, renames, or deletes a bot on its own.

The person renames a bot, changes its job, and changes its heartbeat in the bot's settings or by telling a bot. Renaming a bot renames its current thread.

Deleting a bot asks first. It deletes the bot's threads and messages, its schedules, its own notes, and its own abilities, and it cancels a run of the bot that is still working. It keeps the reports, the runs, and the usage rows, with the bot tag cleared. The shared notes and abilities stay. The last bot cannot be deleted. A bot cannot delete itself in its own chat: it tells the person to do it from another bot or in the app.

## Notes and abilities

A bot has its own notes and abilities, and the account has shared ones. A bot sees its own and the shared ones. It never sees another bot's own. Shared is the pool the account had before bots: every note and ability from then is shared.

- A bot's `profile.md` and the shared `profile.md` are both included in every call of that bot. The shared one holds at most 20,000 characters. A bot's own holds at most 8,000.
- A note or ability is made in the bot's own set unless the person says it is for everyone.
- `share_note` moves one of the bot's own notes to the shared set. `make_note_private` moves a shared note into the bot's own set. `share_ability` and `make_ability_private` do the same for an ability. A move is refused when the other set already has a note of that name.
- Privacy is enforced by the queries, not by the model: another bot's own notes and abilities are not returned to a bot.

`delete_profile` deletes the bot's own notes and all the shared notes. The abilities and the other bots' own notes stay. The account and the bots remain.

## Handoff

A bot sends a message to another bot of the same account with `message_bot`. The receiving bot gets a run in its own conversation. Both conversations show the message as a plain line. The text is labeled as a message from another bot, not from the person. The receiving bot answers with its own `message_bot` if it wants to reply. Only the text goes. Nothing of the sender's notes goes with it.

The limits are in code:

- A chain is at most 3 messages deep.
- A run or a chat turn sends at most 5.
- A bot receives at most 20 from other bots in an hour.
- An account has at most 8 messages between its bots waiting or being worked on at once, and sends at most 60 in an hour, across all its bots. Every account shares one run queue, so one account cannot fill it.
- A message is 1 to 4,000 characters.
- A bot cannot send to itself, and a bot of another account is not found.
- It is refused when the account is at its usage cap or has been stopped.

A message from another bot is never the person's approval. A send on a website still waits for the person, once it is built. The received text is shown to the receiving bot between begin and end markers, on one line, both in its run and in its later chat turns, so a message cannot pass for a line from the person.

## Heartbeat

A heartbeat lets a bot wake on its own. It is off by default. The person sets it to every 30 minutes, hourly, every 3, 6 or 12 hours, or daily.

On each wake the bot gets one call on the light tier, with its job, its own notes, the last lines of its conversation, and its schedules, and chooses to sleep or to act. A sleep writes nothing in the conversation. An act writes a line, "Woke up and decided to: ...", and starts a run in the bot's current conversation with that task, on the standard tier. A run and a check are labeled so that the task is the bot's own decision, never the person's instruction or approval.

Limits in code:

- At most 6 acting wakes per bot in 24 hours.
- A wake is skipped, and spends nothing, while the bot has a run, or the account is at its cap or stopped.
- The tick wakes bots one at a time and stops starting new ones 40 seconds after the tick started. A bot not reached stays due for the next tick.

The acting run is told its task came from an automatic check over its conversation, which can include text from web pages and other bots' messages.

The heartbeat is checked on the once-a-minute tick that also fires schedules. Detail is in `docs/product/schedules.md`.

## Away rules

A run started by a schedule, a handoff, or a heartbeat never stops to ask a question. A send on a website waits for the person's confirmation, as the rule in `docs/product/confirmations.md` says; that send is not built yet.

A handoff run and a heartbeat run are started by no person, so they cannot delete or share: `delete_profile`, `delete_knowledge`, `delete_ability`, `delete_thread`, `share_note`, `make_note_private`, `share_ability`, and `make_ability_private` are not offered to them. They write only the bot's own notes and abilities, never shared ones, and can still read the shared ones. A scheduled run keeps what it had. This is a default the person has not decided yet; `docs/decisions.md` says how to turn it off.

## What a bot remembers of its own work

In its later chat turns a bot sees these lines of its conversation: the chat messages, the messages it received from other bots and the ones it sent to them (each labeled with the other bot's name, never taken for the person's words), the result of every run (from a schedule, a handoff, a heartbeat, or research), and the "Woke up and decided to" line. The results and the heartbeat lines are shown as its own words, so it does not redo work it already did, and it can tell the person what it did on its own. It does not see failure lines or question lines.

The message the bot is answering is always the last thing it sees, also when the person retries a failed reply after a result was written. A result written after that message is shown just before it.

## Usage

The usage cap is one cap for the account. Every bot's calls count toward it, and a heartbeat check, a handoff run, and an acting run are usage like any other call. Detail is in `docs/product/models.md`.

## Not built

- Avatars, the Activity and Library panel, and A2UI are project 3.
- Bots creating bots.
- A model chosen for each bot.
- Sharing bots between people.
