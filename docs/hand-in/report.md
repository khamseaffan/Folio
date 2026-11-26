# Folio: hand-in report

Web application: https://folio.khamseaffan.com (invite only)

Folio is a private AI assistant. You talk to a small team of bots that remember you, research topics on the web, and keep working while you are away.

## 1. Service overview

### What Folio is for

Folio is a personal assistant for one person. It behaves like a small team. It remembers you between conversations, and it keeps working while you are away.

Here is a typical day. In the morning you ask Folio for a report on a topic. It plans the work, reads up to twenty web pages, and writes a report with sources. You download it as a PDF or a Word file, or save it to Google Drive. You tell a second bot, "every Friday, send me a summary of the news about my industry". It does that every week and leaves the result in its conversation.

### What you can do

- **Create an account, sign in, sign out and delete the account.** Sign-in uses Google or a link sent by email. There are no passwords.
- **Chat with bots.** Each account starts with one bot called Folio and can add more, such as a researcher or a planner. Each bot has one conversation that never ends, so there are no threads to manage. Replies appear as they are written, and you can stop one.
- **Let bots work together.** A bot can pass work to another bot. This is called a handoff. The second bot answers in its own conversation.
- **Ask for deep research.** The assistant drafts a plan, shows it to you as a card you can edit, then researches and writes a report with a numbered list of sources.
- **Give it more than text.** You can speak into the microphone, upload files, or import a file from Google Drive. The assistant can read text files, spreadsheets, PDFs and images.
- **Keep the results.** A Reports page lists every report. You can read it there, download it as PDF, Word or Markdown, save it to Drive, or delete it.

### Who can use it

Folio is invite only. An email that is not on the allowlist is refused at sign-in. Each account is private. Deleting an account removes its files, notes, conversations and schedules at once, and this cannot be undone. Usage records for that email are kept.

Each email has a usage cap of 10 million tokens. It does not reset. It stops one person from running up a large bill.

The service is designed for about 25 people, with room for a few hundred. Where that design runs out is in the appendix "Capacity and where the design breaks".

### What was creative here and why

- **Bots shown as a team.** Each bot has a face, a name and a status such as "Working". I chose this because "ask my researcher" is easier to understand than "start a new chat with a different prompt".
- **Limits are plain numbers.** An assistant that calls a paid model and browses the web can spend money by accident, so each limit (tokens, files, pages, minutes) is a constant in the code or the infrastructure files that anyone can find and change.

## 2. Technology and architecture adopted for the entire service

### The pieces

| Piece | What I used | What it does |
| --- | --- | --- |
| Website | Next.js (React), on Vercel | The screens. It holds no account data and forwards `/api` to the API. |
| API | Python 3.13 and FastAPI, on Cloud Run | Sign-in, chat, files and reports. |
| Worker | The same image, a second Cloud Run service | Schedules and handoffs. Only its invoker account can call it. |
| Research service | A third Cloud Run service, with Chrome | Reads web pages for deep research. Only its invoker account can call it. |
| Database | PostgreSQL 18 on Cloud SQL | Accounts, messages, notes, reports and usage. |
| File storage | Cloud Storage | Uploads and files the assistant writes. A PDF or Word download is built when asked and is not stored. |
| Queues | Cloud Tasks, `folio-runs` and `folio-research` | Schedules and handoffs on the first. Research on the second. Each tries a task four times and runs three at once. |
| Clock | Cloud Scheduler | Calls the worker every minute. |
| Sign-in | Firebase Authentication | Proves the email, with Google or a one-time link. |
| Web search | Tavily | Search for research and for scheduled tasks. |
| Voice | AssemblyAI | Turns speech into text in the message box. The audio is discarded. |
| Google Drive | The Drive API, permission `drive.file` | Imports the one file the person picks, and saves a report into a Folio folder. |
| Key encryption | Cloud KMS | Encrypts the Drive refresh token. The account is bound into the ciphertext. |
| Plan cards | A2UI | The model describes the research plan card as data. The app draws it with its own component. |
| Infrastructure | Terraform | The Google Cloud project. I apply it after reading the plan. |

Cloud Run runs a program only when there is work, and a service with no work has no instances. Models are called through LangChain, inside a LangGraph loop, so a tier can move to another provider without changing the tools. Research is its own graph of three steps: plan, research and write.

### How a request moves

A short chat is answered by the API directly, so replies feel immediate. Anything slow goes on a queue: research on `folio-research`, scheduled tasks and handoffs on `folio-runs`. A report can take many minutes and a web request cannot wait that long. If a job fails, the queue tries it four times. After that the job is marked as failed and the conversation shows one line saying so. Uploaded files travel from the browser straight to storage, so the API does not carry large files.

```mermaid
flowchart LR
  web["Website on Vercel"] --> api["API on Cloud Run"]
  web --> auth["Firebase Authentication"]
  api --> db[("Cloud SQL")]
  api --> files[("Cloud Storage")]
  api --> kms["Cloud KMS"]
  api --> drive["Google Drive"]
  api --> runs["Queue: folio-runs"]
  api --> researchq["Queue: folio-research"]
  clock["Cloud Scheduler"] --> worker["Worker"]
  runs --> worker
  researchq --> research["Research service"]
  worker --> runs
  worker --> researchq
  worker --> db
  research --> db
  api --> model["Model providers"]
  worker --> model
  research --> model
  worker --> search["Web search: Tavily"]
  research --> search
```

### Why these choices

| Choice | Why it fits | When I would change it |
| --- | --- | --- |
| Cloud Run that shrinks to nothing | Most hours are quiet for a group this small, so paying for an idle server all month would be waste. The cost is a slow first request after a quiet period. | When people notice the slow start, I would keep one instance warm. |
| A queue for slow work | It retries, and it limits how much runs at once. The cost is that a busy hour makes jobs wait. | When waiting jobs start to fail, I raise the limit on parallel runs. |
| One PostgreSQL database | One place for accounts, messages and usage is simple and consistent at this size. It is also the weakest part, because it is the smallest size, in one zone, with no standby. | When this tier is the limit. The change is in Section 4. |
| Terraform | The whole infrastructure is written down and can be rebuilt. Small changes are slower. | I would keep it at any size. |
| The website on Vercel | It is made for Next.js and gives a preview of every change. It is the one piece outside Google Cloud, so there are two places to look when something breaks. | If one cloud or one bill matters, I would move it. The website holds no data, so this is a small change. |
| LangChain and LangGraph | They hide the provider and make the research steps explicit. The cost is two fast-changing libraries. | I would replace them if they got in the way of a feature. |

### What was creative here and why

- **Limits are enforced in code. The model cannot override them.** The model decides what to say and which tool to call. Ordinary code decides what is allowed: which account, which web addresses, how many pages and how much work.
- **A separate service for the browser.** Research opens addresses found on the internet, so it runs apart from the service that runs schedules. If something goes wrong in the browser, it cannot reach the rest.
- **Direct uploads.** A request to Cloud Run is limited to 32 MiB, and I allow files of 50 MB. The API hands the browser a short-lived address and the file goes straight to storage.
- **The plan card is drawn by Folio.** The card is an A2UI message, checked against a short list of parts. The model can ask for a card. It cannot send page code. Folio does not use the A2UI React library.

## 3. Additional features and ingenuity

### Feature 1: long-term memory

Folio remembers you. Memory is a set of plain notes. Each bot has its own, and the account has a shared set that every bot can read. A bot never sees another bot's own notes. The bot's own profile and the shared profile are included in every reply. Other notes are found by their words, and a call opens at most five of them. You read the notes on the Profile page and change them by telling the bot.

### Feature 2: abilities

An ability is a way of working the bot keeps, such as "always give me a three-line summary first." It has a name and a text. It is the bot's own, or it is shared. The bot writes one after working with you, and opens it when a task needs it. You change or remove it by asking, and you can read the list on the Profile page. A schedule or a handoff can use the bot's own abilities and the shared ones. Deleting the profile does not delete them.

### Feature 3: a team of bots with handoff

A bot is a named member of your team with a job, one continuous conversation and its own notes. You create, rename and delete bots from the sidebar or by asking in the chat. An account can have up to twenty. The last one cannot be deleted.

A bot can hand work to another bot on the same account. Your researcher can finish a report and hand a short summary to your planner. Both conversations show the message, labeled as coming from a bot. A chain stops at three messages. One turn sends at most five. A bot receives at most twenty from other bots in an hour. An account has at most eight handoffs waiting or running, and sends at most sixty in an hour. A handoff run cannot delete or share notes. The next time you talk to that bot, it can.

### Feature 4: periodic autonomous execution

You tell a bot when to work, in plain words: "every weekday at 8, summarize my reading list." There is no form. The bot creates, changes and removes the schedule, and upcoming ones are listed on the Profile page. When the time comes, the bot does the task and leaves a message or a report in its conversation.

A clock wakes the worker once a minute. The worker asks the database which schedules are due and puts each task on the queue. The database is the only place that knows what is due, so a lost queue message cannot end a schedule for good. The next time is worked out from your words, your time zone and the time now, and then stored. A scheduled task cannot create more schedules.

### Feature 5: the model is picked for each job

Deep research needs different models for different jobs. Reading many pages calls for a cheap, fast model. Planning the research and writing the report call for a strong one. Folio picks the model for each job itself, and which models it uses is set by configuration, not in the code. It can use models from OpenAI, Anthropic and xAI, though only OpenAI's are in real use today. The person using the app does not choose the model. They see which model is working on each research step.

### Feature 6: a plan you confirm

Before research starts, the plan appears as a card. You can change the depth, the length, the focus and the questions, then confirm. The run uses that plan. The card format is A2UI, described in Section 2.

### Smaller touches

- **A work card.** While a bot works, a card shows its name, what it is doing, and who asked (you, another bot, or a schedule). Research also shows the current step, up to four earlier steps, and the model on each step. A handoff or a schedule does not show steps.

### What was creative here and why

- **Every source in a report is a page the system actually opened.** The titles and addresses come from the pages, not from the model, so a report cannot cite a page that does not exist.
- **Each page becomes a digest.** A digest is a short summary of a page, written by a cheap model call that has no tools. It keeps the main research loop light, and a hostile page cannot give orders to a model that has tools.
- **If you stop a reply, the provider does not report its cost, so Folio estimates it and still counts it toward your limit.** Without this, someone could stop every reply and never reach the limit.
- **If the provider gives no token count, Folio records the usage as missing.** A missing row adds nothing to the cap. A zero would look like a fact.

## 4. Parts we deliberately omitted and the implementation policy if they were to be implemented

Each item below was left out on purpose. I say why, and what would make me build it.

**Choosing a model in the app.** Folio picks the model itself. When users ask for a choice, I would store it for each account or bot. Every usage record already notes which model was used.

**Anthropic and xAI models in real use.** Both are in the catalog. The tests use a fake model, and the running tiers point at OpenAI. Before I point a tier at either provider, I would run one chat and one research report on that model and check the results.

**Actions on websites, such as filling in forms.** A wrong action cannot be undone. Folio can read a public page. It has no tool that sends data out. The rule for adding one is already written: a card that names the site and the fields, expiring after a day, used once, and ignored if the site or the fields differ. A message from another bot is not your approval.

**A browser task on a signed-in site.** Research opens each page in a fresh browser, and no sign-in carries from one page to the next. A task that works on a site for the person, and a sign-in that lasts between tasks, are not built. Sending data on that site is the confirmation card above.

**Scanned documents.** A scanned PDF is a picture with no text, and Folio says so. Reading it needs an extra paid service. I would add one when scans are a regular part of what people upload.

**Search inside Google Drive.** Folio can only open the single file you pick, because I asked Google for the narrowest permission. Searching Drive needs a wider one, so it needs its own design first.

**Teams of people.** One email is one private account. Sharing notes across people needs an ownership model that does not exist. I would add it when a group needs to share work.

**Bots that create bots.** A bot never creates or deletes a bot on its own, so it cannot multiply itself. I would allow it only with a count limit and your approval.

**An owner screen.** Usage, the cap, and the switch that stops an email are read and changed in the database. A screen would do those three things. I would add it when someone other than me has to do them.

**A stop control for queued work.** You can stop a reply while it is streaming. A research run, a schedule, or a handoff has no stop button. Research is cancelled by telling the bot. The work card would grow a stop control that reaches a queued run, and it would show steps for a handoff and a schedule. Today only research writes steps.

**A test environment.** A merge to the main branch deploys the API, the worker, and the research service to the live site. Vercel previews the website. There is no second Google Cloud project. I would add one when a second person is deploying, or when a bad release would affect anyone other than me.

**A standby database and a warm instance.** The database is zonal and every service scales to zero. Both are acceptable for this group. A standby, and one warm instance of the API, are what I would add when a short outage or a cold start is no longer acceptable.

## 5. System quality assurance and testing strategy

### The pipeline

Every change goes through a pull request on GitHub, and the main branch is protected. A pull request runs the checks that match the files it changes:

- **Backend:** Ruff, then pytest against PostgreSQL 18.
- **Frontend:** lint, a type check, and a production build.
- **Infrastructure:** `terraform fmt` and `terraform validate`. Terraform is not applied.
- **Images:** the API image and the research image must build.
- **Browser:** pytest drives Chromium for the research service.

A merge to main deploys after those checks pass, and only if that commit is still the tip of main. The pipeline builds both images, runs the database migration, updates the worker, then the API, then the research service, and then calls `https://folio.khamseaffan.com/api/ready` until the site reports that it can reach the database. `/health` only reports that the process is up, and the pipeline does not call it. Vercel builds the website. The pipeline signs in to Google with GitHub workload identity, so no deploy key is stored in the repository. I apply infrastructure changes myself after reading the plan.

### How the gates are tested

I write tests first for a new feature. Every outside service has a fake: the model, web search, web pages, Google Drive, the encryption service, and file storage. The tests cost nothing and give the same result every time. The database in the tests is real, because two requests writing at once only show up there.

The tests lock the rules. A handoff chain that is too deep is refused. One bot cannot read another's notes. A second delivery of the same job does not write a second result. Deleting an account removes its files. A web address on a private network is refused. A missing token count is stored as missing. A scripted model cannot set a source's title or address, and it cannot open an address it was never shown.

The model chooses the words and the tools. Code checks the gate. A fake model can prove the gate.

### Where the testing is weak

Real providers are not used in the automatic tests. I check the model, voice, Google Drive, and file storage by hand on the live site. The website has unit tests for message rendering and the plan card, and the pull request does not run them. Nothing clicks through sign-in and chat. That is the first browser test I would add. I have not run a load test. The appendix lists the settings in Terraform.

There is no eval of whether a reply, a report, a note, or a schedule is good. That check matters, and I left it out. Each run would call a paid model, and this project cannot carry that cost.

### What was creative here and why

- **The fake model can return a missing token count.** The rule that a missing count is stored as missing is tested without paying a provider.

## 6. Monitoring and logging design

### What exists

- **Logs.** The API, the worker, and the research service write to Cloud Logging. A line names an account, a thread, or a run, and the kind of failure. Message text, notes, and file contents are not written as the message of the log. A few lines include a traceback. Model errors are cleaned of known keys before they are written.
- **Usage records.** Every model call, web search, and voice transcription writes a row: the email, the time, the operation, the provider, the model, the token counts, and the expected cost. A missing count is stored as missing. This answers who spent what, on which model, without reading a message.
- **Failed jobs.** A queued run that fails after its retries is marked failed, and the conversation shows one line.
- **Health checks.** `/health` reports that the process is up. `/ready` checks the database. The deploy pipeline calls `https://folio.khamseaffan.com/api/ready` after every release.
- **Google's own dashboards.** Cloud Run already shows requests, errors, and latency.

### What does not exist

There are no alerts, no uptime check, and no dashboard of my own. I find a problem in the logs, or from the person using the site. A failed job is recorded in the conversation and nowhere else.

I would build the following in Terraform, in this order, before anyone other than me depends on the site:

1. An uptime check on `/api/ready`, every minute.
2. An alert when the rate of server errors rises.
3. An alert when a run is marked failed, from the log line that is already written.
4. An email to me for each alert.

Later, the same signals can go to one place. OpenTelemetry would carry logs and traces from the API, the worker, the research service, and the website, and PostHog would be the single site that shows them. That is not wired up.

## 7. Security measures

### Who gets in

Only invited email addresses can sign in. There are no passwords to leak, because Google or a one-time email link proves who you are. A session ends after a day of no use, and an account can have only two sessions at once. The session cookie cannot be read by page scripts, and the settings screen names a session by a hash and not by its real id. Any request that changes data is refused unless it comes from Folio's own website.

### Keeping people apart

Every database query is limited to the signed-in account, and each account's files live in their own folder in storage. A bot's own notes belong to that bot, so another bot on the same account cannot read them. The storage bucket is private, and files are sent and fetched through addresses that expire after half an hour. Deleting an account removes its files, notes, conversations and schedules, and its folder of files. The usage records for that email stay.

### Keeping secrets safe

App secrets live in Secret Manager, and each service can read only the ones it needs. The Google Drive permission you grant is stored encrypted with Cloud KMS, and your account is part of what is encrypted. A copied row will not open under a different account. The database has no public address and requires an encrypted connection. Each service runs as its own account with only the permissions it needs. The worker and the research service accept calls only from their invoker account.

### Reading the web safely

Research and scheduled tasks fetch pages through a proxy. The proxy refuses internal addresses, including the cloud's metadata address, which would otherwise hand out credentials. The model can only open addresses it was shown in a search result or on a page it already opened.

### Limits on cost and on bots

Each email has a usage limit, and I can stop an account by hand. Uploads have a size limit and each account has a storage limit. A message from a bot is never taken as your approval. The handoff limits are in Section 3.

### Weak points I know about

- **Prompt injection.** Text on a web page or in a message can try to give the assistant orders. I reduced the risk with the measures above, but I cannot prove a model will never follow a bad instruction. The limits are what keep the damage small.
- **Model keys in three services.** The API, the worker and the research service each hold the model keys. A bug in any of them could leak one. Errors are cleaned of known keys before they are logged, but this is a place to watch.
- **A large Drive import is held in memory.** Several large imports at once could slow the API.
- **No outside security test.** Nobody but me has tested the service.

### What was creative here and why

- **Code checks before the model acts.** Before any tool runs, code checks the account, the web address, the budget and the shape of the request, as described in Section 2.
- **The proxy looks up each address once and connects to exactly that address.** Checking a name and then letting the browser look it up again would leave a gap, because a malicious page could answer the second lookup with an internal address. The proxy closes that gap.

## Appendix

### How I used AI to build Folio

I built Folio with coding agents and kept the decisions myself. Before a piece of work, the agent writes a plan, and I check that the trade-offs are the ones I want. I review the pull request. After a merge I try the feature on the live site, and I read the docs the change adds so they still match the code.

### Capacity and where the design breaks

Section 1 designs the service for about 25 people, with room for a few hundred. These are the settings that bound it.

**What is configured.**

| Limit | Setting |
| --- | --- |
| Research at once | 3. Each instance is 2 CPU and 4 GiB, and takes one run. |
| API / worker | Up to 3 instances / up to 2. |
| A run left in the queue | Marked failed after 30 minutes. |
| Schedules the clock starts | At most 50 a minute. |
| Database | Smallest Cloud SQL size (`db-f1-micro`), one zone, no standby, no connection pooler. |

**How many reports it can finish.** I have timed three runs: 3.9 minutes, 4.3 minutes, and an earlier one of 7.5. I use 8 minutes as the cautious figure, and 4 minutes as the short one. Three at once is about 22 an hour at 8 minutes, and about 45 at 4 minutes. I would time more runs before treating either number as measured capacity.

**Where those settings run out.**

- **Research is first.** Three reports at once. At 8 minutes, about 22 an hour. A run still queued after 30 minutes is marked failed. The change is to raise how many run at once.
- **The database is next.** It is the smallest tier, in one zone, with no standby and no connection pooler. The change is in Section 4.
- **Schedules come after that.** The clock starts at most 50 a minute, so a large share due in the same minute starts late.
- **The API and the worker are not the first limit.** Chat is answered on the request. The API runs up to 3 instances and the worker up to 2.

**What I am least sure about.**

- The report time. The sample is three runs, not a load test.
- The database connection limit. The machine size sets it, and I have not read the value on the instance.
- The model and search provider limits. I have not looked them up, and I expect them to show up before the database does.

### Where to find things in the repository

- `backend/app`: the Python code for the API, the worker, the agent loop, memory, research and limits.
- `backend/tests`: the automatic tests. `backend/migrations`: the database changes.
- `frontend`: the Next.js website.
- `infra`: the Terraform files for Google Cloud.
- `.github/workflows`: the pipelines for checks and deploys.
- `docs/product`: what each feature should do. `docs/architecture.md` and `docs/decisions.md`: the design and the reasons.
