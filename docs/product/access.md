# Access

Folio is invite only. Only people on the allowlist can sign in.

## Who can sign in

An account needs an email address. The address is stored in lowercase, and one email holds one account.

Folio accepts `khamseaffan@gmail.com` and any address at `sakana.ai`. Any other address is refused with "This email is not an allowed account." The first account is `khamseaffan@gmail.com`.

## How people sign in

The site opens on one public page. The person signs in there with a Google account or a magic link sent by email. Firebase Authentication handles both. A magic link works once and expires after 6 hours. Folio stores no password.

When the account is created, the person chooses a display name of 1 to 40 characters. The agent uses that name. Settings can change it.

## Sessions

A session ends after 24 hours in which the person sends nothing and the assistant does nothing. An account may have two sessions. A third sign-in ends the oldest session. The person can see their sessions and end one, and ending a session is logging out.

Ending a session does not stop a reply that is being written. The reply finishes on the server. In another browser, or after a refresh, the person sees it still being written or already finished.

## Deleting an account

Deleting an account happens at once and cannot be undone. It also removes the Firebase sign-in. [failure.md](failure.md) has the details.

## Limits belong to the email

The usage cap and the stop switch belong to the email address, not to the account. They stay with the address even after the account is deleted. Only the owner changes them, in the database. No screen raises a cap or stops an email.

No account can read another account's conversations, files or notes.
