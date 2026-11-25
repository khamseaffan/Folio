# A2UI research plan card: implementation plan

**Goal:** the research agent shows its plan and clarifying questions as an A2UI card the person edits and confirms, with a plain text fallback that keeps research moving.

**Spec:** `docs/superpowers/specs/2026-11-25-a2ui-research-plan-design.md`

**Method:** test first for every task. Each branch passes its own checks and sits on the one before it.

## Merge order and rollout (the owner follows this)

1. `stack/a2ui-1-frontend`. Ships first. The frontend knows the `plan_card` kind and renders a card when a message carries a valid one, and shows the plain body otherwise. Nothing writes the kind yet.
2. Run the migration job (`python -m app.migrate`, the job the deploy already runs before the services) before the backend that writes cards is live. If it is missed, the card write fails, the tool says no card was shown, and chat falls back to text.
3. `stack/a2ui-2-backend`. Adds the validator, the `plan_card` table, the kind in the check constraint, the answer route, and the `show_research_plan` operation. Every operation is an agent tool, so the model is offered it here, but only the prompt in branch 4 tells it when to use it.
4. `stack/a2ui-3-research`. Adds the prompt and flow, so the agent uses the card.
5. `stack/a2ui-4-docs`. Docs only.

Branch 1 must be deployed before branches 2 and 3 are deployed. The live frontend already shows an unknown kind as plain text (see the spec), so even a short gap degrades to text.

## Branch 1: `stack/a2ui-1-frontend`

- [ ] **Validator.** `frontend/lib/a2ui/card.ts`: types, `parseCard(unknown)` returning a card or a reason, `fallbackText`, `answerValid`. No imports. Fixtures in `frontend/lib/a2ui/fixtures/` (good plan card; bad: unknown component, external URL, oversized, nested too deep, script text, action outside the allow list, dangling child, unbound path, extra property). Test `frontend/lib/a2ui/card.test.ts` run by `node --test` (Node 24 strips types). Add `npm test`.
- [ ] **Parser tolerance.** `ThreadMessage` gets an optional `card`. `messageFrom` accepts `plan_card` with `card: {payload, state, values}` and keeps the plain `body` when the card is missing or invalid. Test in `frontend/lib/api.test.ts` that an old shape and an unknown kind still parse and that a bad card never nulls the page.
- [ ] **Renderer.** `frontend/app/a2ui/plan-card.tsx`, loaded with `next/dynamic`, native controls, tokens from `globals.css`, `a2ui.css` merged into `globals.css` rules for `.plan-card`. Props: card, state, values, onSubmit, busy. Heading, groups, labels, live status, focus, disabled while sending.
- [ ] **Wire into the thread.** `folio-app.tsx`: a `plan_card` message renders the card (open, answered read-only, stale as text). `api.ts` gets `streamCardAnswer`. `onSend` is split so a card answer reuses the streaming flow. Tool line for `show_research_plan`.
- [ ] **Delete the spike.** Remove `frontend/app/_a2ui-spike/`, `frontend/app/a2ui-spike/`, `@a2ui/react`, `@a2ui/web_core` and the lock entries. Record the build size.
- [ ] **Verify.** typecheck, lint, test, build. A throwaway fixture page and fake API (not committed) at 1440 and 375, light and dark, keyboard only, console read.

## Branch 2: `stack/a2ui-2-backend`

- [ ] **Validator** `backend/app/plan_card.py`: `validate(payload)`, `render_text(card, values)`, `check_values(card, values)`. Tests `backend/tests/test_plan_card.py` read the shared fixtures and add the same bad cases.
- [ ] **Storage.** `backend/migrations/plan_card.sql` and the kind in `message.sql` (idempotent), `plan_card.py` or `message.py` functions: insert card, list cards for a thread, claim card. Add to `migrate.run`. Tests: survives reload, claim once, stale after a person message, other account is not found.
- [ ] **Composer** `compose(model, question, plan, clarifying)`: standard tier call, one repair, then None. Tests with `FakeModel`: good output, malformed then repaired, malformed twice gives None, usage recorded.
- [ ] **Operation** `show_research_plan` (`chat_only`): usage cap check, compose, validate, store, result text. A failed write or None gives `shown: false`. Tests: never offered or run in a scheduled, handoff or heartbeat run; fallback result.
- [ ] **API.** `card` on the thread view message, `POST /threads/{id}/cards/{message_id}/answer`. Tests: 404 for another account, 409 for a second submit and for a stale card, bad values 400, the answer text and the person message stored, card answered.
- [ ] **History.** `plan_card` is a history kind (its body is shown to the model as the assistant's plan text).

## Branch 3: `stack/a2ui-3-research`

- [ ] **Plan handling.** In `_start_research`, when the latest person message is the answer of a card, use the card's confirmed text as the plan. Test: the run row's plan equals the confirmed text although the model passed another.
- [ ] **Prompt.** `turn.RESEARCH` tells the model to call `show_research_plan`, wait, and fall back to text when told. Test that the chat prompt names the tool and a scheduled run's prompt does not.
- [ ] **Flow test.** A scripted `FakeModel` chat turn that calls the tool, the card appears, the answer route starts a turn, the model calls `start_research`, the run has the confirmed plan.

## Branch 4: `stack/a2ui-4-docs`

- [ ] Update `docs/design/a2ui.md` (present tense, what ships and what does not), `docs/product/research.md`, `docs/product/conversations.md`, `docs/architecture.md`, `README.md` status table and the hand-in report only where untrue. Check no em dashes and no attribution.
