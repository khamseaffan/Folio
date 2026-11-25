# Stage 2. One chat turn

Stage 2 delivers one thread, one reply, and one usage row, and then the rules that finish chat. Decisions D1 to D27 and questions Q1 to Q3 are in `docs/plan/decisions.md`. The product rules are in `docs/product/conversations.md` and `docs/product/models.md`.

## What the stage delivers

- **Thread and message tables.** A thread (name defaults to New thread) and messages (role, kind, unlimited body). `thread` and `message` are each unique on `id` and `account_id`, and the child key is `(thread_id, account_id)`. Deleting a thread deletes its messages, and deleting the account deletes both.
- **Model interface.** One interface takes a system prompt and blocks, yields text, and ends with usage (input, output, total, or "missing") or an error. A fake serves tests. The real implementation is a LangChain chat model on the tier's catalog entry. The key is never logged. Expected cost comes from the catalog price, and a missing price or missing usage gives a null cost.
- **Usage table and writer.** One row per model call with the lowercase email, account id, time, provider, model, tokens, expected cost, `usage_missing`, operation, and `message_id` when a reply exists. The cap total is a query over `usage.total_tokens` for an email. A row survives thread deletion and account deletion with `account_id` cleared where the account is gone.
- **Context window and system prompt.** A call gets the system prompt, the thread summary when one exists, and the newest blocks that fit. The latest 10 person blocks and the latest 10 assistant blocks are always included. Blocks that do not fit are folded into the summary. The person is never told a message is too long.
- **Chat turn service.** The gate runs on the email. Stopped gives "A system admin has stopped your account. Contact khamseaffan@gmail.com." A sum at or above the cap gives "You have reached the allowed usage limit." with no figures. Then the person message is stored, the window is built, and the model is called. The assistant message and its usage row are stored in one save. A call that crosses the cap finishes, and the next turn is refused. Overlapping turns are allowed.
- **Routes.** Send a message (this creates the thread when none is open), list my threads, read my thread. All are scoped to the session's account, and no route reads another account's thread, including for the owner.
- **Streaming and stop.** The reply streams, with a stop button. Stop keeps the partial reply and writes a usage row marked estimated. Closing the tab or ending the session does not stop the reply. A finished reply shows after a refresh.
- **Abort on stop and on account deletion.** When the owner stops the email, or the account is deleted, the current call aborts and the partial reply is kept where the account still exists. This works on one API instance only (Q3).
- **Usage view.** The person sees input, output, and total tokens for their email, with no cost (`GET /usage`).
- **Frontend.** Thread list, open thread, composer, the reply, the two limit lines, and token totals in settings.

## What the stage does not deliver

- A page for the owner to read one email's usage by provider and model, raise a cap, or stop an email. The `usage` table holds the split, and the owner queries it.
