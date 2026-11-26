# Records

This file explains what Folio stores and what happens to it when something is deleted. The table picture is [docs/diagrams/schema.html](../diagrams/schema.html). Every table listed here has a file in `backend/migrations/`. The database is PostgreSQL.

## Ownership

Every row belongs to an account, and a row that hangs off another row belongs to the same account as its parent. Bots, conversations, messages, schedules, runs, files, knowledge files and reports are all tied to their account in this way, so a row can never point at another account's data.

A bot owns its conversation, schedules, own notes and own abilities. Its reports, runs and usage records also carry the bot's id. A note or ability with no bot is shared.

## What each kind of record is

- **Integrations.** One account has one row per provider, such as Google Drive. The secret is on that row. Disconnecting deletes the row. A new provider is a new row.
- **Knowledge files and abilities.** Each has its own table. Deleting the profile removes the knowledge files and keeps the abilities.
- **Runs.** A queued job is one row in the run table, of kind research, schedule, web or handoff. Its id is the job id, so a second delivery cannot write a second result. A handoff run also records which bot sent it and how deep the chain is. The report or message a run writes points back at the run.
- **Research activity.** One row for each search or page read in a research run. Deleting the run deletes its rows.
- **Plan cards.** One row for each plan card message. It holds the card, whether it is open or answered, and the answer. Deleting the message or the account deletes it.
- **Usage.** One row for each model call, tied to the chat turn or run that caused it. It keeps the email. The cap for an email is the sum of its rows. The cap and the stop switch for an email are one more row.
- **Theme.** Not a record. It is stored in the browser.

A send confirmation has no table, because sending on a website does not exist yet.

## Where bytes live

A file's bytes are stored at `accounts/{account id}/.../{row id}/...`. A knowledge note's text is its row. A report's text is its row, and the file at its path is the Markdown download. A PDF or Word copy of a report is built when someone asks for it and is not stored.

## Deleting

**A report or a file** is deleted by itself, with the Delete button or by telling the agent. A report takes its sources with it. Nothing else is touched, and a copy saved to Google Drive stays in Drive. A report exists only after its run has finished, so a delete never meets a report still being written. Deleting a run does not delete its report.

**A bot** removes its conversation, messages, summary, schedules, own notes and own abilities. Its reports, runs and usage records stay with the bot's name cleared. Knowledge files and other files stay.

**An account** removes its conversations, reports, files, integrations, schedules, runs and run activity, the stored bytes and the sign-in. Usage records stay, with the email kept and the account cleared, and so do the cap and the stop switch for that email. A new account for that email keeps them.
