# Drive

Drive is an integration. An import is one file the person picks in Google's picker. The import action is on the Files screen, and the Integrations screen holds the connection. The app stores a private read-only copy of that file from that moment. The copy is a file row. A later edit in Drive waits for another import.

One account has one Google Drive row. The refresh token is envelope-encrypted with Cloud KMS and belongs to that account.

The assistant may ask for a new import during a task. The person starts the import. Folio asks Google for the narrow `drive.file` permission only: it reaches the files the person picks and the files Folio itself saves, and nothing else in the person's Drive. The agent cannot search or list Drive. No tool reads Drive on its own.

The person can disconnect Drive. Disconnecting removes the token and leaves the copies. Deleting the account removes the token and the copies.

A schedule the person told the agent to run may read copies already imported. It does not contact Google, start an import, or write to Drive.

The person can save a report to Drive with a button on the Reports screen, as a DOCX or as a PDF. The file goes into a folder called "Folio" in My Drive. The app makes that folder the first time and reuses it after. The DOCX is converted on upload and opens as an editable Google Doc, and the PDF stays a PDF. The save uses the same connection and the same `drive.file` permission as an import. If Drive is not connected, or Google no longer accepts the saved permission, the screen says so and offers to connect again. Only the person's click starts a save. The agent and a schedule cannot save to Drive, and no tool does.

A Delete button on Reports or Files never touches Drive. A copy saved to Drive stays there, and so does the original of an imported file. The delete dialog says so.

Drive copies are outside the byte count in `docs/product/files.md`. Reading a copy does not require a submit confirmation. A report leaves as a download in Markdown, PDF, or DOCX, or as a save to Drive. A task file leaves as a download. Drive is written only by the person's save of a report.
