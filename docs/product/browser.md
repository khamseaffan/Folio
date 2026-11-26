# Browser

The agent reads web pages in two ways.

## Research: a real browser

A research run uses Chrome. Chrome runs in the research service, which is the API plus a browser. Each page opens in a fresh, empty browser context, so no cookie or sign-in carries from one page to the next.

The run opens public pages only. It reads them and never sends anything. Reading a page needs no confirmation. [research.md](research.md) has the details.

The person watches the run in the work card above the message box. It shows the searches and the pages read. Page text goes to the model, and those calls count toward the usage cap in [models.md](models.md).

## Scheduled tasks: a plain request

A scheduled run has no browser. It fetches a page with a plain request through a proxy that refuses private and internal addresses. [schedules.md](schedules.md) has the details.

## Not available

- A browser task that works on a site for the person.
- Staying signed in to a site between tasks.
- Sending anything on a website. The rule for that is in [confirmations.md](confirmations.md).
- A list of sites the browser may not open, or a list that skips a confirmation. Neither is planned.
