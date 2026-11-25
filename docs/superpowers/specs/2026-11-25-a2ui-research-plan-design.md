# A2UI research plan card: design

## Intent

Research starts with the agent making sure it understands the question and drafting a short plan. Today the plan is a block of chat text and the person confirms by typing. The owner wants the agent to ask its clarifying questions and show the plan as a real card the person edits and confirms: pick the depth, tick the focus areas, edit or remove a sub-question, add one, pick the report length, press Confirm. The run then starts from the plan the person confirmed.

A2UI is the format for that card because the layout varies with the task (a variable number of sub-questions and questions), so a model composes it from a small catalog. Cards that code can build (progress, confirmation of a send) stay typed React and are out of scope.

## Goals

- One use case: the research plan card, made of clarifying questions and the plan.
- The model never ships raw UI. Code validates every card against an allow-listed catalog and size limits before it is stored, and the frontend validates again before it renders.
- A card is a message of its own kind, stored with its payload, so it survives a reload. After the person confirms, the history shows it as answered. An answered or stale card cannot be submitted twice.
- Confirm sends a normal person message built by code from the card's values, plus the structured values stored on the card, so the run starts with the confirmed plan.
- Any failure (model error, malformed output after one repair, validation failure, storage failure, frontend validation failure) falls back to the plain text plan exactly as it works today. A card never blocks research.
- The card is keyboard operable, labelled, announces the result of the submit, and the plain text carries the same information.

## Non-goals

- Cards for progress, confirmations, reports or handoffs. Code builds those as typed React.
- Streaming card updates (`updateDataModel`), data model functions, list templates, modals, tabs, images, media, links.
- Cards in scheduled, heartbeat and handoff runs. They cannot wait for an answer, so they never ask and keep planning themselves as today.
- Changing how a run is limited. Depth and report length are written into the plan as instructions to the run. The ceilings (20 sources, 25 searches, 60 steps, 30 minutes) stay in code.

## Anti-goals (a failure even if it works)

- A card that blocks or delays research when something is wrong.
- A model choosing what a person is shown beyond the plan itself, or any action other than "submit answers".
- Text from a card (which can carry text from web pages the model read) being rendered as markup, or opening a link, an image or a script.
- A person who uses a screen reader being worse off than today.
- A second submit starting a second run.

## Constraints

- The live frontend must ship before the backend writes the new kind. Rollout order is in the plan.
- Tokens: the card uses the existing Team design tokens, light and dark.
- The usage cap and the limits apply to the card model call like to every model call. The call uses the standard tier.
- No new dependency unless justified. No em dashes, no AI attribution, never read `.env`, nothing touches production, Python only through `uv`.

## What the code showed before design

- The live frontend does not reject an unknown message kind. `messageFrom` in `frontend/lib/api.ts` accepts any `kind` string and ignores extra fields, and `folio-app.tsx` renders an assistant message of an unknown kind as a plain reply with its `body`. So a card message whose `body` is the plain text plan already degrades to text in the live frontend. The frontend branch still goes first, because it makes the kind explicit and adds the card, and the parser must never reject a whole thread because of one bad card (a rejected message makes `threadPageFrom` return null for the page).
- The database has a check constraint on `message.kind`. A new kind needs the migration job (`migrate.run`) before the backend writes it. The backend treats a failed write as "no card" and falls back to text, so a missed migration cannot break chat.
- Every scheduled, handoff, heartbeat and research-worker call goes through `operations.call(..., in_run=True)`, and an operation marked `chat_only` is refused there and not offered to the model. The card tool is `chat_only`.

## Approaches

### Renderer: A2UI library or our own components

1. **`@a2ui/react` and `@a2ui/web_core`, code split.** Keeps the reference renderer. The spike measured the renderer at 570,585 bytes uncompressed and 147,232 bytes gzip. Splitting moves when the bytes load, not how many there are, and a card appears in one of the most used flows. The library drops an unknown component and a dangling child without an error, so we validate first anyway. Packages are 0.x with many breaking releases, Lit prints dev warnings, there are two zod majors, a second styling system sits beside `globals.css`, and `Text` is a plain `div` (no heading), a pressed Button stays enabled, and nothing is announced. Each gap needs a wrapper.
2. **Our own renderer for a catalog of eight components, with the A2UI v1.0 message format kept** (a surface with a flat component list, a data model, a named action). Small (a few KB), styled with the tokens in `globals.css`, accessible by construction, one place to validate and render, no dependency churn. We lose drop-in compatibility with other A2UI catalogs and any future component must be written by us.
3. A private JSON format. Rejected: it gives up the standard for no gain.

**Pick: 2.** The catalog is eight components and the library gives no safety we do not already need to write. The wire format stays A2UI v1.0 (`createSurface` with `components` and `dataModel`, `{"@path": "/pointer"}` bindings, a Button with `action.event.name`), so a later move to the library changes the renderer and not the backend. The build output is measured in the frontend branch and written into `docs/design/a2ui.md`. `@a2ui/react` and `@a2ui/web_core` are removed.

### Where the card comes from

1. **The chat model writes the card JSON inside its tool call.** One call, but the chat model (standard tier) mixes planning with UI syntax, and a malformed card costs a whole turn.
2. **A tool `show_research_plan` takes the plain plan (question, plan text, clarifying questions) and code makes a second standard-tier call that composes the card.** The chat model keeps doing what it does today (write the plan as text). The second call has one job and a validator behind it, with one repair attempt. The stored `body` is the plain text built by code from the card.
3. Code builds the card from fixed fields with no model. Safest, but the card could not follow the task, which is the reason for A2UI.

**Pick: 2.** One extra standard-tier call per plan, counted in usage.

### Where the plain text comes from

Code renders the same card to text (`render_text`): static text lines, then each input as a line with its value. The stored `body` of the card message is that text with the initial values, and the person's reply on Confirm is the same function applied to the submitted values. So the fallback, the history for the model, and the answer all carry what the card shows, with no second source of truth.

### How the confirmed values reach the run

The person's reply is a normal person message and the model passes it to `start_research` as the plan. Because a model can paraphrase, code also guarantees the values: when the latest person message of the thread is the answer of a card, `start_research` takes the plan from the card's confirmed text, not from the model's argument. If the person writes anything after answering, the model's plan is used as today.

## Design

### Catalog (the allow list)

`Text` (`text`, `variant`: `body`, `heading`, `caption`), `Column` and `Row` (`children`: ids), `Divider`, `CheckBox` (`label`, `value`), `ChoicePicker` (`label`, `options`, `value`, `variant`: `mutuallyExclusive` or `multipleSelection`), `TextField` (`label`, `value`), `Button` (`child`, `action`). Values are bound with `{"@path": "/name"}`. A property outside this list rejects the card.

### Card shape and limits

The model returns `{"components": [...], "dataModel": {...}}`. Code wraps it in the A2UI envelope with a fixed surface id and catalog id. Both validators enforce the same limits: at most 40 components, depth 5, 12 KB of JSON, 400 characters per text, 3,000 characters of text in all, 1,500 characters of typed answers, 8 options per picker, ids matching `^[A-Za-z][A-Za-z0-9_]{0,31}$`, binding paths `^/[A-Za-z][A-Za-z0-9_]{0,31}$`, a `root` component, no dangling or shared child id, no unreachable component, exactly one Button and its action is `{"event": {"name": "submit_answers"}}` with no context, at least one input, every bound path present in the data model with the right type (boolean, string, or list of option values) and no data model key that nothing binds. Any text containing `http:` or `https:` addresses, `javascript:`, `data:`, `file:` schemes, `//host` paths, an HTML tag, or a control character rejects the card. Text is rendered as text.

A shared set of good and bad fixtures in `frontend/lib/a2ui/fixtures/` is read by the frontend test and the backend test, so the two validators agree.

### Storage and API

`message.kind` allows `plan_card`. A table `plan_card` (message id, account id, payload, status `open` or `answered`, answered values, answered at) holds the card, so the positional `MessageRow` does not change. The thread view adds `card: {payload, state, values}` to a `plan_card` message only. `state` is `open`, `answered`, or `stale` (a person message or a newer card came after it). The `body` is the plain text.

`POST /threads/{id}/cards/{message_id}/answer` with `{"values": {...}}` checks the values against the stored card (only bound paths, right types, options from the card), claims the card with one conditional update (`status = 'open'` and nothing newer), then runs a normal turn with the text from `render_text`. The response is the same stream as a message. A card of another account, or an unknown id, is 404. A second submit, a stale card or an answered one is 409.

### Agent flow

Chat prompt: after the question is understood and when the research needs a plan, call `show_research_plan` with the question, the plan and up to four clarifying questions, say one short line, and wait. If the result says no card was shown, write the plan as text and ask as today. After the person's answer (a card answer or a typed reply), call `start_research` as today.

### Frontend

A lazily loaded `PlanCard` renders the validated surface with `globals.css` tokens: a team card with the bot avatar, controls built on native elements (checkbox, radio group, text input, button), a heading as a real heading, `role="group"` with labels, `aria-live="polite"` status that says "Plan confirmed, starting the research" after submit, focus moves to the status line, the Confirm button disabled while sending. An answered card shows the values read-only with an "Answered" tag. A stale card shows the plain text plan with a "Replaced by your reply" tag. Any validation failure renders `body` as a plain reply.

## What is left to the implementer

- Exact wording of the card composer prompt and the chat prompt, tuned against the fixtures.
- CSS details inside the token system.
- The model call seam used by tests.
- Whether the answered card shows all values or only the changed ones (default: all, read-only).

## Not verifiable here

A real screen reader, the signed-in app, and real model output (no 100-plan trial, so the 95 percent pass rate in `docs/design/a2ui.md` is not measured). The fixtures and a fake model prove the code paths, not the rate.
