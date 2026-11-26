# Research

Research writes a report with cited sources. This file describes how it starts, what it does and when it stops.

## Starting: the plan card

Research starts when the person asks for a report in the chat. The agent first makes sure it understands the question. Then it drafts a short plan: what to compare and what to look for. It shows the plan as a card in the conversation, with up to four questions.

On the card the person can:

- pick the depth and the report length,
- tick the focus areas,
- edit or drop a sub-question,
- add a note.

Pressing Confirm sends the card, with the chosen values, as the person's message. The agent then starts the run with that plan.

A standard-tier model builds the card from the agent's draft plan. Code checks it against a short list of allowed parts, and repairs it once if it fails. If no card can be made, the agent writes the plan as text and the person confirms by replying. If the person replies in the chat instead of using the card, the agent follows what they wrote. A card can be answered once. Depth and length become instructions to the run, and the limits below stay in code.

A scheduled or handoff run never shows a card, because it cannot wait for an answer. A scheduled task can start research. It starts one run in its bot's conversation, and the run makes its own plan. It cannot start another while one is waiting or working there. A person in the chat is not held by that limit.

## The three steps

A run is a graph of three steps: plan, research and write. Each step uses the model tier that suits it.

- **Plan** uses the strong tier. It runs when the run has no plan: always for a scheduled run, and for a chat run whose agent left out the optional plan. A chat run with a confirmed plan skips it.
- **Research** uses the standard tier to search and to decide what to open next. A light-tier model reads each page and writes a short digest. The run never sees a whole page. It works from the digests.
- **Write** uses the strong tier to write the report.

[models.md](models.md) describes the tiers.

## What a run reads

A run searches the web, opens public pages in Chrome and reads the account's knowledge notes when the question needs them. Each page or note it opens is a source. A run can open only an address that a search result or an opened page showed it. A page that disagrees with others is kept. A page that cannot be opened does not count. A page that only repeats an opened page is not opened as another source.

## When it stops

A run opens at most 20 sources, makes at most 25 searches in one try and takes at most 60 steps. The 20 is a ceiling for cost and time, not a target. It stops when:

- it has opened 20 sources,
- the searches or steps run out,
- reading time reaches 25 minutes,
- or new pages mostly repeat the ones already opened. The model decides that, and the stop note says so.

Code enforces the counts and the time. The run has 30 minutes of work in total, across retries. Reading stops at 25 minutes so the report can be written inside the 30.

When code stops the run, one last strong-tier call writes the report from what was read, and the stop note ends with a line saying why. A run never stops to ask a question. The agent asks before it starts.

If the account reaches its usage cap, the run stops reading and writes the report from what it has, and the stop note names the cap. If the owner stops the email, the run is cancelled at once, no report is written, and the conversation shows the stopped line.

A run that opens no source writes no report. It fails with "I could not open any source for this question." and is not retried.

## The report

A report holds the question, the text, a few lines on how the run stopped, and a source list. Each source has its title, its address or file name, and one line on what it was used for. The titles and addresses come from what the run opened, not from the model.

Each run writes one report, tagged with the bot that started it. The conversation shows a line when the report is ready, and it appears on the Reports screen. Until then the conversation shows that the run is working.

The work card above the message box shows the current step and up to four earlier ones. It shows each search and each page read, a line while the plan is made, and a line while the report is written. Each line names the model doing that step. [screens.md](screens.md) describes the card.

The person reads reports on the Reports screen, downloads them as Markdown, PDF or Word, saves them to Google Drive, and deletes them with a button or by telling the agent. The agent renames a report when told. Deleting a bot keeps its reports.

## Cancelling

The person tells the agent to cancel a run that is waiting or working. The work card says so. No button cancels a research run. Cancelling discards the partial text and writes no report, and an earlier ready report stays.

Research only reads. Sending anything on a website needs the confirmation in [confirmations.md](confirmations.md).
