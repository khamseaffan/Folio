# Folio: hand-in report

Web application: https://folio.khamseaffan.com (invite only)

Folio is a private AI assistant. You talk to a small team of bots that remember you, research topics on the web, and keep working while you are away.

## 1. Service overview

**In short:** Folio is a private AI assistant for about 25 invited people, built to grow to a few hundred. Under my assumptions the first part to run out is deep research, at roughly 450 to 500 people.

### What Folio is for

Most chat assistants forget you between conversations and only work while you type. Folio is built the other way round. It is a personal assistant for one person, and it behaves like a small team.

Here is a typical day. In the morning you ask Folio for a report on a topic. It plans the work, reads about twenty web pages, and writes a report with sources. You download it as a PDF or a Word file, or save it to Google Drive. You tell a second bot, "every Friday, send me a summary of the news about my industry". It does that on its own, every week, and leaves the result in its conversation. You never have to start it again.

### What you can do

- **Create an account, sign in, sign out and delete the account.** Sign-in uses Google or a link sent by email. There are no passwords.
- **Chat with bots.** Each account starts with one bot called Folio and can add more, such as a researcher or a planner. Each bot has one conversation that never ends, so there are no threads to manage. Replies appear as they are written, and you can stop one.
- **Let bots work together.** A bot can pass work to another bot. The second bot answers in its own conversation.
- **Ask for deep research.** The assistant drafts a plan, shows it to you as a card you can edit, and then researches and writes a report with a numbered list of sources.
- **Give it more than text.** You can speak into the microphone, upload files, or import a file from Google Drive. The assistant can read text files, spreadsheets, PDFs and images.
- **Keep the results.** A Reports page lists every report. You can read it there, download it as PDF, Word or Markdown, save it to Drive, or delete it.

### Who can use it

Folio is invite only. A short list of allowed email addresses is checked when you sign in, and anyone else is refused. Your data is private to your account. Deleting your account removes your files, notes, conversations and schedules at once, and this cannot be undone.

### Assumptions

There are no real usage numbers yet, so the design rests on assumptions. They are my assumptions, not measurements, and each has a source or a reason. Numbers I worked out myself are marked as inferred.

- **Invited people:** about 25 today, designed to grow to a few hundred. This is the size of a private group I can invite myself.
- **Active on a given day: 30 percent.** For business software the usual share of monthly users who show up on a given day is 10 to 25 percent, median about 13. I chose a higher value because this is a small invited group that uses it as a daily tool.
- **Chat messages per active person per day: 10.** ChatGPT handles about 2.5 billion messages a day for about 700 million weekly users, which is 3 to 4 per person (inferred). An assistant with notes and tools is used more, so I took about three times that.
- **Research reports per person per month: 4, about one a week.** ChatGPT Plus allows about 25 deep research reports a month at most. That is a ceiling, not typical use. A heavy user of Folio would make 15 to 20.
- **Peak:** traffic falls in about 8 working hours, and the busiest hour is 3 times the average hour. The usual rule is to size for a peak of 2 to 5 times the average.

A worked example for 25 people. Chat: 25 x 30 percent x 10 = about 75 messages a day, far less than one a minute. Research: 25 x 4 = 100 reports a month, about 3 a day. Spread over 8 hours that is 0.4 an hour, and in the busiest hour 3 times that, about 1. The system can run about 22 reports an hour, so it is far below capacity.

### Where it would break and what I would do

Capacity today, from the settings: 3 research reports run at once, a report takes about 8 minutes (an early measurement, so the least certain number here), so about 22 reports fit in an hour. A report that waits in the queue for more than 30 minutes is marked as failed. The API runs up to 3 copies and the worker up to 2. The one-minute clock starts at most 50 due schedules per minute. The database is the smallest Cloud SQL tier: shared processor, 0.6 GB of memory, one zone and no standby. Its limit is commonly quoted as about 25 connections at once. Google says the limit depends on memory, so I would check it on the real instance before relying on it. The code opens a short connection for each step and does not pool them.

| People | Busiest hour | What still works | What breaks first | What I would change |
| --- | --- | --- | --- | --- |
| About 25 (today) | About 1 report. Chat under 1 a minute. | Everything. | Nothing. The first request after a quiet period is slow, because the service must start. | Nothing yet. |
| About 200 (comfortable) | About 10 reports, 600 chat messages a day. | Everything, with about half of research capacity in the busiest hour. | Nothing yet. | Add alerts and a staging copy (Sections 4 and 6). |
| About 500 | About 25 reports, more than the 22 an hour that fit. | Chat and the API, easily. | Research is first. The queue starts to back up near 450 to 500 people. Jobs begin to fail when more than about 11 are waiting, because the 12th would wait over 30 minutes. I expect that near 700 people. | Raise the research limit and the number of research copies. Show "waiting in line" instead of failing. |
| About 1,000 | About 50 reports, over twice the capacity. | Chat, about 3,000 messages a day. | Research. I would need about 7 or 8 copies at once, each with 4 GiB of memory. Schedules come next: if 20 percent of 1,500 schedules share the 8:00 slot, that is 300 at 50 a minute, so the last starts about 6 minutes late. The database is close behind. | A bigger database tier with a connection pooler, then a standby copy. Start schedules in parallel. Keep one copy of each service warm. Ask for higher model and search limits. |
| About 10,000 | About 500 reports, about 70 browsers at once. | Chat. 30,000 messages a day is about one every 3 seconds, a few a second in the busiest hour, which three API copies handle. | Several parts at once. Research needs a dedicated pool. The 8:00 schedules would start about an hour late. One database in one zone is the largest risk. | A dedicated research pool. A read copy and a standby for the database. Starting schedules in batches. A second region. Per-person spend alerts. |

What I am unsure about: the 8 minutes per report, the 25 connection limit, and whether the model and search providers would limit me before my own limits do. I have not looked up their limits. A paid search plan and higher model limits would be needed before about 500 people. The cost guard at every size is the limit on model use per person, 10 million tokens by default, so one person cannot run up a large bill.

### What was creative here and why

- **A team, not one chatbot.** I chose to make the bots look like a team, with a face and a status for each one, because people understand "ask my researcher" faster than they understand "start a new chat with a different prompt".
- **A hard budget.** A personal assistant that browses the web and calls a paid model can spend money by accident. I chose to put every limit in plain numbers in the code and the infrastructure files, so it is easy to read and easy to change.

### Where the assumptions come from

- OpenAI, [How People Use ChatGPT](https://openai.com/index/how-people-are-using-chatgpt/), September 2025: about 2.5 billion messages a day, about 700 million weekly users. The per-person figure is my division.
- [Engadget on deep research limits](https://www.engadget.com/ai/openai-expands-deep-research-to-all-paying-chatgpt-users-200045108.html), April 2025: 25 reports a month for paying users. I could not confirm the current number on an official page, so I treat it as a ceiling.
- Share of users active on a given day: [Gainsight](https://www.gainsight.com/product-management-metrics/dau-mau/) and [Statsig](https://statsig.com/perspectives/product-stickiness-b2b-saas) put it at 10 to 25 percent for business software.
- The method (daily users times requests, spread over the active hours, times a peak factor): [ByteByteGo, back of the envelope estimation](https://bytebytego.com/courses/system-design-interview/back-of-the-envelope-estimation).
- Database connection limit: [a Cloud SQL write-up](https://dev.to/gleb_otochkin/demystifying-max-connections-limit-in-cloud-sql-for-postgresql-55o6) gives 25 for the smallest tier, and [Google's quota page](https://docs.cloud.google.com/sql/docs/postgres/quotas) says the machine type sets the limit. It can be checked on the instance with one query.

## 2. Technology and architecture

**In short:** a Python API, a worker and a research service on Google Cloud, one PostgreSQL database, and a website on Vercel. I chose the cheapest design that fits about 25 people and wrote down when each part would change.

### The pieces

| Piece | What I used | What it does |
| --- | --- | --- |
| Website | Next.js (React), hosted on Vercel | The screens you see. It stores nothing and forwards requests to the API. |
| API | Python and FastAPI, on Cloud Run | Handles sign-in, chat, files and reports. |
| Worker | The same code, a second Cloud Run service that is not public | Runs schedules and handoffs between bots. |
| Research service | A third Cloud Run service with a web browser inside | Reads web pages for deep research. |
| Database | PostgreSQL on Cloud SQL | Accounts, messages, notes, reports and usage. |
| File storage | Cloud Storage | Uploaded files and exported reports. |
| Queue and clock | Cloud Tasks and Cloud Scheduler | Start long jobs, retry failed ones, and wake the worker every minute. |
| Sign-in | Firebase Authentication | Checks that you own your email address. |
| Infrastructure | Terraform | Creates everything on Google Cloud from files in the repository. |

Cloud Run runs a program only when there is work, which is why the service can shrink to nothing. The model is reached through LangChain, and the multi-step work (chat tools and research) runs on LangGraph. The model provider can be swapped without changing the rest of the code.

### Why these choices fit the assumed scale

| Choice | Why it fits | When I would change it |
| --- | --- | --- |
| Cloud Run that shrinks to nothing | With about 25 people most hours are quiet, so paying for an idle server all month would be waste. The trade-off is a slow first request after a quiet period. | When people notice the slow start, I keep one copy warm. |
| Three separate services | The browser that opens web pages is the riskiest part, and it needs more memory. Keeping it apart protects the rest, at the price of three things to deploy. | I would not merge them at any size. At large scale I would give research its own pool of browsers. |
| A queue for slow work | A report takes minutes and a web request cannot wait. The queue also retries and limits how much runs at once. The trade-off is that a busy hour makes jobs wait. | When waiting jobs start to fail, I raise the limit on parallel runs and the number of research copies. |
| One PostgreSQL database | One place for accounts, messages, notes and usage keeps things simple and consistent at this size. The trade-off is that it is the weakest part: small, in one zone, with no standby. | It is the part I would enlarge at about 1,000 people: a bigger tier, a connection pooler, then a standby copy. |
| The database knows what is due | Schedules are rows with a next time, so a lost message in a queue cannot end a schedule. The trade-off is that one clock call does the finding. | With about a thousand users, I would start due schedules in parallel. |
| Terraform | The whole infrastructure is written down and can be rebuilt. The trade-off is slower small changes. | I would keep it at any size. A second developer would add a staging copy. |
| The website on Vercel | It is made for Next.js and gives a preview of every change. The trade-off is one piece outside Google Cloud, with a second place to look when something breaks. | If one cloud or one bill matters, I would move it. |
| LangChain and LangGraph | LangChain hides the model provider, and LangGraph makes the research steps explicit and testable. The trade-off is a dependency on two fast-changing libraries. | I would replace them if they get in the way of a feature I need. |

### How a request moves

```mermaid
flowchart LR
  person[Person] --> web["Website on Vercel"]
  web --> api["API on Cloud Run"]
  api --> db[("Database")]
  api --> files[("File storage")]
  api --> queue["Queue"]
  queue --> worker["Worker and research service"]
  worker --> db
  worker --> model["Model provider"]
```

A short chat is answered by the API directly, so replies feel immediate. Anything slow goes on a queue: research, scheduled tasks and handoffs. A report can take many minutes, and a web request cannot wait that long. If a job fails, the queue tries again a few times. After that it is marked as failed and the conversation shows one line saying so. Uploaded files travel from your browser straight to storage, so the API does not carry large files.

The website is the only piece outside Google Cloud. It runs on Vercel because Vercel is made for Next.js and builds a preview of every change. The website holds no data and no secrets, so moving it to Google Cloud later would be a small change.

### What was creative here and why

- **The code sets the limits, the model chooses the words.** The model decides what to say and which tool to use. Ordinary code decides what is allowed: which account, which web addresses, how many pages and how much work. The model never decides that a limit has been passed, because a rule that only the model is asked to follow is not a real limit.
- **Separate services for risky work.** A browser that opens addresses found on the internet runs apart from the service that runs schedules. If something goes wrong in the browser, it cannot reach the rest.
- **The database knows what is due.** Schedules are rows with a next time. The clock only asks "what is due now?" This means a lost message in the queue can never end a schedule for good.

## 3. Additional features and ingenuity

**In short:** I built memory, a team of bots with handoff, schedules and a model chosen for each job. Each is limited in code, so it cannot spend without bound.

`Goal.md` asks for two or more original features. I built four.

### Feature 1: long-term memory

Folio remembers you. Memory is a set of plain notes. There is a short profile that the assistant reads every time it answers, and other notes that it looks up by their words when they are needed. You can read the notes on the Profile page and change them by telling the assistant. Each bot has its own notes, plus a shared set that all your bots can read, so your researcher does not see what your planner wrote unless you want it to.

You can also teach a bot a way of working, such as "always give me a three line summary first". The bot remembers it until you ask it to forget.

I chose plain text notes over a more complex search system because you can read, edit and delete them. Memory you cannot inspect is hard to trust. The profile has a size limit because it is read on every message, and an unbounded profile would make every reply slow and costly.

### Feature 2: a team of bots with handoff

A bot is a named member of your team with a job, one continuous conversation and its own notes. You create, rename and delete bots by asking in the chat. A bot can send a message to another bot, which then answers in its own conversation. For example, your researcher can finish a report and hand a short summary to your planner.

Bots that can talk to each other can also loop forever and spend your whole budget. So the code limits how deep a chain can go, how many messages a bot can send, and how many it can receive in an hour. A message from another bot is clearly labeled when the receiving bot reads it, so it cannot pass for something you said. A bot that was started by another bot cannot delete or share your notes.

### Feature 3: periodic autonomous execution

You tell a bot when to work, in plain words: "every weekday at 8, summarize my reading list". There is no form. The assistant creates, changes and removes the schedule for you. When the time comes, the bot does the task and leaves one message with the result in its conversation.

Under the hood, a clock wakes the worker once a minute. The worker finds the schedules that are due, and puts each task on a queue. I let the model work out the next time from your own words, your time zone and the current time, and then the code stores it and fires it. "Every other Friday" and "the first working day of the month" are questions of meaning, and writing code for every phrase would never end. A scheduled task can use the web in a small way. If it needs many sources, it starts a research run instead. A scheduled task cannot create more schedules, so it cannot multiply itself.

### Feature 4: the model is picked for each job

A deep research run needs different models for different jobs. Reading many web pages calls for a cheap, fast model. Planning the research and writing the final report call for a strong one. Folio picks the model for each job itself. It can use models from OpenAI, Anthropic and xAI, and which one is used for which job is set by configuration, not in the code.

The person using the app does not choose the model. They see which model is working on each research step, so nothing is hidden. I chose this over a model picker because it keeps cost and quality predictable for everyone.

### Smaller touches

- **A work card.** While a bot works, a card shows who it is, what it is doing, who asked for it (you, another bot or a schedule), and its last few steps. A job that takes minutes needs a sign of life.
- **A plan you can edit.** Before research starts, the plan appears as a card with the steps and questions. You can change a line and confirm. The card is built from a small, fixed set of allowed parts (the A2UI format), so the model can only ask for a card, never for arbitrary page code.

### What was creative here and why

- **The source list is a promise.** A web page that was not opened is not a source. The titles and addresses in a report come from the pages themselves, not from the model, so every source can be trusted to exist.
- **Page digests.** Each page is boiled down to a short digest by a cheap model call that has no tools. This keeps the main research loop light, and it means text on a hostile page cannot give orders to a model that has tools.
- **Stopped replies still count.** If you stop a reply, the provider does not report how much work it did. Folio estimates it and counts it anyway. Otherwise someone could stop every reply and never reach their limit.
- **A missing count is stored as missing.** When the provider gives no number, the record says so, because a zero would look like a fact and it would not be one.

## 4. What I left out, and what I would do

**In short:** I left out what a group of 25 does not need yet. Each item names the size or event that would make me build it.

Each item below was left out on purpose. For each one I say why, and what would make me build it.

**Choosing a model in the app.** Folio picks the model itself, as described in Section 3. If users ask for it, I would store the choice for each account or bot. Every usage record already notes which model was used.

**Anthropic and xAI models in real use.** Folio can use models from both, but they have only been tried in automated tests, not in real use. Before I switch any job to them, I would run one chat and one research report on that model and check the results.

**Actions on websites, such as filling in forms.** This is the riskiest thing an agent can do, because a wrong action cannot be undone, and the assignment does not need it. If a real task needed it, I would show you a card with the exact site and the exact fields and ask you to confirm. The card would expire after a day and would be marked as used before anything is sent.

**Scanned documents.** A scanned PDF is a picture with no text, and Folio says so. Reading it needs an extra paid service. I would add one when scans are a regular part of what people upload, which I do not expect with about 25 people.

**Search inside Google Drive.** Folio can only open the single file you pick, because I asked Google for the narrowest permission. Searching Drive needs a wider permission, so it needs its own design first.

**Teams of people.** One email is one private account. At a few hundred users, groups would ask to share notes, and that needs a new ownership model and its own design.

**Bots that create bots.** A bot never creates or deletes a bot on its own, so a bot cannot multiply itself. I would allow it only with a count limit and your approval.

**A test environment.** Right now a merged change goes straight to the live site. This is fine for one developer. A second developer, or about 200 users, is the point where I would add a staging copy.

**Alerts and a failover database.** See Section 6 for alerts. I did not add a standby database or a warm instance because they raise cost for a small group. I would add both at about 1,000 users, or sooner if people cannot afford a short outage (see the table in Section 1).

### What was creative here and why

I wrote this list as triggers, not promises. Each line says what would make the work worth doing. I chose this so the product stays small on purpose, and so a reader can see I thought about each gap.

## 5. Quality assurance and testing strategy

**In short:** every change is checked automatically before it merges and deploys by itself after. The weakest part is that no test clicks through the screens.

### The pipeline

Every change goes through a pull request on GitHub, and the main branch is protected. Automatic checks run on each pull request:

- **Backend:** a style check, then the full test suite against a real PostgreSQL database.
- **Frontend:** a style check, a type check and a build.
- **Infrastructure:** Terraform formatting and validation.
- **Images:** the container images for the API and the research service must build.
- **Browser:** a few tests that run a real browser, for the research service.

A merge to the main branch deploys by itself, which is right for one developer and a small group. The pipeline builds the image, migrates the database, updates the services, and then checks that the live site answers. Vercel builds the website. The pipeline signs in to Google through GitHub's identity for this repository, so no key is stored anywhere. I apply infrastructure changes myself after reading the plan, so the pipeline never holds administrator power.

### How features are tested

I write tests first for new features. Every outside service has a fake version: the model, web search, web pages, Google Drive, the encryption service and file storage. The tests run quickly, cost nothing and give the same result every time. The database is real, not a fake, because the bugs that matter here, such as two requests writing at once, only show up on a real database.

I test the limits as rules. For example: a handoff chain that is too deep is refused, one bot cannot read another bot's notes, a second delivery of the same job does not write a second result, a deleted account removes its files, and a web address that points to a private network is refused.

### Where the testing is weak

Real outside services are not used in the automatic tests. I check the model, voice, Google Drive and the real file storage by hand on the live site. The website screens are checked by the style check, the type check and the build, and a few unit tests, but no test clicks through the screens. This is the weakest part of my setup, and a browser test of sign-in and chat would be the first thing I would add. I have not run a load test, so the sizing in Section 1 comes from the settings and from watching a few real runs.

### What was creative here and why

- **Fast checks that never block.** A job with nothing to check is reported as passed, so a change that only touches the docs is green at once, and the required checks still protect the main branch. I chose this to keep feedback fast without weakening the gate.
- **A fake encryption service that is strict.** The fake refuses to open a secret for the wrong account, so the account binding described in Section 7 is tested and not just assumed.

## 6. Monitoring and logging design

**In short:** logs and usage records exist and carry no message text. There are no alerts yet, which I accept at 25 people and would fix before about 200.

### What exists

- **Logs.** The API, the worker and the research service write to Cloud Logging. Each line names the account, the run or the operation. Logs never contain message text, notes, file contents, prompts, keys or sign-in links. When an error is logged, only the kind of error is written, not its text.
- **Usage records.** Every model call, web search and voice transcription writes a row: who, when, what for, which provider and model, and how much work it did. This answers "who used what" without reading any messages.
- **Failed jobs.** A scheduled or research job that fails after its retries is marked as failed in the database, and the conversation shows one line. A failure is never silent.
- **Health checks.** The API answers whether it is up and whether it can reach the database. The deploy pipeline calls this after every release.
- **Google's own dashboards.** Cloud Run already shows requests, errors and speed.

### What does not exist

There are no alerts, no uptime check and no dashboard of my own. Today nobody is paged, and I find out about a problem by looking at the logs or from a user. For about 25 people I accepted this to keep cost and moving parts down.

This is what I would build in Terraform, in this order:

1. An uptime check on the health address, every minute.
2. An alert when the rate of server errors rises.
3. An alert when a job is marked as failed, using the log line that is already written.
4. An email to me for each alert.

At about 25 people I accepted the gap, because I use the site daily and a user would tell me. I would build these as soon as the group passes about 200 people, anyone other than me depends on the site, or a failure goes unnoticed for a day.

### What was creative here and why

- **Logs follow an account and a job, without content.** I can follow one job across all three services without reading anyone's messages. A log is read by more people and lasts longer than a conversation, so it should hold less.
- **Usage rows instead of an analytics product.** The usage rows, the run records and the request log already answer the questions I need to ask.

## 7. Security measures

**In short:** invited people only, every account isolated, and code limits around the model. I know of weak points, listed at the end, and no one else has tested the service.

### Who gets in

Only invited email addresses can sign in. There are no passwords to leak, because Google or a one-time email link proves who you are. A session ends after a day of no use, an account can have only two sessions at once, and the session cookie cannot be read by page scripts. Any request that changes data is refused unless it comes from Folio's own website.

### Keeping people apart

Every database query is limited to the signed-in account, and each account's files live in their own folder in storage. A bot's own notes belong to that bot, so another bot on the same account cannot read them. Files are sent and fetched through addresses that expire after half an hour, and the storage bucket is private.

### Keeping secrets safe

The Google Drive permission you grant is stored encrypted with Google's key service, and your account is part of what is encrypted. A copied database row will not open under a different account. App secrets live in Secret Manager, and each service can read only the ones it needs. The database has no public address and requires an encrypted connection. Each service runs as its own account with only the permissions it needs, and the worker and research services are not public.

### Reading the web safely

A research browser goes through a proxy that refuses private addresses and the cloud's own internal address, which would otherwise hand out credentials. The proxy checks the address it is about to use and connects to exactly that address, so a web page cannot trick it with a second answer or a redirect. The model can only open addresses it was shown in a search result or on a page it already opened. Page text is passed only to calls that have no tools.

### Limits on cost and on bots

Each email has a usage limit, with a token limit as the measure, and I can stop an account by hand. Uploads have a size limit and each account has a storage limit. Handoffs between bots have limits on depth, count and rate. A message from a bot is never taken as your approval, and a job that no person started cannot delete or share notes.

### Deleting data

Deleting an account removes its files, notes, conversations, schedules, sessions and sign-in record. I keep the usage record for that email, so deleting and re-creating an account does not give a fresh allowance.

### Weak points I know about

- **Prompt injection.** Web pages and messages from other bots can contain instructions. I reduced the risk with the measures above, but I cannot prove that a model will never follow a bad instruction. The limits are what keep the damage small.
- **Model keys in three services.** The API, the worker and the research service each hold the model keys. A bug in any of them could leak one. Errors are cleaned of known keys before they are logged, but this is a place to watch.
- **A large Drive import is held in memory.** Several large imports at once could slow the API.
- **No outside security test.** Nobody but me has tested the service.
- **No alerts.** A slow attack would be noticed by me, not by a system.

### What was creative here and why

- **Code gates around the model.** Before any tool runs, code checks the account, the web address, the budget and the shape of the request. The model's judgment is never the last line of defense.
- **A proxy that connects to the address it checked.** Checking an address and then letting the browser look it up again leaves a gap. I closed it.
- **No session id in the page.** The page script never sees the session, so a script that gets injected cannot steal it.

## Appendix: other highlights

- **Built end to end by one person.** The product, the infrastructure, the pipeline and this report are by one author. The design decisions are written down in the repository, under the docs folder.
- **Decisions come before code.** I write down what a feature should do and why before I build it, and the docs are kept in step with the code.
- **Every limit is a number.** Each limit in this report is a setting a reviewer can find and change.
- **Cost is visible.** Every billable call is recorded, so spending can be traced to a person, a bot and a job.
- **Running it.** The README in the repository explains how to run the API, the worker, the research service and the website on a laptop.
