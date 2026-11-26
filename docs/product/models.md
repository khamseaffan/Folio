# Models and usage

Folio holds the provider keys. A person never brings, stores or replaces a key. The live tiers are OpenAI. The catalog also has Anthropic and xAI.

## Tiers

Folio does not use one model for everything. It uses three tiers, and a small job does not need the most expensive model.

| Tier | Used for |
| --- | --- |
| Strong | Planning research when no plan was given, and writing the report. A scheduled run always plans on this tier. |
| Standard | Chat, scheduled runs, handoffs, and the searching and deciding inside research |
| Light | Summarizing each page a research run opens |

Each tier is one model from a catalog. The catalog holds OpenAI models, two Anthropic models and two xAI models. The most expensive Anthropic model is left out on purpose, and an xAI model is never a default. Each catalog entry records its provider, its context window and its price per token.

The owner chooses which model each tier uses, as configuration. [infra/README.md](../../infra/README.md) says how, and lists the defaults. A model that is not in the catalog stops the service at start with a plain error, so the previous version keeps serving.

The person sees which model runs on each step of the work card during research. The person cannot choose the model. No screen or route changes it.

If a provider has no key, a development run uses fake models. In production every model call fails with an error that names the missing key, so a canned reply never passes for a real answer. If a model cannot be opened for a chat message, the person sees that Folio is down. The error is logged without any key.

The model is called through LangChain. LangGraph runs the loop in the API and the worker. The website never calls a model. The tools and memory stay the same when a tier moves to another model.

## Usage records

Every model call writes a usage record with:

- the account email and the time,
- the provider and the model of that call,
- the input, output and total tokens,
- the expected cost, from the catalog price of that model.

If the provider returns no usage, the record says the usage is missing, and it adds nothing to the cap. A stopped reply is the one exception. The provider sends no counts for it, so Folio counts the text itself and marks the record as estimated. An estimated record counts toward the cap.

A research run writes one record for each model call and one for each web search. A search record has no tokens, so it does not count toward the cap. A record is written when its call ends, so a run that crashes keeps its usage.

The person sees their token totals in Settings, and the file storage used ([files.md](files.md)). The expected cost is never shown to them. The owner can split an email's usage by provider and model with a query on the `usage` table.

## The usage cap

The cap and the stop belong to the email.

- The default cap is 10 million total tokens. It never resets.
- Usage is the sum of recorded tokens for the email, including records kept after an account was deleted.
- The owner raises the cap or sets the stop in the database. A new account for the same email keeps both.
- Every bot of an account counts toward the same cap.

When an account reaches the cap, it sees "You have reached the allowed usage limit." with no figures. When the owner has stopped an email, the account sees "A system admin has stopped your account. Contact khamseaffan@gmail.com."

Either way, the current call is aborted and its partial reply is kept. Queued runs do not start. The account cannot start a chat turn, a research run or a scheduled run.

An account may run several things at once while it is under its cap and its file limit.
