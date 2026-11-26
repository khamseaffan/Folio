# MVP and MLP

## MVP (built)

Each item below exists in the code, except where an item says it is not built.

1. A person has a private account.
2. An account is created for khamseaffan@gmail.com or an address at sakana.ai. Any other email is refused at sign-in.
3. Sign-in is Firebase Authentication with Google or a one-time magic link. The link expires after 6 hours.
4. The person sets a display name of 1 to 40 characters.
5. The person can end a session. A session also ends after 24 hours of silence from the person and the assistant, and an account has at most two sessions.
6. Deleting an account is immediate and cannot be restored. The usage rows, the token cap, and the stop for that email stay.
7. Folio uses three model tiers, strong, standard, and light, that the admin maps to a model catalog of OpenAI, Anthropic, and xAI models in configuration. The person cannot choose a model and sees only the running model on the steps of the work card. The defaults are OpenAI `gpt-6.1-sol`, `gpt-6.1-terra`, and `gpt-6-luna`. The call goes through a LangChain chat model. LangGraph is the loop, and research is a graph of plan, research, and write.
8. The person has bots, each one continuous conversation, with its own notes, abilities, schedules, an optional heartbeat, and `message_bot` handoff to the other bots. A bot is created, renamed, and deleted by a control or by the agent when told. Older conversations can be read and deleted. Detail is in `docs/product/bots.md`.
9. A message has no length limit, and a call includes the newest blocks that fit, including the latest 10 person blocks and the latest 10 assistant blocks.
10. A reply streams, the person can stop it, and the partial reply is kept.
11. Knowledge is English Markdown files, a bot's own profile.md and the shared profile.md are included in every model call, and a search opens at most five other files.
12. The agent writes, changes, and deletes knowledge when told, and the person reads it in the profile panel.
13. The agent remembers abilities, lists them for reading, and changes them when told.
14. Research opens at most 20 sources, makes at most 25 searches in an attempt, stops when new pages mostly repeat or after 30 minutes of work, and the file contains the question, the text, how the run stopped, and the source list. Reading stops at 25 minutes so that the report can be written.
15. The person reads a report on the Reports screen, downloads it as Markdown, PDF, or DOCX, saves it to a Folio folder in Google Drive, and deletes it with a button or by telling the agent. The agent names and renames it when told.
16. The person says a schedule in the chat, the agent creates, updates, and deletes it, and the schedule belongs to a bot, so deleting the bot deletes it.
17. A scheduled run uses files, imported Drive copies, the web, and a remembered ability when the task needs them.
18. When a run of the same schedule is still working or waiting, the next occurrence is skipped, and a different schedule runs at the same time.
19. The person uploads a PDF, plain text, Markdown, CSV, XLSX, JPEG, PNG, WebP, or HEIC file of at most 50 MB.
20. Uploads and task files stop at 5 GB, and knowledge files and Drive copies sit outside that count.
21. The assistant writes the file the task needs, as Markdown, PDF, or another type, and the person can download it.
22. A Drive import is one file the person picks on the Files page, stored as a private read-only copy. A file is deleted with a button after a confirmation.
23. Chrome in the research service reads public pages. The send on a website, which runs only after the person confirms that exact send on a card that expires 24 hours after it appears, is not built.
24. Speech is transcribed into the composer by the provider and model selected for that call. The starting model is AssemblyAI assemblyai-stt-3-7. The audio is discarded.
25. The person sees token totals and the file byte count. The email stops at 10 million recorded tokens unless the owner raises that cap in the database. The cap and the stop stay with the email. A screen for the owner to read usage, raise a cap, and stop an email is not built.
26. The site opens on one public page. Sign-in opens chat, reports, files, a profile panel, integrations, and settings. Settings has a Light, Dark, or System theme, stored in the browser, and Light is the default. The interface is English.
27. A working or waiting run shows on the bot's row and in a work card above the message box with the bot, who asked, the current step, up to four earlier steps, and the elapsed time. A question or a failed run appears in that conversation, and two runs may write in that thread at the same time.
28. When Postgres is unavailable, the app stops and says the system is down.
29. A queued run is its own row and its id is the job id. A second delivery does not write a second result. A dead provider is retried three times, then the failed run stays in the `run` table as the record for the developers.

## MLP (not built)

Nothing below exists yet.

1. The Activity and Library panel (project 3). Bots have avatars and the plan card is the one A2UI card.
2. A bot that creates bots, a model chosen for each bot, and bots shared between people.
3. Searching threads and editing an earlier message.
4. The model writing new code and running it in a sandbox.
5. A repeated form that runs when code matches the site, the form, the allowed fields, and an expiry.
6. A later integration is another row: a connection on the account, a secret in Cloud KMS, and one or more tools.
7. Exporting an account's data.
8. Grouping accounts in an organization.
9. The browser task, the send on a website with its confirmation card, and the owner screen named in the MVP items 23 and 25.
10. A stop control on the work card, and live steps on it for handoff, heartbeat, and scheduled runs. Today only a research run writes steps and only a streaming chat reply can be stopped.
11. Choosing the model, by a person or a bot.
12. Searching Google Drive by the agent. The person picks each file.
