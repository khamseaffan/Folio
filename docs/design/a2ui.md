# A2UI in Folio

A2UI is an open protocol in which an agent describes a user interface as data and the client renders it with its own components. Folio uses its message format for one card, the research plan card, and renders it with its own components. Sources were read on 2026-11-25.

## What ships

- The research agent shows its plan, and the questions it needs answered, as a card made of eight allow-listed components: Text, Column, Row, Divider, CheckBox, TextField, ChoicePicker and Button. The person picks the depth, ticks the focus areas, edits or drops a sub-question, adds a note, picks the report length, and presses Confirm. The answer returns as a normal person message built by code from the card, and the run starts with that plan. The flow is in [Research](../product/research.md), the design in `docs/superpowers/specs/2026-11-25-a2ui-research-plan-design.md`.
- The wire format is A2UI v1.0: a `createSurface` message with a flat list of components, a data model, `{"@path": "/name"}` bindings and a Button with a named action. Folio uses a subset and its own catalog id (`https://folio.khamseaffan.com/a2ui/catalogs/plan-v1`).
- Folio renders the card with its own React component (`frontend/app/a2ui/plan-card.tsx`). It does not use `@a2ui/react` or `@a2ui/web_core`.
- Cards that code builds are typed React components. The work card for a background run is one. A model does not write them. The confirmation card for a send on a website is not built, and when it is, code writes it. A2UI is used only where a model composes a layout that code cannot know in advance.

What does not ship: streaming card updates (`updateDataModel`), data model functions, list templates, images, media, links, modals, tabs, cards in scheduled, handoff and heartbeat runs, and any action other than "submit answers".

## How the card is kept safe

- **The model never ships raw UI.** The model returns components and a data model. Code wraps them in the envelope, validates them, and stores the result. The backend validator (`backend/app/plan_card.py`) runs before the card is stored and again before an answer is accepted. The frontend validator (`frontend/lib/a2ui/card.ts`) runs before the card is drawn. Both read the same fixtures in `frontend/lib/a2ui/fixtures/`, so they agree.
- **Allow list and limits.** A component outside the catalog, a property outside a component's list, a function binding, an action other than `submit_answers` (or one with a context), a child that does not exist or is placed twice, a component that is not placed, a loop, more than one Button, a data key nothing binds, a value that is not one of the card's options, more than 40 components, depth over 5, 12,000 characters of JSON, 400 characters in one text, 3,000 in all and 1,500 of typed answers reject the whole card.
- **No links, images or markup.** Text with a URL scheme (`http:`, `https:`, `javascript:`, `data:`, `file:` and others), a protocol relative `//host`, an HTML tag or a control character rejects the card. React draws every string as text.
- **Fallback.** One repair attempt goes back to the model with the reason. If the card still fails, nothing is stored and the chat model is told to write the plan as text, as before. A card that fails the frontend rules, or has no card data, shows its stored plain text. The card never blocks research.
- **Plain text for everyone.** The stored body of a card is the same card rendered to text by code (`render_fallback`), so a reader that cannot show the card, and the model on later turns, get the same information. The person's answer is the card's lines with the confirmed values (`render_answer`).
- **One answer.** A card is answered once by one conditional update. A card is stale when the person writes in the chat after it or a newer card comes. An answered or stale card refuses a second submit. Another account's card is not found.

## Why Folio renders the catalog itself

The library renderer costs more than the card needs:

- Measured with `npm run build` (Next.js 16.4.5, Turbopack): the library added 570,585 bytes of JavaScript uncompressed and 147,232 bytes gzip to a route. Splitting the code moves when the bytes load, not how many there are. Folio's own renderer is one chunk of 3,412 bytes (1,463 gzip) loaded only when a thread holds a card, and the validator adds a few kilobytes to the main bundle.
- The library drops a component outside the catalog, and a child id that nothing defines, without an error, and leaves a card with a part missing. Folio needs its own check before rendering either way.
- The packages are 0.x (`@a2ui/react` 0.16.1) with breaking changes in many releases, bring Lit (which prints development warnings) and two zod majors, and add a second styling system next to `globals.css`.
- Its `Text` is a plain `div` (no heading), a pressed Button stays enabled and nothing is announced. Each of these needs a wrapper.

The cost of this choice: Folio does not get the library's other catalogs or future components, and each component the card needs is written by Folio. The message format stays A2UI v1.0, so a move to the library changes the renderer and not the backend.

## Accessibility of the card

- Native controls: a checkbox, a radio group in a `fieldset` with a `legend`, a text area with a label, and a submit button. The tab order follows the card. A radio group is one tab stop.
- The title is a heading, the card is a labelled region, and Enter in a text area ends the edit and does not confirm. A line break in a pasted value is turned into a space.
- A live region (`role="status"`) announces "Plan confirmed" after Confirm, "Answered" once the card is answered, and "That did not go through" when the send is refused. Focus moves to that line when Confirm is pressed, because the button disables. Confirm is disabled while an answer is sending.
- An answered card shows the confirmed values read only with an "Answered" tag. A stale card shows its plain text with a "Replaced by your reply" tag.
- The person can always ignore the card and answer in the chat, which makes the card stale.
- Checked: keyboard only in a fixture page (tab order, Space and Enter, the refused path, focus on the status line) at 1440 and 375 pixels wide in light and dark, with no horizontal overflow and no console messages. Not checked: a real screen reader (VoiceOver, NVDA).

## What A2UI is

- A2UI ("Agent-to-User Interface") is an open source generative UI framework: a protocol, renderers and agent SDKs. The README says it "expresses UI using data, not code" ([README](https://github.com/a2ui-project/a2ui)).
- The spec is version 1.0, status "Current", created 20 Nov 2025 and last updated 8 Jun 2026 ([spec](https://a2ui.org/specification/v1.0-a2ui/)). v0.9.1 is the previous version and v0.8 is deprecated ([llms.txt](https://a2ui.org/llms.txt)).
- Agent to renderer messages are JSON envelopes with `"version": "1.0"` and one key: `createSurface`, `updateComponents`, `updateDataModel`, `deleteSurface`, plus function calls (`callRendererFunction`, `agentFunctionResponse`). The renderer answers with `action`, `callAgentFunction`, `rendererFunctionResponse` and `error` ([spec](https://a2ui.org/specification/v1.0-a2ui/)).
- A surface is a flat list of components with ids. The component with id `root` is required. Children are referenced by id, so a model can stream the tree in any order.
- Data binding uses JSON Pointer: a value is a literal, `{"@path": "/name"}`, or a function call `{"@call": "formatString", ...}`. A list takes a template: `{"path": "/steps", "componentId": "step"}`. `updateDataModel` changes one path, which is how a timer or a progress line updates without resending the tree ([basic catalog guide](https://a2ui.org/specification/v1.0-basic-catalog-implementation-guide/)).
- The basic catalog has 18 components: Text, Image, Icon, Video, AudioPlayer, Row, Column, List, Card, Tabs, Divider, Modal, Button, TextField, CheckBox, ChoicePicker, Slider, DateTimeInput. An app can define a custom catalog and use only part of the basic one ([guide](https://a2ui.org/specification/v1.0-basic-catalog-implementation-guide/)).
- A Button carries an action. When pressed, the renderer sends the agent an `action` with a name, the surface id, the source component id, a timestamp and a context built from the data model.

## Who made it and how mature it is

- The repo is [a2ui-project/a2ui](https://github.com/a2ui-project/a2ui), licence Apache 2.0 ([LICENSE](https://github.com/a2ui-project/a2ui/blob/main/LICENSE)). About 18.6k stars, 303 open issues, 200 open pull requests and about 2,000 commits on main when read. The first commits page shows daily activity from 20 to 25 Nov 2026 ([commits](https://github.com/a2ui-project/a2ui/commits/main)).
- The pages read name no sponsoring company. The built-with page says teams "at Google and at other companies" use it, and lists Alation, ByteDance Lynx, Atlassian Jira, Gemini Notebook and Gemini Enterprise ([built with](https://a2ui.org/built-with-a2ui/)). Who founded it, and when, is not stated on those pages.
- The spec is "Current" but the packages are 0.x: `@a2ui/react` 0.16.1, a2ui-core 0.7.x, agent SDK 0.12.x, CLI 0.5.0. The release notes carry many breaking-change entries ([releases](https://github.com/a2ui-project/a2ui/releases)). The roadmap lists features as not yet available. The project moves fast, and a pinned version will need regular upgrades.
- `npx skills add a2ui-project/a2ui` installs a coding-agent skill. The repo holds one file for it, `skills/a2ui/SKILL.md`, which tells a coding agent how to build with A2UI and not to write A2UI code from memory ([SKILL.md](https://github.com/a2ui-project/a2ui/blob/main/skills/a2ui/SKILL.md)). It does not add anything to the running product.

## How it differs from the alternatives

| Approach | What it is | How the UI is described | Who renders it | Security model as documented |
| --- | --- | --- | --- | --- |
| A2UI | Protocol, renderers, agent SDKs | Data: components from a catalog, bound to a data model | The app's own components | No code runs on the client; the agent can only place catalog components ([home](https://a2ui.org/)) |
| MCP Apps (and MCP-UI) | MCP extension, "Stable (2026-01-26)" | An HTML document served as a `ui://` resource | The host, in a sandboxed iframe | Sandboxed iframe, host-set CSP, messages over postMessage ([spec](https://github.com/modelcontextprotocol/ext-apps/blob/main/specification/2026-01-26/apps.mdx)) |
| AG-UI | Event protocol between an agent backend and an app | None: it carries events, and A2UI or MCP Apps run over it | The app | Not discussed on the pages read ([AG-UI](https://docs.ag-ui.com/introduction)) |
| CopilotKit | React framework built on AG-UI | Component-as-tool, A2UI, or MCP Apps | Its React components, its A2UI renderer, or an iframe | MCP Apps widgets are sandboxed ([CopilotKit](https://docs.copilotkit.ai/generative-ui)) |
| Vercel AI SDK UI | Chat and streamed tool calls | A tool result maps to a component the developer wrote | The developer's components | Not discussed on the page read ([AI SDK](https://ai-sdk.dev/docs/ai-sdk-ui/generative-user-interfaces)) |

A2UI and MCP Apps are formats for the UI. AG-UI is a transport. CopilotKit and the AI SDK are frameworks. Folio already has the last role in its own code, so the choice is between a data format with a renderer (A2UI), a sandboxed page (MCP Apps), or typed components that code or a tool result selects (the AI SDK pattern, which Folio can write itself). Folio's docs say the AI SDK does not call the model ([models](../product/models.md)); that does not stop Folio from copying the pattern.

## What the protocol does and does not do for security

- The agent picks components only from the catalog the app registers. The app decides the catalog, so a smaller catalog is a smaller attack surface ([home](https://a2ui.org/)).
- The spec requires media URLs to be `http:`, `https:`, `data:` or relative, rejects `//` paths, and requires `openUrl` to allow only http and https, open with `noopener,noreferrer`, and follow a user gesture ([guide](https://a2ui.org/specification/v1.0-basic-catalog-implementation-guide/)).
- `Text` is Markdown, rendered by a renderer the app supplies, for example `@a2ui/markdown-it` (which uses DOMPurify). The React README tells the developer to treat the agent as untrusted and to add input sanitization and a CSP ([React README](https://github.com/a2ui-project/a2ui/tree/main/typescript/renderers/react)).
- What the protocol does not do: it does not decide whether the text a model wrote is true or safe. A card that says "Money in these fields: no" is as trustworthy as whoever wrote that line. A model must not write the facts of a confirmation card, so Folio builds that card in code.
- The library does not fail safe by itself in two cases: a component outside the catalog and a child id that nothing defines are dropped without an error and leave a card with a part missing. Folio rejects the whole card in both.

## Transport

The spec lists AG-UI as the standard binding, plus A2A, MCP, SSE with JSON-RPC, WebSockets and plain REST for request and response ([spec](https://a2ui.org/specification/v1.0-a2ui/)). It needs reliable, in-order delivery, framing and, for actions, a return channel. Folio's single-origin `/api/*` proxy already carries JSON, so the messages can travel as ordinary JSON in the existing responses, or as server-sent events on the same path. Actions return as a normal `POST` to an `/api/*` route. Nothing needs a second origin or a WebSocket. How Cloud Run's request timeout and buffering behave for a long SSE stream was not tested here.

## Can a model produce the card reliably

- A2UI's own evaluation, 54 samples with a Gemini Flash model at temperature 0, reports 98.1 percent pass at 1 for direct JSON and for the shorter "express" format, and 97.2 percent judge quality ([inference formats](https://a2ui.org/concepts/inference-formats/)). It is run by the vendor, covers one model family, and the datasets are encrypted in git, so it cannot be reproduced from the repo.
- No published results were found for Claude or GPT models emitting A2UI. Claude supports schema-constrained output, which guarantees valid JSON in most cases but not a correct tree ([structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs)). The page lists recursive schemas and `oneOf` as unsupported, and how the A2UI schema maps onto those limits was not checked.
- Folio's tiers are `openai:gpt-6.1-terra` (standard) and `openai:gpt-6-luna` (light) by default ([models](../product/models.md)). Nothing measured says whether either produces valid A2UI.
- A safe design needs three things whatever the model: validation before storage and before render, a plain-text fallback when validation fails, and a retry in which the validation error goes back to the model once. The A2UI docs describe the same self-correction loop. The retry costs a second standard-tier call per failure.

Folio does not constrain the model's output with a schema. It validates it, repairs once, and falls back to text. The model call uses the standard tier and is counted in usage like every model call. How often a standard-tier model passes the validator without a repair was not measured: no real plans were run through it. A trial on at least 100 real plan requests would show it; the pass rate to aim for is 95 percent without a repair, with a median added latency under two seconds. Until that is measured, the fallback is what keeps the flow safe.

## The cases for Folio

| Case | Who generates it | Format |
| --- | --- | --- |
| Research plan and clarifying questions | A model, because the questions vary by task | A2UI card (shipped) |
| Work card for a background run | Code, from the activity lines. A model must not write progress | Typed React (the work card, shipped) |
| Confirmation of a send on a website | Code, from the stored submit. A model-written card would let a model decide what the person is shown | Typed React, with the server rule in [confirmations](../product/confirmations.md). Not built. |
| Handoff and heartbeat cards | Code, from the message record | Typed React (shipped). A report is a page on the Reports screen. |

A2UI pays only where a model composes a layout that code cannot know, and the plan card is the one place.

## Not verified

- A real screen reader, and the signed-in app end to end (the card was drawn in a fixture page with a fake answer, and the flow was tested with scripted models).
- Real model output, its pass rate and latency.
- Minified size from a third party (Bundlephobia returned HTTP 429) and the npm page for `@a2ui/react` (HTTP 403). The sizes above are Folio's own builds.
- Versions of the Lit, Angular, Flutter, SwiftUI and Compose renderers, the date of the first release, and who founded the project.
- SSE or WebSocket behaviour through the Cloud Run proxy (the card uses the existing message stream and a plain `POST`).
