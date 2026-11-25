# Stage 1. Account

Stage 1 delivers the account. An allowed email signs in, a session exists, and ending it is logging out. Decisions D1 to D27 and questions Q1 to Q3 are in `docs/plan/decisions.md`. The product rules are in `docs/product/access.md`.

## What the stage delivers

- **Database and clock.** The API connects to Postgres, and a ready check says up or down. While Postgres is down, every route except health answers that the system is down and repair is underway. The code has one injectable clock, and tests that depend on time use it. CI runs Postgres as a service.
- **Sign-in proof and allowlist.** One interface turns a Firebase sign-in into a verified lowercase email, or the line "This email is not an allowed account." Allowed are `khamseaffan@gmail.com` and an address exactly at `sakana.ai`. Refused are `evilsakana.ai`, `sub.sakana.ai`, `sakana.ai.evil.com`, two @ signs, and an empty address.
- **Account and email limit.** The first allowed sign-in makes the `email_limit` row (cap 10,000,000, not stopped) and the `account` (lowercase email, Firebase uid, empty display name) in one save. A later sign-in finds the same account. The database refuses an account with no `email_limit` row, and refuses deleting an `email_limit` that has an account.
- **Sessions with the two-session lock.** A sign-in locks the account row, ends sessions silent for over 24 hours, recounts the live ones, ends the oldest when two remain, and inserts the new session in the same save.
- **Session gate.** Every route except health and sign-in needs a live session. The gate loads the account, refuses an ended or silent session, and moves `last_active_at` when the person or the assistant acts. A state-changing request must come from the web app's origin.
- **Routes.** Sign-in, sign-out, list my sessions, and end one of my sessions. Another account's session id is "not found". Ending a session is logging out.
- **Display name and account deletion.** The display name is required and is 1 to 40 characters. Until it is set, chat asks for it. Deleting the account is immediate, in one save, and leaves the `email_limit` row.
- **Frontend.** The public page signs in and shows the refusal line. After sign-in the app opens with a chat area, settings, and sign-out. The person is asked for a display name. A popup shows when the API says it is down. The interface is English, and a narrow window works. A lint rule blocks any import of a database package in client code.
- **Settings.** Settings edits the name, lists sessions with an end button, and deletes the account.

## What the stage does not deliver

- The owner tool that raises a cap or stops an email. The `email_limit` row carries both, and the owner changes it in the database.

## Tests

Pytest runs against real Postgres, with a test database made and dropped per run. The frontend runs Vitest and Testing Library, typecheck, lint, and build.
