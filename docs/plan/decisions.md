# Plan decisions

The plan for stage 1 and stage 2 is in `docs/plan/stage-1.md` and `docs/plan/stage-2.md`. Stage 2.5 (CI/CD), stages 3 to 5, files, memory, research, schedules, Drive, the browser, voice, bots, and the model tiers are described in `docs/product/` and `docs/decisions.md`.

Each decision below states the rule and its reason. The code in `backend/` is the reference when a line here is out of step.

## Accounts and sessions

- D1. Sign-in is Firebase Authentication. The API verifies the Firebase proof and takes the lowercase email from it. A typed email with no inbox proof is not a sign-in. The Firebase Auth Emulator is not used, because the real verification path is the one that ships.
- D2. The database major is PostgreSQL 18, and tests run against real Postgres. Postgres 16 is not used.
- D3. The session id (a random uuid) is the cookie value, because the schema has no token column. Anyone who can read the `session` table can use a live session. A hashed token would need a new column. The page is never given a session id, and the settings screen names a session by a hash of its id.
- D4. A thread is created when the person sends a message with no thread open. A bot's current thread is created with the bot.
- D5. When the provider fails in a chat turn, the person gets an error, the person message stays, no assistant message is stored, and a usage row marked missing is written if the call was sent.
- D6. The model catalog holds each model's id, provider, context window, and price per token (`backend/app/catalog.py`). The plan invents none of them. Model keys are envelope-encrypted with Cloud KMS.
- D7. Settings totals are per email, because the cap sums per email. `docs/product/models.md` says "that account's" for the same figure.
- D8. Every composite "set null" key clears only its own id column, never `account_id`, using the Postgres column list form. Deleting a thread must not clear `usage.account_id`.
- D9. `message.run_id` and `usage.run_id` have keys to `run`, and they clear when the run is deleted.
- D10. CI runs Postgres as a service.
- D11. The browser calls the API through the Next.js server, so the cookie is same-origin. The sign-in cookie is httpOnly with SameSite=Lax.
- D12. Chat is refused until the display name is set, because the name is required.
- D13. Two chat turns may overlap. The cap is checked at the start of each turn. A call that crosses the cap finishes, and the next turn is refused.
- D14. The backend uses psycopg 3 and plain SQL migration files. The frontend tests use Vitest and Testing Library.
- D15. A thread name is trimmed and is 1 to 80 characters. The check is in the operation. The table has no check.
- D16. A chat turn runs at most 8 rounds of tool calls. The reply then says "I stopped after 8 tool steps."
- D17. An action on a record is one operation in `backend/app/operations.py`. A route and the agent both call it. Account actions are routes only.
- D18. A request runs a table's CREATE statements only when that table is missing. The migration job always runs them. CREATE statements inside a request take table locks that block other writers.
- D19. A session ends after 24 hours of silence, because a person who returns the next day expects to still be signed in.
- D20. A POST, PUT, PATCH, or DELETE that names an origin is refused with 403 unless the origin is the configured website, the local website, or the host the request was sent to. The check runs before any route, and it adds to D11.
- D21. A failed chat turn, a failed save, a refused tool call, and a request refused by origin are written to the log. The person sees only the fixed sentence.
- D22. A thread name with a null character is refused with the name sentence.
- D23. A stopped model call is stored with token counts that Folio counted itself, marked `estimated`, and counts toward the cap, because the provider sends no counts for a stopped call. A failed call stays missing.
- D24. A knowledge file name and an ability name are trimmed and are 1 to 80 characters. The check is in the operation. The table has no check.
- D25. An ability is addressed by its id, because its name is not unique.
- D26. `knowledge_file` has no `storage_key`. The row holds the text, and no Cloud Storage copy exists.
- D27. A `profile.md` holds at most 20,000 characters (8,000 for a bot's own). A write, append, or edit that would pass it is refused and the agent is told, because it is sent on every call and an unlimited file could outgrow the model's context and stop every turn.
- D27b. Folding old blocks into the thread summary is a model call. It is recorded as a usage row with the operation `chat`, because the `usage.operation` list has no value of its own for it.

## Schedules and runs

- D28. `run` has a `created_at` column, because the rule for a stuck run needs to know when the run began.
- D29. A run cannot create, change, or delete a schedule. Those three tools are left out of a run.
- D30. A run that has been `working` for more than 90 minutes since its latest attempt began is marked dead by the next tick. A run still `queued` 30 minutes after `created_at` is marked dead. A queued run older than 2 minutes is put on the queue again.
- D31. Each queue runs at most 3 runs at once.
- D32. The thread list is asked for again every 20 seconds while a run is working.
- D33. The line written in the thread for a dead run is "A scheduled run failed."
- D34. A one-time schedule stays listed with no next time after it has run. The agent deletes it when asked.
- D35. `run` has a `started_at` column, set each time an attempt begins. Time spent waiting in the queue is not counted against a working run.
- D36. The worker is a second Cloud Run service made from the same image. It serves only the tick and the run routes, and only the queue's service account may call it.

## Research

- D37. The browser is Playwright with Chromium, in a new empty context for each page. Search is Tavily, behind one small interface.
- D38. Research runs in a third Cloud Run service with its own queue and image. A research run is a `run` of kind `research`.
- D39. A page becomes a digest of about 300 words, made by a separate model call on the light tier with no tools. The research loop never sees the page text, and the text is not stored.
- D40. The loop can open only an address that a search result or an opened page showed it.
- D41. Limits that the product docs do not give: 25 searches in an attempt, 60 steps, 8 results for a search, 30 links for a page, 40,000 characters read from a page, 30 seconds to load a page, 12,000 characters of a knowledge file, a report of at most 100,000 characters, and a report name of 1 to 80 characters.
- D42. Reading stops at 25 minutes of the 30. The time of each attempt adds up across attempts. A retry with less than 3 minutes left is not started.
- D43. The token cap does not throw work away: a run that reaches it writes one last report. The admin's stop cancels the run.
- D44. A run with no source is `failed`, writes no report, and is not tried again.
- D45. A cancelled run writes no report. A run cancelled because the admin stopped the account puts one line in the thread. A run cancelled because the thread was deleted says nothing.
- D46. Research is a graph of plan, research, and write, and each node runs on the tier that suits it. The strong tier plans and writes, the standard tier searches and decides, and the light tier digests pages. Tiers are mapped to catalog entries by `FOLIO_MODEL_STRONG`, `FOLIO_MODEL_STANDARD`, and `FOLIO_MODEL_LIGHT`. The person cannot choose a tier.
- D47. A search is a usage row with the price of one search. It does not count toward the token cap, because the cap counts tokens.
- D48. `report` has no `storage_key`, and `report_source` has no `file_id`.
- D49. A run for an account that is stopped or at its limit when it starts shows the matching line in the thread, so the person is not left waiting.

## Bots

- D50. A handoff, a heartbeat check, and an acting heartbeat run use the existing queue and the existing every-minute tick. No second scheduler exists.
- D51. A run no person starts (a handoff run or a heartbeat run) is not offered the operations that delete or share, and it writes only its bot's own notes and abilities. `LIMIT_AUTONOMOUS_RUNS` in `backend/app/operations.py` switches this rule. The rule is open for the person to confirm (`docs/decisions.md`).

## Open questions

The schema picture has no answer to each of these.

- Q1. A reply that is still running after a refresh or in another browser has no status on `message`. It is shown from the memory of the API instance that runs it.
- Q2. Whether the admin can undo a stop is not decided.
- Q3. Aborting a call from another request works on one API instance only. Cloud Run with several instances needs shared state that the schema lacks.
