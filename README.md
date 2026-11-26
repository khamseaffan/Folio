# Folio

[![CI](https://github.com/khamseaffan/Folio/actions/workflows/ci.yml/badge.svg)](https://github.com/khamseaffan/Folio/actions/workflows/ci.yml)
[![Vercel](https://img.shields.io/github/deployments/khamseaffan/Folio/Production?label=vercel&logo=vercel)](https://folio.khamseaffan.com)

A private AI assistant. Talk to it in chat, ask for a researched report with cited sources, let it remember how you like to work, and have it do tasks on a schedule while you are away.

**Live:** https://folio.khamseaffan.com (invite only) · [Privacy policy](https://folio.khamseaffan.com/privacy)

The agent is built for this project: its own chat loop, tools, memory, and limits, and a LangGraph graph for research. It does not host an existing agent.

## What it does

- **Bots.** A team of bots, each with a name, a job, and one continuous conversation. The sidebar is "Your team", with a face and a status line for each bot. A bot has its own notes and abilities and the account shares some. A bot can message another bot, and can wake on a heartbeat to do work on its own. Handoffs and heartbeat wakes show as cards in the conversation. Work a bot starts on its own cannot delete or share notes, and the bot sees its own results in later turns.
- **Chat.** One continuous conversation per bot, replies that stream as they are written, a stop button, and no limit on message length. A long answer is a serif reading card.
- **Deep research.** Ask for a report. The agent shows its plan as a card with a few questions, you confirm it, and a graph of three steps, plan, research, and write, searches the web, opens up to 20 pages in its own browser, and writes a report with a numbered source list. A work card above the message box shows which bot is working, who asked, the current step, up to four earlier steps, and the time.
- **Reports.** A Reports screen lists each report and opens it on a reading page with linked citations and an outline. A report downloads as Markdown, PDF, or DOCX, and you can save it to a Folio folder in your Google Drive, where the DOCX opens as a Google Doc. A Delete button removes a report after you confirm.
- **Files.** Upload files, import one file at a time from Google Drive, and download or delete a file after you confirm. The assistant reads them and writes task files.
- **Models.** Each step uses one of three tiers, strong, standard, or light, so a small job does not use the most expensive model. A tier maps to an OpenAI, Anthropic, or xAI model. The work card names the model that runs a research step, and you do not choose it.
- **Theme.** Settings has a Light, Dark, or System switch. Light is the default, and the choice is kept in the browser.
- **Memory.** Each bot keeps notes about you as Markdown and reads its profile and the shared profile on every message. You read them on the Profile page and change them by telling Folio.
- **Schedules.** Say when, in the chat. A worker runs the task while you are away and the result lands in the bot's conversation. A schedule can start research and can message another bot.
- **Private accounts.** Sign in with Google or an email link. Only approved addresses can join. Each account has a token limit, and deleting an account removes its data at once.

## Status

| Area | State |
| --- | --- |
| Accounts, chat, memory, schedules | Live |
| Deep research and reports, with the work card | Live |
| Bots: the team list, one conversation each, settings, older conversations | Live |
| Handoff between bots | Live |
| The Team design and the graphite dark palette | Live |
| Files: upload, download, and the model reading an upload | Live |
| Files written by the assistant | Built and tested. Not yet tried live. |
| Voice input | Live |
| Report export: download as PDF and DOCX | Live |
| The research plan as a card to edit and confirm (A2UI) | Built and tested with fake models. Not yet tried live. |
| The heartbeat | Built and tested with fake models. Not yet tried live. |
| The Reports screen with the Download menu, outline, and Delete | Built and tested. Not yet tried live. |
| The Light, Dark, and System switch in Settings | Built and tested. Not yet tried live. |
| Delete buttons for reports and files | Built and tested. Not yet tried live. |
| Google Drive import and saving a report to Drive | Built and tested with fakes, not verified live. Drive cannot be connected until `DRIVE_CLIENT_ID`, `DRIVE_APP_ID` and `DRIVE_PICKER_API_KEY` are set in production, see [infra/README.md](infra/README.md). |
| Web access for scheduled tasks | Built and tested. Not yet tried live. |
| Anthropic and Grok models | In the catalog. Not yet run against the real APIs. |
| Confirmed website sends, choosing the model, alerts, a stop control and live steps for handoff and heartbeat runs, agent search of Drive | Not built |

The full requirement list is in [docs/product/mvp-mlp.md](docs/product/mvp-mlp.md).

## How it fits together

```mermaid
flowchart LR
  person[Person] --> web["Website<br/>Next.js on Vercel"]
  web -->|"/api/*"| api["API<br/>FastAPI on Cloud Run"]
  api --> sql[("Cloud SQL<br/>PostgreSQL")]
  api --> bucket[("Cloud Storage<br/>files")]
  api --> tasks["Cloud Tasks"]
  clock["Cloud Scheduler<br/>every minute"] --> worker
  tasks --> worker["Worker<br/>schedules, handoffs, heartbeats"]
  tasks --> research["Research service<br/>with Chrome"]
  worker --> sql
  research --> sql
  api --> model["Model provider"]
  worker --> model
  research --> model
```

A short chat is answered on the request. Research, scheduled runs, handoffs, and heartbeat work go on a queue, and a service picks them up, so a half-hour report does not hold a connection open. The plan card is a message of its own kind, stored in the `plan_card` table. A report saved to Drive and a Drive import go from the API to Google with the narrow `drive.file` permission. The database is on a private address and only the services reach it. [docs/architecture.md](docs/architecture.md) has the full diagram.

## Repository

| Folder | What is in it |
| --- | --- |
| `backend/` | Python 3.13 API, worker, and research service (FastAPI) |
| `frontend/` | The Next.js website |
| `infra/` | Terraform for Google Cloud. See [infra/README.md](infra/README.md). |
| `docs/` | Product rules, decisions, diagrams, and the hand-in report |

## Run it locally

You need [uv](https://docs.astral.sh/uv/), Node 20 or newer, and a PostgreSQL database. The API looks for `postgresql://folio:folio@localhost:5432/folio` unless `DATABASE_URL` says otherwise. For example, with Docker:

```bash
docker run --name folio-db -e POSTGRES_USER=folio -e POSTGRES_PASSWORD=folio -e POSTGRES_DB=folio -p 5432:5432 -d postgres:18
```

**API**, from `backend/`:

```bash
uv sync --all-groups
uv run python -m app.migrate
uv run uvicorn app.main:app --reload
```

**Worker**, from `backend/`. It serves the one-minute tick and the run route.

```bash
uv run uvicorn app.worker:app --port 8001
curl -X POST localhost:8001/tick
```

**Website**, from `frontend/`:

```bash
npm ci
npm run dev
```

**Settings.** The code reads these from the environment.

| Variable | Used for |
| --- | --- |
| `OPENAI_API_KEY` | OpenAI models, the default for all three tiers. Without a key for any provider the tiers map to, the API gives a fixed placeholder reply. |
| `ANTHROPIC_API_KEY` | Anthropic models, when a tier is mapped to one |
| `GROK_AI_API_KEY` | xAI models, when a tier is mapped to one |
| `FOLIO_MODEL_STRONG`, `FOLIO_MODEL_STANDARD`, `FOLIO_MODEL_LIGHT` | Which catalog model each tier uses, as `provider:model_id`. Defaults are in [docs/product/models.md](docs/product/models.md). |
| `TAVILY_API_KEY` | Web search for research |
| `DATABASE_URL` | The database, if it is not the default above |
| `FIREBASE_SERVICE_ACCOUNT_PATH` | Sign-in on the API side |
| `NEXT_PUBLIC_FIREBASE_*` | Sign-in on the website side, in `frontend/.env.local` |

`app.migrate` creates and updates the tables. A request creates a table only when it is missing, so run `app.migrate` again after a change to a file in `backend/migrations`.

## Checks

```bash
uv run ruff check .     # backend, from backend/
uv run pytest           # backend, from backend/
npm run lint            # frontend, from frontend/
npm run typecheck       # frontend, from frontend/
npm test                # frontend, from frontend/
```

Install the commit hook once with `uvx pre-commit install`. It runs the same checks before a commit.

## Deploy

- **Pull request:** GitHub Actions runs `backend`, `frontend`, `terraform`, and `docker`. All four must pass before a merge into `main`.
- **Merge to `main`:** Vercel builds the website. `deploy.yml` builds the images tagged with the commit, runs the migration job, deploys the Cloud Run services (the worker before the API), and checks that the live site answers. Only the newest commit is deployed. Vercel is faster, so a change the website needs from the API ships as two merges, the backend first.
- **Infrastructure:** `infra/` is applied by a person after reading the plan. CI only checks the formatting and the syntax.
- **Same origin:** the website forwards `/api/*` to the API, so the session cookie is first-party.

## Docs

**Start here**
- [Goal](Goal.md), the requirement list
- [Decisions](docs/decisions.md)
- [Architecture](docs/architecture.md) and the [system map](docs/diagrams/system-map.html)
- [Hand-in report](docs/hand-in/report.md)

**Product rules**
- Accounts and control: [Access](docs/product/access.md), [Control](docs/product/control.md), [Models](docs/product/models.md)
- Using Folio: [Bots](docs/product/bots.md), [Screens](docs/product/screens.md), [Conversations](docs/product/conversations.md), [Profile](docs/product/profile.md), [Abilities](docs/product/abilities.md)
- Work it does: [Research](docs/product/research.md), [Schedules](docs/product/schedules.md), [Files](docs/product/files.md), [Drive](docs/product/drive.md), [Browser](docs/product/browser.md), [Voice](docs/product/voice.md), [Submit confirmations](docs/product/confirmations.md)
- When things go wrong: [Failure](docs/product/failure.md)
- Data: [Records](docs/product/records.md) and the [schema picture](docs/diagrams/schema.html)
- What is next: [MVP and MLP](docs/product/mvp-mlp.md), [Later](docs/product/later.md)

**Design**
- [Design notes](docs/design/README.md): the [A2UI note](docs/design/a2ui.md) and the dated [UX audit](docs/design/ux-audit.md)

**Working on the code**
- [Working rules](AGENTS.md)
- [How docs are written](docs/conventions.md)
