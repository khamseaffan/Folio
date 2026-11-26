# Google Drive

Folio connects to Google Drive for two things: importing a file and saving a report.

## Connecting

Each account has at most one Drive connection. The person connects it on the Integrations screen. Folio asks Google for one narrow permission, called `drive.file`. It reaches only the files the person picks and the files Folio itself saves. It cannot see anything else in the person's Drive.

The connection's refresh token is encrypted with Google Cloud KMS and belongs to the account.

The person can disconnect Drive. Disconnecting removes the token and keeps the imported copies. Deleting the account removes the token and the copies.

## Importing a file

The person starts an import on the Files screen and picks one file in Google's picker. Folio makes a private read-only copy of that file at that moment. The copy is an ordinary file in Folio. A later edit in Drive does not reach the copy until the person imports again.

The assistant may ask for an import during a task, but only the person starts it. The agent cannot search or list Drive.

A schedule may read copies that were already imported. It does not contact Google, start an import or write to Drive.

## Saving a report

The Reports screen has a button that saves a report to Drive as Word (DOCX) or PDF. The file goes into a folder called "Folio" in My Drive. Folio creates the folder the first time and reuses it. Drive converts the Word file on upload, so it opens as an editable Google Doc. The PDF stays a PDF.

If Drive is not connected, or Google no longer accepts the permission, the screen says so and offers to connect again. Only the person's click starts a save. The agent and schedules cannot save to Drive.

## Deleting

A Delete button on Reports or Files never touches Drive. A report saved to Drive stays there, and so does the original of an imported file. The delete dialog says so.

Imported copies do not count toward the storage limit in [files.md](files.md). Reading a copy needs no confirmation.
