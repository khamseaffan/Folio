# Folio: hand-in report

Web application: https://folio.khamseaffan.com (invite only)

Folio is a private AI assistant. You talk to a small team of bots that remember you, research topics on the web, and keep working while you are away.

## 1. Service overview

### What Folio is for

Most chat assistants forget you between conversations and only work while you type. Folio is built the other way round. It is a personal assistant for one person, and it behaves like a small team.

Here is a typical day. In the morning you ask Folio for a report on a topic. It plans the work, reads up to twenty web pages, and writes a report with sources. You download it as a PDF or a Word file, or save it to Google Drive. You tell a second bot, "every Friday, send me a summary of the news about my industry". It does that every week and leaves the result in its conversation.

### What you can do

- **Create an account, sign in, sign out and delete the account.** Sign-in uses Google or a link sent by email. There are no passwords.
- **Chat with bots.** Each account starts with one bot called Folio and can add more, such as a researcher or a planner. Each bot has one conversation that never ends, so there are no threads to manage. Replies appear as they are written, and you can stop one.
- **Let bots work together.** A bot can pass work to another bot. This is called a handoff. The second bot answers in its own conversation.
- **Ask for deep research.** The assistant drafts a plan, shows it to you as a card you can edit, then researches and writes a report with a numbered list of sources.
- **Give it more than text.** You can speak into the microphone, upload files, or import a file from Google Drive. The assistant can read text files, spreadsheets, PDFs and images.
- **Keep the results.** A Reports page lists every report. You can read it there, download it as PDF, Word or Markdown, save it to Drive, or delete it.

### Who can use it

Folio is invite only. A short list of allowed email addresses is checked when you sign in, and anyone else is refused. Each account is private. Deleting an account removes its files, notes, conversations and schedules at once, and this cannot be undone.

Each person also has a cap on model usage, counted in tokens, the unit models bill by. It stops one person from running up a large bill.

### Assumptions

There are no real usage numbers yet, so the design rests on assumptions. They are my assumptions, not measurements. Each has a source or a reason. A number marked "inferred" is my own calculation.

- **About 25 invited people today**, designed to grow to a few hundred. This is the size of a private group I can invite myself.
- **30 percent of them are active on a given day.** For business software the usual share is 10 to 25 percent, median about 13. I chose more because this is a small group using a daily tool.
- **10 chat messages per active person per day.** ChatGPT serves about 2.5 billion messages a day to about 700 million weekly users, which is 3 to 4 each (inferred). An assistant with notes and tools gets more use, so I took about three times that.
- **4 research reports per person per month, about one a week.** ChatGPT Plus allows about 25 a month at most, which is a ceiling and not typical use.
- **A busy hour is 3 times the average hour for chat and 5 times for research.** Traffic falls in about 8 working hours. People cluster around mornings and announcements, so research gets the larger factor.

A worked example for 25 people. Chat: 25 x 30 percent x 10 is about 75 messages a day, less than one a minute. Research: 25 x 4 is 100 reports a month, about 3 a day. Spread over 8 hours that is under one an hour, and in the busiest hour with the factor of 5, about 2. The system can run about 22 reports an hour, so it is far below its limit.

### Where it would break

Each part of the design is sized for these assumptions. The weakest part is deep research, because each report needs its own web browser and a few minutes. Research runs in instances, which are running copies of a service. At about 25 people nothing is close to a limit. Under my assumptions, research is the first part to run out, somewhere between about 250 and 500 people, depending on how long a report takes. After that the database and the clock that starts schedules are next. The reasoning and the capacity numbers are in the appendix "Capacity and where the design breaks".

| People | Busiest hour | What breaks first | What I would change |
| --- | --- | --- | --- |
| About 25 (today) | About 2 reports | Nothing. | Nothing yet. |
| About 100 | About 8 reports | Nothing. | Add alerts and a test copy of the site. |
| About 250 to 500 | 21 to 42 reports | Research, because reports wait in a queue. | Allow more research at once. |
| About 1,000 | About 83 reports | Research, then the database. | Many more research instances and a bigger database. |
| About 10,000 | About 830 reports | Research, the database and one region. | A separate pool for research and a second region. |

### What was creative here and why

- **Bots shown as a team.** Each bot has a face, a name and a status such as "Working". I chose this because "ask my researcher" is easier to understand than "start a new chat with a different prompt".
- **Limits are plain numbers.** An assistant that calls a paid model and browses the web can spend money by accident, so each limit (tokens, files, pages, minutes) is a constant in the code or the infrastructure files that anyone can find and change.

### Where the assumptions come from

- OpenAI, [How People Use ChatGPT](https://openai.com/index/how-people-are-using-chatgpt/), September 2025: about 2.5 billion messages a day and about 700 million weekly users. The per-person figure is my division.
- [Engadget on deep research limits](https://www.engadget.com/ai/openai-expands-deep-research-to-all-paying-chatgpt-users-200045108.html), April 2025: 25 reports a month for paying users. I could not confirm the current number on an official page, so I treat it as a ceiling.
- Share of users active on a given day: [Gainsight](https://www.gainsight.com/product-management-metrics/dau-mau/) and [Statsig](https://statsig.com/perspectives/product-stickiness-b2b-saas) put it at 10 to 25 percent for business software.
- The method (daily users times requests, spread over the active hours, times a peak factor): [ByteByteGo, back of the envelope estimation](https://bytebytego.com/courses/system-design-interview/back-of-the-envelope-estimation).

## 2. Technology and architecture

### The pieces

| Piece | What I used | What it does |
| --- | --- | --- |
| Website | Next.js (React), hosted on Vercel | The screens you see. It stores nothing and forwards requests to the API. |
| API | Python and FastAPI, on Cloud Run | Handles sign-in, chat, files and reports. |
| Worker | The same code, a second Cloud Run service that is not public | Runs schedules and handoffs. |
| Research service | A third Cloud Run service with a web browser inside | Reads web pages for deep research. |
| Database | PostgreSQL on Cloud SQL | Accounts, messages, notes, reports and usage. |
| File storage | Cloud Storage | Uploaded files and exported reports. |
| Queue | Cloud Tasks, a queue that retries failed jobs | Holds slow jobs until a service is free. |
| Clock | Cloud Scheduler, a clock that calls a web address on a timer | Wakes the worker every minute. |
| Sign-in | Firebase Authentication, Google's sign-in service | Checks that you own your email address. |
| Infrastructure | Terraform, which describes infrastructure as files | Creates everything on Google Cloud from files in the repository. |

Cloud Run runs a program only when there is work, and a service with no work has no instances. The model is reached through LangChain, a library that talks to the model providers, so the provider can be swapped without changing the rest of the code. Multi-step jobs, such as research, run on LangGraph, a library that describes a job as a graph of steps.

### How a request moves

A short chat is answered by the API directly, so replies feel immediate. Anything slow goes on the queue: research, scheduled tasks and handoffs. A report can take many minutes and a web request cannot wait that long. If a job fails, the queue tries again a few times. After that the job is marked as failed and the conversation shows one line saying so. Uploaded files travel from your browser straight to storage, so the API does not carry large files. The diagram below shows the pieces.

```mermaid
flowchart LR
  web["Website on Vercel"] --> api["API on Cloud Run"]
  web --> auth["Sign-in: Firebase"]
  api --> db[("Database")]
  api --> files[("File storage")]
  api --> queue["Queue: Cloud Tasks"]
  clock["Clock: Cloud Scheduler"] --> worker["Worker"]
  queue --> worker
  queue --> research["Research service with a browser"]
  worker --> db
  research --> db
  worker --> model["Model provider"]
  api --> model
  research --> model
```

### Why these choices fit the assumed size

| Choice | Why it fits | When I would change it |
| --- | --- | --- |
| Cloud Run that shrinks to nothing | Most hours are quiet with about 25 people, so paying for an idle server all month would be waste. The cost is a slow first request after a quiet period. | When people notice the slow start, I would keep one instance warm. |
| Three separate services | The browser that opens web pages is the riskiest part and needs more memory. Keeping it apart protects the rest, at the price of three things to deploy. | I would not merge them at any size. At large scale research gets its own pool. |
| A queue for slow work | It retries, and it limits how much runs at once. The cost is that a busy hour makes jobs wait. | When waiting jobs start to fail, I raise the limit on parallel runs. |
| One PostgreSQL database | One place for accounts, messages and usage is simple and consistent at this size. It is also the weakest part, because it is the smallest size, in one zone, with no standby (a second database ready to take over). | At about 1,000 people: a bigger size, a connection pooler, then a standby copy. |
| Terraform | The whole infrastructure is written down and can be rebuilt. Small changes are slower. | I would keep it at any size. |
| The website on Vercel | It is made for Next.js and gives a preview of every change. It is the one piece outside Google Cloud, so there are two places to look when something breaks. | If one cloud or one bill matters, I would move it. The website holds no data, so this is a small change. |
| LangChain and LangGraph | They hide the provider and make the research steps explicit. The cost is two fast-changing libraries. | I would replace them if they got in the way of a feature. |

### What was creative here and why

- **Limits are enforced in code. The model cannot override them.** The model decides what to say and which tool to call. Ordinary code decides what is allowed: which account, which web addresses, how many pages and how much work.
- **A separate service for the browser.** Research opens addresses found on the internet, so it runs apart from the service that runs schedules. If something goes wrong in the browser, it cannot reach the rest.
- **Direct uploads.** A request to Cloud Run is limited to 32 MiB, and I allow files of 50 MB. The API hands the browser a short-lived address and the file goes straight to storage.

## 3. Additional features and ingenuity

`Goal.md` asks for two or more original features. I built four.

### Feature 1: long-term memory

Folio remembers you. Memory is a set of plain notes. A short profile is read every time the assistant answers, and other notes are looked up by their words when needed. You read the notes on the Profile page and change them by telling the assistant. Each bot has its own notes, plus a shared set that all your bots can read.

You can also teach a bot a way of working, such as "always give me a three line summary first". The bot remembers it until you ask it to forget.

### Feature 2: a team of bots with handoff

A bot is a named member of your team with a job, one continuous conversation and its own notes. You create, rename and delete bots by asking in the chat. A bot can send a handoff to another bot. For example, your researcher can finish a report and hand a short summary to your planner.

Bots that can message each other can also loop and spend your whole budget. So code limits how deep a chain of handoffs can go, how many a bot can send, and how many one can receive in an hour. The receiving bot sees the message labeled as from a bot, so it cannot pass for something you said, and a bot that was started by another bot cannot delete or share your notes.

### Feature 3: periodic autonomous execution

You tell a bot when to work, in plain words: "every weekday at 8, summarize my reading list". There is no form. The assistant creates, changes and removes the schedule. When the time comes, the bot does the task and leaves one message in its conversation.

A clock wakes the worker once a minute. The worker asks the database which schedules are due and puts each task on the queue. The database is the only place that knows what is due, so a lost queue message cannot end a schedule for good. The model works out each next time from your own words, your time zone and the current time, and then code stores it. A phrase such as "every other Friday" is easy for a model to read and hard to cover with code. A scheduled task cannot create more schedules, so it cannot multiply itself.

### Feature 4: the model is picked for each job

Deep research needs different models for different jobs. Reading many pages calls for a cheap, fast model. Planning the research and writing the report call for a strong one. Folio picks the model for each job itself, and which models it uses is set by configuration, not in the code. It can use models from OpenAI, Anthropic and xAI, though only OpenAI's are in real use today. The person using the app does not choose the model. They see which model is working on each research step.

### Smaller touches

- **A work card.** While a bot works, a card shows its name, what it is doing, who asked for it (you, another bot or a schedule), and its last few steps.
- **A plan you can edit.** Before research starts, the plan appears as a card with the steps and questions. You can change a line and confirm. The card follows A2UI, a small standard for describing a card that the app draws, so the model can ask for a card but cannot send arbitrary page code.

### What was creative here and why

- **Every source in a report is a page the system actually opened.** The titles and addresses come from the pages, not from the model, so a report cannot cite a page that does not exist.
- **Each page becomes a digest.** A digest is a short summary of a page, written by a cheap model call that has no tools. It keeps the main research loop light, and a hostile page cannot give orders to a model that has tools.
- **If you stop a reply, the provider does not report its cost, so Folio estimates it and still counts it toward your limit.** Without this, someone could stop every reply and never reach the limit.
- **If the provider gives no token count, Folio records "unknown", not zero.** A zero would look like a fact.

## 4. What I left out, and what I would do

Each item below was left out on purpose. I say why, and at what size or event I would build it.

**Choosing a model in the app.** Folio picks the model itself. When users ask for a choice, I would store it for each account or bot. Every usage record already notes which model was used.

**Anthropic and xAI models in real use.** Models from both have only been tried in automated tests, not in real use. Before I switch any job to them, I would run one chat and one research report on that model and check the results.

**Actions on websites, such as filling in forms.** This is the riskiest thing an agent can do, because a wrong action cannot be undone, and the assignment does not need it. If a real task needed it, I would show a card with the exact site and fields and ask you to confirm. The card would expire after a day and be marked as used before anything is sent.

**Scanned documents.** A scanned PDF is a picture with no text, and Folio says so. Reading it needs an extra paid service. I would add one when scans are a regular part of what people upload.

**Search inside Google Drive.** Folio can only open the single file you pick, because I asked Google for the narrowest permission. Searching Drive needs a wider one, so it needs its own design first.

**Teams of people.** One email is one private account. At a few hundred users, groups would ask to share notes, and that needs a new ownership model.

**Bots that create bots.** A bot never creates or deletes a bot on its own, so it cannot multiply itself. I would allow it only with a count limit and your approval.

**A test environment.** A merged change goes straight to the live site. This is fine for one developer. I would add a test copy when a second developer joins, or at about 100 people.

**A standby database and a warm instance.** They raise cost for a small group. I would add both at about 1,000 people, or sooner if people cannot afford a short outage.

### What was creative here and why

- **Every omission has a trigger.** For example, scanned documents wait for "scans are a regular upload", not for "later".

## 5. Quality assurance and testing strategy

### The pipeline

Every change goes through a pull request on GitHub, and the main branch is protected. Automatic checks run on each pull request:

- **Backend:** a style check, then the full test suite against a real PostgreSQL database.
- **Frontend:** a style check, a type check and a build.
- **Infrastructure:** Terraform formatting and validation.
- **Images:** the container images for the API and the research service must build.
- **Browser:** tests that drive a real browser for the research service.

A merge to the main branch deploys by itself. The pipeline builds the image, migrates the database, updates the services, and then checks that the live site answers, including that it can reach the database. Vercel builds the website. The pipeline signs in to Google as this repository, using GitHub's built-in identity (workload identity federation), so no key is stored anywhere. I apply infrastructure changes myself after reading the plan, so the pipeline never holds administrator power.

### How features are tested

I write tests first for new features. Every outside service has a fake version: the model, web search, web pages, Google Drive, the encryption service and file storage. The tests run quickly, cost nothing and give the same result every time. The database is real, because the bugs that matter here, such as two requests writing at once, only show up on a real database.

I test the limits as rules. For example: a handoff chain that is too deep is refused, one bot cannot read another bot's notes, a second delivery of the same job does not write a second result, a deleted account removes its files, and a web address that points to a private network is refused.

### Where the testing is weak

Real outside services are not used in the automatic tests. I check the model, voice, Google Drive and the real file storage by hand on the live site. The website screens have a style check, a type check, a build and a few unit tests, but no test clicks through them. This is the weakest part, and a browser test of sign-in and chat is the first thing I would add. I have not run a load test, so the sizing in the appendix comes from settings and reasoning, not from load.

### What was creative here and why

- **The fake model can report a missing token count.** This lets me test the "unknown, not zero" rule from Section 3 without paying a provider.
- **A release that cannot reach the database fails.** The last deploy step calls the site's health address, which checks the database, so a bad release is caught before people use it.

## 6. Monitoring and logging design

### What exists

- **Logs.** The API, the worker and the research service write to Cloud Logging. Each line names the account, the run or the operation. Logs never contain message text, notes, file contents, prompts, keys or sign-in links. When an error is logged, only the kind of error is written, not its text.
- **Usage records.** Every model call, web search and voice transcription writes a row: who, when, what for, which provider and model, and how much work it did. This answers "who used what" without reading any messages.
- **Failed jobs.** A scheduled or research job that fails after its retries is marked as failed in the database, and the conversation shows one line.
- **Health checks.** The API answers whether it is up and whether it can reach the database. The deploy pipeline calls this after every release.
- **Google's own dashboards.** Cloud Run already shows requests, errors and speed.

### What does not exist

There are no alerts, no uptime check and no dashboard of my own. Nobody is paged, and I find out about a problem by looking at the logs or from a user. With about 25 people I accepted this to keep cost and moving parts down. A failed job is always recorded and shown in the conversation, but no alert is sent yet.

I would build the following in Terraform, in this order, before the group passes about 100 people or anyone but me depends on the site:

1. An uptime check on the health address, every minute.
2. An alert when the rate of server errors rises.
3. An alert when a job is marked as failed, using the log line that is already written.
4. An email to me for each alert.

### What was creative here and why

- **Logs follow an account and a job, without content.** I can follow one research run across all three services by its run id without reading anyone's messages.
- **Usage rows replace an analytics product.** One row per model call lets me answer "who spent what, on which model" with a database query.

## 7. Security measures

### Who gets in

Only invited email addresses can sign in. There are no passwords to leak, because Google or a one-time email link proves who you are. A session ends after a day of no use, and an account can have only two sessions at once. The session cookie cannot be read by page scripts, and the settings screen names a session by a hash and not by its real id. Any request that changes data is refused unless it comes from Folio's own website.

### Keeping people apart

Every database query is limited to the signed-in account, and each account's files live in their own folder in storage. A bot's own notes belong to that bot, so another bot on the same account cannot read them. The storage bucket is private, and files are sent and fetched through addresses that expire after half an hour. Deleting an account removes its rows and its whole folder of files.

### Keeping secrets safe

App secrets live in Secret Manager, Google's store for passwords and keys, and each service can read only the ones it needs. The Google Drive permission you grant is stored encrypted with Google's Cloud KMS key service, and your account is part of what is encrypted. A copied row will not open under a different account. The database has no public address and requires an encrypted connection. Each service runs as its own account with only the permissions it needs, and the worker and research services are not public.

### Reading the web safely

Research and scheduled tasks fetch pages through a proxy, a gatekeeper the browser must go through. The proxy refuses internal addresses, including the cloud's metadata address, which would otherwise hand out credentials. It looks up each address once and connects to exactly that address, so a malicious page cannot redirect it to an internal address. The model can only open addresses it was shown in a search result or on a page it already opened.

### Limits on cost and on bots

Each email has a usage limit, and I can stop an account by hand. Uploads have a size limit and each account has a storage limit. A message from a bot is never taken as your approval. The handoff limits are in Section 3.

### Weak points I know about

- **Prompt injection.** Text on a web page or in a message can try to give the assistant orders. I reduced the risk with the measures above, but I cannot prove a model will never follow a bad instruction. The limits are what keep the damage small.
- **Model keys in three services.** The API, the worker and the research service each hold the model keys. A bug in any of them could leak one. Errors are cleaned of known keys before they are logged, but this is a place to watch.
- **A large Drive import is held in memory.** Several large imports at once could slow the API.
- **No outside security test.** Nobody but me has tested the service.

### What was creative here and why

- **Code checks before the model acts.** Before any tool runs, code checks the account, the web address, the budget and the shape of the request, as described in Section 2.
- **The proxy looks up each address once and connects to exactly that address.** A malicious page cannot answer a second lookup with an internal address.

## Appendix

### How I used AI to build Folio

I built Folio with AI coding agents and kept the decisions myself. I start by understanding what people need, not only what they ask for, and I did the same with the goal of this assignment. Then I set ground rules for the agents. Before each piece of work, the agent writes a plan, and I read it to check that it matches what I want and that the trade-offs are the ones I would make. Agents tend to over-build for a system with no traffic, so I check security and race conditions myself. I kept the scale modest, because this project will not have heavy traffic, and left room to grow later.

I review every pull request. Generated code is often redundant, and I have caught mistakes such as calls to a model or an outside service made inside a database transaction, which causes timeouts. A second AI agent reviews the same change for cases I might miss. After a merge, I test the feature myself on the running system. I also read all the documentation the agents write, because it comes out padded, and I make sure a person can read it.

The design started from one idea: the assistant should be a real bot, not a chat window. It can talk with me and with other bots and share information with them. That idea became the team of bots described in this report.

### Capacity and where the design breaks

This appendix shows the arithmetic behind the table in Section 1. The assumptions are the ones listed there.

**What the system can do today.** Research is limited to 3 reports at once. A report takes between about 4 and 8 minutes. The two real runs I could measure took a median of 3.9 minutes, the longest 4.3, and an earlier measurement took 7.5. Two runs is a tiny sample, so I use 8 minutes as the cautious figure and would time ten real runs before relying on either. At 8 minutes, 3 at once is about 22 reports an hour. At 4 minutes it is about 45. A report that waits in the queue more than 30 minutes is marked as failed. The API can run up to 3 instances and the worker up to 2. The one-minute clock starts at most 50 due schedules per run. The database is the smallest Cloud SQL size, with a shared processor and 0.6 GB of memory, in one zone with no standby. Its default limit is about 25 connections at once, from [a third-party write-up](https://dev.to/gleb_otochkin/demystifying-max-connections-limit-in-cloud-sql-for-postgresql-55o6) that I could not match to a Google table. [Google's quota page](https://docs.cloud.google.com/sql/docs/postgres/quotas) says the machine size sets the limit, and one query on the instance shows the real value. The code opens a short connection for each step and has no connection pooler, a service that shares a few connections among many callers.

**The arithmetic.** Reports in the busiest hour = people x 4 reports a month, divided by 30 days, divided by 8 hours, times the factor of 5. That is about 0.083 reports an hour for each person. At 8 minutes per report the system is full at about 270 people (22.5 divided by 0.083). At 4 minutes it is full at about 540. So the first break is between about 250 and 500 people.

**Each step.**

- **About 100 people.** About 8 reports in the busiest hour, well under capacity. Chat is about 300 messages a day. Nothing breaks. This is the size where I would add alerts and a test copy of the site, because more people now depend on it.
- **About 250 to 500 people.** Between 21 and 42 reports in the busiest hour. At 8 minutes per report this is at or over capacity, so reports start waiting in the queue. A report fails when it waits over 30 minutes, which is when about 11 are ahead of it at 8 minutes per report. The fix is to raise the limit on parallel research and the number of research instances, and to show "waiting in line" instead of failing. Each research instance needs 4 GiB of memory.
- **About 1,000 people.** About 83 reports in the busiest hour, about 4 times capacity at 8 minutes. I would need about 12 research instances at 8 minutes per report, or about 6 at 4 minutes. Schedules come next. With 1 to 2 schedules each, if 20 percent of 1,500 share the 8:00 slot, that is 300. At 50 a minute the last starts about 6 minutes late. The database is close behind, and I would move to a bigger size with a connection pooler and then add a standby copy. I would keep one instance of each service warm and ask for higher limits from the model and search providers, which I have not looked up. Chat is about 3,000 messages a day and is not a problem.
- **About 10,000 people.** About 830 reports in the busiest hour, roughly 110 browsers at 8 minutes or 55 at 4 minutes, so research needs a dedicated pool. The 8:00 schedules would start about an hour late. Chat is 30,000 messages a day, about one a second over 8 hours and about 3 a second in the busiest hour, which three API instances handle easily. The database would need a read copy and a standby, and a second region would reduce the risk of one place failing. I would add a per-person spend alert, and letting strangers sign up would need abuse controls that I have not designed.

**What I am least sure about.** The report time, because the sample is two runs. The connection limit, which I have not checked on the instance. The activity assumptions, which are reasoned and not measured. And the model and search provider limits, which I expect to matter before I reach my own.

### Where to find things in the repository

- `backend/app`: the Python code for the API, the worker, the agent loop, memory, research and limits.
- `backend/tests`: the automatic tests. `backend/migrations`: the database changes.
- `frontend`: the Next.js website.
- `infra`: the Terraform files for Google Cloud.
- `.github/workflows`: the pipelines for checks and deploys.
- `docs/product`: what each feature should do. `docs/architecture.md` and `docs/decisions.md`: the design and the reasons.

### Checks and deploys

Every pull request runs the checks in Section 5, and a merge to the main branch builds the images, migrates the database, deploys the three services and checks that the site answers.
