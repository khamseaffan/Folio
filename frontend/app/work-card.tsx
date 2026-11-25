"use client";

import { ChevronDownIcon } from "@heroicons/react/24/outline";
import { useEffect, useState } from "react";
import { getActivity, type ActivityLine, type ThreadMessage } from "../lib/api";
import { BotAvatar, type BotTone } from "./bot-avatar";

const ACTIVITY_POLL_MS = 5000;
const DETAIL_MAX = 140;
// How many earlier steps the card lists above the current one.
const RECENT_STEPS = 4;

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

function shorten(text: string): string {
  const flat = text.replace(/\s+/g, " ").trim();
  return flat.length > DETAIL_MAX ? `${flat.slice(0, DETAIL_MAX - 1)}…` : flat;
}

// What a run is, and who asked for it, from the thread's working kind and the messages already in it.
// A run that writes no progress lines still has the request text to show.
export type WorkDetail = {
  verb: string;
  askedBy: { kind: "person" } | { kind: "bot"; name: string } | { kind: "heartbeat" } | { kind: "schedule" };
  line: string | null;
  // Only a research run can be cancelled, and the person does it by telling the bot.
  cancelHint: boolean;
};

export function workDetail(kind: string | null, messages: ThreadMessage[]): WorkDetail {
  const last = (wanted: string) => {
    for (let index = messages.length - 1; index >= 0; index -= 1) {
      const message = messages[index];
      if (message !== undefined && message.kind === wanted) return message;
    }
    return null;
  };
  if (kind === "handoff") {
    const request = last("handoff_in");
    return {
      verb: "is working on a request",
      askedBy: { kind: "bot", name: request?.peerName ?? "another bot" },
      line: request === null ? null : shorten(request.body),
      cancelHint: false,
    };
  }
  if (kind === "heartbeat") {
    const wake = last("heartbeat");
    return {
      verb: "is working on its own task",
      askedBy: { kind: "heartbeat" },
      line: wake === null ? null : shorten(wake.body),
      cancelHint: false,
    };
  }
  if (kind === "schedule") {
    return { verb: "is running a scheduled task", askedBy: { kind: "schedule" }, line: null, cancelHint: false };
  }
  if (kind === "research") {
    return { verb: "is researching", askedBy: { kind: "person" }, line: null, cancelHint: true };
  }
  return { verb: "is working in the background", askedBy: { kind: "person" }, line: null, cancelHint: false };
}

export type WorkCardProps = {
  threadId: string;
  botName: string;
  botTone: BotTone;
  since: string | null;
  detail: WorkDetail;
  toneOf: (name: string) => BotTone;
};

// The card slot above the composer. Today it holds the work card. A confirmation card is
// another member of this union, so it has a place here without a new layout.
export type SlotCard = ({ kind: "work" } & WorkCardProps);

export function CardSlot({ cards }: { cards: SlotCard[] }) {
  return (
    <div className="card-slot" data-card-slot>
      {cards.map((card) => (
        <WorkCard key={`${card.kind}-${card.threadId}`} {...card} />
      ))}
    </div>
  );
}

export function WorkCard({ threadId, botName, botTone, since, detail, toneOf }: WorkCardProps) {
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

  const latest = lines[lines.length - 1] ?? null;
  const recent = lines.slice(Math.max(0, lines.length - 1 - RECENT_STEPS), -1);
  const asked = detail.askedBy;
  return (
    <section className="work-card" aria-label={`${botName} ${detail.verb}`}>
      <div className="work-card-head">
        <BotAvatar name={botName} tone={botTone} />
        <div className="work-card-who">
          <p className="work-card-title">
            {botName} {detail.verb}
          </p>
          <p className="work-card-asked">
            {asked.kind === "bot" ? (
              <>
                Asked by <BotAvatar name={asked.name} tone={toneOf(asked.name)} size="sm" />
                {asked.name}
              </>
            ) : asked.kind === "heartbeat" ? (
              "Started by its heartbeat"
            ) : asked.kind === "schedule" ? (
              "Started by a schedule"
            ) : (
              "Asked by you"
            )}
          </p>
        </div>
        {since ? <span className="work-card-time">{elapsedText(since, now)}</span> : null}
        <button
          type="button"
          className="work-toggle"
          aria-expanded={open}
          aria-controls={`steps-${threadId}`}
          aria-label={open ? "Hide recent steps" : "Show recent steps"}
          onClick={() => setOpen((current) => !current)}
        >
          <ChevronDownIcon aria-hidden="true" />
        </button>
      </div>
      <p className="work-card-now" role="status">
        <span className="work-dot" aria-hidden="true" />
        {latest !== null ? <ActivityText line={latest} /> : (detail.line ?? "Working on it.")}
      </p>
      <div id={`steps-${threadId}`} hidden={!open}>
        {recent.length > 0 ? (
          <ul className="work-card-steps" aria-label="Recent steps">
            {recent.map((line, index) => (
              <li key={`${line.at}-${index}`}>
                <ActivityText line={line} />
              </li>
            ))}
          </ul>
        ) : null}
        {detail.cancelHint ? (
          <p className="work-card-hint">To cancel, tell {botName} to cancel the research.</p>
        ) : null}
      </div>
    </section>
  );
}
