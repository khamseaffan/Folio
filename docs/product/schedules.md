# Schedules

The person says in the chat when the work should happen. The agent creates the schedule, updates it, and deletes it. Upcoming schedules are listed in the profile panel for reading. Detail is in `docs/product/screens.md`.

A schedule belongs to the bot the person asked, and fires into that bot's current conversation. Deleting a thread does not delete a schedule. Deleting the bot deletes its schedules. One account may have any number of schedules.

A schedule runs the task the person described. The run uses the account's files, imported Drive copies, the web, and a remembered ability when the task needs them. A new Drive import still starts when the person picks the file. The run does not write to Drive. A send on a website still requires the confirmation in `docs/product/confirmations.md`.

The run writes a message in the bot's conversation or a report.

A schedule runs while the account is inside its usage limit and its storage count. Detail is in `docs/product/models.md` and `docs/product/files.md`.

When a run of that same schedule is still working or waiting and the next time comes, that next run is skipped. A different schedule runs at the same time.

## How a schedule fires

A clock calls the worker once a minute. That call is the tick. The tick finds every schedule whose next time has come. A stopped account, or an account at its usage limit, starts nothing, and its schedule stays due until the limit allows it.

For a due schedule the model works out the next time from the person's own words, their time zone, and the time now. The answer is a time or "none". "None" leaves the schedule listed with no next time, which is how a one-time schedule ends. If the answer cannot be used, the schedule gets no next time, the bot's conversation shows one line saying so, and the failure is logged.

The tick then makes one run and puts it on a queue. The queue calls the worker with the run id. The worker runs the task with the same agent loop as chat, and writes the result as one message in the bot's current conversation. A second delivery of the same run writes nothing.

A run can use the web with a small budget: at most 6 searches, 8 pages, and 5 minutes of reading. The worker has no browser, so a page is fetched with a plain request that goes through the same proxy as research, which refuses private and metadata addresses. A page that only shows its text after a script runs is read as the text it has. The model may open only an address it was shown in a search result or on a page it opened, and page text goes only to a separate call with no tools. Each search and each model call is recorded as usage of the run. A task that needs many sources starts research instead.

A run has the same tools as chat, except the chat-only ones: creating, changing, and deleting a schedule, creating, changing, and deleting a bot, deleting a file, and the tools for reports and for cancelling or listing research runs. A handoff run and a heartbeat run also lack the tools that delete or share notes and abilities (`docs/product/bots.md`). A run is limited to 8 tool rounds.

## Other runs on the same tick

The same tick also starts the heartbeat of the bots that have one. It does that last, after the schedules and the recovery of stuck and queued runs, and stops starting new wakes 40 seconds after the tick started, so a slow model call cannot starve the tick. A heartbeat check and an acting run are described in `docs/product/bots.md`. A handoff run is queued by the sending bot, not by the tick, and the tick queues it again if it was never put on the queue.

The person's time zone comes from the browser with each message. It is written into the schedule's words, so the schedule does not move when the person travels.
