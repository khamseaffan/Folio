# A2UI in Folio

A2UI is an open protocol in which an agent describes a user interface as data, and the app draws it with its own components. Folio uses its message format for one card, the research plan card, and draws it with its own React component.

This note explains how the card works, why Folio draws it itself, and how the card is kept safe.

## The research plan card

Before research starts, the agent shows its plan and the questions it needs answered as a card. The person picks the depth, ticks the focus areas, edits or drops a sub-question, adds a note, picks the report length and presses Confirm. Code turns the answer into a normal message from the person, and the run starts with that plan. [research.md](../product/research.md) describes the flow.

- **The format.** The card is an A2UI v1.0 `createSurface` message: a flat list of components, a data model, bindings such as `{"@path": "/name"}`, and one Button with a named action. Folio uses a small part of the format and its own catalog id.
- **The components.** The card may use eight: Text, Column, Row, Divider, CheckBox, TextField, ChoicePicker and Button.
- **The renderer.** `frontend/app/a2ui/plan-card.tsx` draws the card. Folio does not use the `@a2ui/react` library.
- **What is not used.** Streaming updates, functions, lists, images, media, links, modals, tabs, cards in scheduled and handoff runs, and any action other than "submit answers".

## Who writes which card

A2UI is used only where a model composes a layout that code cannot know in advance.

| Card | Who writes it | Format |
| --- | --- | --- |
| Research plan and questions | A model, because the questions vary by task | A2UI card |
| Work card for a background run | Code, from the activity lines. A model must not write progress. | Typed React component |
| Confirmation of a send on a website | Code. A model-written card would let a model decide what the person is shown before they agree. | Typed React component. It does not exist yet. See [confirmations.md](../product/confirmations.md). |
| Handoff cards | Code, from the message record | Typed React component |

## How the card is kept safe

- **The model never ships raw UI.** The model returns components and a data model. Code wraps them, checks them and stores the result. The backend check (`backend/app/plan_card.py`) runs before a card is stored and again before an answer is accepted. The frontend check (`frontend/lib/a2ui/card.ts`) runs before the card is drawn. Both read the same fixtures in `frontend/lib/a2ui/fixtures/`, so they agree.
- **An allow list.** The whole card is rejected for any of these: a component outside the catalog, a property a component does not list, a function binding, an action other than `submit_answers`, a missing or twice-placed child, a component that is never placed, a loop, more than one Button, a data key nothing binds, or a value that is not one of the card's options. Limits on size and depth also reject it.
- **No links, images or markup.** Text with a URL scheme (such as `http:`, `javascript:` or `data:`), a `//host` address, an HTML tag or a control character rejects the card. React draws every string as plain text.
- **A fallback.** One repair attempt goes back to the model with the reason. If the card still fails, nothing is stored and the chat model writes the plan as text. A card that fails the frontend check shows its stored plain text. The card never blocks research.
- **Plain text for everyone.** The stored body of a card is the same card turned into text by code (`render_fallback`). A reader that cannot show the card, and the model on later turns, get the same information. The person's answer is the card's lines with the confirmed values (`render_answer`).
- **One answer.** A card is answered once, by one conditional update. A card becomes stale when the person writes in the chat after it or a newer card appears. A second submit on an answered or stale card is refused. Another account's card is not found.

The protocol itself does not decide whether text a model wrote is true or safe. A card that says "Money in these fields: no" is only as trustworthy as whoever wrote that line. That is why a model never writes the facts of a confirmation card.

## Why Folio draws the card itself

The library renderer costs more than the card needs.

- It adds a large amount of JavaScript to the page. Folio's own renderer is one small piece of code that loads only when a conversation holds a card.
- It silently drops a component outside the catalog and a child that nothing defines, and leaves a card with a part missing. Folio needs its own check first either way.
- Its packages are version 0.x with many breaking changes, bring in extra dependencies and add a second styling system next to `globals.css`.
- Its Text is a plain `div` with no heading, and a pressed Button stays enabled and announces nothing. Each of these would need a wrapper.

The cost of this choice is that Folio does not get the library's other catalogs or future components, and writes each component the card needs. The message format stays A2UI v1.0, so a later move to the library would change the renderer and not the backend.

## Accessibility of the card

- The card uses native controls: a checkbox, a radio group in a `fieldset` with a `legend`, a text area with a label and a submit button. The tab order follows the card.
- The title is a heading and the card is a labelled region. Enter in a text area ends the edit and does not confirm. A line break in a pasted value becomes a space.
- A status line announces "Plan confirmed" after Confirm, "Answered" once the card is answered and "That did not go through" if the send is refused. Focus moves to that line when Confirm is pressed, because the button disables.
- An answered card shows the confirmed values read only, with an "Answered" tag. A stale card shows its plain text with a "Replaced by your reply" tag.
- The person can always ignore the card and answer in the chat, which makes the card stale.

## What A2UI is

- A2UI ("Agent-to-User Interface") is an open source framework for generative UI. It has a protocol, renderers and agent SDKs, and it expresses UI as data, not code. The project is [a2ui-project/a2ui](https://github.com/a2ui-project/a2ui), under the Apache 2.0 license, and the spec is at [a2ui.org](https://a2ui.org/specification/v1.0-a2ui/).
- The agent sends JSON messages, such as `createSurface` and `updateComponents`. The app answers with an `action` when a Button is pressed.
- A surface is a flat list of components with ids. A component with the id `root` is required. Components refer to children by id, so a model can send the tree in any order.
- Values are literals or bindings into a data model. A list can repeat a template, and `updateDataModel` changes one value without resending the tree.
- The basic catalog has 18 components, and an app can define its own catalog and use only part of it.
- The packages are still version 0.x and release breaking changes often, so a pinned version needs regular upgrades.

## How it differs from the alternatives

| Approach | What it is | How the UI is described | Who draws it |
| --- | --- | --- | --- |
| A2UI | Protocol, renderers, SDKs | Components from a catalog, bound to a data model | The app's own components |
| MCP Apps | An MCP extension | An HTML page served as a `ui://` resource | The host, in a sandboxed iframe |
| AG-UI | An event protocol between an agent and an app | Not described: it carries events, and A2UI or MCP Apps travel over it | The app |
| CopilotKit | A React framework built on AG-UI | A component per tool, A2UI, or MCP Apps | Its React components or an iframe |
| Vercel AI SDK UI | Chat with streamed tool calls | A tool result maps to a component the developer wrote | The developer's components |

A2UI and MCP Apps are formats for the UI. AG-UI is a transport. CopilotKit and the AI SDK are frameworks. Folio has the framework role in its own code, so the real choice is between a data format with a renderer (A2UI), a sandboxed page (MCP Apps) and typed components chosen by code (the AI SDK pattern, which Folio can write itself).

## Safety rules in the protocol

- The agent can place only components from the catalog the app registers. A smaller catalog means a smaller attack surface.
- The spec requires media URLs to be `http:`, `https:`, `data:` or relative, rejects `//` paths, and requires links to open only http and https addresses after a user gesture.
- `Text` is Markdown drawn by a renderer the app supplies. The React library's own notes tell the developer to treat the agent as untrusted and to add input sanitizing and a content security policy.

## Transport

The spec lists AG-UI, A2A, MCP, server-sent events, WebSockets and plain REST. Folio's single-origin `/api/*` proxy already carries JSON, so the card travels as ordinary JSON in the existing messages. The answer returns as a normal `POST`. Nothing needs a second origin or a WebSocket.

## Can a model produce the card

A model can produce a card that is valid most of the time, but not always, and nothing guarantees a correct tree. A safe design needs three things whatever the model: a check before storing and before drawing, a plain-text fallback, and one repair attempt in which the error goes back to the model. Folio does all three. The repair costs one more standard-tier call. It does not constrain the output with a schema.
