# Report export plan

Each task is test first: a failing test, then the code, then the checks.

1. Filename: `download_filename(name, extension)`; existing `.md` behavior unchanged.
2. Block parser: headings, paragraphs, bullets, numbered items, links, bold, unicode kept.
3. DOCX render: headings, lists, hyperlinks, sources, unicode; read back with python-docx in tests.
4. PDF render with the embedded font: text extractable with pypdf, accents and curly quotes present, unsupported scripts become "?", no crash on a long report.
5. Download route `?format=`: content type, `Content-Disposition`, 404 for another account, 400 for an unknown format.
6. Drive client: `ensure_folder`, `create_file` on the fake and the HTTP client (HTTP tested through a mock transport).
7. Save route: creates the Folio folder once and reuses it, refuses when not connected, reconnect message on a revoked token, size refusal over 5 MB, 404 for another account.
8. Operations test: no operation reaches the Drive write.
9. Frontend API client and the report actions.
10. Docs.
