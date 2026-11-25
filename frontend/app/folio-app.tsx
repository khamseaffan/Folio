"use client";

import {
  ArrowPathIcon,
  ArrowRightStartOnRectangleIcon,
  Bars3Icon,
  ChevronDownIcon,
  Cog6ToothIcon,
  DocumentTextIcon,
  PuzzlePieceIcon,
  FolderIcon,
  PaperAirplaneIcon,
  StopIcon,
  UserCircleIcon,
} from "@heroicons/react/24/outline";
import type { ComponentType, ReactNode, SVGProps } from "react";
import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import {
  createBot,
  deleteBot,
  deleteThread,
  getActivity,
  getBots,
  getReady,
  getSession,
  getThread,
  listThreads,
  postDisplayName,
  postSignIn,
  postSignOut,
  postStop,
  streamThreadMessage,
  streamThreadRetry,
  updateBot,
  type Account,
  type ActivityLine,
  type ApiDown,
  type ApiMessage,
  type Bot,
  type BotPatch,
  type Thread,
  type ThreadMessage,
  type ThreadWithMessages,
} from "../lib/api";
import {
  completeEmailLink,
  currentIdToken,
  emailLinkHref,
  readStoredEmail,
  sendEmailLink,
  signInWithGoogle,
  signOutFirebase,
} from "../lib/firebase-auth";
import { Integrations, type DriveReturn } from "./integrations";
import { Markdown } from "./markdown";
import { ProfilePanel } from "./profile-panel";
import { Files } from "./files";
import { Reports } from "./reports";
import { Settings } from "./settings";
import { BotAvatar, toneFor, type BotTone } from "./bot-avatar";
import { BotStrip } from "./bot-strip";
import { heartbeatText } from "./bot-text";
import { BotList } from "./bot-list";
import { BotSettings } from "./bot-settings";
import { AttachButton, AttachmentChips, plainBody, referenceLine, useAttachments } from "./attach";
import { VoiceButton } from "./voice-button";

function GoogleMark() {
  return (
    <svg viewBox="0 0 48 48" aria-hidden="true">
      <path
        fill="#FFC107"
        d="M43.611 20.083H42V20H24v8h11.303c-1.649 4.657-6.08 8-11.303 8-6.627 0-12-5.373-12-12s5.373-12 12-12c3.059 0 5.842 1.154 7.961 3.039l5.657-5.657C34.046 6.053 29.268 4 24 4 12.955 4 4 12.955 4 24s8.955 20 20 20 20-8.955 20-20c0-1.341-.138-2.65-.389-3.917z"
      />
      <path
        fill="#FF3D00"
        d="m6.306 14.691 6.571 4.819C14.655 15.108 18.961 12 24 12c3.059 0 5.842 1.154 7.961 3.039l5.657-5.657C34.046 6.053 29.268 4 24 4 16.318 4 9.656 8.337 6.306 14.691z"
      />
      <path
        fill="#4CAF50"
        d="M24 44c5.166 0 9.86-1.977 13.409-5.192l-6.19-5.238A11.91 11.91 0 0 1 24 36c-5.202 0-9.619-3.317-11.283-7.946l-6.522 5.025C9.505 39.556 16.227 44 24 44z"
      />
      <path
        fill="#1976D2"
        d="M43.611 20.083H42V20H24v8h11.303a12.04 12.04 0 0 1-4.087 5.571l.003-.002 6.19 5.238C36.971 39.205 44 34 44 24c0-1.341-.138-2.65-.389-3.917z"
      />
    </svg>
  );
}

function Mark() {
  return (
    <svg className="mark" viewBox="0 0 64 64" aria-hidden="true">
      <rect width="64" height="64" rx="14" fill="currentColor" />
      <path d="M42 0H50A14 14 0 0 1 64 14V22H50A8 8 0 0 1 42 14Z" fill="var(--mark)" />
      <path d="M18 18h22v7H26v6h12v7H26v10h-8z" fill="var(--paper)" />
    </svg>
  );
}

// What the agent is doing while it runs a tool. A new tool is one more line here.
function toolStatus(name: string): string {
  switch (name) {
    case "list_threads":
      return "Looking at your conversations";
    case "delete_thread":
      return "Deleting an older conversation";
    case "message_bot":
      return "Messaging another bot";
    case "list_bots":
      return "Looking at your bots";
    case "create_bot":
      return "Creating a bot";
    case "rename_bot":
    case "set_bot_job":
    case "set_heartbeat":
      return "Changing a bot";
    case "delete_bot":
      return "Deleting a bot";
    case "list_knowledge":
      return "Looking at your notes";
    case "search_knowledge":
      return "Searching your notes";
    case "read_knowledge":
      return "Reading your notes";
    case "write_knowledge":
    case "append_knowledge":
    case "edit_knowledge":
      return "Updating your notes";
    case "delete_knowledge":
      return "Deleting a note";
    case "delete_profile":
      return "Deleting your profile";
    case "list_abilities":
      return "Looking at abilities";
    case "write_ability":
      return "Saving an ability";
    case "delete_ability":
      return "Deleting an ability";
    case "list_schedules":
      return "Looking at your schedules";
    case "write_schedule":
      return "Saving a schedule";
    case "delete_schedule":
      return "Deleting a schedule";
    case "start_research":
      return "Starting research";
    case "cancel_research":
      return "Cancelling research";
    case "list_research_runs":
      return "Looking at research";
    case "list_reports":
      return "Looking at reports";
    case "rename_report":
      return "Renaming a report";
    case "delete_report":
      return "Deleting a report";
    default:
      return "Working on it";
  }
}

const SYSTEM_DOWN = "The system is down and repair is underway.";
const FAILED_REPLY = "That didn't go through.";
const UNAVAILABLE = "Sign-in is unavailable.";
const LINK_SENT = "Check your email for a sign-in link. Open it in this browser.";

type View = "checking" | "signed-out" | "link-email" | "ask-name" | "ready";

type BootResult = {
  down: boolean;
  view: Exclude<View, "checking">;
  notice: string | null;
  status: string | null;
  displayName: string | null;
  accountEmail: string | null;
  linkHref: string | null;
};

const QUIET: BootResult = {
  down: false,
  view: "signed-out",
  notice: null,
  status: null,
  displayName: null,
  accountEmail: null,
  linkHref: null,
};

let bootTask: Promise<BootResult> | null = null;

function threadsNewestFirst(threads: Thread[]): Thread[] {
  return [...threads].sort((left, right) => {
    if (left.created_at === right.created_at) return 0;
    return left.created_at < right.created_at ? 1 : -1;
  });
}

function retryTarget(current: ThreadMessage[]): string {
  let failureIndex = -1;
  for (let index = 0; index < current.length; index += 1) {
    const message = current[index];
    if (message !== undefined && message.kind === "failure") failureIndex = index;
  }
  if (failureIndex < 0) return crypto.randomUUID();
  for (let index = failureIndex - 1; index >= 0; index -= 1) {
    const message = current[index];
    if (message === undefined) continue;
    if (message.role === "person") break;
    if (message.role === "assistant" && message.kind === "chat") return message.id;
  }
  return crypto.randomUUID();
}

function applyRetryChunk(
  current: ThreadMessage[],
  assistantId: string,
  chunk: string,
  replace: boolean,
): ThreadMessage[] {
  if (current.some((message) => message.id === assistantId)) {
    return current.map((message) => {
      if (message.id !== assistantId) return message;
      return { ...message, body: replace ? chunk : message.body + chunk };
    });
  }
  const created: ThreadMessage = {
    id: assistantId,
    role: "assistant",
    kind: "chat",
    body: chunk,
    created_at: new Date().toISOString(),
  };
  const failureIndex = current.findIndex((message) => message.kind === "failure");
  if (failureIndex < 0) return [...current, created];
  return [...current.slice(0, failureIndex), created, ...current.slice(failureIndex)];
}

function threadSummary(thread: Thread): Thread {
  return {
    id: thread.id,
    name: thread.name,
    created_at: thread.created_at,
    working: thread.working,
    working_since: thread.working_since,
    working_kind: thread.working_kind,
    latest_message_at: thread.latest_message_at,
    botId: thread.botId,
  };
}

// A single thread's answer may not carry the list's fields, so the list's values stay.
function withListed(page: Thread, listed: Thread | undefined): Thread {
  return {
    ...threadSummary(page),
    working: listed?.working ?? page.working,
    working_since: listed ? listed.working_since : page.working_since,
    working_kind: listed ? listed.working_kind : page.working_kind,
    latest_message_at: listed?.latest_message_at ?? page.latest_message_at,
    botId: page.botId,
  };
}

// A bot's older conversations: its threads other than any bot's current one.
function olderOf(bot: Bot | null, bots: Bot[], threads: Thread[]): Thread[] {
  if (bot === null) return [];
  const current = new Set(bots.map((item) => item.currentThreadId));
  return threads.filter((thread) => !current.has(thread.id) && thread.botId === bot.id);
}

// A handoff or heartbeat line sits apart from the chat bubbles. A handoff draws the two bots,
// sender then receiver, with the message under them. A heartbeat is the bot's own wake line.
function EventLine({
  message,
  botName,
  botTone,
  toneOf,
}: {
  message: ThreadMessage;
  botName: string;
  botTone: BotTone;
  toneOf: (name: string) => BotTone;
}) {
  const peer = message.peerName ?? "another bot";
  if (message.kind === "heartbeat") {
    return (
      <div className="event-line" data-event="heartbeat">
        <p className="event-head">
          <BotAvatar name={botName} tone={botTone} size="sm" />
          {botName} woke on its heartbeat
        </p>
        <p className="event-body">{message.body}</p>
      </div>
    );
  }
  const incoming = message.kind === "handoff_in";
  const from = incoming ? { name: peer, tone: toneOf(peer) } : { name: botName, tone: botTone };
  const to = incoming ? { name: botName, tone: botTone } : { name: peer, tone: toneOf(peer) };
  return (
    <div className="event-line" data-event="handoff">
      <p className="event-head">
        <BotAvatar name={from.name} tone={from.tone} size="sm" />
        <span className="event-arrow" aria-hidden="true">
          &rarr;
        </span>
        <BotAvatar name={to.name} tone={to.tone} size="sm" />
        {incoming ? `Message from ${peer}` : `Messaged ${peer}`}
      </p>
      <p className="event-body">{message.body}</p>
    </div>
  );
}

// A reply: the bot's face beside a bubble. A long answer, such as a report, is a reading
// card instead, with a serif face and a wider measure.
function ReplyBubble({
  name,
  tone,
  long,
  children,
}: {
  name: string;
  tone: BotTone;
  long: boolean;
  children: ReactNode;
}) {
  return (
    <div className={long ? "message reply reading" : "message reply"}>
      <BotAvatar name={name} tone={tone} size="sm" />
      <div className="bubble">
        <span className="speaker">{name}</span>
        {children}
      </div>
    </div>
  );
}

// Answers at least this long are shown as a reading card.
const READING_MIN = 600;

const EVENT_KINDS = new Set(["handoff_in", "handoff_out", "heartbeat"]);

const POLL_MS = 20000;

function accountBoot(account: Account): BootResult {
  if (account.display_name === null || account.display_name.trim() === "") {
    return { ...QUIET, view: "ask-name", accountEmail: account.email };
  }
  return {
    ...QUIET,
    view: "ready",
    displayName: account.display_name,
    accountEmail: account.email,
  };
}

function clearLink(): void {
  window.history.replaceState(null, "", window.location.pathname);
}

async function exchangeToken(token: string): Promise<BootResult> {
  const result = await postSignIn(token);
  if (result.kind === "down") return { ...QUIET, down: true };
  if (result.kind === "message") {
    if (result.refused) await signOutFirebase();
    clearLink();
    return { ...QUIET, notice: result.message };
  }
  clearLink();
  return accountBoot(result.value);
}

async function runBoot(): Promise<BootResult> {
  try {
    const ready = await getReady();
    if (ready.kind === "down") return { ...QUIET, down: true };
    if (ready.kind === "message") return { ...QUIET, notice: ready.message };

    const session = await getSession();
    if (session.kind === "down") return { ...QUIET, down: true };
    if (session.kind === "value") {
      clearLink();
      return accountBoot(session.value);
    }
    if (!session.unauthorized) return { ...QUIET, notice: session.message };

    const href = await emailLinkHref();
    if (href) {
      const stored = readStoredEmail();
      if (!stored) return { ...QUIET, view: "link-email", linkHref: href };
      const finished = await completeEmailLink(stored, href);
      if (finished.kind === "token") return exchangeToken(finished.token);
      clearLink();
      if (finished.kind === "cancel") return QUIET;
      if (finished.kind === "unavailable") return { ...QUIET, notice: UNAVAILABLE };
      return { ...QUIET, notice: finished.message };
    }

    const current = await currentIdToken();
    if (current.kind === "token") return exchangeToken(current.token);
    if (current.kind === "message") return { ...QUIET, notice: current.message };
    return QUIET;
  } catch {
    return { ...QUIET, notice: "This could not be completed." };
  }
}

function bootOnce(): Promise<BootResult> {
  bootTask ??= runBoot();
  return bootTask;
}

// "4 min 12 s" for a run that has been going on for 252 seconds.
function elapsedText(since: string, now: number): string {
  const started = Date.parse(since);
  if (Number.isNaN(started)) return "";
  const seconds = Math.max(0, Math.floor((now - started) / 1000));
  const minutes = Math.floor(seconds / 60);
  if (minutes === 0) return `${seconds} s`;
  if (minutes < 60) return `${minutes} min ${seconds % 60} s`;
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

function domainOf(url: string | null): string {
  if (url === null) return "";
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
}

function ActivityText({ line }: { line: ActivityLine }) {
  return (
    <>
      <ActivityLineText line={line} />
      {line.model ? <span className="act-site">· {line.model}</span> : null}
    </>
  );
}

function ActivityLineText({ line }: { line: ActivityLine }) {
  if (line.kind === "search") {
    return <span className="act-text">Searched for “{line.text}”</span>;
  }
  if (line.kind === "skipped") {
    return <span className="act-text">Could not open {domainOf(line.text) || line.text}</span>;
  }
  if (line.kind === "plan" || line.kind === "write") {
    return <span className="act-text">{line.text}</span>;
  }
  const site = domainOf(line.url);
  return (
    <>
      <span className="act-text">{line.url === null ? `Read your note ${line.text}` : `Read ${line.text}`}</span>
      {site ? <span className="act-site">{site}</span> : null}
    </>
  );
}

const TITLE_WAIT_MS = 3000;
const ACTIVITY_POLL_MS = 5000;

const DETAIL_MAX = 140;

function shorten(text: string): string {
  const flat = text.replace(/\s+/g, " ").trim();
  return flat.length > DETAIL_MAX ? `${flat.slice(0, DETAIL_MAX - 1)}\u2026` : flat;
}

// What a run that writes no progress lines is doing, from the messages already in the thread.
function workDetail(kind: string | null, messages: ThreadMessage[]): WorkDetail {
  const last = (wanted: string) => {
    for (let index = messages.length - 1; index >= 0; index -= 1) {
      const message = messages[index];
      if (message !== undefined && message.kind === wanted) return message;
    }
    return null;
  };
  if (kind === "handoff") {
    const request = last("handoff_in");
    const peer = request?.peerName ?? "another bot";
    return {
      title: `Working on a request from ${peer}`,
      line: request === null ? null : shorten(request.body),
    };
  }
  if (kind === "heartbeat") {
    const wake = last("heartbeat");
    return { title: "Working on its own task", line: wake === null ? null : shorten(wake.body) };
  }
  if (kind === "schedule") return { title: "Running a scheduled task", line: null };
  if (kind === "research") return { title: "Research in progress", line: null };
  return { title: "Working in the background", line: null };
}

type WorkDetail = { title: string; line: string | null };

function WorkBanner({
  threadId,
  since,
  detail,
}: {
  threadId: string;
  since: string | null;
  detail: WorkDetail;
}) {
  const [now, setNow] = useState(() => Date.now());
  const [lines, setLines] = useState<ActivityLine[]>([]);
  const [open, setOpen] = useState(true);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  useEffect(() => {
    let alive = true;
    async function load() {
      const result = await getActivity(threadId);
      if (alive && result.kind === "value") setLines(result.value.items);
    }
    void load();
    const timer = window.setInterval(() => void load(), ACTIVITY_POLL_MS);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [threadId]);
  const title = detail.title;
  const latest = lines.length > 0 ? lines[lines.length - 1] : null;
  return (
    <div className="work-banner">
      <span className="work-dot" aria-hidden="true" />
      <div className="work-text">
        <p className="work-title" role="status">
          {title}
          {since ? <span className="work-time">{elapsedText(since, now)}</span> : null}
        </p>
        {latest && open ? (
          <p className="work-now">
            <ActivityText line={latest} />
          </p>
        ) : null}
        {!latest && detail.line !== null && open ? (
          <p className="work-now">{detail.line}</p>
        ) : null}
      </div>
      <button
        type="button"
        className="work-toggle"
        aria-expanded={open}
        aria-label={open ? "Minimize progress" : "Show progress"}
        onClick={() => setOpen((current) => !current)}
      >
        <ChevronDownIcon aria-hidden="true" />
      </button>
    </div>
  );
}

function readDriveReturn(): DriveReturn | null {
  if (typeof window === "undefined") return null;
  const value = new URLSearchParams(window.location.search).get("drive");
  return value === "connected" || value === "failed" ? value : null;
}

export function FolioApp() {
  const [view, setView] = useState<View>("checking");
  const [down, setDown] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [email, setEmail] = useState("");
  const [draftName, setDraftName] = useState("");
  const [displayName, setDisplayName] = useState<string | null>(null);
  const [accountEmail, setAccountEmail] = useState<string | null>(null);
  const [threads, setThreads] = useState<Thread[]>([]);
  const [threadsLoaded, setThreadsLoaded] = useState(false);
  const [bots, setBots] = useState<Bot[]>([]);
  // The selected bot. The open thread is its current conversation or one of its older ones.
  const [openBotId, setOpenBotId] = useState<string | null>(null);
  // The bot whose settings are open, if any.
  const [settingsBotId, setSettingsBotId] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ThreadMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [working, setWorking] = useState(false);
  const [toolLine, setToolLine] = useState<string | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [reportsOpen, setReportsOpen] = useState(false);
  const [driveReturn] = useState<DriveReturn | null>(readDriveReturn);
  const [integrationsOpen, setIntegrationsOpen] = useState(driveReturn !== null);
  const [filesOpen, setFilesOpen] = useState(false);
  // Only used below 900 px, where the sidebar is a menu that covers the page.
  const [railOpen, setRailOpen] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const linkHref = useRef<string | null>(null);
  const streamAbort = useRef<AbortController | null>(null);
  const stopping = useRef(false);
  const dialogRef = useRef<HTMLDivElement>(null);
  const composerText = useRef<HTMLTextAreaElement>(null);
  const messagePane = useRef<HTMLDivElement>(null);
  const requestGeneration = useRef(0);
  const acting = useRef(false);
  // The generation of the action that holds `acting`. An action lets go of it only while it is
  // still the holder, so a stream that was let go of cannot clear a newer action's hold.
  const actingFor = useRef<number | null>(null);
  const pollBusy = useRef(false);
  // Raised when the list is changed by a rename, create or delete, so an older poll answer is dropped.
  const listEdits = useRef(0);
  // What the page last knew about the open thread, to tell when something changed without it.
  const knownOpen = useRef<{ id: string; latest: string | null; working: boolean } | null>(null);
  const threadsRef = useRef<Thread[]>([]);
  const botsRef = useRef<Bot[]>([]);
  const openBotIdRef = useRef<string | null>(null);

  // Google sends the person back to /?drive=connected or /?drive=failed. The shell shows the page that
  // explains it, then removes the value so a reload does not repeat the line.
  useEffect(() => {
    if (driveReturn === null) return;
    const params = new URLSearchParams(window.location.search);
    params.delete("drive");
    const query = params.toString();
    window.history.replaceState(
      null,
      "",
      `${window.location.pathname}${query === "" ? "" : `?${query}`}${window.location.hash}`,
    );
  }, [driveReturn]);
  const messagesRef = useRef<ThreadMessage[]>([]);
  const openIdRef = useRef<string | null>(null);
  // Set when messages are reloaded while the person has scrolled up, so the view stays put.
  const keepScroll = useRef(false);

  function applyBoot(result: BootResult) {
    setDown(result.down);
    setView(result.view);
    setNotice(result.notice);
    setStatus(result.status);
    setDisplayName(result.displayName);
    setAccountEmail(result.accountEmail);
    linkHref.current = result.linkHref;
  }

  const endSession = useCallback(async (message: string | null, stillActive: () => boolean) => {
    requestGeneration.current += 1;
    streamAbort.current?.abort();
    acting.current = false;
    actingFor.current = null;
    setStreaming(false);
    setWorking(false);
    setToolLine(null);
    setNotice(message);
    await signOutFirebase();
    if (!stillActive()) return;
    setDisplayName(null);
    setAccountEmail(null);
    setThreads([]);
    setBots([]);
    setOpenBotId(null);
    setSettingsBotId(null);
    setOpenId(null);
    setMessages([]);
    setDraft("");
    setThreadsLoaded(false);
    setPending(false);
    setSettingsOpen(false);
    setProfileOpen(false);
    setReportsOpen(false);
    setIntegrationsOpen(false);
    setFilesOpen(false);
    setView("signed-out");
  }, []);

  const settingsSignedOut = useCallback(
    (message: string | null) => void endSession(message, () => true),
    [endSession],
  );
  const settingsDown = useCallback(() => setDown(true), []);
  const attach = useAttachments({ onSignedOut: settingsSignedOut, onDown: settingsDown }, openId);
  const named = view === "ready" && displayName !== null && displayName !== "";

  useEffect(() => {
    let cancelled = false;
    void bootOnce().then((result) => {
      if (!cancelled) applyBoot(result);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!down) return;
    dialogRef.current?.focus();
  }, [down]);

  useEffect(() => {
    // Keyed on whether a name exists, so saving a new name in settings does not reload the threads.
    if (!named) return;
    const generation = ++requestGeneration.current;
    let active = true;
    void (async () => {
      // The bots first: reading them can make a bot's missing current thread, which the
      // thread list then includes.
      const listedBots = await getBots();
      const listed = listedBots.kind === "value" ? await listThreads() : listedBots;
      if (!active || requestGeneration.current !== generation) return;
      const failed = listedBots.kind !== "value" ? listedBots : listed.kind !== "value" ? listed : null;
      if (failed !== null && failed.kind === "down") {
        setDown(true);
        setThreadsLoaded(true);
        return;
      }
      if (failed !== null && failed.kind === "message") {
        if (failed.unauthorized) {
          await endSession(failed.message, () => active);
          return;
        }
        setNotice(failed.message);
        setThreads([]);
        setBots([]);
        setOpenBotId(null);
        setOpenId(null);
        setMessages([]);
        setThreadsLoaded(true);
        return;
      }
      if (listedBots.kind !== "value" || listed.kind !== "value") return;
      setThreads(listed.value);
      setBots(listedBots.value);
      // The first bot is the account's oldest, Folio, unless it was renamed.
      const first = listedBots.value[0];
      if (first === undefined) {
        setOpenBotId(null);
        setOpenId(null);
        setMessages([]);
        setThreadsLoaded(true);
        return;
      }
      setOpenBotId(first.id);
      const opened = await getThread(first.currentThreadId);
      if (!active || requestGeneration.current !== generation) return;
      if (opened.kind === "down") {
        setDown(true);
        setThreadsLoaded(true);
        return;
      }
      if (opened.kind === "message") {
        if (opened.unauthorized) {
          await endSession(opened.message, () => active);
          return;
        }
        setNotice(opened.message);
        setOpenId(null);
        setMessages([]);
        setThreadsLoaded(true);
        return;
      }
      const page = opened.value;
      setThreads((current) =>
        current.some((thread) => thread.id === page.id)
          ? current.map((thread) => (thread.id === page.id ? withListed(page, thread) : thread))
          : [...current, threadSummary(page)],
      );
      setOpenId(page.id);
      setMessages(page.messages);
      setThreadsLoaded(true);
    })();
    return () => {
      active = false;
    };
  }, [named, endSession]);

  useEffect(() => {
    threadsRef.current = threads;
    messagesRef.current = messages;
    openIdRef.current = openId;
    botsRef.current = bots;
    openBotIdRef.current = openBotId;
  });

  // True when the thread's messages were loaded again. A failure or a skipped load is false,
  // so the caller can leave its record of the thread unchanged and try again later.
  const reloadOpen = useCallback(
    async (threadId: string): Promise<boolean> => {
      const generation = requestGeneration.current;
      const pane = messagePane.current;
      const atBottom = pane === null || pane.scrollHeight - pane.scrollTop - pane.clientHeight < 40;
      const page = await getThread(threadId);
      if (requestGeneration.current !== generation || acting.current) return false;
      if (page.kind === "value") {
        keepScroll.current = !atBottom;
        setMessages(page.value.messages);
        setReloadKey((key) => key + 1);
        return true;
      }
      if (page.kind === "down") setDown(true);
      else if (page.unauthorized) await endSession(page.message, () => true);
      return false;
    },
    [endSession],
  );

  useEffect(() => {
    const open = threadsRef.current.find((thread) => thread.id === openId);
    knownOpen.current =
      open === undefined
        ? null
        : { id: open.id, latest: open.latest_message_at, working: open.working };
  }, [openId]);

  useEffect(() => {
    if (!named) return;
    let active = true;
    async function poll() {
      if (pollBusy.current || document.visibilityState === "hidden") return;
      pollBusy.current = true;
      const edits = listEdits.current;
      try {
        const [listedBots, listed] = await Promise.all([getBots(), listThreads()]);
        if (!active) return;
        if (listed.kind === "value") {
          if (listEdits.current !== edits) return;
          setThreads(listed.value);
          const freshBots = listedBots.kind === "value" ? listedBots.value : botsRef.current;
          if (listedBots.kind === "value") setBots(listedBots.value);
          const id = openIdRef.current;
          const now = listed.value.find((thread) => thread.id === id);
          const before = knownOpen.current;
          // A turn of the person's own records its result itself, so it is left alone here.
          if (acting.current || id === null) return;
          if (now === undefined) {
            // Deleted elsewhere, with its bot or as an older conversation. Show the bot's own
            // conversation, or the first bot's when the bot is gone.
            const generation = ++requestGeneration.current;
            knownOpen.current = null;
            setDraft("");
            setToolLine(null);
            const fallback =
              freshBots.find((bot) => bot.id === openBotIdRef.current) ?? freshBots[0] ?? null;
            setOpenBotId(fallback?.id ?? null);
            const page = fallback === null ? null : await getThread(fallback.currentThreadId);
            if (!active || requestGeneration.current !== generation) return;
            if (page !== null && page.kind === "value") {
              setOpenId(page.value.id);
              setMessages(page.value.messages);
            } else {
              setOpenId(null);
              setMessages([]);
            }
            return;
          }
          const changed =
            before !== null &&
            before.id === now.id &&
            (before.latest !== now.latest_message_at || (before.working && !now.working));
          // The record moves on only after the reload worked, so a failed one is tried again.
          if (changed && !(await reloadOpen(now.id))) return;
          if (openIdRef.current === now.id) {
            knownOpen.current = { id: now.id, latest: now.latest_message_at, working: now.working };
          }
          return;
        }
        if (listed.kind === "down") setDown(true);
        else if (listed.unauthorized) await endSession(listed.message, () => active);
      } finally {
        pollBusy.current = false;
      }
    }
    const timer = setInterval(() => void poll(), POLL_MS);
    // The timer skips while hidden, so catch up once when the page comes back.
    const onVisible = () => {
      if (document.visibilityState === "visible") void poll();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      active = false;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [named, endSession, reloadOpen]);

  useEffect(() => {
    const pane = messagePane.current;
    if (!pane) return;
    if (keepScroll.current) {
      keepScroll.current = false;
      return;
    }
    pane.scrollTop = pane.scrollHeight;
  }, [messages, openId]);

  async function onGoogle() {
    setPending(true);
    setNotice(null);
    setStatus(null);
    try {
      const result = await signInWithGoogle();
      if (result.kind === "token") {
        applyBoot(await exchangeToken(result.token));
        return;
      }
      if (result.kind === "cancel") return;
      setNotice(result.kind === "unavailable" ? UNAVAILABLE : result.message);
    } finally {
      setPending(false);
    }
  }

  async function onEmail(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = email.trim();
    if (trimmed === "") {
      setNotice("Enter an email address.");
      return;
    }
    setPending(true);
    setNotice(null);
    try {
      const href = linkHref.current;
      if (href) {
        const finished = await completeEmailLink(trimmed, href);
        if (finished.kind === "token") {
          applyBoot(await exchangeToken(finished.token));
          return;
        }
        clearLink();
        linkHref.current = null;
        setProfileOpen(false);
        setReportsOpen(false);
    setFilesOpen(false);
        setView("signed-out");
        if (finished.kind === "cancel") return;
        setNotice(finished.kind === "unavailable" ? UNAVAILABLE : finished.message);
        return;
      }
      const sent = await sendEmailLink(trimmed);
      if (sent.kind === "sent") {
        setStatus(LINK_SENT);
        return;
      }
      setNotice(sent.kind === "unavailable" ? UNAVAILABLE : sent.message);
    } finally {
      setPending(false);
    }
  }

  async function onName(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setNotice(null);
    try {
      const result = await postDisplayName(draftName.trim());
      if (result.kind === "down") {
        setDown(true);
        return;
      }
      if (result.kind === "message") {
        if (result.unauthorized) await endSession(result.message, () => true);
        else setNotice(result.message);
        return;
      }
      const saved = result.value.display_name;
      setAccountEmail(result.value.email);
      if (saved === null || saved.trim() === "") {
        setView("ask-name");
        return;
      }
      setDisplayName(saved);
      setDraftName("");
      setView("ready");
    } finally {
      setPending(false);
    }
  }

  async function onSignOut() {
    setPending(true);
    setNotice(null);
    try {
      const result = await postSignOut();
      if (result.kind === "down") {
        setDown(true);
        return;
      }
      if (result.kind === "message") {
        setNotice(result.message);
        return;
      }
      await endSession(null, () => true);
      setDraftName("");
      setStatus(null);
      setEmail("");
      linkHref.current = null;
    } finally {
      setPending(false);
    }
  }

  async function showChatError(result: ApiDown | ApiMessage) {
    if (result.kind === "down") {
      setDown(true);
      return;
    }
    if (result.unauthorized) {
      await endSession(result.message, () => true);
      return;
    }
    setNotice(result.message);
  }

  function remember(page: ThreadWithMessages, botId: string) {
    setThreads((current) => {
      const exists = current.some((thread) => thread.id === page.id);
      if (!exists) return [...current, { ...threadSummary(page), botId }];
      return current.map((thread) =>
        thread.id === page.id ? withListed(page, thread) : thread,
      );
    });
    setOpenBotId(botId);
    setOpenId(page.id);
    setMessages(page.messages);
  }

  // Shows a thread of a bot: its current conversation, or one of its older ones.
  async function onOpenThread(id: string, botId: string) {
    if (pending || id === openId) return;
    if (acting.current) {
      // Another open is on its way, so this one waits for the person's next click.
      if (streamAbort.current === null) return;
      // A reply is streaming into the thread being left. Let go of it: the reply goes on at
      // the server and is kept with its thread.
      releaseStream();
    }
    acting.current = true;
    const generation = ++requestGeneration.current;
    actingFor.current = generation;
    setPending(true);
    setNotice(null);
    try {
      const result = await getThread(id);
      if (requestGeneration.current !== generation) return;
      if (result.kind !== "value") {
        await showChatError(result);
        return;
      }
      remember(result.value, botId);
      setDraft("");
      setToolLine(null);
    } finally {
      letGo(generation);
      if (requestGeneration.current === generation) setPending(false);
    }
  }

  function onOpenBot(botId: string) {
    const bot = bots.find((item) => item.id === botId);
    if (bot === undefined) return;
    if (bot.currentThreadId === openId) {
      setOpenBotId(bot.id);
      return;
    }
    void onOpenThread(bot.currentThreadId, bot.id);
  }

  async function refreshBots() {
    const listed = await getBots();
    if (listed.kind === "value") setBots(listed.value);
  }

  async function refreshThreads(threadId: string, generation: number) {
    // A turn can create, rename or delete a bot, so the bots are read again too.
    void refreshBots();
    const listed = await listThreads();
    if (listed.kind !== "value") {
      if (requestGeneration.current === generation) await showChatError(listed);
      return;
    }
    listEdits.current += 1;
    setThreads(listed.value);
    const turned = listed.value.find((t) => t.id === threadId);
    if (
      turned !== undefined &&
      requestGeneration.current === generation &&
      openIdRef.current === threadId
    ) {
      // A scheduled run may have written into this thread while the turn was running.
      const shownNewest = Math.max(
        0,
        ...messagesRef.current.map((message) => Date.parse(message.created_at) || 0),
      );
      const newest = turned.latest_message_at === null ? 0 : Date.parse(turned.latest_message_at);
      const behind = Number.isFinite(newest) && newest > shownNewest;
      if (!behind || (await reloadOpen(threadId))) {
        knownOpen.current = {
          id: turned.id,
          latest: turned.latest_message_at,
          working: turned.working,
        };
      }
    }
    // The thread can be gone with its bot, deleted from another bot's chat.
    if (requestGeneration.current === generation && !listed.value.some((t) => t.id === threadId)) {
      setOpenId(null);
      setMessages([]);
    }
  }

  // A refusal the person can fix is shown by the control. Anything else goes to the shared handler.
  async function refusal(result: ApiDown | ApiMessage): Promise<string | null> {
    if (result.kind === "message" && !result.unauthorized) return result.message;
    await showChatError(result);
    return null;
  }

  function letGo(generation: number) {
    if (actingFor.current !== generation) return;
    acting.current = false;
    actingFor.current = null;
  }

  // Stops reading a reply that is streaming into the open thread, and frees the chat at once.
  // The generation bump makes the stream's late callbacks and its finally leave the page alone:
  // each callback returns when the generation moved on, and the finally clears `acting` only
  // while the stream is still the holder (see letGo).
  function releaseStream() {
    requestGeneration.current += 1;
    streamAbort.current?.abort();
    streamAbort.current = null;
    acting.current = false;
    actingFor.current = null;
    setStreaming(false);
    setWorking(false);
    setToolLine(null);
  }

  // Clears the open thread, stopping a reply that is still being typed into it.
  function closeOpen() {
    releaseStream();
    setOpenId(null);
    setMessages([]);
    setDraft("");
  }

  async function onDeleteOlder(id: string): Promise<string | null> {
    const result = await deleteThread(id);
    if (result.kind !== "value") return refusal(result);
    listEdits.current += 1;
    setThreads((current) => current.filter((thread) => thread.id !== id));
    if (id === openId) {
      // Back to the bot's own conversation.
      closeOpen();
      const bot = bots.find((item) => item.id === openBotId);
      if (bot !== undefined) void onOpenThread(bot.currentThreadId, bot.id);
    }
    return null;
  }

  async function onCreateBot(name: string, job: string): Promise<string | null> {
    const result = await createBot(name, job);
    if (result.kind !== "value") return refusal(result);
    const made = result.value;
    listEdits.current += 1;
    setBots((current) => [...current.filter((bot) => bot.id !== made.id), made]);
    go("chat");
    await onOpenThread(made.currentThreadId, made.id);
    return null;
  }

  async function onSaveBot(botId: string, patch: BotPatch): Promise<string | null> {
    const result = await updateBot(botId, patch);
    if (result.kind !== "value") return refusal(result);
    const saved = result.value;
    listEdits.current += 1;
    setBots((current) => current.map((bot) => (bot.id === saved.id ? saved : bot)));
    return null;
  }

  async function onDeleteBot(botId: string): Promise<string | null> {
    const result = await deleteBot(botId);
    if (result.kind !== "value") return refusal(result);
    const gone = bots.find((bot) => bot.id === botId);
    const remaining = bots.filter((bot) => bot.id !== botId);
    listEdits.current += 1;
    setBots(remaining);
    // Its conversation and older conversations went with it.
    setThreads((current) =>
      current.filter((thread) => thread.botId !== botId && thread.id !== gone?.currentThreadId),
    );
    setSettingsBotId(null);
    if (botId === openBotId) {
      closeOpen();
      const next = remaining[0];
      setOpenBotId(next?.id ?? null);
      if (next !== undefined) void onOpenThread(next.currentThreadId, next.id);
    }
    return null;
  }

  async function sendDraft(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault();
    const typed = draft;
    const sentFiles = attach.ready;
    if (typed.trim() === "" && sentFiles.length === 0) return;
    if (openId === null || acting.current || pending || streaming || attach.busy) return;
    // An older conversation is read-only. The server refuses a message to it as well.
    if (!bots.some((bot) => bot.currentThreadId === openId)) return;
    // The message names each attached file, so the assistant knows which stored file is meant.
    const text =
      sentFiles.length === 0
        ? typed
        : `${typed.trim() === "" ? "" : `${typed.trimEnd()}\n\n`}${referenceLine(sentFiles)}`;
    const threadId = openId;
    acting.current = true;
    const generation = ++requestGeneration.current;
    actingFor.current = generation;
    const controller = new AbortController();
    streamAbort.current = controller;
    setNotice(null);
    const personId = crypto.randomUUID();
    const assistantId = crypto.randomUUID();
    let opened = false;
    // Show the message and the working dots now. They are undone if the server refuses the send.
    setDraft("");
    attach.clear();
    setMessages((current) => [
      ...current,
      {
        id: personId,
        role: "person",
        kind: "chat",
        body: text,
        created_at: new Date().toISOString(),
      },
    ]);
    setWorking(true);
    try {
      const result = await streamThreadMessage(
        threadId,
        text,
        controller.signal,
        () => {
          if (requestGeneration.current !== generation) return;
          opened = true;
          setStreaming(() => requestGeneration.current === generation);
        },
        (chunk) => {
          if (requestGeneration.current !== generation) return;
          setWorking(false);
          setToolLine(null);
          setMessages((current) => {
            if (requestGeneration.current !== generation) return current;
            if (!current.some((message) => message.id === assistantId)) {
              return [
                ...current,
                {
                  id: assistantId,
                  role: "assistant",
                  kind: "chat",
                  body: chunk,
                  created_at: new Date().toISOString(),
                },
              ];
            }
            return current.map((message) =>
              message.id === assistantId ? { ...message, body: message.body + chunk } : message,
            );
          });
        },
        (name) => {
          if (requestGeneration.current !== generation) return;
          setToolLine(toolStatus(name));
          setWorking(true);
        },
      );
      if (requestGeneration.current !== generation) return;
      if (result.kind === "done" || result.kind === "closed") return;
      if (opened && result.kind === "message") return;
      if (result.kind === "failed") {
        setWorking(false);
        setToolLine(null);
        setMessages((current) => {
          if (requestGeneration.current !== generation) return current;
          return [
            ...current,
            {
              id: crypto.randomUUID(),
              role: "assistant",
              kind: "failure",
              body: FAILED_REPLY,
              created_at: new Date().toISOString(),
            },
          ];
        });
        return;
      }
      if (!opened) {
        // The server refused the send, so nothing was stored. Take the message back out.
        setMessages((current) => current.filter((message) => message.id !== personId));
        setDraft((current) => (current === "" ? typed : current));
        attach.restore(sentFiles);
      }
      setWorking(false);
      setToolLine(null);
      await showChatError(result);
    } finally {
      if (streamAbort.current === controller) streamAbort.current = null;
      letGo(generation);
      if (requestGeneration.current === generation) {
        setStreaming(false);
        setWorking(false);
        setToolLine(null);
      }
      void refreshThreads(threadId, generation);
      // A new thread is titled just after its first reply, so look once more shortly after.
      const shown = threadsRef.current.find((thread) => thread.id === threadId);
      if (shown === undefined || shown.name === "New thread") {
        window.setTimeout(() => void refreshThreads(threadId, generation), TITLE_WAIT_MS);
      }
      setReloadKey((key) => key + 1);
    }
  }

  async function onRetry() {
    if (openId === null || acting.current || pending || streaming) return;
    if (!bots.some((bot) => bot.currentThreadId === openId)) return;
    if (!messages.some((message) => message.kind === "failure")) return;
    const threadId = openId;
    const assistantId = retryTarget(messages);
    acting.current = true;
    const generation = ++requestGeneration.current;
    actingFor.current = generation;
    const controller = new AbortController();
    streamAbort.current = controller;
    setNotice(null);
    let opened = false;
    let first = true;
    try {
      const result = await streamThreadRetry(
        threadId,
        controller.signal,
        () => {
          if (requestGeneration.current !== generation) return;
          opened = true;
          setStreaming(() => requestGeneration.current === generation);
        },
        (chunk) => {
          if (requestGeneration.current !== generation) return;
          const replace = first;
          first = false;
          setWorking(false);
          setToolLine(null);
          setMessages((current) => {
            if (requestGeneration.current !== generation) return current;
            return applyRetryChunk(current, assistantId, chunk, replace);
          });
        },
        (name) => {
          if (requestGeneration.current !== generation) return;
          setToolLine(toolStatus(name));
          setWorking(true);
        },
      );
      if (requestGeneration.current !== generation) return;
      if (result.kind === "done" && first) {
        const page = await getThread(threadId);
        if (requestGeneration.current !== generation) return;
        if (page.kind === "value") {
          setMessages(page.value.messages);
          return;
        }
      }
      if (result.kind === "done") {
        setMessages((current) => current.filter((message) => message.kind !== "failure"));
        return;
      }
      if (result.kind === "closed" || result.kind === "failed") return;
      if (opened && result.kind === "message") return;
      await showChatError(result);
    } finally {
      if (streamAbort.current === controller) streamAbort.current = null;
      letGo(generation);
      if (requestGeneration.current === generation) {
        setStreaming(false);
        setWorking(false);
        setToolLine(null);
      }
      void refreshThreads(threadId, generation);
      setReloadKey((key) => key + 1);
    }
  }

  async function onStop() {
    if (openId === null || stopping.current) return;
    stopping.current = true;
    const threadId = openId;
    const generation = requestGeneration.current;
    try {
      const result = await postStop(threadId);
      if (result.kind === "value" || requestGeneration.current !== generation) return;
      await showChatError(result);
    } finally {
      stopping.current = false;
    }
  }

  function addTranscript(text: string) {
    setDraft((current) => (current.trim() === "" ? text : `${current.trimEnd()} ${text}`));
    composerText.current?.focus();
  }

  function onComposerKey(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key !== "Enter" || event.shiftKey) return;
    // Safari reports the IME confirm as Enter.
    if (event.nativeEvent.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    void sendDraft();
  }

  function leaveLink() {
    clearLink();
    linkHref.current = null;
    setNotice(null);
    setProfileOpen(false);
    setReportsOpen(false);
    setFilesOpen(false);
    setView("signed-out");
  }

  function holdFocus(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Tab") event.preventDefault();
  }

  type Page = "chat" | "reports" | "files" | "profile" | "integrations" | "settings";

  // One page at a time. Leaving a page is choosing another one in the sidebar.
  function go(next: Page) {
    setSettingsOpen(next === "settings");
    setReportsOpen(next === "reports");
    setFilesOpen(next === "files");
    setProfileOpen(next === "profile");
    setIntegrationsOpen(next === "integrations");
    setRailOpen(false);
  }

  const signedIn = view === "ask-name" || view === "ready";
  const landing = view === "signed-out" || view === "link-email";
  const visibleThreads = threadsNewestFirst(threads);
  const openThread = visibleThreads.find((thread) => thread.id === openId) ?? null;
  const openBot = bots.find((bot) => bot.id === openBotId) ?? null;
  const settingsBot = bots.find((bot) => bot.id === settingsBotId) ?? null;
  const olderThreads = olderOf(openBot, bots, visibleThreads);
  // The open thread is an older conversation when it is no bot's current one.
  const readOnly = openThread !== null && !bots.some((bot) => bot.currentThreadId === openThread.id);
  const speaker = openBot?.name ?? "Folio";
  const speakerTone = toneFor(openBot?.id ?? speaker);
  // A peer on a handoff line is known by name only, so look its colour up from the bots we have.
  const toneOfName = (name: string): BotTone => toneFor(bots.find((bot) => bot.name === name)?.id ?? name);
  const page: Page = settingsOpen
    ? "settings"
    : reportsOpen
      ? "reports"
      : filesOpen
        ? "files"
        : profileOpen
          ? "profile"
          : integrationsOpen
            ? "integrations"
            : "chat";
  const initials =
    (displayName ?? "")
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((word) => word[0]?.toUpperCase() ?? "")
      .join("") || "F";
  const navItems: { id: Exclude<Page, "chat">; label: string; icon: ComponentType<SVGProps<SVGSVGElement>> }[] = [
    { id: "reports", label: "Reports", icon: DocumentTextIcon },
    { id: "files", label: "Files", icon: FolderIcon },
    { id: "profile", label: "Profile", icon: UserCircleIcon },
    { id: "integrations", label: "Integrations", icon: PuzzlePieceIcon },
    { id: "settings", label: "Settings", icon: Cog6ToothIcon },
  ];

  return (
    <>
      <div className="app" inert={down}>
        {landing ? (
          <div className="landing-page">
          <header className="landing-nav">
            <span className="wordmark">
              <Mark />
              Folio
            </span>
            <a className="landing-link" href="#what-folio-does">
              What Folio does
            </a>
          </header>
          <div className="landing">
            <section className="landing-hero" aria-labelledby="hero-h">
              <h1 id="hero-h">Meet your team of private AI bots.</h1>
              <p className="landing-lead">
                Folio is an invite-only AI assistant. You make named bots, give each one a job,
                and let them research, keep notes, hand work to each other and work on a schedule.
                Everything stays in your own account.
              </p>
              <div className="landing-body">
                {notice ? (
                  <p role="alert" className="notice">
                    {notice}
                  </p>
                ) : null}
                {status ? (
                  <p role="status" className="status">
                    {status}
                  </p>
                ) : null}
                {view === "signed-out" ? (
                  <>
                    <button
                      type="button"
                      className="google"
                      onClick={() => void onGoogle()}
                      disabled={pending}
                    >
                      <GoogleMark />
                      Continue with Google
                    </button>
                    <p className="divider">or use your email</p>
                  </>
                ) : (
                  <p className="hint">Enter the email address the link was sent to.</p>
                )}
                <form className="email-form" onSubmit={(event) => void onEmail(event)} aria-busy={pending}>
                  <input
                    id="email"
                    name="email"
                    type="email"
                    autoComplete="email"
                    autoCapitalize="none"
                    autoCorrect="off"
                    inputMode="email"
                    placeholder="you@example.com"
                    aria-label="Email"
                    required
                    value={email}
                    onChange={(event) => setEmail(event.target.value)}
                  />
                  <button type="submit" disabled={pending}>
                    {view === "link-email" ? "Continue" : "Email me a link"}
                  </button>
                </form>
                {view === "link-email" ? (
                  <button type="button" className="text-button" onClick={leaveLink} disabled={pending}>
                    Use another sign-in
                  </button>
                ) : null}
                <p className="fine">Folio is invite only. Only approved email addresses can sign in.</p>
              </div>
            </section>
            <section className="landing-team" aria-labelledby="team-h">
              <h2 id="team-h">An example team</h2>
              <p className="section-lead">Each bot has a name and a job. When one needs another, it passes the work on, and both conversations show it.</p>
              <div className="team-row" role="list">
                <article className="team-card" role="listitem">
                  <BotAvatar name="Voyager" tone={2} size="lg" />
                  <h3>Voyager</h3>
                  <p>Plans trips and remembers your dates.</p>
                  <p className="team-say">Can you check scam safety for Osaka?</p>
                </article>
                <p className="team-pass" aria-hidden="true">
                  <span>hands off</span>
                  <span className="team-arrow">&rarr;</span>
                </p>
                <article className="team-card" role="listitem">
                  <BotAvatar name="Scout" tone={3} size="lg" />
                  <h3>Scout</h3>
                  <p>Reads the web and writes cited reports.</p>
                  <p className="team-say">On it. Reading source 9 of 14.</p>
                </article>
                <article className="team-card" role="listitem">
                  <BotAvatar name="Ledger" tone={4} size="lg" />
                  <h3>Ledger</h3>
                  <p>Wakes every morning and checks your notes.</p>
                  <p className="team-say">Nothing new. Back to sleep.</p>
                </article>
              </div>
            </section>
            <section className="landing-report" aria-labelledby="report-h">
              <h2 id="report-h">A finished report</h2>
              <p className="section-lead">Research ends in a report with numbered sources, shown here as an example.</p>
              <article className="sample">
                <p className="sample-meta">
                  <span className="chip">Example report</span>12 sources opened, 9 cited
                </p>
                <h3>Do 4-day work weeks hold up for small teams?</h3>
                <p>
                  Across the pilots Folio read, most small teams{" "}
                  <mark>kept output level while cutting hours</mark>
                  <sup>1</sup>, though results were weaker where work depends on customer coverage
                  <sup>2</sup>.
                </p>
                <p>
                  Reported gains were mostly <mark>fewer sick days and lower turnover</mark>
                  <sup>3</sup>. Two sources disagree on how long the effect lasts<sup>4</sup>.
                </p>
                <ol>
                  <li>
                    <b>Four Day Week pilot results</b>, 4dayweek.com
                  </li>
                  <li>
                    <b>Coverage limits in service teams</b>, hbr.org
                  </li>
                  <li>
                    <b>Turnover after a shorter week</b>, nber.org
                  </li>
                  <li>
                    <b>Do the gains last?</b>, economist.com
                  </li>
                </ol>
              </article>
            </section>
          </div>
          <div className="landing-more">
            <section id="what-folio-does" aria-labelledby="more-h">
              <h2 id="more-h">What Folio does</h2>
              <p className="more-lead">
                Folio is built for one person at a time. It reads, remembers, researches and
                schedules for you. You see which model is running, and Folio picks it.
              </p>
              <ul className="features">
                <li>
                  <h3>Bots with a job</h3>
                  <p>Your account starts with one bot named Folio. Add more, up to 20. Each has a name, a job you write, one continuous conversation and its own notes.</p>
                </li>
                <li>
                  <h3>Bots that work together</h3>
                  <p>A bot can send a message to another bot to pass work on. Both conversations show it. Notes can be shared with every bot or kept private to one, and a bot never sees another bot&apos;s private notes.</p>
                </li>
                <li>
                  <h3>Heartbeat</h3>
                  <p>Turn it on for a bot and it wakes every 30 minutes, hourly, or up to once a day. It checks its notes and conversation and decides to sleep or to work, so it can work while you are away. It is off by default.</p>
                </li>
                <li>
                  <h3>Deep research</h3>
                  <p>Ask for a report. Folio agrees a short plan with you, searches the web, reads up to 20 sources and writes a report with a numbered source list. Download it as Markdown, PDF or DOCX, or save it to a Folio folder in your Google Drive.</p>
                </li>
                <li>
                  <h3>Schedules</h3>
                  <p>Say in the chat when something should happen. The bot does it on time and leaves the result in its conversation or as a report.</p>
                </li>
                <li>
                  <h3>Notes that last</h3>
                  <p>Each bot keeps notes about you and your work as plain Markdown. You read them on the Profile page and change them by telling a bot.</p>
                </li>
                <li>
                  <h3>Files and Google Drive</h3>
                  <p>Upload PDFs, text, spreadsheets and images. Pick a file in Google Drive and Folio keeps a private read-only copy. Folio writes to Drive only when you save a report, into a folder called Folio.</p>
                </li>
                <li>
                  <h3>Voice</h3>
                  <p>Speak instead of typing. The words appear in the message box for you to check before you send. The audio is not kept.</p>
                </li>
                <li>
                  <h3>Reads the web, sends nothing</h3>
                  <p>Research opens pages in a real browser, so pages that need scripts still read. Folio does not fill in or send forms on websites for you.</p>
                </li>
              </ul>
            </section>
            <section aria-labelledby="who-h">
              <h2 id="who-h">Who it is for</h2>
              <p className="more-lead">
                People who want one assistant for ongoing work, such as a research bot, a planning
                bot and a bot that watches a topic each morning. Accounts are personal. No one else
                can read your conversations, files or notes.
              </p>
            </section>
            <section aria-labelledby="open-h">
              <h2 id="open-h">Invite only</h2>
              <p className="more-lead">
                Only approved email addresses can sign in, with Google or a link sent to your email.
                Folio has no passwords. Each account has a usage limit, and deleting your account
                removes your data at once.
              </p>
            </section>
          </div>
          <p className="landing-foot">
            Your conversations are private to your account. <a href="/privacy">Privacy policy</a>
          </p>
          </div>
        ) : named && displayName !== null ? (
          <div className="desk" data-rail={railOpen ? "open" : "closed"}>
            <aside className="rail" id="rail">
              <span className="wordmark">
                <Mark />
                Folio
              </span>
              <BotList
                bots={bots}
                openBotId={openBotId}
                openThreadId={openId}
                older={olderThreads}
                disabled={pending}
                onOpen={(id) => {
                  go("chat");
                  onOpenBot(id);
                }}
                onOpenOlder={(id) => {
                  go("chat");
                  if (openBotId !== null) void onOpenThread(id, openBotId);
                }}
                onSettings={setSettingsBotId}
                onCreate={onCreateBot}
                onDeleteOlder={onDeleteOlder}
              />
              <nav aria-label="Account">
                {navItems.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className="nav-item"
                    aria-current={page === item.id ? "page" : undefined}
                    onClick={() => go(item.id)}
                  >
                    <item.icon aria-hidden="true" />
                    {item.label}
                  </button>
                ))}
              </nav>
              <div className="who">
                <span className="avatar" aria-hidden="true">
                  {initials}
                </span>
                <div className="who-text">
                  <p className="account-name">{displayName}</p>
                  {accountEmail ? <p className="mail">{accountEmail}</p> : null}
                </div>
                <button
                  type="button"
                  className="sign-out"
                  onClick={() => void onSignOut()}
                  disabled={pending}
                >
                  <ArrowRightStartOnRectangleIcon aria-hidden="true" />
                  Sign out
                </button>
              </div>
            </aside>
            <main className="main">
              <div className="mobilebar">
                <button
                  type="button"
                  className="menu-button"
                  aria-expanded={railOpen}
                  aria-controls="rail"
                  onClick={() => setRailOpen((open) => !open)}
                >
                  <Bars3Icon aria-hidden="true" />
                  {railOpen ? "Close menu" : "Menu"}
                </button>
                <BotStrip
                  bots={bots}
                  openBotId={openBotId}
                  disabled={pending}
                  onOpen={(id) => {
                    go("chat");
                    onOpenBot(id);
                  }}
                />
              </div>
              {notice ? (
                <p role="alert" className="notice">
                  {notice}
                </p>
              ) : null}
              {!threadsLoaded ? <p className="hint pad">One moment.</p> : null}
              {threadsLoaded && page === "settings" ? (
                <Settings
                  account={{ email: accountEmail ?? "", display_name: displayName }}
                  onAccountChange={(account) => {
                    setDisplayName(account.display_name);
                    setAccountEmail(account.email);
                  }}
                  onSignedOut={settingsSignedOut}
                  onDown={settingsDown}
                />
              ) : null}
              {threadsLoaded && page === "reports" ? (
                <Reports reloadKey={reloadKey} onSignedOut={settingsSignedOut} onDown={settingsDown} />
              ) : null}
              {threadsLoaded && page === "files" ? (
                <Files reloadKey={reloadKey} onSignedOut={settingsSignedOut} onDown={settingsDown} />
              ) : null}
              {threadsLoaded && page === "profile" && openBot !== null ? (
                <ProfilePanel
                  reloadKey={reloadKey}
                  botId={openBot.id}
                  botName={openBot.name}
                  onSignedOut={settingsSignedOut}
                  onDown={settingsDown}
                />
              ) : null}
              {threadsLoaded && page === "integrations" ? (
                <Integrations
                  returned={driveReturn}
                  onSignedOut={settingsSignedOut}
                  onDown={settingsDown}
                />
              ) : null}
              {threadsLoaded && page === "chat" ? (
                openThread ? (
                  <section
                    className={messages.length === 0 ? "thread thread-empty" : "thread"}
                    aria-label={readOnly || openBot === null ? openThread.name : openBot.name}
                  >
                    <header className="top">
                      {openBot !== null ? (
                        <BotAvatar name={openBot.name} tone={speakerTone} />
                      ) : null}
                      <div className="top-text">
                        <h1 className="thread-name">
                          {readOnly || openBot === null ? openThread.name : openBot.name}
                        </h1>
                        {openBot !== null && !readOnly && openBot.job.trim() !== "" ? (
                          <p className="top-job">{openBot.job}</p>
                        ) : null}
                      </div>
                      {readOnly ? <span className="chip">Older conversation</span> : null}
                      {openBot !== null ? (
                        <button
                          type="button"
                          className="top-settings"
                          aria-label={`Settings for ${openBot.name}`}
                          onClick={() => setSettingsBotId(openBot.id)}
                        >
                          <Cog6ToothIcon aria-hidden="true" />
                        </button>
                      ) : null}
                    </header>
                    {messages.length === 0 ? (
                      <div className="welcome">
                        {readOnly || openBot === null ? (
                          <h2>This conversation is empty.</h2>
                        ) : (
                          <>
                            <BotAvatar name={openBot.name} tone={speakerTone} size="lg" />
                            <p className="welcome-hello">Hello, {displayName}. This is</p>
                            <h2>{openBot.name}</h2>
                            {openBot.job.trim() !== "" ? (
                              <p className="welcome-job">{openBot.job}</p>
                            ) : (
                              <p className="welcome-job">
                                {openBot.name} has no job yet. Open its settings to write one, or just start talking.
                              </p>
                            )}
                            <p className="welcome-facts">
                              {heartbeatText(openBot.heartbeatEveryMinutes) === null
                                ? "Its heartbeat is off."
                                : `It wakes ${heartbeatText(openBot.heartbeatEveryMinutes)} to check its notes.`}{" "}
                              Say hello to begin.
                            </p>
                          </>
                        )}
                      </div>
                    ) : (
                      <div className="messages" ref={messagePane} tabIndex={0} aria-label="Messages">
                        {messages.map((message) =>
                          EVENT_KINDS.has(message.kind) ? (
                            <EventLine
                              key={message.id}
                              message={message}
                              botName={speaker}
                              botTone={toneFor(openBot?.id ?? speaker)}
                              toneOf={toneOfName}
                            />
                          ) : message.kind === "failure" ? (
                            <div className="failure-row" key={message.id}>
                              <p className="failure-line">{message.body}</p>
                              {streaming || readOnly ? null : (
                                <button
                                  type="button"
                                  className="quiet retry"
                                  onClick={() => void onRetry()}
                                  disabled={pending}
                                >
                                  <ArrowPathIcon aria-hidden="true" />
                                  Try again
                                </button>
                              )}
                            </div>
                          ) : message.role === "person" ||
                            (message.kind !== "chat" && message.kind !== "result") ? (
                            message.role === "person" ? (
                              <p key={message.id} className="message person">
                                <span className="speaker">You</span>
                                {plainBody(message.body)}
                              </p>
                            ) : (
                              <ReplyBubble key={message.id} name={speaker} tone={speakerTone} long={false}>
                                <p className="plain-reply">{plainBody(message.body)}</p>
                              </ReplyBubble>
                            )
                          ) : (
                            <ReplyBubble
                              key={message.id}
                              name={speaker}
                              tone={speakerTone}
                              long={message.body.length >= READING_MIN}
                            >
                              <Markdown text={message.body} />
                            </ReplyBubble>
                          ),
                        )}
                        {working ? (
                          <div className="message reply working">
                            <BotAvatar name={speaker} tone={speakerTone} size="sm" />
                            <span className="dots" role="status" aria-label={`${speaker} is working`}>
                              <span className="dot" aria-hidden="true" />
                              <span className="dot" aria-hidden="true" />
                              <span className="dot" aria-hidden="true" />
                            </span>
                            <span className="working-line" role="status" aria-live="polite">
                              {toolLine}
                            </span>
                          </div>
                        ) : null}
                      </div>
                    )}
                    {openThread.working ? (
                      <WorkBanner
                        threadId={openThread.id}
                        since={openThread.working_since}
                        detail={workDetail(openThread.working_kind, messages)}
                      />
                    ) : null}
                    {readOnly ? (
                      <div className="readonly-bar">
                        <p id="readonly-reason">
                          This is an older conversation. It can be read, not continued.
                        </p>
                        {openBot !== null ? (
                          <button
                            type="button"
                            className="quiet"
                            onClick={() => onOpenBot(openBot.id)}
                            disabled={pending}
                          >
                            Back to {openBot.name}
                          </button>
                        ) : null}
                      </div>
                    ) : null}
                    <AttachmentChips items={attach.items} notice={attach.notice} onRemove={attach.remove} />
                    <form className="composer" onSubmit={(event) => void sendDraft(event)}>
                      <AttachButton disabled={pending || streaming || readOnly} onFiles={attach.add} />
                      <textarea
                        rows={1}
                        value={draft}
                        placeholder={readOnly ? "Read-only" : `Message ${speaker}`}
                        aria-label="Message"
                        aria-describedby={readOnly ? "readonly-reason" : undefined}
                        autoComplete="off"
                        disabled={pending || readOnly}
                        onChange={(event) => setDraft(event.target.value)}
                        onKeyDown={onComposerKey}
                        ref={composerText}
                      />
                      <VoiceButton disabled={pending || readOnly} onText={addTranscript} />
                      {streaming ? (
                        <button type="button" className="primary send" onClick={() => void onStop()}>
                          <StopIcon aria-hidden="true" />
                          Stop
                        </button>
                      ) : (
                        <button
                          type="submit"
                          className="primary send"
                          disabled={
                            pending ||
                            readOnly ||
                            attach.busy ||
                            (draft.trim() === "" && attach.ready.length === 0)
                          }
                        >
                          <PaperAirplaneIcon aria-hidden="true" />
                          Send
                        </button>
                      )}
                    </form>
                  </section>
                ) : (
                  <section className="thread thread-empty" aria-label="Start">
                    <header className="top">
                      <h1 className="thread-name">{openBot?.name ?? "Folio"}</h1>
                    </header>
                    <div className="welcome">
                      <p className="welcome-hello">Hello, {displayName}</p>
                      <h2>Choose a bot to begin.</h2>
                    </div>
                  </section>
                )
              ) : null}
            </main>
            {settingsBot !== null ? (
              <BotSettings
                key={settingsBot.id}
                bot={settingsBot}
                isLast={bots.length <= 1}
                onClose={() => setSettingsBotId(null)}
                onSave={(patch) => onSaveBot(settingsBot.id, patch)}
                onDelete={() => onDeleteBot(settingsBot.id)}
              />
            ) : null}
          </div>
        ) : (
          <div className="center">
            <section className="panel">
              <span className="wordmark">
                <Mark />
                Folio
              </span>
              {notice ? (
                <p role="alert" className="notice">
                  {notice}
                </p>
              ) : null}
              {status ? (
                <p role="status" className="status">
                  {status}
                </p>
              ) : null}
              {view === "checking" ? <p className="hint">One moment.</p> : null}
              {view === "ask-name" ? (
                <form className="block" onSubmit={(event) => void onName(event)} aria-busy={pending}>
                  <h1>What should Folio call you?</h1>
                  <input
                    id="display-name"
                    name="display-name"
                    type="text"
                    autoComplete="name"
                    autoCapitalize="words"
                    placeholder="Your name"
                    aria-label="Your name"
                    maxLength={40}
                    required
                    value={draftName}
                    onChange={(event) => setDraftName(event.target.value)}
                  />
                  <button type="submit" className="primary" disabled={pending}>
                    Save
                  </button>
                </form>
              ) : null}
              {signedIn ? (
                <button type="button" className="quiet" onClick={() => void onSignOut()} disabled={pending}>
                  <ArrowRightStartOnRectangleIcon aria-hidden="true" />
                  Sign out
                </button>
              ) : null}
            </section>
          </div>
        )}
      </div>
      {down ? (
        <div className="down-layer">
          <div
            ref={dialogRef}
            className="down-panel"
            role="dialog"
            aria-modal="true"
            aria-labelledby="system-down"
            tabIndex={-1}
            onKeyDown={holdFocus}
          >
            <p id="system-down">{SYSTEM_DOWN}</p>
          </div>
        </div>
      ) : null}
    </>
  );
}
