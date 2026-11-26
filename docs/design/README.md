# Design notes

Design work for the interface and for model-composed cards. The first two files are record and reference, and the code is the truth for how a screen works. How each screen works is in [screens](../product/screens.md).

| File | What it is |
|------|------------|
| [a2ui.md](a2ui.md) | How Folio uses the A2UI message format for the research plan card, why it renders the card itself, how the card is kept safe, and what the protocol does and does not do. |
| [ux-audit.md](ux-audit.md) | A dated record of the findings from 2026-11-25, with a Status section that maps each finding to fixed, partly fixed, or open. |
| [directions.html](directions.html) | A self-contained gallery of three visual directions: Press (calm, editorial), Bench (dense workspace with an activity rail) and Team (friendly, rounded, bots with faces). The product ships the Team direction. The gallery shows the landing page, the signed-in app and the settings on desktop and phone, in light and dark, and ends with a comparison. |

To view the gallery, open `directions.html` in a browser. It needs no build step. Fonts load from Google Fonts and fall back to system fonts when offline. Use the bar at the top to switch direction, theme, screen and device.
