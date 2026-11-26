# Infrastructure

This folder holds the Terraform that builds Folio's Google Cloud project, `khamsebot`. Read it before you apply a change. The Terraform state is in the bucket `gs://khamsebot-folio-tfstate`. It contains the generated database password, so keep the bucket private.

## Apply a change

First time only: `bash bootstrap.sh`, then `gcloud auth application-default login`.

```bash
terraform init
terraform plan -out=plan.tfplan
terraform apply plan.tfplan
```

Read the plan before you apply it. CI only checks formatting and syntax (`terraform fmt -check` and `terraform validate`). Images are deployed by `.github/workflows/deploy.yml`, not by Terraform.

## Settings the code reads

| Variable | What it does |
| --- | --- |
| `OPENAI_API_KEY` | Key for OpenAI models. Without a key for any provider a tier uses, the API gives a fixed placeholder reply. |
| `ANTHROPIC_API_KEY` | Key for Anthropic models |
| `GROK_AI_API_KEY` | Key for xAI models |
| `FOLIO_MODEL_STRONG`, `FOLIO_MODEL_STANDARD`, `FOLIO_MODEL_LIGHT` | The model each tier uses, as `provider:model_id`. See Models below. An empty value means the default. |
| `TAVILY_API_KEY` | Web search for research |
| `ASSEMBLYAI_API_KEY` | Voice input |
| `DATABASE_URL` | The database. Locally it defaults to `postgresql://folio:folio@localhost:5432/folio`. |
| `FIREBASE_SERVICE_ACCOUNT_PATH` | Sign-in, on the API side |
| `NEXT_PUBLIC_FIREBASE_*` | Sign-in, on the website side. Put them in `frontend/.env.local`. |

## Schedules and handoffs

Three pieces run schedules and handoffs. They are in `worker.tf`.

- `folio-worker` is a second Cloud Run service. It uses the API image but starts `app.worker:app`. It is not public. Only the `folio-invoker` account may call it, and a call can last up to 30 minutes.
- `folio-runs` is a Cloud Tasks queue. The API and the worker put one task on it for each schedule or handoff run. A task is tried up to 4 times, and 3 run at once.
- `folio-tick` is a Cloud Scheduler job. Every minute it calls the worker's `/tick` route. The tick starts due schedules, frees stuck runs and queues runs that were never queued.

`folio-invoker` is the account that Cloud Tasks and Cloud Scheduler use to call the worker. It can only do that. The worker's own account, `folio-worker`, has the same secrets as the API, may put tasks on the queue and may act as the invoker.

A service cannot read its own address in its own settings. So the worker's address is built from the project number: `https://folio-worker-<project number>.<region>.run.app`.

To set it up:

1. Apply Terraform. This creates the worker with a placeholder image.
2. Merge to `main`, or run the Deploy workflow again. It puts the real image on `folio-worker`. Before step 1 the workflow skips the worker and says so.

## Secrets added by hand

Model, search and voice keys are added once by hand, so they never enter Terraform state. A service that binds a secret cannot start while the secret has no value, so add the value before the API deploys.

```bash
grep '^OPENAI_API_KEY=' ../.env | cut -d= -f2- | gcloud secrets versions add openai-api-key --data-file=-
grep '^ASSEMBLYAI_API_KEY=' ../.env | cut -d= -f2- | gcloud secrets versions add assemblyai-api-key --data-file=-
grep '^TAVILY_API_KEY=' ../.env | cut -d= -f2- | gcloud secrets versions add tavily-api-key --data-file=-
grep '^ANTHROPIC_API_KEY=' ../.env | cut -d= -f2- | gcloud secrets versions add anthropic-api-key --data-file=-
grep '^GROK_AI_API_KEY=' ../.env | cut -d= -f2- | gcloud secrets versions add grok-ai-api-key --data-file=-
```

On a project that already has live services, make the new secrets first, because a secret has to exist before it can get a value:

1. `terraform apply -target=google_secret_manager_secret.tavily_api_key -target=google_secret_manager_secret.anthropic_api_key -target=google_secret_manager_secret.grok_ai_api_key`
2. Add a value to each secret with the commands above.
3. Apply Terraform as usual.

A service reads a provider's key only when a tier uses that provider. If you add a placeholder value, make it long and distinctive, and replace it with the real key before a tier uses that provider. Folio replaces every key it holds with "redacted" in model error messages, so a short placeholder such as "none" would blank out that word wherever it appears.

## Research

Research runs on its own service and queue. They are in `research.tf`.

- `folio-research` is a Cloud Run service. Its image is built from `backend/Dockerfile.research`, which is the API image plus Chrome, and it starts `app.research_worker:app`. It is not public. Only `folio-invoker` may call it, and a call can last up to 30 minutes. Each instance takes one call at a time, has 4 GiB of memory and 2 CPUs, and runs from 0 to 3 instances.
- `folio-research` is also a Cloud Tasks queue. A task is tried up to 4 times, and 3 run at once, so Chrome's memory stays bounded.
- `folio-research` is also the service account of that service. It can read only the database URL, the three model keys and the Tavily key.

The API and the worker know the queue, the service address and the invoker account, so they can queue a research run. The research service's address is built from the project number, like the worker's.

To set it up:

1. Make the secret first: `terraform apply -target=google_secret_manager_secret.tavily_api_key`.
2. Add the Tavily key with the command above.
3. Apply Terraform as usual. This creates the service with a placeholder image.
4. Merge to `main`, or run the Deploy workflow again. It puts the real image on `folio-research`. Before step 3 the workflow skips that service and says so.

## Models

Each tier (strong, standard, light) uses one model from the catalog in `backend/app/catalog.py`. The defaults are three OpenAI models: `openai:gpt-6.1-sol` (strong), `openai:gpt-6.1-terra` (standard) and `openai:gpt-6-luna` (light). Three Terraform variables set the choice for the API, the worker and the research service together, each as `provider:model_id`:

```hcl
model_strong   = "anthropic:claude-sonnet-5-5"
model_standard = "openai:gpt-6.1-terra"
model_light    = "xai:grok-4.3"
```

Put them in the git-ignored `terraform.tfvars` and apply. An empty or missing variable keeps the default. A value outside the catalog stops the service at start, so read the plan and check the logs after the apply. Every service can read the keys for all three providers, so a tier can move to any provider with no other change. The live tiers are the OpenAI defaults. A research step names the model that ran. The person cannot choose it.

## Google Drive

Drive needs three public values and one secret. Only the API uses them. Without them the Connect button fails at once, because the API does not send the person to Google.

| Value | Where it lives | What it is |
| --- | --- | --- |
| `drive_client_id` | Terraform variable, sets `DRIVE_CLIENT_ID` | The client ID of the OAuth client |
| `drive_picker_api_key` | Terraform variable, sets `DRIVE_PICKER_API_KEY` | An API key for Google's file picker |
| `drive_app_id` | Terraform variable, sets `DRIVE_APP_ID` | The Cloud project number, `789764397116` |
| the client secret | Secret Manager secret `drive-client-secret` | The secret of the same OAuth client |

Terraform enables the Drive API and the Picker API (`registry.tf`). Folio asks for one scope, `https://www.googleapis.com/auth/drive.file`. It lets Folio read the files a person picks and create the Folio folder and the files it writes. It does not let Folio see the rest of the person's Drive.

In the Google Cloud console for project `khamsebot`:

1. **OAuth consent screen.** Choose the app's name and support email. Add the scope `.../auth/drive.file`. While the app is in testing, add each person's Google account as a test user. To let any invited person connect, publish the app. The scope is not a sensitive one.
2. **OAuth client.** Under APIs and Services, Credentials, create an OAuth client ID of type Web application. Add the redirect URI `https://folio.khamseaffan.com/api/integrations/drive/callback`. Add `https://folio.khamseaffan.com` as an authorized JavaScript origin, because the picker runs in the browser. Copy the client ID and the client secret.
3. **Picker API key.** Create an API key. Restrict it to the Google Picker API and to the website `https://folio.khamseaffan.com/*`.
4. **Client secret.** The secret exists after the first apply. Add its value by hand:

```bash
printf '%s' 'THE-CLIENT-SECRET' | gcloud secrets versions add drive-client-secret --data-file=-
```

5. **Public values.** Put them in `infra/terraform.tfvars`, which git ignores:

```hcl
drive_client_id      = "1234567890-example.apps.googleusercontent.com"
drive_picker_api_key = "THE-PICKER-API-KEY"
drive_app_id         = "789764397116"
```

6. **Apply Terraform.** It changes only the API service's environment, and Cloud Run starts a new revision.

To check it, open Integrations and choose Connect Google Drive. Google shows its consent screen and returns to Folio. Then open Files and choose Import from Google Drive. The Save to Drive button on a report creates a folder called Folio in the person's Drive.

If Connect returns to Folio with "Google Drive could not be connected", look in the API logs for a request to `/integrations/drive/callback`. No request means the API never sent the person to Google, so one of the values above is empty. A request followed by the same message means Google refused the code. Check that the redirect URI, the client ID and the client secret all belong to the same OAuth client.

## Deploying

A deploy is a merge to `main`. The workflow runs the migration job, then deploys the worker, the API and the research service, in that order. Keep that order.

The migration job runs `python -m app.migrate`. It holds the final table definitions and is safe to run again. It has no backfill. Every thread and schedule needs its bot, so the migration fails on a database where one lacks it.

Why the worker goes before the API: the API queues handoff runs, so a worker that can run them must be live first. An old worker would run a handoff without the "not from the person" label.

The `folio-tick` job has a 120 second deadline. Each step of a tick is a short database call and a queue call.

A migration that changes a constraint on `message`, `run` or `usage` takes brief table locks.

## Deleting threads that are not a bot's current thread

A bot has one conversation. Any other thread has no place in the product, and a command deletes it for good. It is a command and not a migration, because a deploy runs migrations by itself and a delete must not. Notes, reports, files, schedules, bots, usage rows and each bot's current conversation stay. Reports, runs and schedules that pointed at a deleted thread keep their rows and lose only that link.

`python -m app.purge_older_threads` is a dry run. It prints counts per account and changes nothing. With `--apply` it deletes in one transaction and rolls back if any other table changed. It refuses to run when a bot has no current thread or a thread has no bot. A second run deletes nothing, and it prints no message text.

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
