# Schedules

A schedule runs a task at a time the person chose, while the person is away. For example: "Every Monday at 9, summarize what I did last week."

## Creating and changing

The person says in the chat when the work should happen. The agent creates, updates and deletes the schedule. Upcoming schedules are listed on the Profile panel for reading. [screens.md](screens.md) describes it.

A schedule belongs to the bot the person asked, and its result goes into that bot's conversation. An account may have any number of schedules. Deleting a bot deletes its schedules.

## What a run can do

A run does the task the person described. It can use the account's files, imported Drive copies, the web and a remembered ability.

A run never writes to Drive and never starts a Drive import. A send on a website still needs the confirmation described in [confirmations.md](confirmations.md).

The run leaves a message in the bot's conversation, or a report. It has the same tools as chat, except:

- creating, changing and deleting schedules and bots,
- deleting files,
- the tools for reports and for cancelling or listing research runs.

A run is limited to 8 tool rounds. A task that needs many sources starts a research run instead. Research started this way is described in [research.md](research.md).

A schedule runs only while the account is under its usage limit and storage limit. See [models.md](models.md) and [files.md](files.md).

## Using the web

A run has no browser. It fetches a page with a plain request through a proxy that refuses private and internal addresses. A page that shows its text only after a script runs is read as the text it has.

A run has a small budget: at most 6 searches, 8 pages and 5 minutes of reading. It may open only an address that a search result or an opened page showed it. Page text goes only to a separate model call that has no tools. Each search and model call counts as usage.

## How a schedule fires

A clock calls the worker once a minute. This is the tick. The tick finds every schedule whose time has come.

For each due schedule, a model works out the next time from the person's own words, their time zone and the time now. The answer is a time or "none". "None" ends a one-time schedule: it stays listed with no next time. If the answer cannot be used, the schedule gets no next time, the conversation shows one line saying so, and the failure is logged.

The tick then puts one run on a queue. The queue calls the worker with the run, and the worker does the task with the same agent loop as chat. A second delivery of the same run writes nothing.

If a run of the same schedule is still working or waiting when the next time comes, that time is skipped. Different schedules run at the same time. A stopped account, or one at its usage limit, starts nothing, and its schedules stay due until the limit allows them.

The tick also queues a handoff run again if it was never put on the queue.

## Time zones

The person's time zone comes from the browser with each message. It is written into the schedule's words, so the schedule does not move when the person travels.
