# Shadow hand-in

A short copy of the hand-in report (`report.md`), in the order of the assignment. The last section is a note on reliability, consistency, availability, scale, and security. The note does not change the design. Where this copy and `report.md` differ, `report.md` is the one to read.

Live site: https://folio.khamseaffan.com (invite only). Date: 2026-11-25.

Sign-in, chat, research, bots in the sidebar, a handoff between two bots, the Team design with its graphite dark palette, voice input, uploading and downloading a file, the model reading uploaded files, and downloading a report as PDF and DOCX are checked on the live site. The heartbeat, the research plan card, the new Reports screen layout and menus, the delete buttons, the theme switch, schedules made by a bot, and the Anthropic and xAI tiers are built and tested with fakes, and are not yet tried live. Google Drive (import and save) is built and tested with fakes but blocked on the Google console setup: it cannot connect until three Google values are set in production, so it is not verified. `report.md` lists each check in Appendix A.

## Service overview

Folio is a private assistant for one person.

**Conversation**

- You talk to bots. Each bot is one continuous conversation, with its own notes, its own abilities, and its own schedules.
- An account has a bot named Folio and can have up to 20 bots. The last bot cannot be deleted.
- A reply appears as it is written, and you can stop it.
- A message has no length limit.
- A bot's older conversations stay readable. A message to one is refused.

**Bots that work together**

- A bot sends text to another bot with `message_bot`. The other bot answers in its own conversation.
- A chain is at most 3 deep. A run sends at most 5. A bot receives at most 20 an hour. An account has at most 8 waiting at once and 60 sent an hour.
- A message from a bot is never your approval.
- A bot can wake on its own, when you turn on its heartbeat. A cheap check chooses to sleep or to act. A bot has at most 6 acting wakes in 24 hours.

**Model**

- Folio uses three tiers: strong, standard, and light. I map each tier to one model of a fixed catalog (OpenAI, Anthropic, or xAI) with an environment variable and a deploy. The defaults are OpenAI: `gpt-6.1-sol`, `gpt-6.1-terra`, and `gpt-6-luna`. I pay for them.
- You see which model is working on each research step of the work card. You do not pick a model, and you do not paste in a key. The tools, the memory, and the loop stay the same when I change a tier.

**The interface**

- The product reads as a team. The sidebar is "Your team", with a face and a status line for each bot, and a phone shows the bots as chips above the conversation.
- A handoff and a heartbeat wake are cards. A long answer is a serif reading card. An empty conversation shows the bot's face, name and job.
- A work card shows what a running bot is doing. Only research writes steps. A handoff, heartbeat or scheduled run shows no steps and has no stop control. The Stop button reaches only a streaming reply, and a research run is cancelled by telling the bot.
- There are two designed themes, Light and Dark, with a graphite dark palette. Settings has a Light, Dark or System choice. Light is the default and the choice stays in the browser.
- The Reports screen is a list and a reading page, with a Download menu (Markdown, PDF, DOCX), Save to Drive and a Delete button that asks first. A delete never touches a copy in Drive.

**Who can join**

- The site opens on one public page. You sign in from that page.
- An account is `khamseaffan@gmail.com` or `@sakana.ai`. Any other email is refused at sign-in.
- Sign-in is Google, or a magic link that works once and lasts six hours.
- You can end your session. A third sign-in ends the oldest one. A session ends after 24 hours of no activity.
- Deleting an account is immediate, and the account cannot be restored. The usage rows, the token cap, and the stop for that email stay, so a new account does not start from zero.

**Size**

- About 25 people, with room for a few hundred, in one region.

**Why this shape**

The assistant is code written for this project, in the API and in a background worker. The assignment asks for an original agent, and a service this small should be readable from the message to the reply.

## Deep research

A research report is separate from a chat reply. You can leave the page. The finished report is there to open and download.

**How a run starts**

- You ask for it in the thread. The assistant drafts a short plan and you confirm it.
- Or a schedule you already set starts one. That run makes its own plan and asks no one.

**How it runs**

- Research is a graph of three steps: plan, research loop, and write.
- The strong tier plans and writes. The standard tier searches and decides. The light tier writes a digest of each page it opens.
- The work card above the message box shows the bot, who asked, the time, the current step and up to four earlier steps. Each research step shows each search, each page, and the model doing that step.
- The plan is a card with a few questions. You confirm it and the run starts with that plan.

**What it may read**

- Your notes and files.
- Public pages, opened in Chrome through a proxy that refuses private addresses.
- It can open only an address that a search result or an opened page showed it.

**When it stops**

- After 20 opened sources, 25 searches, 60 steps, 25 minutes of reading, or 30 minutes of work, or when new pages mostly repeat the ones already opened.
- A page that cannot be opened does not count.
- A run does not stop to ask a question. The assistant asks before it starts.
- If the account reaches its token cap, the run stops reading and writes the report from what it has.

**What you get**

- One report per run. You can keep several.
- The file contains the question, the writing, a few lines on how the run stopped, and the sources. Each source has a title, an address or a file name, and one line on what it was used for. Titles and addresses come from the pages, not from the model.
- Until the report is ready, the thread shows that the run is working.
- If you cancel, the unfinished writing is discarded. The last finished report stays.

**Why**

Reading the web and writing a long piece should continue after you leave. The limits give the run an ending. The source list is saved with the text so a finished report can be checked.

## Technology and architecture

You use a website. Longer work runs in the background.

| Piece | Choice |
| --- | --- |
| Website | Next.js on Vercel |
| API and worker | Python 3.13, FastAPI, on Cloud Run. The worker runs schedules, handoffs, and heartbeats. |
| Research service | The same code plus Chrome, on Cloud Run, one run per instance |
| Account record | PostgreSQL 18 on Cloud SQL |
| Files | Cloud Storage, one folder per person |
| Sign-in | Firebase, sign-in only |
| Queues | Cloud Tasks (one queue for runs, one for research) and Cloud Scheduler (every minute) |
| Model | LangChain and LangGraph, three tiers |
| Keys | Cloud KMS for integration tokens, Secret Manager for app secrets and model keys |
| Infrastructure | Terraform, region `us-central1` |
| Checks | GitHub Actions |

**How a request moves**

- A short chat is answered on the API request.
- Research, a scheduled run, a handoff, and a heartbeat run go on a queue. A worker or the research service picks them up.
- A failed run is tried four times in all. The run is then marked dead in the database, and the thread shows one line.
- Google Drive is the first integration. It is one file you pick. Folio keeps a private copy from that moment. A later integration is another row, with its own secret and tools.

**Why**

The assignment asks for a React app and for Google Cloud. The website sits on Vercel. The records and the jobs stay in one region, and the database has a private address. Chat stays on the request so a reply feels immediate. Research uses a queue because it can take half an hour.

## Additional features

The assignment asks for two features of my own. Folio has three.

**1. Memory**

- Notes in English, kept as Markdown.
- Your profile, how you like to work, is read on every call. A bot has its own profile and shares one with the others. The shared profile holds at most 20,000 characters, and a bot's own holds at most 8,000.
- A bot never sees another bot's own notes.
- Other notes are found by their words. One call opens at most five.
- You read them in the Profile page, and you change them by saying so.

**2. Work while you are away**

- You say when, in the chat. There is no form.
- The assistant creates the schedule, changes it, and removes it.
- It belongs to a bot. Deleting the bot deletes the schedule.
- The run can use your files, imported Drive copies, the web with a small budget (6 searches, 8 pages, 5 minutes), and a way of working it has learned.
- The result is a message in the thread. A task that needs many sources starts research.
- If that same task is still running or queued, the next one is skipped.
- A scheduled run cannot create, change, or delete schedules.

**3. A team of bots**

- Handoff and the heartbeat, as in the service overview.
- A run that no person started (a schedule, a handoff, a heartbeat) never stops to ask a question. A handoff run and a heartbeat run cannot delete or share notes, abilities, or threads.

**Beyond the assignment**

- A remembered way of working, taught in the chat, removed when you say so.
- A file written when the result of the task is a file: Markdown, text, CSV, or PDF.
- Token totals and file space in settings. The email stops at 10 million tokens unless I raise it, and all bots of an account share that cap. Files stop at 5 GB. One upload stops at 50 MB.
- The site opens on one public page. After sign-in: chat, reports, files, a profile page, integrations, and settings.
- Files has upload, "Import from Google Drive" and a Delete button that asks first.

**Why these extras**

The caps give a small service a limit I can see and raise. Ways of working stay in the conversation, which is where you already explain the job.

## Omissions

Not built, and not required by the assignment. One email stays one private account.

- A send on a website with a confirmation card. The design is in `docs/product/confirmations.md`.
- A choice of model for a person or a bot, and a screen to map tiers.
- A stop control on the work card, and live steps for handoff, heartbeat and scheduled runs.
- Searching Google Drive by the agent.
- Bots that create bots, and sharing a bot between people.
- Search across old threads, and editing a message you already sent.
- The model writing new code and running it.
- OCR for scanned PDFs, and PDFs with characters outside Latin-1.
- Connections other than Google Drive.
- A full export of the account before deletion.
- Grouping accounts into an organization.
- Alert policies, an uptime check, and a staging environment.

**Narrower than the assignment might sound**

- Drive is one file, imported as a private copy. Folio writes to Drive only when you save a report to your Folio folder with a button.
- Voice is dictation. The words land in the composer, you send them as a chat message, and the recording is discarded. The assistant does not speak.

## Quality assurance

A change reaches the main branch through a pull request. GitHub Actions runs Ruff and pytest against a real PostgreSQL, lint, type check and build for the website, Terraform format and validate, a Docker build, and a Chrome test job. The same checks run before a commit. The main branch is protected. A merge deploys by itself.

1,351 backend tests pass, and 17 are skipped locally because they need Chrome (1,368 in all). The website has lint, a type check, a build, and 31 unit tests of message parsing and the plan card check. It has no screen tests and no end to end tests.

**Checks I do not leave to the model**

- A file over 50 MB, or one that would pass 5 GB, is refused.
- Research stops at 20 opened sources and at 30 minutes.
- The same job delivered twice does not create two results.
- A report is ready only when the question, the writing, how the run stopped, and the source list are saved together.
- A schedule does not start a second copy of itself while the first is still going.
- A handoff chain deeper than 3 is refused, and the other caps on count and rate are enforced in code.
- A bot does not get another bot's own notes.
- A heartbeat wake is skipped while the bot has a run, and an acting wake is capped at 6 a day.
- A tier mapped to a model outside the catalog stops the service at start.
- Deleting a bot deletes its threads, schedules, and own notes. Deleting an account deletes that person's bots, threads, files, and reports, and leaves the usage rows.
- A call with no usage figure is stored as missing, not as zero.

**Not yet checked on the live site**

Heartbeat, the research plan card, the new Reports screen layout and menus, the delete buttons, the theme switch, a schedule made by a bot, the Anthropic and xAI tiers, and Google Drive import and save (blocked until three Google values are set in production).

## Monitoring and logging

**Logs**

- API, worker, and research logs go to Cloud Logging.
- A line names the account, the run, and the operation.
- It leaves out the conversation, the transcript, file contents, the prompt, keys, integration secrets, cookies, and magic links.

**Usage**

- One row per model call, search, and transcription: when, which operation, which provider and model, token counts, and the expected cost. A heartbeat check is a row with the operation `heartbeat`.
- That is how I watch the bill and raise one account's limit.
- No separate analytics product. The request log, the run, and the usage row are enough.

**Health**

- `/health` and `/ready` exist. The deploy workflow calls `/api/ready` after each deploy.

**Not built**

- Alert policies, an uptime check, and a dashboard. The design is an uptime check on `/api/ready`, an alert on the 5xx rate, an alert on a dead run, and an email channel.
- Today I find out about a problem by looking, or from a user.

## Security

**Getting in**

- The email has to be allowed. Sign-in from the public page creates the account.
- No password. Google, or a one-time link, proves the address.
- A session ends after 24 hours of no activity. At most two sessions.
- A change from another site is refused.

**What I can see**

- Usage, the token limit, and a stop button.
- Not another person's threads, files, or notes.
- A stop says a system admin stopped the account, and shows my email.

**Where secrets live**

- Model keys and app secrets are in Secret Manager. Each service reads only what it needs.
- A Drive token is encrypted with Cloud KMS, and the account is bound into the ciphertext.
- The database has a private address only.
- The scheduler calls the worker as a Google service account, not with a shared password.

**What can leave the account**

- Nothing is sent to a website on a person's behalf.
- A model call sends text to the provider mapped to that tier.

**Reading web pages**

- The browser goes through a proxy that refuses private addresses and the cloud metadata service, and connects to the address it checked.
- Page text goes only to a call with no tools.

**Bots**

- Text from another bot is labeled, so it does not pass for the person.
- An unattended run cannot delete or share.

**Why**

Sign-in stays in Firebase. The notes stay in Postgres. Code, not the model, checks the account, the address, and the budget before a tool runs.

## Appendix

- Settings shows tokens, not a price. The expected cost is stored so I can compare it with the bill. It uses the short-context price, so a very long request can be understated.
- Postgres holds the account, the bots, the runs, and the usage. There is no separate cache.
- The migrations hold the final schema.

## How it holds up

Five questions for a service of about 25 people, with room for a few hundred. The care sits on a lost report, a token counted twice, or a message delivered twice. A new machine, a second queue, or a second region waits until a real limit shows up.

**Reliability. A finished job stays finished.**

In place:

- Chat is answered on the request. Research and every other run use a queue.
- The same job delivered twice writes one result. A handoff or a heartbeat run is its own row, and its id is the job id.
- A failed run is tried four times in all. The person then sees one line, and the run is marked dead.
- A run stuck as working for 90 minutes, or queued for 30, is marked dead by a later tick.
- A report is saved as one set: the question, the writing, how it stopped, and the sources.
- If the database is down, the app stops and takes no new work.

To watch:

- A database outage is a wait. It is not one of the four tries.
- A schedule moves its next time in the same save that starts the run. A second delivery of that fire does nothing.
- A heartbeat tick stops starting wakes after 40 seconds, and the bots it did not reach stay due for the next tick.

**Consistency. Two records of the same thing agree.**

In place:

- A child row names the same account as its parent.
- Deleting the account leaves the usage rows, the cap, and the stop on the email.
- A file appears after its bytes are stored and its row is saved. An unfinished upload is dropped after a day.
- A third sign-in ends the oldest session in that same save.
- A usage row is saved with its call. A missing figure is stored as missing, and a stopped reply is stored as an estimate.
- A note moves between a bot's own set and the shared set in one save, and a move is refused when the other set has that name.

To watch:

- The account is held until a pending upload is counted, so two uploads cannot both slip past 5 GB.
- A worker that finds the run cancelled, already finished, or gone writes nothing.

**Availability. The product is down, or one job failed.**

In place:

- Database down is a notice for everyone, and the app waits.
- One failed run is one line in that thread.
- One region and one database zone, with backups on.
- A research run inside its 30 minutes is work in progress. The person can leave the page.
- A service that is mapped to a model outside the catalog, or to a provider with no key, stops at start, so the running revision keeps serving.

To watch:

- Alerts are not built. The four in the monitoring section turn on when someone other than me depends on the site.
- A provider outage fails the run that needs it. Mapping the tier to another provider needs a deploy.

**Scale. The limits match the crowd.**

In place:

- Research stops at 20 opened sources or 30 minutes, and one run fits one instance.
- One upload stops at 50 MB. Uploads and task files stop at 5 GB.
- An email stops at 10 million tokens unless that cap is raised, across all its bots.
- A reply opens at most five notes. A large file is read in parts.
- At most two sessions. Only an allowed email can join. At most 20 bots per account.
- Bots are capped by depth, count, and rate, and a heartbeat by 6 acting wakes a day. One account cannot fill the run queue.

To watch:

- A long run lets go of the database while it reads the web, and saves at the end.
- A cap on how many research runs run at once is 3, set in the queue. It rises only when runs pile up.
- A size rule for Drive copies waits until a large import is a real problem.

**Security. One person's files stay theirs.**

In place:

- An allowed email, Google or a one-time link, no password, and two sessions.
- Usage and a stop are visible. Another person's threads, files, and notes are not.
- Code checks identity and the account before a tool runs. The model does not pass that check.
- Secrets are not in logs, and model errors strip known keys.
- A download uses a signed address that lasts 30 minutes.

To watch:

- Page text, a bot's message, and a heartbeat's view of a conversation can carry instructions. The labels, the proxy, the digest call with no tools, and the caps limit the damage, and I cannot prove a model never follows one.
- The three model keys sit in three services.
- A Drive import holds up to 50 MB in memory.
- Nobody else has tested the service.

**Left as it is**

- Chat stays on the request. The person can send it again.
- A crashed research run starts over. The report is written once, at the end.
- Two runs may write in one thread. Two calls that both started under the cap may both finish. The next call reads the new total.
- A deleted account stays deleted.
- There is one database, two queues, and one region.

**Why**

A service this size fails in a few familiar ways. Those ways have a rule, or they are listed above. The rest is a solution waiting for a problem.
