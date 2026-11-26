# Folio UI and UX audit

> Findings from 2026-11-25, before the redesign shipped. This is a dated record of what the screens did then. The Status section at the end says what the product does for each finding. For how the screens work now, read [screens](../product/screens.md).

This audit covers the frontend as it stands on `main`. It is evidence first: code read, real screens looked at, colour contrast measured. Findings are ranked by how much each hurts a first-time visitor and a daily user.

## How it was done

- Code read: `frontend/app/globals.css` (2,253 lines), `folio-app.tsx` (1,944), `bot-list.tsx`, `bot-settings.tsx`, `profile-panel.tsx`, `reports.tsx`, `files.tsx`, `settings.tsx`, `integrations.tsx`, and the landing view in `folio-app.tsx`.
- Screens looked at: the signed-out landing page, run locally with no backend, at 1440 and 375 px wide, in light and dark. The signed-in screens cannot run without a backend, so two real screenshots of the live app in dark mode were used: a bot conversation with a handoff line and the "Working in the background" bar, and a research report answer inside a bot conversation.
- Colour: every contrast ratio below is computed from the WCAG 2.x relative luminance formula on the hex tokens in `globals.css`.
- Not covered: tablet width was not inspected separately (the layout switches at 900 px and the 768 px landing page is the phone layout), and no screen reader or keyboard run was done on the signed-in app.

## Ranked findings

Impact reads as: first-time visitor (V), daily user (D).

| # | Finding | V | D |
|---|---------|---|---|
| 1 | The dark theme is flat, glaring and saturated | high | high |
| 2 | There is no theme control, and no light default | high | high |
| 3 | The work banner says almost nothing | low | high |
| 4 | The landing page asks for a sign-in before it shows the product | high | none |
| 5 | The bots do not read as a team | medium | high |
| 6 | Inputs and panel edges are too faint | medium | medium |
| 7 | The empty state is the same for every bot | medium | medium |
| 8 | The type and radius scales have drifted | low | medium |
| 9 | Phone navigation takes over the whole page | low | medium |
| 10 | Focus and motion are mostly sound, with two exceptions | low | low |

### 1. The dark theme is flat, glaring and saturated

The dark tokens (`globals.css` lines 21 to 36) are:

| Token | Value | Measured |
|-------|-------|----------|
| `--paper` | `#12151c` | a navy at 22 percent saturation |
| `--ink` | `#eef0f4` | 16.01 to 1 on paper, near white on near black |
| `--accent` | `#8d9bff` | 100 percent saturated, 7.19 to 1 on paper |
| `--wash` against `--paper` | `#1a1e27` on `#12151c` | 1.09 to 1 |
| `--line` against `--paper` | `#2a303c` | 1.38 to 1 |
| `--line` against `--wash` | | 1.26 to 1 |

What a person sees in the live screenshots:

- The sidebar, the thread and the composer sit at almost the same darkness, so the page reads as one slab. The selected bot in the sidebar is `--paper` on `--wash`, which is a 1.09 step, so only its hairline outline shows it.
- Body text at 16 to 1 on a near black field is the strongest glare in the screen. The long report answer is a wall of bright text.
- The periwinkle accent (`#8d9bff`) is fully saturated and vibrates against the navy. It is used for the Send button, links, the work bar and its dot, so the most saturated thing on screen is also the most frequent.
- The yellow highlighter becomes `--mark #6b5a12`, a muddy olive.

The two candidate palettes in the brief fix the glare but keep the flat slab. Their wash step is 1.10 (graphite) and 1.09 (warm charcoal), the same as today. The directions in `directions.html` keep the softer ink (12.5 to 12.7 to 1) and the calmer accents, and widen the step between page and panel to 1.13 to 1.17 with hairlines at 1.4 to 1.7. A separation of that size is not a contrast requirement, but it is what makes panels read as panels.

| Palette | ink on paper | ink-3 on paper | accent on paper | wash against paper |
|---------|--------------|----------------|-----------------|--------------------|
| Current dark | 16.01 | 6.21 | 7.19 | 1.09 |
| A, graphite (`#1b1c1f`) | 12.55 | 5.13 | 7.43 | 1.10 |
| B, warm charcoal (`#1f1d1b`) | 12.66 | 5.05 | 7.81 | 1.09 |

The light theme is sound on the main pairs (ink on paper, accent button 7.54 to 1) with one exception: `--ink-3 #6b7380` on `--wash #f4f5f7` is 4.39 to 1, under AA for body text, wherever quiet text sits on a wash.

### 2. There is no theme control, and no light default

`color-scheme: light dark` plus `@media (prefers-color-scheme: dark)` is the whole mechanism. `settings.tsx` has no appearance setting. A person whose computer is in dark mode gets the dark theme in every session with no way out, and a new account cannot start in light. Both themes are also one token swap, not two designed themes: the dark theme reuses the light layout, borders and shadows unchanged.

### 3. The work banner says almost nothing

`WorkBanner` (`folio-app.tsx` from line 456) renders a title, an elapsed time and at most one line. The title comes from a small function that returns one of a handful of fixed strings. In the live screenshots it reads "Working in the background" with "1 h 0 min", then the same words with "13 s".

- The person cannot tell what the bot is doing, who asked, or how far along it is.
- For a handoff run the title is "Working on a request from Voyager" and the one line is a shortened copy of the request. It does not say which bot is working.
- The activity feed behind it is polled and only its latest line is shown, so a long run looks frozen.
- The elapsed time sits inside `role="status"`, so a live region changes every second. This is likely to be noisy for a screen reader. It was not tested with one.
- Collapsing the banner hides even that one line.

The banner is a `--accent-wash` bar with a 3 px accent edge. It carries no step list, no progress, no stop control and no link to the bot that is working.

### 4. The landing page asks for a sign-in before it shows the product

At 1440 px the first screen is a headline, a lead, a Google button, an email form and a sample report on the right. On a phone the sample report is hidden (`.landing-sample` is `display: none` below 900 px), so the first screen is text and a form with no picture of the product.

- The page below the fold is 3,352 px tall on a phone. It is nine text cards of equal weight, then two paragraphs, with no screenshot, no diagram and no sign of a bot.
- The headline says "a team of bots" but nothing shows a bot, a handoff or a heartbeat.
- Small text is 14.1 to 14.7 px (`.fine`, `.landing-foot`, `.divider`). The headline is 33.6 px on a phone, which is fine.
- The dark landing page is the same navy slab as the app, so it looks heavier than the product warrants.
- With no backend running, the page shows a red "This could not be completed." notice above the button. That is an artifact of the local setup, but it shows the notice sits between the lead and the first action, which pushes the button down.

### 5. The bots do not read as a team

The brief for the redesign is a team of agents. The screens show a list of names.

- The sidebar lists bots as plain text with one pulsing dot for "working". There is no avatar, no role line, no status in words, no hint that a bot is on a heartbeat or asleep.
- A handoff shows as a quoted grey block, "Message from Folio", in the same weight as body text. Who sent it and who it is for are not visible at a glance.
- When a report finishes, the answer ends with a plain sentence, "Your report ... is ready. Open Reports to read or download it." It is not a card and not a link, and the PDF, DOCX and Drive actions exist only inside the Reports page.
- Five utility links (Reports, Files, Profile, Integrations, Settings) have the same weight as the bots, and they take the lower third of the sidebar.
- Bots that work for each other have no shared view of what is running now.

### 6. Inputs and panel edges are too faint

`--line` is used as the border of inputs, the composer and buttons. In light it is `#e1e4e9` on `#ffffff`, 1.27 to 1. WCAG 1.4.11 asks for 3 to 1 on the boundary of an input. In dark the boundary is 1.38 to 1. The composer relies on its focus ring (`--accent` border and a 3 px `--accent-wash` halo) to be seen as a control at all.

### 7. The empty state is the same for every bot

`.welcome` renders "Hello, {name}" and "How can I help today?" for every bot, whatever its name or job. The bot's job, its notes, its schedule and its last report are all known and none is used. A new bot, which starts empty, is the first thing a person sees after creating one.

### 8. The type and radius scales have drifted

- 23 distinct `font-size` values across the stylesheet, among them `0.92rem` ten times, `0.9rem`, `0.88rem`, `0.85rem`, `0.82rem` and `0.8rem` as separate sizes. A scale of six steps would cover the same use.
- Nine radius values: 4, 6, 8, 10 and 12 px, 99 px, 50 percent, one asymmetric bubble, and `var(--radius)` (8 px). The tokens at the top define only one.
- Two colours are hard-coded outside the tokens: `rgba(127, 127, 127, 0.1)` for the nav hover and `rgba(10, 12, 18, 0.5)` for the modal scrim. The tokens cover colour only, with no type, radius, spacing or elevation tokens.
- One 2,253-line `globals.css` mixes layout, components and state. The shared controls rule lists eleven class names in one selector.

### 9. Phone navigation takes over the whole page

Below 900 px the sidebar is a menu that replaces the page (`.desk[data-rail="open"] .main > :not(.mobilebar) { display: none }`). Switching bots means opening the menu, choosing a bot and returning. There is no visible current bot status on the conversation, and no way to see that another bot is working without opening the menu. The composer and header otherwise fit at 375 px without horizontal scroll.

### 10. Focus and motion are mostly sound

- A global `:focus-visible` rule draws a 2 px accent outline with a 2 px offset on everything. This is a good baseline. Accent on paper is 7.19 to 1 in dark and 7.54 to 1 in light, so the ring is visible.
- Row actions (rename, delete) appear on hover or keyboard focus and stay visible on touch. That is correct.
- Motion is limited to a pulsing dot (`pulse`), a voice recording pulse and a chevron turn, and all three are switched off under `prefers-reduced-motion`.
- Exceptions: the `role="status"` timer noted in finding 3, and the composer, which sets `outline: 0` on the textarea and depends on `:focus-within` styling on the container. That works while the container rule stays intact.

## Screens

**Landing.** Sound structure (one action, one proof), weak execution: finding 4. In dark it is the app's flat slab.

**Signed-in shell.** A 17 rem sidebar, a 56 px header and a 44 rem reading column. The column width and line height are good. The sidebar is the weakest part: findings 1, 5 and 9.

**Message list.** The person's message is a bordered bubble on `--wash` (1.09 to 1 on paper, so it is the hairline that draws it). The bot's reply is unframed full-width text, which is right for long answers. Handoff and heartbeat lines share one `event-line` style (a 2 px left rule, 0.92 rem text) so a handoff, a heartbeat wake and a quoted request all look alike.

**Composer.** A 12 px radius container with an attach button, a voice button and Send. Good touch targets (44 px). Edge contrast: finding 6.

**Reports.** A list and a reader, with PDF and DOCX export and Save to Drive in the reader. The actions are the right ones, but they are only reachable here, not from the answer in the conversation.

**Files, Integrations, Settings, Profile.** Four panels built from the same `settings-section` pattern: a heading, a note and a stack of rows with 44 px buttons. Consistent and plain. They are readable but undifferentiated. Settings has no appearance row (finding 2). Profile lists Knowledge, Abilities and Schedules as three headings with no summary at the top.

## Reference practice

What comparable products do, from the sources read for this effort. Product claims are from the cited pages and may have changed.

- **Agent lists and parallel work.** Claude's desktop redesign puts a sidebar of sessions beside one conversation, filtered by status and grouped by project, with active and recent work together ([Anthropic, Redesigning Claude Code on desktop](https://claude.com/blog/claude-code-desktop-redesign)). The terminal agent view puts all background sessions on one screen with what is running, what needs input and what is done ([Claude Code docs, agent view](https://code.claude.com/docs/en/agent-view)). A list that shows state in words, not only a dot, is the common pattern.
- **Background work and handoffs.** Smashing Magazine proposes a "living breadcrumb" for low-priority background work and a step-by-step checklist for high-stakes work, instead of a spinner ([Practical Interface Patterns For AI Transparency](https://smashingmagazine.com/2026/05/practical-interface-patterns-ai-transparency/)). A task board with owners and status plus an activity timeline, with chat as a secondary channel, is argued for in [Hatchworks, Agent UX patterns](https://hatchworks.com/blog/ai-agents/agent-ux-patterns/). Pause and stop for work that continues after the person leaves are recommended in [Infosys, Agentic UI patterns](https://blogs.infosys.com/digital-experience/mobility/agentic-ui-patterns-designing-frontends-that-collaborate-with-ai-agents.html). All three point to the same card: who, what, step, elapsed, stop.
- **Control and consent.** Autonomy by risk level, with confirmation for high-stakes actions only ([Smashing Magazine, Designing for agentic AI](https://smashingmagazine.com/2026/02/designing-agentic-ai-practical-ux-patterns/)).
- **Dark themes.** Material's dark theme starts from `#121212`, not black, and shows elevation with lighter surfaces, not shadows, while keeping text at AA on every elevation ([Material Design, Dark theme](https://m2.material.io/design/color/dark-theme)). Softer than pure white body text is common advice in secondary sources, for example [UX Planet, 8 tips for dark theme design](https://uxplanet.org/8-tips-for-dark-theme-design-8dfc2f8f7ab6). The single mention of halation read was in one blog post, so it is treated as plausible, not established.
- **AI landing pages.** Pages that work show the product itself beside a short promise and one clear action. Linear's dark page puts a two-line promise above the product interface; guidance pieces list four jobs above the fold: say what it is, show trust, show what using it looks like, give one next step ([Evil Martians, 100 dev tool landing pages](https://evilmartians.com/chronicles/we-studied-100-devtool-landing-pages-here-is-what-actually-works-in-2025), [Dev Community, anatomy of an AI SaaS landing page](https://dev.to/thekitbase/the-anatomy-of-a-high-converting-ai-saas-landing-page-with-real-examples-5hj6)). Folio's page does the first and last of these.
- **Not verified.** The Grok Bot interface the owner describes was not looked at directly. Empty-state patterns of specific products were not researched beyond the above.

## What the directions change

`directions.html` answers findings 1 to 9 in three ways. Each direction has a designed light and dark theme with a wider surface step, edges at 3.3 to 1 or more for inputs, a work card that shows the bot, the person who asked, the step and the elapsed time, a bot list that shows state in words, and a phone layout that keeps the current bot and activity in view. Each settings panel includes the Light, Dark, System control that Settings lacks today.

The conversation reserves a card slot for richer work-in-progress and confirmation cards. Cards that code builds (progress, confirmation) are plain React components. A2UI is used only for the research plan card that a model composes, in `docs/design/a2ui.md`.

## Status

Each finding above is mapped to the product as it is on `main`. Fixed means the code does what the finding asked. Colour figures were not measured again for this status. `globals.css` states that its text pairs are checked at 4.5 to 1 for body text and 3 to 1 for control edges.

| # | Finding | Status | What the product has |
|---|---------|--------|----------------------|
| 1 | The dark theme is flat, glaring and saturated | Fixed | A graphite dark palette: paper `#1b1c1f`, raised `#26272b`, a darker wash `#151618`, ink `#dcdde0` and a softer periwinkle accent `#9aa7f0`. The light and dark themes are two designed token sets, not one swap. |
| 2 | There is no theme control, and no light default | Fixed | Settings has an Appearance section with Light, Dark and System. Light is the default, the choice is stored in the browser, and the device setting applies only for System. A script in the page head sets the theme before the first paint. |
| 3 | The work banner says almost nothing | Partly fixed | A work card shows which bot works, who asked, the current step, up to four earlier steps that can be hidden, and the elapsed time, which is outside the live region. Open: it has no stop control, no progress figure, and no link to the bot. Handoff, heartbeat and scheduled runs show no live steps, because only research writes them. |
| 4 | The landing page asks for a sign-in before it shows the product | Fixed | The page has the sign-in and then an example team of three bots with a handoff, and an example report with numbered sources. |
| 5 | The bots do not read as a team | Partly fixed | The sidebar is "Your team", with a face and a status line for each bot ("Working", "Ready", or when it wakes). A handoff and a heartbeat wake are cards with the bots' faces. Open: the end of a research answer is still the plain sentence that the report is ready, not a card with the export actions, and no screen shows every bot's running work together. |
| 6 | Inputs and panel edges are too faint | Fixed | An `--edge` token for the edges of inputs and controls, separate from the hairline `--line` token. |
| 7 | The empty state is the same for every bot | Fixed | An empty conversation shows the bot's face, its name, its job, and whether its heartbeat is on. A bot with no job says so. |
| 8 | The type and radius scales have drifted | Partly fixed | Type, radius and spacing tokens exist and most rules use them. A few size and radius values are still written out in `globals.css`, and the file is still one stylesheet. |
| 9 | Phone navigation takes over the whole page | Fixed | A row of bot chips sits above the conversation on a phone. One tap switches bot and a working bot shows "Working". The sidebar is still a menu on a phone. |
| 10 | Focus and motion are mostly sound, with two exceptions | Partly fixed | The elapsed time is no longer inside the live region. The composer still removes the textarea outline and relies on the container's focus style. A screen reader run of the signed-in app has not been done. |
