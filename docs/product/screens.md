# Screens

## The public page

The site opens on one public page. It has the sign-in, an example team of three bots with a handoff between two of them, and an example report with numbered sources.

## The app

After sign-in the sidebar lists Chat, Reports, Files, Profile, Integrations and Settings.

### Look and feel

The interface reads as a team of agents.

- Each bot has a face: a round avatar with its initial, in one of four colors.
- The bot list is titled "Your team". A reply shows the bot's face beside it.
- A handoff is a card between chat messages, with the faces of the bots it names.
- A long answer (600 characters or more) is a reading card in a serif typeface.
- On a phone the bots are a row of chips above the conversation.

There are two themes, Light and Dark. Dark is a neutral graphite, not a darkened Light.

### Theme

Settings has an Appearance section with three choices: Light, Dark and System. Light is the default. System follows the device. The choice is saved in the browser, not on the account, so another browser starts in Light. The theme is set before the page first paints, so Dark does not flash Light. It applies to every screen. The choices can be changed with the arrow keys.

### Chat

The sidebar lists the bots. Each row shows the bot's face, its name and a status: "Working" while a run of that bot is working or waiting, and "Ready" otherwise. The "+" asks for a name and a job.

Choosing a bot opens its one conversation. An empty conversation shows the bot's face, name and job. The bot's settings hold its name, its job and a Delete button. Delete asks first and says what goes. The last bot cannot be deleted.

In a conversation:

- A message to or from another bot is a handoff card with both faces and an arrow.
- A research plan is a card the person edits and confirms ([research.md](research.md)).
- The paperclip attaches files, up to 5 per message. They are uploaded to Files, and the message names them so the assistant opens exactly those files.
- While a reply is being written, the Send button is a Stop button.

### The work card

While a run of the open bot is working or waiting, a work card sits above the message box. It shows:

- what the bot is doing: "is researching", "is running a scheduled task", "is working on a request" for a handoff, or "is working in the background",
- who asked: "Asked by you", "Asked by" another bot, or "Started by a schedule",
- the time elapsed,
- the current step on one line, and up to four earlier steps that a button shows or hides.

A step is a search, a page or note read, a page that could not be opened, the plan or the write. Each step names the model that did it. The card refreshes every 5 seconds.

Only research writes steps. A handoff run shows the request that started it. A scheduled run shows "Working on it." Only a research run adds the line "To cancel, tell" the bot's name "to cancel the research." The card has no stop control. The Stop button belongs to a reply being written.

### Reports

Reports replaces the chat in the main area. It has a list and a reading page.

The list shows each report, newest first, with its name, the bot that wrote it, its date and one line of its question. The newest opens first. On a phone, choosing a report opens it, and "All reports" goes back. With no reports the screen says "No reports yet".

The reading page has a title, a line with the bot, the date and a link to how the research stopped, and three buttons:

- **Download** offers Markdown, PDF and Word.
- **Save to Drive** offers "As DOCX" and "As PDF". The file goes into the Folio folder in the person's Drive and a link to it appears. If Drive is not connected, or Google no longer accepts the permission, the screen says so and offers "Connect Google Drive".
- **Delete** asks first, says that a copy in Google Drive stays there and that this cannot be undone, then removes the report and opens the next. If the request fails, the dialog says so and the report stays.

The question shows two lines, with Show more when it is longer. The text is in a serif typeface, about 66 characters wide. A numbered citation is a link that scrolls to its source. A report with three or more headings gets an "On this page" outline that marks the section being read, and on a narrow screen the outline is a button. Below the text come "How this research stopped" and the numbered sources. A web source opens in a new tab and has a line on what it was used for.

A finished report appears without a reload. Naming and renaming a report is done in the chat.

### Files

Files lists the account's uploads, files the assistant wrote and Drive copies, with the type, date and size of each. The person can upload by choosing files or dragging them in, download a file, and see the storage used against the 5 GB limit.

"Import from Google Drive" opens Google's picker. If Drive is not connected, it says so and starts the connection, and Google returns the person to Files. A Drive copy is marked "Imported from Drive".

Each row has a Delete button. It asks first, shows the file's name and size, and says that a copy in Google Drive stays there. It then removes the file and lowers the storage used. If the request fails, the screen says so and changes nothing.

### Profile

The Profile panel opens from the top of the chat. It shows the selected bot's own notes and abilities, the shared ones marked "shared", and the upcoming schedules. The person reads them there. Changing them is done in the chat.

### Integrations

Integrations holds Google Drive. It shows whether Drive is connected and as which account. The person can connect or disconnect it. Disconnecting asks first and keeps the files already imported. A link goes to Files, where importing happens.

### Settings

Settings holds the Appearance choice, the display name, the sessions, the token totals, the storage used and deleting the account. Nothing there chooses a model.

### Layout

On a wide window the conversation and the Profile panel sit side by side. Below 900 pixels the sidebar becomes a menu that covers the page. Every control has a visible keyboard focus. The interface is English.
