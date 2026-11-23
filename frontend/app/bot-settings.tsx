"use client";

import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import type { Bot, BotPatch } from "../lib/api";
import { BOT_JOB_LIMIT, BOT_NAME_LIMIT } from "./bot-list";
import { ConfirmDialog } from "./confirm-dialog";

// The heartbeat choices the API takes, in minutes. Null is off.
const HEARTBEATS: { label: string; value: number | null }[] = [
  { label: "Off", value: null },
  { label: "Every 30 minutes", value: 30 },
  { label: "Hourly", value: 60 },
  { label: "Every 3 hours", value: 180 },
  { label: "Every 6 hours", value: 360 },
  { label: "Every 12 hours", value: 720 },
  { label: "Daily", value: 1440 },
];

const LAST_BOT = "The last bot cannot be deleted. Create another bot first.";

type Props = {
  bot: Bot;
  // The last bot of the account cannot be deleted, so its delete control is inactive.
  isLast: boolean;
  onClose: () => void;
  // Each returns the sentence to show when the server refused, or null when it is handled.
  onSave: (patch: BotPatch) => Promise<string | null>;
  onDelete: () => Promise<string | null>;
};

export function BotSettings({ bot, isLast, onClose, onSave, onDelete }: Props) {
  const id = useId();
  const [name, setName] = useState(bot.name);
  const [job, setJob] = useState(bot.job);
  const [every, setEvery] = useState<number | null>(bot.heartbeatEveryMinutes);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const panelRef = useRef<HTMLDivElement>(null);
  const nameRef = useRef<HTMLInputElement>(null);
  const deleteRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    // Focus goes back to the control that opened the dialog when it closes. When that control
    // is gone (its bot was deleted), it goes to the selected bot's row, or else to the "+".
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    nameRef.current?.focus();
    return () => {
      if (opener !== null && opener.isConnected) {
        opener.focus();
        return;
      }
      requestAnimationFrame(() => {
        const fallback =
          document.querySelector<HTMLElement>('#rail .thread-open[aria-current="true"]') ??
          document.getElementById("bot-add");
        fallback?.focus();
      });
    };
  }, []);

  const patch: BotPatch = {};
  if (name.trim() !== bot.name) patch.name = name.trim();
  if (job !== bot.job) patch.job = job;
  if (every !== bot.heartbeatEveryMinutes) patch.heartbeatEveryMinutes = every;
  const changed = Object.keys(patch).length > 0;

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving || !changed || name.trim() === "") return;
    setSaving(true);
    const refused = await onSave(patch);
    setSaving(false);
    if (refused === null) {
      onClose();
      return;
    }
    setError(refused);
  }

  function onKey(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Escape") {
      event.preventDefault();
      if (!saving) onClose();
      return;
    }
    if (event.key !== "Tab") return;
    // Focus stays in the dialog: Tab from the last control goes back to the first.
    const controls = panelRef.current?.querySelectorAll<HTMLElement>(
      "input, textarea, select, button:not(:disabled)",
    );
    if (controls === undefined || controls.length === 0) return;
    const first = controls[0];
    const last = controls[controls.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last?.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first?.focus();
    }
  }

  async function confirmDelete() {
    if (deleting) return;
    setDeleting(true);
    const refused = await onDelete();
    setDeleting(false);
    if (refused === null) return;
    setDeleteError(refused);
  }

  if (confirming) {
    return (
      <ConfirmDialog
        title={`Delete ${bot.name}?`}
        body={
          "Its conversations, its schedules, and its own notes and abilities are deleted. " +
          "Reports and shared notes stay. This cannot be undone."
        }
        confirmLabel="Delete"
        error={deleteError}
        busy={deleting}
        onCancel={() => {
          setConfirming(false);
          setDeleteError(null);
          requestAnimationFrame(() => deleteRef.current?.focus());
        }}
        onConfirm={() => void confirmDelete()}
      />
    );
  }

  return (
    <div className="down-layer">
      <div
        ref={panelRef}
        className="confirm-panel bot-settings"
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${id}-title`}
        onKeyDown={onKey}
      >
        <h2 id={`${id}-title`}>Settings for {bot.name}</h2>
        <form className="bot-settings-form" onSubmit={(event) => void save(event)} aria-busy={saving}>
          <label htmlFor={`${id}-name`}>Name</label>
          <input
            ref={nameRef}
            id={`${id}-name`}
            type="text"
            maxLength={BOT_NAME_LIMIT}
            autoComplete="off"
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
          <label htmlFor={`${id}-job`}>Job</label>
          <textarea
            id={`${id}-job`}
            rows={5}
            maxLength={BOT_JOB_LIMIT}
            aria-describedby={`${id}-job-note`}
            value={job}
            onChange={(event) => setJob(event.target.value)}
          />
          <p id={`${id}-job-note`} className="settings-note">
            At most 2,000 characters. {job.length.toLocaleString("en-US")} used.
          </p>
          <label htmlFor={`${id}-heartbeat`}>Heartbeat</label>
          <select
            id={`${id}-heartbeat`}
            aria-describedby={`${id}-heartbeat-note`}
            value={every === null ? "off" : String(every)}
            onChange={(event) =>
              setEvery(event.target.value === "off" ? null : Number(event.target.value))
            }
          >
            {HEARTBEATS.map((choice) => (
              <option
                key={choice.label}
                value={choice.value === null ? "off" : String(choice.value)}
              >
                {choice.label}
              </option>
            ))}
          </select>
          <p id={`${id}-heartbeat-note`} className="settings-note">
            How often the bot wakes on its own to check whether there is work to do.
          </p>
          {error ? (
            <p role="alert" className="rename-error">
              {error}
            </p>
          ) : null}
          <div className="confirm-actions">
            <button type="button" className="confirm-cancel" onClick={onClose} disabled={saving}>
              Cancel
            </button>
            <button
              type="submit"
              className="primary"
              disabled={saving || !changed || name.trim() === ""}
            >
              Save
            </button>
          </div>
        </form>
        <div className="bot-settings-danger">
          <button
            ref={deleteRef}
            type="button"
            className="settings-button settings-danger"
            aria-describedby={isLast ? `${id}-last` : undefined}
            disabled={isLast || saving}
            onClick={() => setConfirming(true)}
          >
            Delete bot
          </button>
          {isLast ? (
            <p id={`${id}-last`} className="settings-note">
              {LAST_BOT}
            </p>
          ) : null}
        </div>
      </div>
    </div>
  );
}
