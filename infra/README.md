# Infrastructure

Terraform for the Folio Google Cloud project `khamsebot`. State lives in `gs://khamsebot-folio-tfstate`.

First time: `bash bootstrap.sh`, then `gcloud auth application-default login`.

```bash
terraform init
terraform plan -out=plan.tfplan
terraform apply plan.tfplan
```

Read the plan before applying. CI only runs `terraform fmt -check` and `terraform validate`. Deploys of the API image happen in `.github/workflows/deploy.yml`, not here.

## Schedules

Three things run schedules. All of them are in `worker.tf`.

- `folio-worker` is a second Cloud Run service. It uses the same image as the API but starts `app.worker:app`. It is not public. Only the `folio-invoker` account may call it. A call can last up to 30 minutes.
- `folio-runs` is a Cloud Tasks queue. The worker puts one task on it for each run. It tries a task up to 4 times and runs at most 3 at once.
- `folio-tick` is a Cloud Scheduler job. It calls the worker's `/tick` route every minute.

`folio-invoker` is the account that Cloud Tasks and Cloud Scheduler call the worker as. It can do one thing: call the worker. The worker's own account, `folio-worker`, has the same secrets as the API, may put tasks on the queue, and may act as the invoker.

The worker needs to know its own address, but a service cannot read its own address in its own settings. So the address is built from the project number, in the form `https://folio-worker-<project number>.<region>.run.app`. Cloud Run serves a service at that address.

Order for a person:

1. Apply Terraform as above. This makes the worker with the placeholder image.
2. Merge to `main`, or run the Deploy workflow again. It puts the real image on `folio-worker`. Before step 1 the workflow skips the worker and says so.

The OpenAI key is added once by hand, so it never enters Terraform state:

```bash
grep '^OPENAI_API_KEY=' ../.env | cut -d= -f2- | gcloud secrets versions add openai-api-key --data-file=-
```

The AssemblyAI key (voice) is added the same way. Do it before the API deploys, because the API cannot start while the secret has no version:

```bash
grep '^ASSEMBLYAI_API_KEY=' ../.env | cut -d= -f2- | gcloud secrets versions add assemblyai-api-key --data-file=-
```

The Anthropic and Grok keys are added once by hand, in the same way. Do this before the next apply, because the api, worker, and research services bind both secrets and will fail to start while a secret has no version. The existing services are live, so the order matters:

1. Make the secrets first: `terraform apply -target=google_secret_manager_secret.anthropic_api_key -target=google_secret_manager_secret.grok_ai_api_key`. A secret has to exist before it can get a value.
2. Add a value to each, with the commands below.
3. Apply Terraform as above.

```bash
grep '^ANTHROPIC_API_KEY=' ../.env | cut -d= -f2- | gcloud secrets versions add anthropic-api-key --data-file=-
grep '^GROK_AI_API_KEY=' ../.env | cut -d= -f2- | gcloud secrets versions add grok-ai-api-key --data-file=-
```

A service reads a provider's key only when a tier is mapped to that provider. If you add a placeholder value, do not map a tier to that provider later without replacing it with the real key, because a fake-looking key would then be sent to the provider. Make a placeholder long and distinctive, for example a 32-character random-looking string. Folio replaces every key value it holds with "redacted" in model error messages, so a short placeholder such as "none" would also blank out that word wherever it appears in an error.

## Research

Research runs use a second service and a second queue. All of them are in `research.tf`.

- `folio-research` is a Cloud Run service. It uses its own image, built from `backend/Dockerfile.research`, which is the API image plus Chrome. It starts `app.research_worker:app`. It is not public. Only `folio-invoker` may call it. A call can last up to 30 minutes. It takes one call at a time per instance, has 4 GiB of memory and 2 CPUs, and runs 0 to 3 instances. The memory and CPU are a first guess. Measure a real run and change them.
- `folio-research` is also a Cloud Tasks queue. It tries a task up to 4 times and runs at most 3 at once, so Chrome's memory stays bounded.
- `folio-research` is also the service account of that service. It can read only the database URL, the three model keys (OpenAI, Anthropic, and Grok), and the Tavily key.

The API and the worker know the queue, the service address, and the invoker account, so they can put a research run on the queue. Their accounts may put tasks on the research queue, and the API's account may act as `folio-invoker`. The address of the research service is built from the project number, as the worker's is.

Order for a person:

1. Make the secret first: `terraform apply -target=google_secret_manager_secret.tavily_api_key`. A secret has to exist before it can get a value.
2. Add the Tavily key, with the command below. Do this before the full apply, because Cloud Run will not start the service while the secret has no value.
3. Apply Terraform as above. This makes the research service with the placeholder image.
4. Merge to `main`, or run the Deploy workflow again. It puts the real image on `folio-research`. Before step 3 the workflow skips that service and says so.

The Tavily key is added once by hand, in the same way as the OpenAI key, so it never enters Terraform state:

```bash
grep '^TAVILY_API_KEY=' ../.env | cut -d= -f2- | gcloud secrets versions add tavily-api-key --data-file=-
```

## Deploying bots

The bots change added tables and columns and swapped some constraints. Nothing in `infra/` changes for it. The migration job runs `python -m app.migrate`, which holds the final table definitions and constraints and is safe to run again, on a new database or on one that already ran it. It has no backfill: every thread and schedule needs its bot, and the migration makes `thread.bot_id` and `schedule.bot_id` required, so it fails on a database where a row still lacks one.

The rollout used two steps, backend first and frontend after, and the compatibility code for it was removed once it was live. A deploy is now the ordinary one: merge to `main`, and the workflow runs the migration job and then deploys the worker, the API, and the research service, in that order. Keep that order.

Things that still hold:

1. **Worker before API.** The workflow deploys the worker before the API, so an old worker never runs a `handoff` run queued by the new API (it would run it without the "not from the person" label). While the worker rolls out, a new instance's tick can queue a `heartbeat` or `handoff` run that an old instance, still draining, picks up and runs without the rule. This ends when the old instances stop.
2. **The tick.** The heartbeat check has no timeout of its own on the light model client. The tick stops starting new wakes 40 seconds after the tick itself started, so the schedules and the recovery count toward the 40 seconds. The `folio-tick` job in `worker.tf` has `attempt_deadline = "120s"`, the 40 second budget plus one slow call.
3. **Locks.** A migration that changes a constraint on `message`, `run`, or `usage` takes brief table locks. That is fine at the current size.

The state holds the generated database password. Keep the bucket private.
