# Conversations

Each bot has one continuous conversation, named after the bot. There is no list of conversations. The conversation goes away only when its bot is deleted.

## Messages

A message is one Enter from the person, or one reply from the assistant. Several Enters before a reply are several person messages. A message has no length limit.

## What the model sees

For each call the model gets the system prompt, the profile notes, a summary of older messages when one exists, and as many of the newest messages as fit. The 10 latest person messages and the 10 latest assistant messages are always included.

Messages that do not fit stay stored. Before a call that would leave older messages out, they are folded into the summary. Each new summary is written from the previous summary plus the messages being folded in. The person cannot see or edit the summary, and a short chat and a long chat look the same. Nobody is told that a message is too long.

Deleting a bot removes its conversation, its messages and its summary. Knowledge files and other files stay.

## Replies

A reply appears as it is written. The person can stop it while it streams. The model call stops and the partial reply is kept. Ending a session does not stop a reply.

Only a reply that streams on a request can be stopped. A queued run, which means research, a scheduled run or a handoff, has no stop button.

## Work in progress

The bot's row in the sidebar shows a mark while a run is working or waiting. The work card above the message box shows what the run is doing. [screens.md](screens.md) has the details.

Two runs may write in the same conversation at the same time. The conversation holds only the person and the agent. A failed run leaves one line that says it failed. [failure.md](failure.md) has the details.

## The research plan card

The agent can show a research plan as a card in the conversation. The card and its plain text are stored, so it is still there after a reload and the model reads the same plan on later turns.

The person edits the card and presses Confirm. The card then shows what was chosen, and that answer counts as the person's message. A card can be answered once. If the person writes in the chat instead, or a newer card appears, the old card shows as replaced and can no longer be answered. A card that cannot be shown appears as plain text. [research.md](research.md) describes the flow.
