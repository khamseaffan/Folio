# Frontend

The website is a Next.js app hosted on Vercel. It is the only part the person uses. It calls the API through one origin, because the website forwards `/api/*` to the API. It never holds the database, the files or the keys.

`app/` holds the public page, the signed-in app (`folio-app.tsx`) and its panels: the bot list and bot settings, reports, files, integrations, the profile panel and settings.

To run it, see the [root README](../README.md). The coding rules for this folder are in [AGENTS.md](AGENTS.md).
