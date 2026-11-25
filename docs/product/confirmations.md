# Submit confirmation

The send on a website is not built. No `browser_submit` tool and no confirmation table exist. This file states the rule that governs the send, and no run has code that sends today.

A send on a website is the only action that sends data. A public page read, a file read, a file write inside the account, and a Drive-copy read do not require a confirmation.

A submit runs only after the person confirms the card for that submit. The person confirms that card. The agent does not confirm a send, and a message from another bot is never the person's confirmation. The card shows the site, the field names, the field values, and whether money or personal data is in the fields. The model sets whether money or personal data is in the fields. Code does not read the field text to decide that. Code sends only when the card matches the site and the fields.

The confirmation belongs to that account and to that card. A different site, field, value, or amount needs a new card. The card stays in the thread through later messages. It expires 24 hours after it appears. An expired card cannot be confirmed and cannot send. The confirmation is consumed when that submit runs. An unused confirmation does not authorize a later submit.

The person's words are stored with the confirmation as the reason they agreed. Those words do not authorize a submit.

The model may propose the submit. Code sends only when an unused confirmation for this account matches the site and the fields on the card. A missing confirmation, a used confirmation, an expired confirmation, a confirmation from another account, or a mismatch does not send.

A task that would cause physical harm stops and asks. The model stops and asks. Code has no separate gate for that judgment. No tool moves money or touches the physical world except through a send on a website.
