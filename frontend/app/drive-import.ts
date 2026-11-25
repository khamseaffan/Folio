"use client";

import { useCallback, useRef, useState } from "react";
import {
  driveConnectUrl,
  getDriveToken,
  importDriveFile,
  type ApiDown,
  type ApiMessage,
  type DriveIntegration,
  type ImportedFile,
} from "../lib/api";

// Where the person goes after Google sends them back from connecting Drive.
export type DriveReturnTo = "files" | "integrations";

const RETURN_KEY = "folio.drive-return-to";

// Remembered in this tab only, so the return from Google can land on the page the person started from.
export function startDriveConnect(returnTo: DriveReturnTo): void {
  try {
    window.sessionStorage.setItem(RETURN_KEY, returnTo);
  } catch {
    // Without storage the person lands on Integrations, which still works.
  }
  window.location.assign(driveConnectUrl());
}

// Read once on the way back. The value is removed so it never applies to a later visit.
export function takeDriveReturnTo(): DriveReturnTo {
  try {
    const value = window.sessionStorage.getItem(RETURN_KEY);
    window.sessionStorage.removeItem(RETURN_KEY);
    return value === "files" ? "files" : "integrations";
  } catch {
    return "integrations";
  }
}

type PickerResponse = {
  action: string;
  docs?: { id: string; name?: string }[];
};

type PickerView = {
  setIncludeFolders: (on: boolean) => PickerView;
  setSelectFolderEnabled: (on: boolean) => PickerView;
};
type Picker = { setVisible: (on: boolean) => void };
type PickerBuilder = {
  addView: (view: PickerView) => PickerBuilder;
  setOAuthToken: (token: string) => PickerBuilder;
  setDeveloperKey: (key: string) => PickerBuilder;
  setAppId: (id: string) => PickerBuilder;
  setOrigin: (origin: string) => PickerBuilder;
  setCallback: (callback: (response: PickerResponse) => void) => PickerBuilder;
  build: () => Picker;
};
type PickerApi = {
  PickerBuilder: new () => PickerBuilder;
  DocsView: new (viewId?: string) => PickerView;
  ViewId: { DOCS: string };
  Action: { PICKED: string; CANCEL: string };
};
type GoogleGlobals = {
  gapi?: {
    load: (name: string, options: { callback: () => void; onerror?: () => void }) => void;
  };
  google?: { picker?: PickerApi };
};

const SCRIPT = "https://apis.google.com/js/api.js";
const PICKER_FAILED = "Google Drive could not be opened. Try again.";
const FALLBACK = "This could not be completed.";

let pickerReady: Promise<PickerApi> | null = null;

function globals(): GoogleGlobals {
  return window as unknown as GoogleGlobals;
}

// The script and the picker module load once. A failure clears the cache so the next click retries.
function loadPicker(): Promise<PickerApi> {
  if (pickerReady !== null) return pickerReady;
  const attempt = new Promise<PickerApi>((resolve, reject) => {
    const withGapi = () => {
      const gapi = globals().gapi;
      if (gapi === undefined) {
        reject(new Error("gapi missing"));
        return;
      }
      gapi.load("picker", {
        callback: () => {
          const api = globals().google?.picker;
          if (api === undefined) reject(new Error("picker missing"));
          else resolve(api);
        },
        onerror: () => reject(new Error("picker failed")),
      });
    };
    if (globals().gapi !== undefined) {
      withGapi();
      return;
    }
    const script = document.createElement("script");
    script.src = SCRIPT;
    script.async = true;
    script.onload = withGapi;
    script.onerror = () => {
      script.remove();
      reject(new Error("script failed"));
    };
    document.head.appendChild(script);
  });
  pickerReady = attempt;
  attempt.catch(() => {
    pickerReady = null;
  });
  return attempt;
}

type Options = {
  drive: DriveIntegration | null;
  // Turns a failed result into a sentence, or null when the whole screen handles it.
  sentence: (result: ApiDown | ApiMessage) => string | null;
  // Called after a file was imported, or after the picker was closed without one.
  onSettled: (file: ImportedFile | null) => void;
};

// Opens Google's picker and keeps a private copy of the one file picked.
export function useDriveImport({ drive, sentence, onSettled }: Options) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [imported, setImported] = useState<string | null>(null);
  const running = useRef(false);

  const finish = useCallback(
    (file: ImportedFile | null, problem: string | null) => {
      running.current = false;
      setBusy(false);
      if (problem !== null) setError(problem);
      if (file !== null) setImported(file.name);
      onSettled(file);
    },
    [onSettled],
  );

  const clear = useCallback(() => {
    setError(null);
    setImported(null);
  }, []);

  const open = useCallback(async () => {
    if (running.current || drive === null || !drive.connected) return;
    running.current = true;
    setBusy(true);
    setError(null);
    setImported(null);
    const token = await getDriveToken();
    if (token.kind !== "value") {
      finish(null, sentence(token));
      return;
    }
    let api: PickerApi;
    try {
      api = await loadPicker();
    } catch {
      finish(null, PICKER_FAILED);
      return;
    }
    try {
      const view = new api.DocsView(api.ViewId.DOCS)
        .setIncludeFolders(false)
        .setSelectFolderEnabled(false);
      new api.PickerBuilder()
        .addView(view)
        .setOAuthToken(token.value.access_token)
        .setDeveloperKey(drive.picker_api_key)
        .setAppId(drive.app_id)
        .setOrigin(`${window.location.protocol}//${window.location.host}`)
        .setCallback((response) => {
          if (response.action === api.Action.PICKED) {
            const id = response.docs?.[0]?.id;
            if (id === undefined || id === "") {
              finish(null, FALLBACK);
              return;
            }
            void (async () => {
              const result = await importDriveFile(id);
              if (result.kind !== "value") finish(null, sentence(result));
              else finish(result.value, null);
            })();
          } else if (response.action === api.Action.CANCEL) {
            finish(null, null);
          }
        })
        .build()
        .setVisible(true);
    } catch {
      finish(null, PICKER_FAILED);
    }
  }, [drive, finish, sentence]);

  return { busy, error, imported, open, clear };
}
