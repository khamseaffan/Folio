# Records

The record picture is `docs/diagrams/schema.html`. Each table below exists in `backend/migrations/`.

Every product row carries the account id while the account exists. A child row names the same account as its parent. `bot`, `thread`, `message`, `schedule`, `run`, `file`, `knowledge_file`, and `report` are unique on `id` and `account_id`, and the child link uses that pair.

An integration is its own table, `integration`. One account has one row per provider. The secret is on that row. Disconnecting deletes the row. A new provider is a new row. A list or a fact that row cannot hold is a separate table, created when that provider is built.

Knowledge files and abilities are separate tables. Deleting the profile removes the knowledge files and leaves the abilities. A send confirmation has no table, because the send on a website is not built.

A research run's activity is its own table, `run_activity`. It has one row for each search or page read of the run. Deleting the run deletes its rows.

A queued run is its own row in `run`, of kind research, schedule, web, handoff, or heartbeat. Its id is the job id. A handoff run records the sending bot in `from_bot_id` and its chain depth in `depth`. The report or the message it writes points at that run. A second delivery cannot write a second result.

A usage record is its own table, one row per model call. The row points at the chat turn or the run that caused it. The row keeps the email. Deleting the account clears the account id and leaves the row. Deleting a thread, a message, or a run leaves the account id set. The cap for that email is the sum of these rows. The token cap and the stop are one row for that email. Deleting the account leaves that row. A new account for that email keeps the cap and the stop.

Deleting an account removes its threads, reports, file rows, integrations, schedules, runs, and run activity by a foreign key. It leaves the usage rows. Deleting a run does not delete its report. A report is deleted by itself, by the Delete button on the Reports screen or by the agent, and takes its sources with it. A file is deleted the same way from the Files screen. A report exists only once its run has finished, so a delete never meets a report that is still being written. A copy saved to Google Drive is not touched. Deleting the account removes the report before the run. The same request deletes the stored bytes, the Firebase sign-in, the integration secrets, and the browser cookies.

A stored file's path is `accounts/{account_id}/.../{row id}/...`. The knowledge text is the row. A report keeps its text in the row, and the file at its path is the download. A PDF or DOCX of a report is built from the row when it is asked for and is not stored.

A bot's thread goes with the bot, and with it its messages and its summary. Knowledge files and other files stay. A schedule, a thread, a run, a report, a usage row, an ability, and a knowledge file carry the id of the bot that owns them. Deleting a bot removes its threads, schedules, own notes, and own abilities. Its reports, runs, and usage rows stay with the tag cleared. A note or ability with no bot is shared. Detail is in `docs/product/bots.md`.

A plan card is its own table, `plan_card`, with one row for each card message. The message has the kind `plan_card` and holds the plan as plain text, and the row holds the card, its status (`open` or `answered`), and the answer. Deleting the message or the account deletes the row.

The theme is not a record. It is stored in the browser.

Postgres holds these records. The database major is PostgreSQL 18.
