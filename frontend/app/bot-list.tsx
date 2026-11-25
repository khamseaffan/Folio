"use client";

import { ChevronDownIcon, Cog6ToothIcon, PlusIcon, TrashIcon } from "@heroicons/react/24/outline";
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import type { Bot, Thread } from "../lib/api";
import { BotAvatar, toneFor } from "./bot-avatar";
import { botStatus } from "./bot-text";
import { ConfirmDialog } from "./confirm-dialog";

export const BOT_NAME_LIMIT = 40;
export const BOT_JOB_LIMIT = 2000;

type Props = {
  bots: Bot[];
  // The selected bot, and the thread shown: its current conversation or an older one.
  openBotId: string | null;
  openThreadId: string | null;
  // The selected bot's older conversations, newest first.
  older: Thread[];
  disabled: boolean;
  onOpen: (botId: string) => void;
  onOpenOlder: (threadId: string) => void;
  onSettings: (botId: string) => void;
  // Each returns the sentence to show when the server refused, or null when it is handled.
  onCreate: (name: string, job: string) => Promise<string | null>;
  onDeleteOlder: (threadId: string) => Promise<string | null>;
};

export function BotList({
  bots,
  openBotId,
  openThreadId,
  older,
  disabled,
  onOpen,
  onOpenOlder,
  onSettings,
  onCreate,
  onDeleteOlder,
}: Props) {
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [job, setJob] = useState("");
  const [createError, setCreateError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [olderOpen, setOlderOpen] = useState(false);
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const nameRef = useRef<HTMLInputElement>(null);
  const addRef = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  const showingOlder = older.some((thread) => thread.id === openThreadId);

  useEffect(() => {
    if (creating) nameRef.current?.focus();
  }, [creating]);

  function closeForm() {
    setCreating(false);
    setName("");
    setJob("");
    setCreateError(null);
    requestAnimationFrame(() => addRef.current?.focus());
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving || name.trim() === "") return;
    setSaving(true);
    const refused = await onCreate(name.trim(), job);
    setSaving(false);
    if (refused !== null) {
      setCreateError(refused);
      nameRef.current?.focus();
      return;
    }
    closeForm();
  }

  function onFormKey(event: KeyboardEvent<HTMLFormElement>) {
    if (event.key !== "Escape") return;
    event.preventDefault();
    closeForm();
  }

  function closeConfirm() {
    const id = confirmId;
    setConfirmId(null);
    setDeleteError(null);
    if (id !== null) {
      requestAnimationFrame(() => {
        listRef.current?.querySelector<HTMLElement>(`[data-delete="${id}"]`)?.focus();
      });
    }
  }

  async function confirmDelete() {
    if (confirmId === null || deleting) return;
    setDeleting(true);
    const refused = await onDeleteOlder(confirmId);
    setDeleting(false);
    if (refused === null) {
      setConfirmId(null);
      setDeleteError(null);
      return;
    }
    setDeleteError(refused);
  }

  return (
    <>
      <div className="thread-scroll" ref={listRef}>
        <div className="bot-head">
          <h3 id="bot-heading">Your team</h3>
          <button
            ref={addRef}
            id="bot-add"
            type="button"
            className="bot-add"
            aria-label="New bot"
            aria-expanded={creating}
            aria-controls="bot-form"
            onClick={() => (creating ? closeForm() : setCreating(true))}
            disabled={disabled}
          >
            <PlusIcon aria-hidden="true" />
          </button>
        </div>
        {creating ? (
          <form
            id="bot-form"
            className="bot-form"
            aria-label="New bot"
            onSubmit={(event) => void submit(event)}
            onKeyDown={onFormKey}
            aria-busy={saving}
          >
            <input
              ref={nameRef}
              type="text"
              maxLength={BOT_NAME_LIMIT}
              autoComplete="off"
              placeholder="Name"
              aria-label="Bot name"
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
            <textarea
              rows={3}
              maxLength={BOT_JOB_LIMIT}
              placeholder="Its job, in plain words"
              aria-label="Bot job"
              value={job}
              onChange={(event) => setJob(event.target.value)}
            />
            {createError ? (
              <p role="alert" className="rename-error">
                {createError}
              </p>
            ) : null}
            <div className="bot-form-actions">
              <button type="button" className="quiet" onClick={closeForm} disabled={saving}>
                Cancel
              </button>
              <button
                type="submit"
                className="primary"
                disabled={saving || disabled || name.trim() === ""}
              >
                Create
              </button>
            </div>
          </form>
        ) : null}
        <ul aria-labelledby="bot-heading">
          {bots.map((bot) => {
            const selected = bot.id === openBotId;
            return (
              <li key={bot.id}>
                <div className="thread-row bot-row">
                  <button
                    type="button"
                    className="thread-open"
                    aria-current={selected && !showingOlder ? "true" : "false"}
                    onClick={() => onOpen(bot.id)}
                    disabled={disabled}
                  >
                    <BotAvatar name={bot.name} tone={toneFor(bot.id)} />
                    <span className="bot-text">
                      <span className="thread-open-name">{bot.name}</span>
                      <span className="bot-state" data-working={bot.working ? "true" : undefined}>
                        {bot.working ? <span className="thread-working-dot" aria-hidden="true" /> : null}
                        {botStatus(bot)}
                      </span>
                    </span>
                  </button>
                  <div className="row-actions">
                    <button
                      type="button"
                      aria-label={`Settings for ${bot.name}`}
                      onClick={() => onSettings(bot.id)}
                      disabled={disabled}
                    >
                      <Cog6ToothIcon aria-hidden="true" />
                    </button>
                  </div>
                </div>
                {selected && older.length > 0 ? (
                  <div className="older">
                    <button
                      type="button"
                      className="older-toggle"
                      aria-expanded={olderOpen || showingOlder}
                      aria-controls="older-list"
                      onClick={() => setOlderOpen((open) => !(open || showingOlder))}
                    >
                      <ChevronDownIcon aria-hidden="true" />
                      Older conversations
                    </button>
                    {olderOpen || showingOlder ? (
                      <ul id="older-list" aria-label={`Older conversations of ${bot.name}`}>
                        {older.map((thread) => (
                          <li key={thread.id} className="thread-row">
                            <button
                              type="button"
                              className="thread-open"
                              aria-current={thread.id === openThreadId ? "true" : "false"}
                              onClick={() => onOpenOlder(thread.id)}
                              disabled={disabled}
                            >
                              <span className="thread-open-name">{thread.name}</span>
                            </button>
                            <div className="row-actions">
                              <button
                                type="button"
                                aria-label={`Delete older conversation ${thread.name}`}
                                data-delete={thread.id}
                                onClick={() => {
                                  setDeleteError(null);
                                  setConfirmId(thread.id);
                                }}
                                disabled={disabled}
                              >
                                <TrashIcon aria-hidden="true" />
                              </button>
                            </div>
                          </li>
                        ))}
                      </ul>
                    ) : null}
                  </div>
                ) : null}
              </li>
            );
          })}
        </ul>
      </div>
      {confirmId !== null ? (
        <ConfirmDialog
          title="Delete this older conversation?"
          body="Its messages are deleted. This cannot be undone."
          confirmLabel="Delete"
          error={deleteError}
          busy={deleting}
          onCancel={closeConfirm}
          onConfirm={() => void confirmDelete()}
        />
      ) : null}
    </>
  );
}
