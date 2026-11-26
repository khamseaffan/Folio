# Profile

The profile is what Folio remembers about the person. It is a set of Markdown notes in English.

## Own notes and shared notes

A note is either one bot's own or shared by the whole account. A bot sees its own notes and the shared ones, and never another bot's own. [bots.md](bots.md) has the details.

A bot writes a new note into its own set, unless the person says it is for everyone. If a bot's own note and a shared note have the same name, the bot sees its own first.

## profile.md

`profile.md` holds how the person likes to work. The bot's own `profile.md` and the shared one are both included in every model call of that bot. Because they are sent every time, the shared one holds up to 20,000 characters and a bot's own up to 8,000. A change that would go over is refused, and the agent is told, so it can shorten the file or move facts into another note.

Other notes have names that say what they hold, such as `answer-bank.md` or `tracker.md`. The agent creates one when no existing note fits. An account can have any number of notes. A note is a title and text, with no tags.

## What gets stored

A stored fact is a short plain statement of what the person said. It keeps the substance. The assistant writes it into the fitting note without asking.

When two facts disagree, the assistant says so and names the one it thinks should go. It deletes one only after the person confirms. The model makes that judgment.

## How notes are used

The model is not given every note. It searches the words in the notes and opens at most five other notes in a turn. Opening a note again, or opening the two `profile.md` notes, does not count. Code enforces the limit. An opened note is read whole.

The agent changes a note in one of three ways:

- It adds a fact at the end, which cannot damage what is there.
- It replaces one piece of text, which is refused unless that text appears exactly once.
- It replaces the whole text, for a new or reorganized note.

## Reading and changing

The person reads the notes on the Profile panel ([screens.md](screens.md)). The person changes or deletes a fact, or the whole profile, by telling the agent.

Deleting the profile removes the bot's own notes and all shared notes, and cannot be undone. Abilities, other bots' own notes, the account and the bots stay.

Deleting a conversation does not delete notes. Deleting a bot deletes its own notes and keeps the shared ones.
