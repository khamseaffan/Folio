# Web

Next.js app on Vercel. It is the only surface the person uses. It calls the API through one origin, and the website forwards `/api/*` to the API. It never holds the database, the files, or the keys.

`app/` holds the public page, the signed-in app (`folio-app.tsx`), and the panels: the bot list and bot settings, reports, files, integrations, the profile panel, and settings. Run instructions are in the repository README.
