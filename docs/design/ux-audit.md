# Interface review

This note records what a review of the interface looked for, and how the interface answers each point. The review covered the code, the real screens at desktop and phone width in light and dark, and text contrast. [screens.md](../product/screens.md) describes how each screen works.

## What the review looked for and how the interface answers

**Dark theme.** A dark theme should not glare or vibrate. Folio's dark theme is a neutral graphite with softer text and a calmer accent. Panels sit a clear step lighter than the page, so they read as panels. Light and Dark are two designed sets of colors, not one set swapped.

**Theme control.** A person should be able to choose. Settings has Light, Dark and System. Light is the default, the choice is kept in the browser, and only System follows the device. The theme is applied before the page first paints, so it does not flash.

**The work card.** A bar that says "Working in the background" tells the person nothing. The work card shows which bot is working, who asked, the current step, up to four earlier steps and the elapsed time. The elapsed time sits outside the live region, so a screen reader is not interrupted every second.

**The first screen.** A page that asks for a sign-in before it shows the product gives a visitor little to go on. The public page shows the sign-in, then an example team of three bots with a handoff, and an example report with numbered sources.

**A team, not a list of names.** The sidebar is "Your team". Each bot has a face and a status in words, "Working" or "Ready". A handoff is a card with the faces of both bots.

**Edges.** The edges of inputs and controls need enough contrast to be seen as controls. They use their own color, separate from the faint line between panels.

**Empty conversations.** A new bot shows its face, name and job, not the same greeting for every bot.

**Consistent sizes.** Type, radius and spacing come from shared tokens in `globals.css`. A few sizes are still written out in place, and the stylesheet is a single file.

**Phone navigation.** On a phone the bots are a row of chips above the conversation. One tap switches bot, and a working bot shows "Working". The full sidebar is a menu.

**Focus and motion.** Every control has a visible keyboard focus. Motion is limited to a pulsing dot, a voice recording pulse and a turning arrow, and all three stop when the person asks for reduced motion. The composer removes the text area's own outline and relies on the focus style of the box around it.

## What the interface does not do yet

- The work card has no stop control, no progress figure and no link to the working bot.
- Handoff and scheduled runs show no live steps, because only research writes them.
- The end of a research answer is a plain sentence that the report is ready. It is not a card with the export actions.
- No screen shows all the bots' running work together.
- The signed-in app has not been tried with a screen reader.

## What comparable products do

- Agent tools list background work with its state in words, not only a dot. Claude's desktop app and the Claude Code agent view put what is running, what needs input and what is done on one screen ([Claude Code docs, agent view](https://code.claude.com/docs/en/agent-view)).
- For background work, design writers suggest a step list or a "living breadcrumb" instead of a spinner, and pause or stop controls for work that continues after the person leaves ([Smashing Magazine](https://smashingmagazine.com/2026/05/practical-interface-patterns-ai-transparency/), [Infosys](https://blogs.infosys.com/digital-experience/mobility/agentic-ui-patterns-designing-frontends-that-collaborate-with-ai-agents.html)). They all point to the same card: who, what, step, elapsed time and stop.
- Confirmation is for high-stakes actions only ([Smashing Magazine](https://smashingmagazine.com/2026/02/designing-agentic-ai-practical-ux-patterns/)).
- Material Design's dark theme starts from a dark gray rather than black and shows depth with lighter surfaces ([Material Design](https://m2.material.io/design/color/dark-theme)).
- Landing pages that work show the product beside a short promise and one clear action ([Evil Martians](https://evilmartians.com/chronicles/we-studied-100-devtool-landing-pages-here-is-what-actually-works-in-2025)).

## Where the cards come from

The conversation has a slot for richer work-in-progress and confirmation cards. Cards that code builds are plain React components. A2UI is used only for the research plan card that a model composes. See [a2ui.md](a2ui.md).
