# A2UI and Folio

Recommendation in one line: build Folio's cards as plain React components now, and keep the door open to A2UI later. Do not adopt A2UI for the redesign.

## What A2UI is

A2UI is an open-source "generative UI" framework from Google. An agent describes a screen as data, and the application draws it with its own native components. The README says it expresses UI using data, not code. The site lists renderers for React, Lit, Angular, Flutter, SwiftUI and Jetpack Compose, with community ones for Svelte, Vue and others ([a2ui.org](https://a2ui.org/), [google/A2UI](https://github.com/google/A2UI)).

How it works, from the specification:

- The agent sends a stream of JSON messages, one per line. Four of them build the screen: `createSurface`, `updateComponents`, `updateDataModel` and `deleteSurface`. A surface has an id and names the catalog it uses. Components are a flat list that refers to each other by id. Values are bound to a data model with JSON pointers, and inputs edit local state until an `action` message goes back to the agent ([specification v1.0](https://a2ui.org/specification/v1.0-a2ui/)).
- A catalog is a JSON Schema contract between agent and renderer: the components, functions and instructions the agent may use. The agent can only name types and properties the renderer can build, never raw HTML, CSS or scripts. The basic catalog has 18 components and 14 functions, and an app can use it, restyle it, extend it or replace it ([catalogs](https://a2ui.org/concepts/catalogs/)).
- It carries over A2A, AG-UI, MCP or plain WebSockets. A2A and AG-UI have their own bindings, and an MCP Apps bridge exists in both directions ([overview](https://a2ui.org/concepts/overview/), [roadmap](https://a2ui.org/roadmap/)).
- License: Apache 2.0.

## Maturity

- The specification page marks version 1.0 as "Current", last updated 8 June 2026. The roadmap lists v1.0 as current, v0.9.1 and v0.9 as previous, v0.8 as deprecated, and says plans can change ([roadmap](https://a2ui.org/roadmap/)).
- The packages are not at 1.0. The releases page shows `a2ui-core` 0.7.1, `a2ui-agent-sdk` 0.12.1, the CLI 0.5.0 and a Swift package 0.12.0 ([releases](https://github.com/a2ui-project/a2ui/releases)). The repository shows about 18.6k stars and 303 open issues, and `google/A2UI` serves the content of `a2ui-project/a2ui`.
- Sources disagree on the React renderer. The SDKs page lists `@a2ui/react` for v0.8, v0.9.1 and v1.0 ([SDKs](https://a2ui.org/concepts/sdks/)), and a Google post says the official React renderer landed with v0.9. A separate search result says the renderers page still lists React as in progress, which looks stale. Treat React as available but young.
- Not verified here: no A2UI package was installed or run, the AG-UI, MCP Apps and A2A pages were not read, and the security statements below come from the specification and overview pages, since the docs have no dedicated security page.

## Security model

The model is the main reason A2UI is interesting for an app like Folio:

- The agent sends data, not code. Functions are referred to by name, and a renderer rejects unregistered or invalid calls with `INVALID_FUNCTION_CALL`.
- Components are limited to the catalog the app registered. A reference to a catalog outside the allowed set is invalid, and a renderer must not fetch it from the network.
- Functions declare who may call them (`rendererOnly`, `agentOnly`, `rendererOrAgent`), and some, such as opening a URL, require a user gesture.
- With `sendDataModel`, form data goes only to the agent that created the surface.

This closes the largest risk of generated UI, which is the model writing markup or scripts. It does not remove the need to treat the model's output as untrusted: the content inside a component (a title, a link, a label) is still text a model produced, and a plain React app has the same duty.

## Folio's cases

| Case | Shape | Who writes it | Needs generative layout? |
|------|-------|---------------|--------------------------|
| Progress card for a bot run: who is working, who asked, the step, elapsed time, stop | Fixed | Backend, from the activity feed | No |
| Confirmation card: approve or decline a sensitive step | Fixed, small | Backend, when a tool needs consent | No |
| Report card: title, source count, PDF, DOCX, Save to Drive | Fixed | Backend, when a report finishes | No |
| Handoff line and card: from bot, to bot, request, result | Fixed | Backend, when a bot sends a message | No |
| A bot builds an ad hoc form or dashboard in the chat | Open-ended | The model | Yes, and Folio does not do this |

All four cases Folio has today are fixed shapes written by Folio's own backend. The model never chooses the layout, only the words in it. That is the case plain components handle well, with the type safety and tests the app already has. A2UI earns its cost when the agent decides what to draw, when several independent agents render into one app, or when one agent must serve several front ends (web, iOS, Android). Folio has one web front end and one author of cards.

## Costs of adopting it now

- Packages are pre-1.0 and the renderer story is uneven across the docs.
- A flat adjacency list with JSON pointers is more machinery than a typed `ProgressCard` with five props.
- A catalog of Folio's own components has to be written anyway: the four cards above, styled to the chosen direction. A2UI adds a layer on top of that work and does not replace it.
- The redesign is already large. Adding a new protocol to it spreads the risk across two efforts.

## Recommendation and smallest-first path

1. **Now, in the redesign.** Write the cards as plain React components with typed props: `WorkCard`, `ConfirmCard`, `ReportCard`, `HandoffLine`. The backend sends small typed JSON events, for example `{ "kind": "work", "bot": "Scout", "askedBy": "Voyager", "step": "Reading 9 of 14", "since": "..." }`, and the frontend maps each kind to its component. Validate them with a schema (zod is enough) and ignore unknown kinds. This already gives the data-not-code property A2UI is chosen for.
2. **Shape the event like A2UI without adopting it.** Keep each event self-contained, keyed by an id so a later event updates the same card, and keep display data separate from actions. If A2UI is adopted later, mapping these events onto surfaces and components is mechanical.
3. **Try it behind a flag, only if a real need appears.** The need would be a bot that composes its own layout, or a second client. Install `@a2ui/react`, register a catalog containing only the four Folio components, and render one surface from one bot. Keep the plain path as the fallback. Judge it on bundle size, streaming behaviour, and whether the package has reached 1.0 by then.
4. **Do not** expose the full basic catalog to the model in production, and do not accept catalogs, components or URLs the app did not register.

The decision to revisit: whether Folio will ever let a bot design its own screen. If the answer stays no, A2UI is not needed.
