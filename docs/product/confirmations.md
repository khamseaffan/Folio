# Confirming a send

This file states the rule for sending data on a website. Folio has no tool that sends on a website yet, so no run can do it today.

A send on a website is the only action that sends data out. Reading a public page, reading a file, writing a file inside the account and reading a Drive copy need no confirmation.

## The rule

A send runs only after the person confirms a card for that send. The agent never confirms a send, and a message from another bot never counts as the person's confirmation.

The card shows:

- the site,
- the field names and values,
- whether money or personal data is in the fields.

The model decides whether money or personal data is involved. Code does not read the field text to decide that.

## What a confirmation covers

- A confirmation belongs to one account and one card. A different site, field, value or amount needs a new card.
- The card stays in the conversation and expires 24 hours after it appears. An expired card cannot be confirmed.
- A confirmation is used up when its send runs. An unused confirmation never authorizes a later send.
- The person's words are saved with the confirmation as the reason they agreed. Those words do not authorize anything.

The model may propose a send. Code sends only when an unused confirmation for this account matches the site and the fields on the card. A missing, used, expired or mismatched confirmation, or one from another account, sends nothing.

## Physical harm

If a task could cause physical harm, the model stops and asks. Code has no separate check for that. No tool moves money or touches the physical world except through a send on a website.
