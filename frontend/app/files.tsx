"use client";

import { ArrowDownTrayIcon, ArrowUpTrayIcon, TrashIcon } from "@heroicons/react/24/outline";
import { useCallback, useEffect, useRef, useState, type ChangeEvent, type DragEvent } from "react";
import {
  completeUpload,
  deleteFile,
  fileDownloadUrl,
  getFiles,
  getIntegrations,
  startUpload,
  uploadBytes,
  type ApiDown,
  type ApiMessage,
  type DriveIntegration,
  type FileItem,
  type FileList,
  type ImportedFile,
} from "../lib/api";
import { ConfirmDialog } from "./confirm-dialog";
import { DriveIcon } from "./drive-icon";
import { startDriveConnect, useDriveImport } from "./drive-import";
import { ACCEPT, refusal } from "./file-rules";
import { formatBytes } from "./file-size";

type Props = {
  // The message is the sentence to show on the public page.
  onSignedOut: (message: string | null) => void;
  onDown: () => void;
  // Raised by the shell each time a chat turn ends or the open thread gets a new message.
  reloadKey: number;
  // Set when Google has just sent the person back here from connecting Drive.
  driveReturned?: "connected" | "failed" | null;
};

const FALLBACK = "This could not be completed.";
const NO_FILES = "No files yet. Upload one or import one from Google Drive above.";

type Upload = {
  key: number;
  name: string;
  percent: number;
  // A sentence when the upload failed, otherwise null.
  error: string | null;
};

function whenText(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString();
}

function typeText(contentType: string, name: string): string {
  const dot = name.lastIndexOf(".");
  if (dot >= 0 && dot < name.length - 1) return name.slice(dot + 1).toUpperCase();
  return contentType;
}

export function Files({ onSignedOut, onDown, reloadKey, driveReturned = null }: Props) {
  const [list, setList] = useState<FileList | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [dragging, setDragging] = useState(false);
  const queue = useRef<{ key: number; file: File }[]>([]);
  const running = useRef(false);
  const nextKey = useRef(0);
  const mounted = useRef(true);
  const picker = useRef<HTMLInputElement>(null);
  const driveButton = useRef<HTMLButtonElement>(null);
  const [drive, setDrive] = useState<DriveIntegration | null>(null);
  const [driveLine, setDriveLine] = useState<string | null>(
    driveReturned === "connected"
      ? "Google Drive is connected. Choose Import from Google Drive to pick a file."
      : driveReturned === "failed"
        ? "Google Drive could not be connected. Try again."
        : null,
  );
  const [driveError, setDriveError] = useState<string | null>(null);
  const [removing, setRemoving] = useState<FileItem | null>(null);
  const [removingBusy, setRemovingBusy] = useState(false);
  const [removeError, setRemoveError] = useState<string | null>(null);
  const deleteButtons = useRef(new Map<string, HTMLButtonElement>());
  const listHeading = useRef<HTMLHeadingElement>(null);

  // A 401 or a down result is handled for the whole screen. Anything else is a sentence to show in place.
  const section = useCallback(
    (result: ApiDown | ApiMessage): string | null => {
      if (result.kind === "down") {
        onDown();
        return null;
      }
      if (result.unauthorized) {
        onSignedOut(result.message);
        return null;
      }
      return result.message;
    },
    [onDown, onSignedOut],
  );

  const show = useCallback(
    (listed: Awaited<ReturnType<typeof getFiles>>) => {
      if (!mounted.current) return;
      if (listed.kind === "value") {
        setList(listed.value);
        setListError(null);
        return;
      }
      setListError(section(listed));
      setList((previous) => previous ?? { files: [], used_bytes: 0, limit_bytes: 0 });
    },
    [section],
  );

  const loadDrive = useCallback(async () => {
    const result = await getIntegrations();
    if (!mounted.current) return;
    if (result.kind === "value") {
      setDrive(result.value);
      setDriveError(null);
      return;
    }
    setDriveError(section(result) ?? FALLBACK);
  }, [section]);

  useEffect(() => {
    void (async () => {
      const result = await getIntegrations();
      if (!mounted.current) return;
      if (result.kind === "value") setDrive(result.value);
      else setDriveError(section(result) ?? FALLBACK);
    })();
  }, [section]);

  const settled = useCallback(
    (file: ImportedFile | null) => {
      if (file !== null) void getFiles().then(show);
      requestAnimationFrame(() => driveButton.current?.focus());
    },
    [show],
  );
  const importer = useDriveImport({
    drive,
    sentence: section,
    onSettled: settled,
  });

  function importFromDrive() {
    if (importer.busy) return;
    setDriveLine(null);
    setDriveError(null);
    importer.clear();
    if (drive === null) {
      void loadDrive();
      setDriveError("Google Drive could not be checked. Try again.");
      return;
    }
    if (!drive.connected) {
      setDriveLine("Google Drive is not connected. Taking you to Google to connect it.");
      startDriveConnect("files");
      return;
    }
    void importer.open();
  }

  useEffect(() => {
    mounted.current = true;
    void (async () => show(await getFiles()))();
    return () => {
      mounted.current = false;
    };
  }, [show, reloadKey]);

  function patch(key: number, change: Partial<Upload>) {
    setUploads((current) =>
      current.map((item) => (item.key === key ? { ...item, ...change } : item)),
    );
  }

  function drop(key: number) {
    setUploads((current) => current.filter((item) => item.key !== key));
  }

  async function send(key: number, file: File) {
    const started = await startUpload(file.name, file.size);
    if (started.kind !== "value") {
      patch(key, { error: section(started) ?? FALLBACK });
      return;
    }
    const sent = await uploadBytes(started.value, file, (bytes) =>
      patch(key, {
        percent: Math.min(99, Math.round((bytes / Math.max(file.size, 1)) * 100)),
      }),
    );
    if (sent.kind !== "value") {
      patch(key, { error: section(sent) ?? FALLBACK });
      return;
    }
    const finished = await completeUpload(started.value.id);
    if (finished.kind !== "value") {
      patch(key, { error: section(finished) ?? FALLBACK });
      return;
    }
    drop(key);
    show(await getFiles());
  }

  async function drain() {
    if (running.current) return;
    running.current = true;
    try {
      for (let next = queue.current.shift(); next !== undefined; next = queue.current.shift()) {
        if (!mounted.current) break;
        await send(next.key, next.file);
      }
    } finally {
      running.current = false;
    }
  }

  function add(chosen: File[]) {
    const added: Upload[] = [];
    for (const file of chosen) {
      const key = nextKey.current++;
      const problem = refusal(file);
      added.push({ key, name: file.name, percent: 0, error: problem });
      if (problem === null) queue.current.push({ key, file });
    }
    setUploads((current) => [...current, ...added]);
    void drain();
  }

  function picked(event: ChangeEvent<HTMLInputElement>) {
    add(Array.from(event.target.files ?? []));
    // Clearing lets the same file be chosen again.
    event.target.value = "";
  }

  function dragOver(event: DragEvent<HTMLElement>) {
    if (!event.dataTransfer.types.includes("Files")) return;
    event.preventDefault();
    setDragging(true);
  }

  function dragLeave(event: DragEvent<HTMLElement>) {
    if (event.currentTarget.contains(event.relatedTarget as Node | null)) return;
    setDragging(false);
  }

  function dropped(event: DragEvent<HTMLElement>) {
    event.preventDefault();
    setDragging(false);
    add(Array.from(event.dataTransfer.files));
  }

  async function confirmRemove() {
    if (removing === null || removingBusy) return;
    const file = removing;
    setRemovingBusy(true);
    setRemoveError(null);
    const result = await deleteFile(file.id);
    if (!mounted.current) return;
    setRemovingBusy(false);
    if (result.kind === "value") {
      const files = list?.files ?? [];
      const at = files.findIndex((item) => item.id === file.id);
      const rest = files.filter((item) => item.id !== file.id);
      setList((previous) =>
        previous === null
          ? previous
          : {
              ...previous,
              files: rest,
              used_bytes: Math.max(0, previous.used_bytes - file.byte_size),
            },
      );
      setRemoving(null);
      // Focus goes to the delete button now at that place, else the one before, else the heading.
      const neighbour = rest[Math.min(Math.max(at, 0), rest.length - 1)];
      requestAnimationFrame(() =>
        (neighbour !== undefined
          ? deleteButtons.current.get(neighbour.id)
          : listHeading.current
        )?.focus(),
      );
      return;
    }
    const sentence = section(result);
    if (sentence !== null) setRemoveError(sentence);
  }

  const counted = list !== null && list.limit_bytes > 0;
  const percentUsed = counted ? Math.min(100, (list.used_bytes / list.limit_bytes) * 100) : 0;

  return (
    <section
      className={dragging ? "files files-dragging" : "files"}
      aria-label="Files"
      onDragOver={dragOver}
      onDragLeave={dragLeave}
      onDrop={dropped}
    >
      <div className="settings-head">
        <h2 ref={listHeading} tabIndex={-1}>
          Files
        </h2>
      </div>

      <div className="files-upload">
        <input
          ref={picker}
          type="file"
          multiple
          accept={ACCEPT}
          className="files-input"
          aria-label="Choose files to upload"
          tabIndex={-1}
          onChange={picked}
        />
        <div className="files-actions">
          <button type="button" className="primary" onClick={() => picker.current?.click()}>
            <ArrowUpTrayIcon aria-hidden="true" />
            Upload files
          </button>
          <button
            ref={driveButton}
            type="button"
            className="settings-button"
            onClick={importFromDrive}
            disabled={importer.busy}
            aria-busy={importer.busy}
          >
            <DriveIcon />
            {importer.busy ? "Importing" : "Import from Google Drive"}
          </button>
        </div>
        <p className="settings-note">
          Or drop files anywhere on this page. PDF, text, Markdown, CSV, XLSX, JPEG, PNG, WebP, or
          HEIC, up to 50 MB each. From Google Drive you pick one file at a time and Folio keeps a
          private, read-only copy.
          {drive !== null && !drive.connected
            ? " Google Drive is not connected yet, so that button connects it first."
            : ""}
        </p>
        <div className="files-drive-status">
          {importer.busy ? (
            <p role="status" className="settings-note">
              Working on it. Pick a file in the Google window.
            </p>
          ) : null}
          {importer.imported !== null ? (
            <p role="status" className="settings-note">
              Imported {importer.imported}. It is in the list below.
            </p>
          ) : null}
          {driveLine !== null ? (
            <p role="status" className="settings-note">
              {driveLine}
            </p>
          ) : null}
          {(importer.error ?? driveError) ? (
            <p role="alert" className="rename-error">
              {importer.error ?? driveError}
            </p>
          ) : null}
        </div>
      </div>

      {counted ? (
        <div className="files-usage">
          <p>
            {formatBytes(list.used_bytes)} of {formatBytes(list.limit_bytes)} used
          </p>
          <div
            className="files-bar"
            role="progressbar"
            aria-label="Storage used"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(percentUsed)}
            aria-valuetext={`${formatBytes(list.used_bytes)} of ${formatBytes(list.limit_bytes)} used`}
          >
            <span style={{ width: `${percentUsed}%` }} />
          </div>
        </div>
      ) : null}

      {uploads.length > 0 ? (
        <ul className="files-uploads" aria-label="Uploads" aria-live="polite">
          {uploads.map((item) => (
            <li key={item.key} className="files-row">
              <span className="files-name">{item.name}</span>
              {item.error !== null ? (
                <>
                  <span role="alert" className="rename-error">
                    {item.error}
                  </span>
                  <button type="button" className="settings-button" onClick={() => drop(item.key)}>
                    Dismiss
                  </button>
                </>
              ) : (
                <>
                  <div
                    className="files-bar files-progress"
                    role="progressbar"
                    aria-label={`Uploading ${item.name}`}
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={item.percent}
                  >
                    <span style={{ width: `${item.percent}%` }} />
                  </div>
                  <span className="settings-note">
                    {item.percent === 0 ? "Waiting" : `${item.percent}%`}
                  </span>
                </>
              )}
            </li>
          ))}
        </ul>
      ) : null}

      {list === null ? <p className="settings-note">One moment.</p> : null}
      {list !== null && list.files.length === 0 && listError === null ? (
        <p className="settings-note">{NO_FILES}</p>
      ) : null}
      {listError ? (
        <p role="alert" className="rename-error">
          {listError}
        </p>
      ) : null}

      {list !== null && list.files.length > 0 ? (
        <ul aria-label="File list" className="files-list">
          {list.files.map((file) => (
            <li key={file.id} className="files-row">
              <span className="files-name">{file.name}</span>
              <span className="settings-note files-meta">
                {file.kind === "drive_copy"
                  ? "Imported from Drive"
                  : typeText(file.content_type, file.name)}
                {" · "}
                {formatBytes(file.byte_size)}
                {" · "}
                {whenText(file.created_at)}
              </span>
              <a
                className="report-download"
                href={fileDownloadUrl(file.id)}
                aria-label={`Download ${file.name}`}
              >
                <ArrowDownTrayIcon aria-hidden="true" />
                Download
              </a>
              <button
                type="button"
                className="settings-button settings-danger"
                ref={(node) => {
                  if (node === null) deleteButtons.current.delete(file.id);
                  else deleteButtons.current.set(file.id, node);
                }}
                aria-label={`Delete ${file.name}`}
                onClick={() => {
                  setRemoveError(null);
                  setRemoving(file);
                }}
              >
                <TrashIcon aria-hidden="true" />
                Delete
              </button>
            </li>
          ))}
        </ul>
      ) : null}

      <p className="settings-note files-delete-note">
        Deleting a file removes it from Folio. A copy still in your Google Drive stays there.
      </p>
      {removing !== null ? (
        <ConfirmDialog
          title={`Delete ${removing.name}?`}
          body={`${removing.name} is ${formatBytes(removing.byte_size)}. This frees ${formatBytes(removing.byte_size)}. A bot that used this file in the past keeps what it wrote. This cannot be undone.`}
          confirmLabel="Delete file"
          error={removeError}
          busy={removingBusy}
          onCancel={() => {
            const id = removing.id;
            setRemoving(null);
            setRemoveError(null);
            requestAnimationFrame(() => deleteButtons.current.get(id)?.focus());
          }}
          onConfirm={() => void confirmRemove()}
        />
      ) : null}
    </section>
  );
}
