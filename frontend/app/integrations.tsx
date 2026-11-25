"use client";

import { useEffect, useRef, useState } from "react";
import {
  disconnectDrive,
  getIntegrations,
  type ApiDown,
  type ApiMessage,
  type DriveIntegration,
} from "../lib/api";
import { ConfirmDialog } from "./confirm-dialog";
import { DriveIcon } from "./drive-icon";
import { startDriveConnect } from "./drive-import";

export type DriveReturn = "connected" | "failed";

type Props = {
  returned: DriveReturn | null;
  // The message is the sentence to show on the public page, or null for a plain sign out.
  onSignedOut: (message: string | null) => void;
  onDown: () => void;
  onOpenFiles: () => void;
};

export function Integrations({ returned, onSignedOut, onDown, onOpenFiles }: Props) {
  const [drive, setDrive] = useState<DriveIntegration | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [disconnectError, setDisconnectError] = useState<string | null>(null);
  const [line, setLine] = useState<string | null>(
    returned === "connected"
      ? "Google Drive is connected."
      : returned === "failed"
        ? "Google Drive could not be connected. Try again."
        : null,
  );
  const disconnectButton = useRef<HTMLButtonElement>(null);
  const connectButton = useRef<HTMLButtonElement>(null);
  const focusConnect = useRef(false);

  // A 401 or a down result is handled for the whole screen. Anything else is a sentence for the card.
  function sentence(result: ApiDown | ApiMessage): string | null {
    if (result.kind === "down") {
      onDown();
      return null;
    }
    if (result.unauthorized) {
      onSignedOut(result.message);
      return null;
    }
    return result.message;
  }

  useEffect(() => {
    let active = true;
    void (async () => {
      const result = await getIntegrations();
      if (!active) return;
      if (result.kind === "value") setDrive(result.value);
      else {
        if (result.kind === "down") onDown();
        else if (result.unauthorized) onSignedOut(result.message);
        else setLoadError(result.message);
      }
    })();
    return () => {
      active = false;
    };
  }, [onDown, onSignedOut]);

  useEffect(() => {
    if (focusConnect.current && drive !== null && !drive.connected) {
      focusConnect.current = false;
      connectButton.current?.focus();
    }
  }, [drive]);

  async function confirmDisconnect() {
    if (busy) return;
    setBusy(true);
    setDisconnectError(null);
    const result = await disconnectDrive();
    setBusy(false);
    if (result.kind !== "value") {
      setDisconnectError(sentence(result));
      return;
    }
    setConfirming(false);
    setLine("Google Drive is disconnected.");
    focusConnect.current = true;
    setDrive((current) =>
      current === null ? current : { ...current, connected: false, label: null },
    );
  }

  function cancelDisconnect() {
    setConfirming(false);
    setDisconnectError(null);
    requestAnimationFrame(() => disconnectButton.current?.focus());
  }

  const shownError = loadError;

  return (
    <section className="settings" aria-label="Integrations">
      <div className="settings-head">
        <h2>Integrations</h2>
      </div>

      <section className="settings-section" aria-labelledby="integrations-drive">
        <h3 id="integrations-drive" className="integration-heading">
          <DriveIcon size={20} />
          Google Drive
        </h3>
        {drive === null && loadError === null ? <p className="settings-note">One moment.</p> : null}
        {drive !== null && !drive.connected ? (
          <>
            <p className="settings-note">
              Not connected. Connect Google Drive to import files from it. Folio keeps a private,
              read-only copy of each file you pick and never changes your Drive.
            </p>
            <div className="integration-actions">
              <button
                ref={connectButton}
                type="button"
                className="settings-button"
                onClick={() => startDriveConnect("integrations")}
              >
                <DriveIcon />
                Connect Google Drive
              </button>
            </div>
          </>
        ) : null}
        {drive !== null && drive.connected ? (
          <>
            <p className="settings-note">
              Connected
              {drive.label !== null && drive.label !== "" ? ` as ${drive.label}` : ""}. Folio can
              keep a private, read-only copy of a file you pick, and never changes your Drive.
            </p>
            <p className="settings-note">You import files from Google Drive on the Files page.</p>
            <div className="integration-actions">
              <button type="button" className="settings-button" onClick={onOpenFiles}>
                Go to Files
              </button>
              <button
                ref={disconnectButton}
                type="button"
                className="settings-button settings-danger"
                onClick={() => setConfirming(true)}
                disabled={busy}
              >
                Disconnect
              </button>
            </div>
          </>
        ) : null}
        {busy && !confirming ? (
          <p role="status" className="settings-note">
            Working on it.
          </p>
        ) : null}
        {line !== null ? (
          <p role="status" className="settings-note">
            {line}
          </p>
        ) : null}
        {shownError ? (
          <p role="alert" className="rename-error">
            {shownError}
          </p>
        ) : null}
      </section>

      {confirming ? (
        <ConfirmDialog
          title="Disconnect Google Drive?"
          body="Files you already imported stay in Folio."
          confirmLabel="Disconnect"
          error={disconnectError}
          busy={busy}
          onCancel={cancelDisconnect}
          onConfirm={() => void confirmDisconnect()}
        />
      ) : null}
    </section>
  );
}
