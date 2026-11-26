# Bots

A bot is a member of the person's team. It has a name, a job, one continuous conversation, its own notes and abilities, and its own schedules. An account has one or more bots. The person talks to one bot at a time, and the bots can pass work to each other.

## The default bot

Every account starts with a bot named "Folio". The last bot of an account cannot be deleted, so an account always has at least one.

## The conversation

A bot has one continuous conversation, named after the bot. The person never creates a conversation, and there is no list of conversations. The conversation cannot be deleted on its own. It goes away with the bot. [conversations.md](conversations.md) has the details.

## Creating, renaming and deleting

The person creates a bot with the "+" in the sidebar or by telling a bot.

- A name is 1 to 40 characters and unique in the account, ignoring case. It has no line breaks.
- A job is up to 2,000 characters and may be empty.
- An account can have up to 20 bots.
- A bot never creates, renames or deletes a bot on its own.

The person renames a bot or changes its job in the bot's settings, or by telling a bot. Renaming a bot renames its conversation.

Deleting a bot asks first. It deletes the bot's conversation, schedules, own notes and own abilities, and it cancels a run of that bot that is still working. Reports and usage records stay, without the bot's name on them. Shared notes and abilities stay. A bot cannot delete itself in its own chat. It tells the person to do it from another bot or in the app.

## Notes and abilities

A bot has its own notes and abilities, and the account has shared ones that every bot sees. A bot never sees another bot's own.

- Every call of a bot includes its own `profile.md` and the shared `profile.md`. The shared one holds up to 20,000 characters and a bot's own up to 8,000.
- A new note or ability is the bot's own, unless the person says it is for everyone.
- The agent can move a note or ability between the bot's own set and the shared set. It refuses the move if the other set already has one with that name.
- The database queries enforce privacy, not the model. Another bot's own notes are never returned to a bot.

Deleting the profile deletes the bot's own notes and all shared notes. Abilities and other bots' own notes stay.

## Handoff

A bot can send a message to another bot of the same account. The receiving bot works on it in its own conversation. Both conversations show the message as a card. The message is labeled as coming from another bot, never from the person. If the receiving bot wants to reply, it sends its own message back. Only the text travels. None of the sender's notes go with it.

The limits are:

- A chain of handoffs is at most 3 messages deep.
- One run or chat turn sends at most 5 messages.
- A bot receives at most 20 messages from other bots in an hour.
- An account has at most 8 handoffs waiting or running at once, and sends at most 60 in an hour.
- A message is 1 to 4,000 characters.
- A bot cannot send to itself, and bots of other accounts cannot be found.
- A send is refused when the account is at its usage cap or has been stopped.

A message from another bot is never the person's approval. The receiving bot sees the text between clear begin and end markers, so it cannot pass for a line from the person.

## Working while the person is away

A bot works alone in two ways. A schedule runs a task at a time the person chose. A handoff lets another bot pass work over.

Such a run never stops to ask a question. A handoff run is started by no person, so it cannot delete or share anything. It cannot delete notes or abilities, and it cannot move notes or abilities between the own and shared sets. It writes only to the bot's own notes and abilities, though it can read the shared ones. A scheduled run keeps every operation. [decisions.md](../decisions.md) records whether to withhold these operations from every kind of run.

## What a bot remembers of its own work

In later chat turns a bot sees:

- the chat messages,
- the handoff messages it sent and received, each labeled with the other bot's name,
- the result of every run: a schedule, a handoff or research.

It sees results as its own words, so it does not redo finished work and can tell the person what it did alone. It does not see failure lines or question lines.

The message the bot is answering always comes last, even when the person retries a failed reply.

## Usage

Every bot's calls count toward one usage cap for the account, and handoff runs count like any other call. [models.md](models.md) has the details.

## Not available

- Avatars, and an Activity and Library panel.
- Bots that create bots.
- Choosing a model for each bot.
- Sharing a bot between people.
