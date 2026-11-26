# Files

Folio keeps the files a person gives it and the files the assistant makes for them.

## Uploading

A person can upload a PDF, plain text, Markdown, CSV, XLSX, JPEG, PNG, WebP or HEIC file. One upload is at most 50 MB.

There are three ways to add a file:

- The upload button on the Files page.
- The paperclip beside the message box. The file is stored like any other upload, listed on the Files page and available to every bot. The chat shows the message without the file's id.
- An import from Google Drive. The copy is listed as "Imported from Drive". [drive.md](drive.md) has the details.

An unfinished upload is discarded after 24 hours.

## How the model reads a file

The model gets the opened file. Plain text is read as text, a spreadsheet as cells, a PDF as a document and an image as an image. A file that fits in the call is sent whole. A larger file is read in parts during the same run. Folio keeps no search index of files.

## Files the assistant writes

The assistant writes a file when the person's task needs a file as its result, such as a Markdown or PDF document. A reply that stays in the chat writes no file. Knowledge files are a separate thing, described in [profile.md](profile.md).

## Downloading and deleting

The person can download an uploaded file, a file the assistant wrote, or a report.

The person deletes a file with the button on the Files page, or by telling the agent. Both do the same thing. The button asks first and tells the person the file's size and that a copy in Google Drive stays there. Deleting a file keeps the messages that mentioned it and anything a bot wrote from it. A knowledge file is not deleted from the Files page.

## Storage limit

Each account can store up to 5 GB of uploads and assistant files. The person can see how much is used. Knowledge files and Drive copies do not count. A file that would push the total over 5 GB is not stored. Deleting a file, or discarding an unfinished upload, lowers the total.
