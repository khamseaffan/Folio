# Conversations

An account has bots, and a bot is one continuous conversation: its current thread, named after the bot. Every other thread of a bot is an older conversation. An older conversation can be read and deleted, not continued: a message to it is refused. A bot's current conversation cannot be deleted on its own; it goes when the bot is deleted. The person deletes an older conversation with a control in the sidebar, or tells the agent to do it. Both run the same operation.

A message block is one Enter from the person, or one reply from the assistant. Several Enters before a reply are several person blocks. A message has no length limit.

One call is sent the system prompt, `profile.md`, the thread summary when one exists, and as many of the newest blocks as fit in that call. The latest 10 person blocks and the latest 10 assistant blocks are included.

Blocks that do not fit stay stored. They are folded into the summary before the call. A later summary replaces the earlier one and is written from the earlier summary plus the blocks being folded in. The person is not told a message is too long.

The person cannot see or edit the summary. A short chat and a long chat look the same. The summary is ready before a call leaves an older message out.

Deleting an older conversation removes its message blocks, its summary, and its name. The bot's schedules stay. Knowledge files and other files stay.

A reply is streamed as tokens arrive. The person can stop a turn while it is streaming. The provider call stops. The partial reply is kept. Ending a session does not stop that call. The stop reaches only a reply that is streaming on a request. A queued run, which is research, a scheduled run, a handoff run, or a heartbeat run, has no stop control.

The bot's row shows a status mark while a run is working or waiting, and the work card above the message box shows what the run is doing (`docs/product/screens.md`). A waiting question appears in that thread. Inside the thread the person sees the assistant's messages. Two runs may write in the same thread at the same time. The thread holds the person and the agent. A failed run leaves one line in that thread, that the run failed. Detail is in `docs/product/failure.md`.

The agent can show a research plan as a card in the conversation. A card is a message of its own kind, stored with its card and with the plan as plain text, so it is still there after a reload and the model reads the same plan text on later turns. The person edits it and presses Confirm, and the card then shows as answered, with the values chosen, and its answer is their message. A card is answered once. If the person writes in the chat instead, or a newer card comes, the card shows as replaced and cannot be answered. A card that cannot be shown is a line of text. The flow is in `docs/product/research.md`.
