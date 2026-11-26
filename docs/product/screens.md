# Screens

The site opens on one public page. The person signs in from that page.

The app has chat, reports, files, a profile panel, integrations, and settings. The sidebar lists Chat, Reports, Files, Profile, Integrations, and Settings.

Chat is the bot list and the open bot's conversation. The sidebar lists the bots, each with a status mark while a run of that bot is working or waiting, and a "+" that asks for a name and a job. Choosing a bot opens its one conversation. A bot's settings, from its row or the conversation header, hold its name, its job (at most 2,000 characters), its heartbeat (off, every 30 minutes, hourly, every 3, 6 or 12 hours, or daily), and delete, which asks first and says what goes. The last bot cannot be deleted. A bot that has older conversations lists them under its row. An older conversation opens read-only, with the message box off and a way back, and can be deleted. In a conversation, a message from another bot, a message sent to another bot, and a heartbeat wake are plain lines between the chat messages. A waiting question appears in that thread. Inside the thread the person sees the assistant's messages. While research runs, a banner above the message box shows the status and the current step. The message box has a paperclip. A file attached there is uploaded to Files, and the message names it so the assistant can open exactly that file. At most 5 files go with one message.

Reports opens from the account block beside Settings and takes the place of the chat. It lists the account's reports, newest first, each with its name, question, time, and the bot that wrote it, and shows the newest one at first. A report shows its name, its question, its text, how the research stopped, and its numbered sources. A web source is a link that opens in a new tab, and each source has a line on what it was used for. Download links save the report as a Markdown, PDF, or DOCX file. Two buttons save it to the Folio folder in the person's Google Drive, as a DOCX that opens as a Google Doc or as a PDF, and then show a link to the saved file. If Drive is not connected, the screen says so and offers to connect. The list updates when a chat turn ends or the open thread gets a new message, so a finished report appears without a reload. Each open report has a Delete button. It asks first, says that a copy saved to Google Drive stays in Drive, and then removes the report and opens the next one. When none is left the empty state shows. If the request fails the screen says "Could not delete. Try again in a minute." and changes nothing. Naming and renaming stay in the chat.

Files lists the account's uploads, task files, and Drive copies. The person can upload from the computer, import one file from Google Drive, download, and see the byte count. The Drive action opens Google's picker when Drive is connected. When Drive is not connected it starts the connect flow, and Google returns the person to Files. Each row has a Delete button. It asks first, shows the file's name and size and how much it frees, and then removes the row and lowers the byte count without a reload. If the request fails the screen says "Could not delete. Try again in a minute." and changes nothing.

The profile panel opens from the top of the chat. It shows the selected bot's own knowledge files and abilities and the shared ones, which are marked "shared", and the upcoming schedules. The person reads them there. Creating, changing, and deleting them stays in the chat.

Integrations is its own page, directly below Profile. It holds Google Drive. The person can connect it, see which account it is connected as, disconnect it, and go to Files to import.

Settings holds the display name, the sessions, and deleting the account. The token totals are shown there. No account selects the provider or the model.

In a wide window the thread and the profile panel sit side by side. A narrow window remains usable.

The interface is English.
