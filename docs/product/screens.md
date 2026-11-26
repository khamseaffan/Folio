# Screens

The site opens on one public page. It has the sign-in, an example team of three bots with a handoff between two of them, and an example report with numbered sources. The person signs in from that page.

The app has chat, reports, files, a profile panel, integrations, and settings. The sidebar lists Chat, Reports, Files, Profile, Integrations, and Settings.

## The Team design

The interface is built to read as a team of agents. Each bot has a face, a round avatar with its initial in one of four colours. The sidebar names the bot list "Your team". A reply shows the bot's face beside it. A handoff and a heartbeat wake are cards between the chat messages, with the faces of the bots they name. A long answer, 600 characters or more, is a reading card in a serif face with a wider measure. A phone shows the bots as a row of chips above the conversation. The design has two themes, Light and Dark, each with its own palette. Dark is a neutral graphite, not a darkened Light.

## Theme

Settings has an Appearance section with three choices: Light, Dark, and System. Light is the default for a person who has not chosen. System follows the device and changes when the device changes. The choice is stored in the browser, not on the account, so another browser starts in Light. A script in the page head sets the theme before the first paint, so a stored Dark does not flash Light. The theme applies to the public page, the sign-in, and every screen. The switch is a radio group that works with the arrow keys.

## Chat

Chat is the bot list and the open bot's conversation. The sidebar lists the bots under "Your team". Each row shows the bot's face, its name, and a status line: "Working" while a run of that bot is working or waiting, "Wakes" with its interval when its heartbeat is on, and "Ready" otherwise. A "+" asks for a name and a job. Choosing a bot opens its one conversation. A bot's settings, from its row or the conversation header, hold its name, its job (at most 2,000 characters), its heartbeat (off, every 30 minutes, hourly, every 3, 6 or 12 hours, or daily), and delete, which asks first and says what goes. The last bot cannot be deleted. A bot that has older conversations lists them under its row. An older conversation opens read-only, with the message box off and a way back, and can be deleted.

An empty conversation shows the bot's face, its name, its job, and whether its heartbeat is on. A bot with no job says so.

In a conversation, a message from another bot and a message sent to another bot are handoff cards with both bots' faces and an arrow. A heartbeat wake is a card that says the bot woke on its heartbeat, with what it decided. A waiting question appears in that thread. A research plan is a card in the thread that the person edits and confirms (`docs/product/research.md`). The message box has a paperclip. A file attached there is uploaded to Files, and the message names it so the assistant can open exactly that file. At most 5 files go with one message. While a reply streams the Send button is a Stop button.

## The work card

While a run of the open bot is working or waiting, a work card sits above the message box. It shows:

- the bot's face and what it is doing: "is researching", "is running a scheduled task", "is working on a request" (a handoff), or "is working on its own task" (a heartbeat);
- who asked: "Asked by you", "Asked by" and the other bot's face and name, "Started by its heartbeat", or "Started by a schedule";
- the time elapsed, counted up each second;
- the current step on one line, and up to four earlier steps in a list that a button hides and shows.

A step is a search, a page or note that was read, a page that could not be opened, the plan, or the write, and it names the model that did it. The card reads the steps again every 5 seconds. Only a research run writes steps. A handoff run shows the request that started it, and a heartbeat run shows its wake line, as the current step, with no earlier steps. A scheduled run shows "Working on it." The card has no stop control. A research run adds the line "To cancel, tell" followed by the bot's name and "to cancel the research." A handoff, heartbeat, or scheduled run has no cancel line and no stop control. The Stop button belongs to a streaming chat reply, and the stop route reaches only those replies.

## Reports

Reports opens from the account block beside Settings and takes the place of the chat. It has a list and a reading page. The list shows each report, newest first, with its name, the bot that wrote it, its date, and one line of its question. The newest report opens first. On a phone the list and the report take turns: choosing a report opens it, and an "All reports" button goes back to the list. When the last report is deleted, or there are none, the screen says "No reports yet".

The reading page has one title and one line of meta, the bot, the date, and a link to how the research stopped. Beside the title are three buttons:

- **Download** opens a menu with Markdown, PDF, and DOCX.
- **Save to Drive** opens a menu with "As DOCX" and "As PDF", each with the Drive mark. The file goes to the Folio folder in the person's Google Drive and a link to it shows. If Drive is not connected, or Google no longer accepts the permission, the screen says so and offers "Connect Google Drive".
- **Delete** asks first, says that a copy saved to Google Drive stays in Drive and that this cannot be undone, and then removes the report and opens the next one. If the request fails the dialog says so and the report stays.

The question shows two lines, with a Show more button when it is longer. A heading at the top of the text that repeats the title is not drawn again. The text sits on a raised surface in a serif face, about 66 characters wide. A numbered citation in the text is a link that scrolls to its source and marks it. When the text has three or more headings, an "On this page" outline lists them and marks the one being read. On a narrow screen the outline is a button. Below the text come "How this research stopped" and the numbered sources. A web source is a link that opens in a new tab, and each source has a line on what it was used for. The list updates when a chat turn ends or the open thread gets a new message, so a finished report appears without a reload. Naming and renaming stay in the chat.

## Files

Files lists the account's uploads, task files, and Drive copies, with the type, the date, and the size of each. The person can upload by choosing files or by dragging them in, import one file at a time from Google Drive, download, and see the byte count against the 5 GB limit. "Import from Google Drive" opens Google's picker when Drive is connected. When Drive is not connected it says so and starts the connect flow, and Google returns the person to Files. A copy from Drive is marked "Imported from Drive". Each row has a Delete button. It asks first, shows the file's name and size, says that a copy still in Google Drive stays there, and then removes the row and lowers the byte count without a reload. If the request fails the screen says so and changes nothing.

## Profile panel

The profile panel opens from the top of the chat. It shows the selected bot's own knowledge files and abilities and the shared ones, which are marked "shared", and the upcoming schedules. The person reads them there. Creating, changing, and deleting them stays in the chat.

## Integrations

Integrations is its own page, directly below Profile. It holds Google Drive. It shows whether Drive is connected and as which account. The person can connect it, disconnect it (which asks first and keeps the files already imported), and go to Files, where the import is.

## Settings

Settings holds the Appearance choice, the display name, the sessions, the token totals and the byte count, and deleting the account. No account selects the provider or the model.

## Layout and language

In a wide window the thread and the profile panel sit side by side. Below 900 pixels the sidebar is a menu that covers the page, and the bot chips stay above the conversation. A narrow window remains usable. The controls have visible keyboard focus. The interface is English.
