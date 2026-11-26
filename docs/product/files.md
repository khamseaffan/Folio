# Files

A person can upload a PDF, plain text, Markdown, CSV, XLSX, JPEG, PNG, WebP, or HEIC file. One upload is at most 50 MB.

Plain text is read as text, a spreadsheet as cells, a PDF as a document, and an image as the image. The model receives the opened file. A file that fits in the call is sent whole. A file that does not fit is read in successive parts in that same run. Folio keeps no embedding index.

The assistant writes a task file when the person's task needs that file as its result. That file is Markdown, PDF, or another type the task needs. A reply that stays in the thread writes no task file. Knowledge files are specified in `docs/product/profile.md`.

A person can also import one file from Google Drive on the Files page. The copy is listed there as "Imported from Drive". See `docs/product/drive.md`.

A person can also attach a file in the chat with the paperclip beside the message box. It is stored like any other upload, so it is counted, listed on the Files page, and available to every thread. The message names the file by its id, and the page shows the message without the id.

The person can download one uploaded file, one task file, or one report. The person deletes one file with a button on the Files screen, or tells the agent to delete it, and both do the same thing. The button asks first and says the file's size and that a copy still in Google Drive stays there. Deleting a file leaves the messages that mentioned it and what a bot wrote from it. A knowledge file is not one of these files and is not deleted from Files.

An upload is a file after its bytes are stored and its ownership row commits. Its path is `accounts/{account_id}/files/{file id}/...`. An unfinished upload is discarded after 24 hours.

Each account has a byte count of uploads and task files, including an upload whose row has not committed yet. The person can see this count. Knowledge files and Drive copies are outside that count. A file is not stored when the count plus that file would exceed 5 GB. Deleting a file lowers the count. Discarding an unfinished upload lowers the count.
