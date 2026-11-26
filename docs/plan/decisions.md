# Engineering decisions

This file records smaller decisions about how Folio is built, each with its reason. The product is described in `docs/product/` and the larger decisions are in [../decisions.md](../decisions.md). When a line here disagrees with the code in `backend/`, the code is right.

## Accounts and sessions

- **Sign-in.** Firebase Authentication. The API verifies Firebase's proof and takes the lowercase email from it. The Firebase emulator is not used, because the real verification path is the one that ships.
- **Session id.** A random id is the cookie value, because the schema has no token column. Anyone who can read the `session` table can use a live session. The page never sees a session id, and the settings screen names a session by a hash of its id.
- **Cookies and origins.** The browser calls the API through the Next.js server, so the cookie is same-origin. It is httpOnly with SameSite=Lax. A POST, PUT, PATCH or DELETE that names a different origin is refused with 403 before any route runs.
- **Session length.** A session ends after 24 hours of silence, because a person who returns the next day expects to be signed in.
- **Display name.** Chat is refused until the name is set, because the agent needs it.
- **Database.** PostgreSQL 18, and tests run against real PostgreSQL. CI runs it as a service. The backend uses psycopg 3 and plain SQL migration files. Frontend unit tests run with `node --test`. CI does not run them.
- **Table creation.** A request creates a table only when it is missing, because CREATE statements take locks that block other writers. The migration job always runs them.
- **Delete rules.** A "set null" key clears only its own id column and never the account id. Deleting a conversation must not clear a usage record's account.
- **Names.** A name is trimmed and has no null character. A bot name is 1 to 40 characters. A note or ability name is 1 to 80. The check is in the operation, not the table. An ability is addressed by its id, because names are not unique.
- **One operation per action.** An action on a record is one operation in `backend/app/operations.py`. A route and the agent both call it. Account actions are routes only.
- **Logs.** A failed chat turn, failed save, refused tool call and refused origin are logged. The person sees only the fixed sentence.

## Chat

- **Provider failure.** The person gets an error, their message stays, no assistant message is stored, and a usage record marked missing is written if the call was sent.
- **Overlapping turns.** Two turns may overlap. The cap is checked at the start of each. A call that crosses the cap finishes, and the next turn is refused.
- **Tool rounds.** A chat turn runs at most 8 rounds of tool calls, then says "I stopped after 8 tool steps."
- **Stopped calls.** A stopped call is stored with token counts Folio counted itself, marked estimated, and it counts toward the cap, because the provider sends no counts for a stopped call. A failed call stays missing.
- **Summaries.** Folding old messages into the summary is a model call. It is recorded as a usage row with the operation `chat`.
- **Profile size.** `profile.md` holds at most 20,000 characters (8,000 for a bot's own). A write that would pass it is refused and the agent is told, because it is sent on every call and an unlimited file could outgrow the model's context and stop every turn.
- **Notes.** A knowledge note has no copy in Cloud Storage. The row holds the text.
- **Models and keys.** The catalog holds each model's id, provider, context window and price per token in `backend/app/catalog.py`. Model keys are in Secret Manager. Cloud KMS encrypts the Drive refresh token.
- **Settings totals.** They are per email, because the cap sums per email.

## Schedules and runs

- **Worker.** A second Cloud Run service built from the same image. It serves only the tick and the run routes, and only the queue's service account may call it.
- **Queues.** Each queue runs at most 3 runs at once.
- **Stuck runs.** A run needs to know when it began, so `run` has `created_at` and `started_at`. `started_at` is set at each attempt, so queue waiting time is not counted against a working run. A run working for more than 90 minutes is marked dead by the next tick. A run queued for 30 minutes is marked dead too. A queued run older than 2 minutes is queued again.
- **Run tools.** A run cannot create, change or delete a schedule.
- **Dead runs.** The line in the conversation is "A scheduled run failed."
- **One-time schedules.** A one-time schedule stays listed with no next time after it runs. The agent deletes it when asked.
- **Polling.** The app asks for the bot list again every 20 seconds while a run is working.
- **Handoffs.** A handoff uses `folio-runs`, and the every-minute tick queues it again if it was never queued. A handoff run is not offered the operations that delete or share, and writes only its bot's own notes and abilities. `LIMIT_AUTONOMOUS_RUNS` in `operations.py` turns the rule off, and the owner has not yet confirmed it ([../decisions.md](../decisions.md)).

## Research

- **Browser and search.** Playwright with Chromium, in a new empty context for each page. Search is Tavily, behind one small interface.
- **Service.** Research runs in a third Cloud Run service with its own queue and image. A research run is a run of kind `research`.
- **Digests.** A page becomes a digest of about 300 words, written by a separate light-tier call with no tools. The research loop never sees page text, and the text is not stored.
- **Addresses.** The loop can open only an address that a search result or an opened page showed it.
- **Limits not in the product docs.** 25 searches in a try, 60 steps, 8 results for a search, 30 links for a page, 40,000 characters read from a page, 30 seconds to load a page, 12,000 characters of a knowledge note, a report of at most 100,000 characters, and a report name of 1 to 80 characters.
- **Time.** Reading stops at 25 of the 30 minutes. The time of each attempt adds up across attempts. A retry with less than 3 minutes left is not started.
- **Cap and stop.** A run that reaches the usage cap writes one last report, so work is not thrown away. The owner's stop cancels the run.
- **No source.** A run with no source fails, writes no report and is not retried.
- **Cancelled runs.** A cancelled run writes no report. If the owner stopped the account, one line goes in the conversation. If the conversation was deleted, nothing is said.
- **Starting stopped.** A run for an account that is stopped or at its limit when it starts shows the matching line, so the person is not left waiting.
- **Searches in usage.** A search is a usage record with the price of one search. It does not count toward the token cap, which counts tokens.
- **Reports.** A report has no storage path, and a report source has no file id.

## Open questions

- A reply still being written has no status on the message row after a refresh or in another browser. It is shown from the memory of the API instance running it.
- Whether the owner can undo a stop is not decided.
- Stopping a call from another request works on one API instance only. With several instances, Cloud Run would need shared state that the schema lacks.
