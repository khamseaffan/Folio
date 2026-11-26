# Folio

[![CI](https://github.com/khamseaffan/Folio/actions/workflows/ci.yml/badge.svg)](https://github.com/khamseaffan/Folio/actions/workflows/ci.yml)
[![Vercel](https://img.shields.io/github/deployments/khamseaffan/Folio/Production?label=vercel&logo=vercel)](https://folio.khamseaffan.com)

Folio is a private AI assistant for a small group of invited people. You talk to a team of bots in chat. Each bot has a name, a job and one long conversation. Ask a bot for a researched report with cited sources, let it remember how you like to work, and have it do tasks on a schedule while you are away.

Live at https://folio.khamseaffan.com (invite only). [Privacy policy](https://folio.khamseaffan.com/privacy).

## What it does

- **Bots.** Each bot has its own conversation and notes. A bot can hand work to another bot, and both conversations show the message.
- **Chat.** Replies appear as they are written. You can stop a reply that is still streaming.
- **Deep research.** The bot shows a plan card, you confirm it, and it searches the web and writes a report with numbered sources.
- **Reports.** Read a report in the app, download it as Markdown, PDF or Word, or save it to Google Drive.
- **Files and voice.** Upload files, import one from Google Drive, or speak. The text lands in the message box and is sent when you send it. The audio is discarded.
- **Schedules.** Say when, in the chat. The bot does the task while you are away and leaves the result in its conversation.

Folio picks the model for each job. The live tiers are OpenAI. Anthropic and xAI are in the catalog. You do not choose the model. A research step names the one that ran.

Only an allowlisted email can sign in. Deleting an account removes its files, notes, conversations and schedules. Usage records for that email stay. The theme is stored in the browser: light, dark, or the device setting. Light is the default.

## How it fits together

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

The website forwards `/api/*` to the API. A short chat is answered on the request. Schedules and handoffs go on `folio-runs`, and the worker runs them. Research goes on `folio-research`, and its own service runs it. Firebase is sign-in. Cloud KMS encrypts the Drive token. The clock wakes the worker, and search is Tavily. The database is reachable only from the services. [docs/architecture.md](docs/architecture.md) has the full picture.

## Run it locally

You need [uv](https://docs.astral.sh/uv/), Python 3.13, Node 24, and a PostgreSQL database. The API connects to `postgresql://folio:folio@localhost:5432/folio` unless `DATABASE_URL` says otherwise. With Docker:

```bash
docker run --name folio-db -e POSTGRES_USER=folio -e POSTGRES_PASSWORD=folio -e POSTGRES_DB=folio -p 5432:5432 -d postgres:18
```

API, from `backend/`:

```bash
uv sync --all-groups
uv run python -m app.migrate
uv run uvicorn app.main:app --reload
```

Worker, from `backend/`:

```bash
uv run uvicorn app.worker:app --port 8001
curl -X POST localhost:8001/tick
```

Website, from `frontend/`:

```bash
npm ci
npm run dev
```

Run `app.migrate` again after a change in `backend/migrations`. The settings the code reads, such as the model keys, are listed in [infra/README.md](infra/README.md).

## Checks

```bash
uv run ruff check .     # backend, from backend/
uv run pytest           # backend, from backend/
npm run lint            # frontend, from frontend/
npm run typecheck       # frontend, from frontend/
```

Install the commit hook once with `uvx pre-commit install`. It runs these checks on the files a commit changes. `npm test`, from `frontend/`, runs the frontend unit tests. The commit hook and CI do not.

## Folders

- `backend/` is the Python API, worker and research service.
- `frontend/` is the Next.js website.
- `infra/` is the Terraform for Google Cloud.
- `docs/` holds the product rules, decisions and diagrams.

## Other documents

- [Goal](Goal.md): the requirements.
- [Product rules](docs/product/bots.md): how each part behaves. The other files are in `docs/product/`.
- [Architecture](docs/architecture.md) and the [system map](docs/diagrams/system-map.html).
- [Decisions](docs/decisions.md).
- [Infrastructure and settings](infra/README.md).
- [Design notes](docs/design/README.md).
- [Hand-in report](docs/hand-in/report.md).
- [Working rules](AGENTS.md) and [how docs are written](docs/conventions.md).
