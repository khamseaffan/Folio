# When things go wrong

## Deleting an account

Deleting an account happens at once and cannot be undone. It removes the sign-in, sessions, conversations, files, Drive connection, schedules and every other record of the account. Usage records stay, with the email kept and the account cleared, and the usage cap and stop switch for that email stay too. [records.md](records.md) has the details. Folio's own model keys are not touched.

## The database is down

The app stops. A popup says the system is down and repair is underway. It accepts no work until the database is back.

## A failed chat reply

The person's message is kept, and so are any words that had already arrived. The conversation shows "That didn't go through." and a Try again button. Try again sends the same message once more, and a reply that arrives then replaces the earlier words and removes the line. The screen shows no cause.

If a worker crashes, the conversation says so. A send on a website that may already have gone through is never repeated. The agent tells the person what happened. When nothing was sent, the agent decides the next step and may ask the person whether to try again.

## Queued runs

Research, scheduled runs and handoffs run from a queue.

- A dead model provider is retried up to three times after the first try, so a run is tried up to four times. After the last failure the run is marked dead, and the conversation shows one line saying so. Google Cloud Tasks keeps no separate dead letter queue. The failed run stays in the `run` table with its status and attempt count, and that table is the record developers use.
- A run for an account that is stopped or at its limit is cancelled and not retried. A run whose conversation was deleted is cancelled too.

The failure lines are:

| Run | Line in the conversation |
| --- | --- |
| Scheduled run | "A scheduled run failed." |
| Handoff | "A message from another bot could not be answered." |
| Research | "The research failed." |

These lines are plain assistant messages. They have no Try again button. Only a failed chat reply has one.

## Research

Research follows the same rules, with these differences:

- Each try uses part of the 30 minutes the run is allowed. A retry is not started when less than 3 minutes are left. The run fails with the same line.
- A run that opens no source fails with "I could not open any source for this question." and is not retried.
- An account that is stopped or at its limit when research starts sees the stopped line or the limit line.
- An account stopped during the run cancels it, with no report.
- An account that reaches its limit during the run gets one last call that writes the report.
- Cancelling the run, or deleting its conversation, ends it with no report.

## Stuck runs

Every minute a check looks for stuck runs:

- A run that has been working for more than 90 minutes since its latest try began is marked dead, and the conversation says so. This frees its schedule to fire again.
- A run that has waited in the queue for more than 30 minutes is marked dead the same way.
- A run that was never put on the queue and is more than 2 minutes old is put on the queue again, so it is not lost.

## A schedule with no next time

A schedule never stops without a word. If its next time cannot be worked out, the conversation says: "This schedule has no next time now. Tell Folio when it should run again."
