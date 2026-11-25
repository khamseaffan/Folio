# Design discovery

The design work for a full UI and UX redesign of Folio. It contains no product code.

| File | What it is |
|------|------------|
| [ux-audit.md](ux-audit.md) | Findings by screen, ranked, with measured colour contrast and a short survey of how comparable products handle the same problems. |
| [directions.html](directions.html) | A self-contained gallery of three visual directions: Press (calm, editorial), Bench (dense workspace with an activity rail) and Team (friendly, rounded, bots with faces). Each shows the landing page, the signed-in app with a bot conversation and a work card, and the settings and profile panel, on desktop and phone, in light and dark. It ends with a comparison and one pick. |
| [a2ui.md](a2ui.md) | What the A2UI protocol is, how mature it is, its security model, and whether Folio should adopt it. |

To view the gallery, open `directions.html` in a browser. It needs no build step. Fonts load from Google Fonts and fall back to system fonts when offline. Use the bar at the top to switch direction, theme, screen and device. The contrast tables are computed from the same tokens the preview uses, and a line under the preview reports a measured check of every text run it shows.
