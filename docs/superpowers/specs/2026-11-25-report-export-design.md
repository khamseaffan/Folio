# Report export design

## Intent

A report is written by the research feature and listed on the Reports screen. Today it leaves the app only as a Markdown file. The person can also keep it as a PDF or a Word file, and can save either to their own Google Drive with one click.

## Goals

- Four new actions on each report next to the Markdown download: Download PDF, Download DOCX, Save DOCX to Google Drive, Save PDF to Google Drive.
- All formats are built from the same data as the Markdown download: the title, the question, the body with headings, lists and links, the stop note, and the numbered source list.
- A Drive save puts the file in a folder called "Folio" in My Drive. The folder is created when missing and reused when present. The DOCX is converted on upload and opens as an editable Google Doc. The PDF stays a PDF.
- Only the person's click starts a Drive save.

## Non-goals

- Choosing another folder, renaming the folder, or saving into a shared drive. The folder name lives in one constant (`REPORT_FOLDER` in `backend/app/google_drive.py`) so a later choice has one place to change.
- Exporting a Markdown file to Drive, exporting several reports at once, or syncing edits back.
- Letting a schedule or a bot write a report to Drive.
- Page headers, a table of contents, images or tables inside the PDF and DOCX. The report body is headings, paragraphs, lists and links.

## Anti-goals

- No operation, tool, prompt or schedule may write to Drive. The route is a plain HTTP route behind the signed-in session, and no entry in `OPERATIONS` calls it. A test walks the operations list to keep that true.
- No new Google scope and no new consent screen for people who already connected Drive.
- No second source of truth for the report text. A format that drifts from the Markdown download is a bug.

## Constraints

- Python runs only through uv. The PDF library `fpdf2` is already a dependency and stays the PDF writer.
- Generation must not block the event loop. The routes are plain `def` routes, which FastAPI runs on its thread pool, and the Drive save runs through `run_in_threadpool` like the import does.
- Unicode text must not crash and must not show boxes where the font can draw the letter.

## What Google's documentation says

Read on 2026-11-25 from developers.google.com (the api-specific-auth, manage-uploads, folder, create-file and search-files guides).

- `drive.file` is listed under non-sensitive scopes and described as recommended for most apps. It allows creating new Drive files. The scope stays as it is, so nobody who connected Drive must consent again, and the OAuth consent screen needs no new scope. This is consistent with what the app already requests (`SCOPE` in `google_drive.py`).
- Multipart upload is `POST https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart`, with a JSON metadata part first and the media part second. Setting the metadata `mimeType` to `application/vnd.google-apps.document` converts a Word file on import. Multipart is for files up to 5 MB. A larger file needs a resumable upload, so the app refuses with a plain message above 5 MB instead.
- A folder is a file with `mimeType` `application/vnd.google-apps.folder`. A file is placed in it with `parents`.

Not stated on those pages, so not verified, and designed around:

- That `drive.file` alone may create a folder in the top of My Drive. Google's Java sample for folders uses `drive.file`, and the scope's description says the app may create files. The first live save is the real test.
- That `files.list` under `drive.file` returns only files the app created or the person opened with it. If so, a folder the person made by hand called "Folio" is invisible, and the app creates its own "Folio" folder next to it. The design accepts that: two folders with the same name, never an error.
- Which fields `files.create` returns by default. The app asks for `id,name,webViewLink` and, when a link is missing, builds one from the id.
- Whether the Drive API must be switched on for the Cloud project. The Picker import already reads and exports files through the same Drive API v3, so it is already on. If it were not, the picker import would already fail.

A token that Google no longer accepts (revoked, expired after a long idle time, a project in testing mode where tokens last seven days) comes back from the token endpoint as `invalid_grant`. The existing code turns that into `DriveReconnect`. A 401 from a write, or a 403 whose reason is `insufficientPermissions` or `authError`, is treated the same way. The person sees: "Folio can no longer reach your Google Drive. Connect it again, then save once more." The app shows a Connect button, because the connect flow already exists in the app.

## Approaches considered

### DOCX writer

1. `python-docx` (picked). The long-standing standard library for Word files, maintained by one active author, MIT licensed, current releases support Python 3.13. Its only runtime dependencies are `lxml` and `typing_extensions`. `lxml` ships binary wheels for 3.13 on Linux and macOS, so the image build needs no compiler. Headings, numbered and bulleted lists come from its built-in template styles. Hyperlinks need a small helper that adds a relationship and a `w:hyperlink` element, about 15 lines.
2. A hand-written package with `zipfile` and XML strings. No dependency, but the document, relationships, styles and numbering parts have to be written and kept valid by us, and Word is unforgiving. More code and more risk than a library.
3. Convert Markdown to HTML and let Google convert the HTML. Works only for the Drive path, and gives no DOCX download.

Pick 1. A pure-Python library with no `lxml` does not exist at this quality.

### PDF text

1. `fpdf2` with the built-in Helvetica. Latin-1 only, so curly quotes beyond Latin-1 and every non-Latin script become question marks. `text_pdf.py` does this for task files and stays unchanged.
2. `fpdf2` with an embedded Unicode TrueType font (picked). DejaVu Sans, regular and bold, shipped in `backend/app/fonts/`. It is under a permissive free license. It covers Latin with accents, Greek, Cyrillic, Armenian, Georgian, many symbols and the typographic punctuation that models write. About 1.4 MB in the image.

What a PDF cannot render: Chinese, Japanese and Korean text, Indic scripts, Thai, and most emoji (the font has a few). Arabic and Hebrew letters are drawn but in the wrong order and unjoined. A character the font has no glyph for is written as "?" so a box never shows. The DOCX and the Markdown keep every character, because Word and Google Docs choose their own fonts.

### Where it runs

1. A normal request (picked). A long research report is a few hundred KB of text. `fpdf2` lays it out in well under a few seconds, and python-docx in less. The routes are sync routes on the thread pool, so no event loop is blocked, and the Drive upload is one folder lookup, one optional folder create and one upload, each with a 60 second timeout.
2. A queued job with polling. More moving parts (a table, a worker, a progress view) for work that finishes in seconds. Revisit only if a report grows past tens of megabytes.

### Drive save route

`POST /reports/{id}/drive` with `{"format": "docx"|"pdf"}`. It loads the report through the same ownership check as the download (another account's report is a 404), takes the access token the picker import already uses (`_drive_access`), finds or creates the folder, uploads, and returns `{"file_id", "name", "url", "folder"}`.

## Shape of the code

- `backend/app/report_export.py`: parses the body Markdown into a small list of blocks (heading, paragraph, bullet, numbered item, with inline links and bold), builds the same block list for the title, question, stop note and sources, and renders it to PDF or DOCX. The Markdown download keeps `render_download`.
- `backend/app/fonts/`: the two font files and a notice.
- `backend/app/google_drive.py`: `ensure_folder` and `create_file` on the `GoogleDrive` protocol, on `HttpDrive` and on `FakeDrive`, plus `REPORT_FOLDER`.
- `backend/app/main.py`: `GET /reports/{id}/download?format=md|pdf|docx` (no format means Markdown, as today) and `POST /reports/{id}/drive`.
- Frontend: a parser in `frontend/lib/api.ts` and a small menu on each report in `frontend/app/reports.tsx`.

## Left to the implementer

- The exact font sizes and spacing, inside the existing look of the app.
- How much of inline Markdown beyond links and bold to honor. The rule is: whatever is not understood is kept as plain text, never dropped.
- The wording of plain error lines, within the rule that they say what happened and what to do.

## Not verified without a real Google account

The live behavior of folder creation, the visibility of a hand-made folder, the conversion result, and the returned link. The owner should save one DOCX and one PDF once after deploy and open both. Nothing in Cloud Console changes as long as `drive.file` is already on the consent screen and the Drive API is enabled for the project, which the picker import already needs.
