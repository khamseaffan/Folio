# Browser

## Built

Chrome runs in the research service (`folio-research`), whose image is the API image plus Chrome. Each page opens in a new empty context, so no cookie or sign-in carries from one page to the next. A research run opens public pages only, reads them, and never sends data. A page read needs no confirmation. Detail is in `docs/product/research.md`.

The scheduled-run worker has no browser. It fetches a page with a plain request through the proxy that refuses private and metadata addresses. Detail is in `docs/product/schedules.md`.

The person watches a research run in the work card above the message box, and sees the searches and pages it read. A run has no time limit beyond the 30 minutes in `docs/product/research.md`. Page text goes to the model, and those calls count toward the token cap in `docs/product/models.md`.

## Not built

- A browser task that drives a site for the person.
- Cookies kept between tasks, encrypted with Cloud KMS.
- Signing the browser into a site, and more than one browser task per account at a time.
- A send on a website. The rule that governs it is in `docs/product/confirmations.md`.
- A list of sites the browser may not open, or a list that skips a confirmation. Neither list is planned.
