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

Three things run schedules, handoffs, and heartbeats. All of them are in `worker.tf`.

- `folio-worker` is a second Cloud Run service. It uses the same image as the API but starts `app.worker:app`. It is not public. Only the `folio-invoker` account may call it. A call can last up to 30 minutes.
- `folio-runs` is a Cloud Tasks queue. The worker and the API put one task on it for each schedule, handoff, or heartbeat run. It tries a task up to 4 times and runs at most 3 at once.
- `folio-tick` is a Cloud Scheduler job. It calls the worker's `/tick` route every minute. The tick fires due schedules, frees stuck runs, puts unqueued runs on the queue, and wakes due bots.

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

The Anthropic and Grok keys are added once by hand, in the same way. The api, worker, and research services bind both secrets and fail to start while a secret has no version, so on a project with live services the order matters:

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

## Models

Each of the three tiers (strong, standard, light) uses one model from the catalog in `backend/app/catalog.py`. The defaults are OpenAI. Terraform sets the choice for the API, the worker and the research service together, with three variables, each as `provider:model_id`:

```hcl
model_strong   = "anthropic:claude-sonnet-5-5"
model_standard = "openai:gpt-6.1-terra"
model_light    = "xai:grok-4.3"
```

Put them in the git-ignored `terraform.tfvars` file and run `terraform apply`. An empty or missing variable keeps the default. A value outside the catalog stops the service at start, so read the plan and check the logs after the apply. The keys for OpenAI, Anthropic and xAI are Secret Manager secrets that every service can read, so a tier can move to any provider without another change. The person using Folio sees which model runs and cannot choose it.

## Google Drive

Drive needs three public values and one secret. Only the API uses them. Without them the Connect button fails at once, because the API does not send the person to Google.

| Value | Where it lives | What it is |
| --- | --- | --- |
| `drive_client_id` | Terraform variable, sets `DRIVE_CLIENT_ID` | The client ID of the OAuth client |
| `drive_picker_api_key` | Terraform variable, sets `DRIVE_PICKER_API_KEY` | An API key for Google's file picker |
| `drive_app_id` | Terraform variable, sets `DRIVE_APP_ID` | The Cloud project number, `789764397116` |
| the client secret | Secret Manager secret `drive-client-secret` | The secret of the same OAuth client |

The Drive API and the Picker API are enabled by Terraform (`registry.tf`). Folio asks for one scope, `https://www.googleapis.com/auth/drive.file`. It lets the app read the files a person picks and create the files and the Folio folder it writes. It does not let the app see the rest of the person's Drive.

Steps, in the Google Cloud console for project `khamsebot`:

1. **OAuth consent screen.** Choose the app's name and support email. Add the scope `.../auth/drive.file`. While the app is in testing, add each person's Google account as a test user. To let any invited person connect without being listed, publish the app. The scope is not a sensitive one.
2. **OAuth client.** Under APIs and Services, Credentials, create an OAuth client ID of type Web application. Add this authorized redirect URI: `https://folio.khamseaffan.com/api/integrations/drive/callback`. Add `https://folio.khamseaffan.com` as an authorized JavaScript origin, because the picker runs in the browser. Copy the client ID and the client secret.
3. **Picker API key.** Create an API key. Restrict it to the Google Picker API and to the website `https://folio.khamseaffan.com/*`.
4. **Put the client secret in Secret Manager.** The secret exists after the first apply. Add the value once by hand so it never enters Terraform state:

```bash
printf '%s' 'THE-CLIENT-SECRET' | gcloud secrets versions add drive-client-secret --data-file=-
```

5. **Put the three public values in `infra/terraform.tfvars`.** `*.tfvars` is git-ignored, so the file stays on the machine.

```hcl
drive_client_id      = "1234567890-example.apps.googleusercontent.com"
drive_picker_api_key = "THE-PICKER-API-KEY"
drive_app_id         = "789764397116"
```

6. **Apply Terraform** as above. The plan changes the environment of the API service only. Cloud Run starts a new revision with the values.

To check it, open Integrations and choose Connect Google Drive. Google shows its consent screen and returns to Folio. Then open Files and choose Import from Google Drive. A Save to Drive button on a report creates a folder called Folio in the person's Drive.

If Connect returns to Folio with "Google Drive could not be connected", look at the API logs for a request to `/integrations/drive/callback`. No request means the API never sent the person to Google, so a value above is empty. A request that is followed by the same message means Google refused the code. Check that the redirect URI, the client ID and the client secret all belong to the same OAuth client.

## Deploying

Nothing in `infra/` is specific to bots. The migration job runs `python -m app.migrate`, which holds the final table definitions and constraints and is safe to run again, on a new database or on one that already ran it. It has no backfill: every thread and schedule needs its bot, and the migration makes `thread.bot_id` and `schedule.bot_id` required, so it fails on a database where a row lacks one.

A deploy is a merge to `main`. The workflow runs the migration job and then deploys the worker, the API, and the research service, in that order. Keep that order.

1. **Worker before API.** The API queues `handoff` runs, so a worker that runs them must be live first. An old worker would run a handoff without the "not from the person" label. While the worker rolls out, a new instance's tick can queue a `heartbeat` or `handoff` run that an old instance, still draining, picks up and runs without the rule. That ends when the old instances stop.
2. **The tick.** The heartbeat check has no timeout of its own on the light model client. The tick stops starting new wakes 40 seconds after the tick itself started, so the schedules and the recovery count toward the 40 seconds. The `folio-tick` job in `worker.tf` has `attempt_deadline = "120s"`, the 40 second budget plus one slow call.
3. **Locks.** A migration that changes a constraint on `message`, `run`, or `usage` takes brief table locks. That is fine at the current size.

The state holds the generated database password. Keep the bucket private.

## Removing the old conversations

Folio no longer has older conversations, so the threads that are not a bot's current thread are deleted for good. This is a command, not a migration, because a deploy runs migrations by itself and a delete must not. Notes, reports, files, schedules, bots, usage rows and each bot's current conversation are not touched. Reports, runs and schedules that pointed at an old thread keep their rows and lose only that link.

`python -m app.purge_older_threads` is a dry run: it prints counts per account and changes nothing. `--apply` deletes in one transaction, counts every other table before and after, and rolls back if any of them changed. It refuses to run when a bot has no current thread or a thread has no bot, and a second run deletes nothing. It prints no message text.

Run it after the deploy that carries it, as a temporary job built like `folio-migrate` (same image, service account `folio-api`, `DATABASE_URL` secret, and private network). Make the job once:

```bash
PROJECT=khamsebot REGION=us-central1
IMAGE=$(gcloud run jobs describe folio-migrate --region $REGION --project $PROJECT --format='value(spec.template.spec.template.spec.containers[0].image)')
gcloud run jobs create folio-purge --region $REGION --project $PROJECT --image "$IMAGE" \
  --service-account folio-api@$PROJECT.iam.gserviceaccount.com --max-retries 0 \
  --command python --args=-m,app.purge_older_threads \
  --set-secrets DATABASE_URL=database-url:latest \
  --network folio --subnet folio-run --vpc-egress private-ranges-only
```

1. The dry run. Read its counts in the log and check them against what you expect.

```bash
gcloud run jobs execute folio-purge --region $REGION --project $PROJECT --wait
gcloud logging read 'resource.type="cloud_run_job" AND resource.labels.job_name="folio-purge"' --project $PROJECT --limit 20 --freshness 1h --format='value(textPayload)'
```

2. The delete. `--args` replaces the job's arguments for this one execution only. This cannot be undone.

```bash
gcloud run jobs execute folio-purge --region $REGION --project $PROJECT --args=-m,app.purge_older_threads,--apply --wait
```

Read the log again: it ends with `older threads left after: 0`. Then delete the job:

```bash
gcloud run jobs delete folio-purge --region $REGION --project $PROJECT --quiet
```
