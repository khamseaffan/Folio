# What exists and what is planned

## What exists

**Accounts**

- Each person has a private account. Only approved emails can sign in, with Google or a magic link. [access.md](access.md)
- The person can end a session, change the display name and delete the account.
- The interface is English. Settings has a light and dark theme, and light is the default.

**Bots and chat**

- A person has bots. Each has one continuous conversation, its own notes, abilities and schedules, and can hand work to another bot. [bots.md](bots.md)
- Replies appear as they are written, and the person can stop a reply that is still being written. There is no limit on message length.
- The agent writes, changes and deletes notes and abilities when told, and the person reads them on the Profile panel. [profile.md](profile.md)

**Work the bots do**

- Deep research with a plan card, a work card that shows the steps, and a report with sources. [research.md](research.md)
- Reports on their own screen, with download as Markdown, PDF or Word, saving to Google Drive, and delete. [records.md](records.md)
- Schedules said in the chat, which run while the person is away. [schedules.md](schedules.md)
- Files up to 50 MB, with a 5 GB total for each account, and import of a Drive file. [files.md](files.md), [drive.md](drive.md)
- Voice: speech is turned into text in the message box, and the audio is discarded. [voice.md](voice.md)
- Public pages are read by Chrome during research. [browser.md](browser.md)

**Models and limits**

- Folio picks the model for each job. The live tiers are OpenAI. Anthropic and xAI are in the catalog. A research step names the model. The person cannot choose it. [models.md](models.md)
- Each email has a usage cap. Reaching it stops the account, and so does the owner's stop switch.
- A failed run leaves a line in the conversation. A dead model provider is retried, up to four tries in all. A second queue of the same run is refused. [failure.md](failure.md)

## What does not exist yet

These are planned.

- Sending data on a website, with the confirmation card that guards it. [confirmations.md](confirmations.md)
- A browser task that works on a site for the person, and staying signed in between tasks.
- An owner screen to read usage, raise a cap and stop an email. The owner does these in the database today.
- A stop button on the work card, and live steps for handoff and scheduled runs. Only research shows steps today, and only a reply being written can be stopped.
- Alerts when a run finishes.
- Avatars for bots, and the Activity and Library panel.

[later.md](later.md) lists ideas further ahead.
