"use client";

import {
  ArrowDownTrayIcon,
  ArrowLeftIcon,
  TrashIcon,
} from "@heroicons/react/24/outline";
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import {
  deleteReport,
  driveConnectUrl,
  getReport,
  listReports,
  reportDownloadUrl,
  saveReportToDrive,
  type ApiDown,
  type ApiMessage,
  type ReportDetail,
  type ReportItem,
  type ReportSource,
  type SavedReport,
} from "../lib/api";
import { ConfirmDialog } from "./confirm-dialog";
import { DriveIcon } from "./drive-icon";
import { ActionMenu } from "./action-menu";
import { Markdown } from "./markdown";

type Props = {
  // The message is the sentence to show on the public page.
  onSignedOut: (message: string | null) => void;
  onDown: () => void;
  // Raised by the shell each time a chat turn ends or the open thread gets a new message.
  reloadKey: number;
};

function dayText(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

// One line of the question, cut at a word, for the list.
function preview(text: string, limit = 90): string {
  const flat = text.replace(/\s+/g, " ").trim();
  if (flat.length <= limit) return flat;
  const cut = flat.slice(0, limit);
  const space = cut.lastIndexOf(" ");
  return `${(space > 40 ? cut.slice(0, space) : cut).replace(/[\s,.;:]+$/, "")}\u2026`;
}

function words(text: string): Set<string> {
  return new Set(text.toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, " ").split(/\s+/).filter(Boolean));
}

// When the report opens with a heading that says what the title says, the screen shows it once.
// This changes only what is drawn. The stored and downloaded text is not touched.
function withoutRepeatedTitle(body: string, title: string): string {
  const match = /^\s*#{1,2}[ \t]+(.+?)[ \t]*#*[ \t]*(?:\r?\n|$)/.exec(body);
  if (match === null) return body;
  const a = words(match[1] ?? "");
  const b = words(title);
  if (a.size === 0 || b.size === 0) return body;
  let shared = 0;
  for (const word of a) if (b.has(word)) shared += 1;
  return shared / (a.size + b.size - shared) >= 0.5 ? body.slice(match[0].length) : body;
}

// Only a web address becomes a link. Anything else is shown as text.
function webAddress(value: string | null): string | null {
  if (value === null) return null;
  try {
    const parsed = new URL(value);
    return parsed.protocol === "http:" || parsed.protocol === "https:" ? parsed.href : null;
  } catch {
    return null;
  }
}

function Source({ source, hit }: { source: ReportSource; hit: boolean }) {
  const href = source.kind === "page" ? webAddress(source.url) : null;
  return (
    <li
      value={source.position}
      id={`source-${source.position}`}
      tabIndex={-1}
      data-hit={hit ? "true" : undefined}
      className="report-source"
    >
      {href !== null ? (
        <a href={href} target="_blank" rel="noopener noreferrer">
          {source.title}
        </a>
      ) : (
        <span>{source.title}</span>
      )}
      {source.url !== null ? <span className="settings-note">{source.url}</span> : null}
      <span className="report-used">{source.used_for}</span>
    </li>
  );
}

type Saving = "docx" | "pdf" | null;

// Four ways to keep a report next to the Markdown file. A save to Drive happens only when the
// person presses its button, and the result stays on screen until the next press.
function ReportActions({
  reportId,
  onSignedOut,
  onDown,
  onDeleted,
}: {
  reportId: string;
  onSignedOut: (message: string | null) => void;
  onDown: () => void;
  onDeleted: (id: string) => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const deleteRef = useRef<HTMLButtonElement>(null);
  const [saving, setSaving] = useState<Saving>(null);
  const [saved, setSaved] = useState<SavedReport | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [reconnect, setReconnect] = useState(false);
  // The parent keys this component by report, so a new report starts with clean buttons.
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  async function save(format: "docx" | "pdf") {
    const mine = reportId;
    setSaving(format);
    setSaved(null);
    setProblem(null);
    setReconnect(false);
    const result = await saveReportToDrive(mine, format);
    if (!alive.current) return;
    setSaving(null);
    if (result.kind === "value") {
      setSaved(result.value);
    } else if (result.kind === "down") {
      onDown();
    } else if (result.unauthorized) {
      onSignedOut(result.message);
    } else {
      setProblem(result.message);
      setReconnect(result.conflict === true);
    }
  }

  async function confirmDelete() {
    if (deleting) return;
    setDeleting(true);
    setDeleteError(null);
    const result = await deleteReport(reportId);
    if (!alive.current) return;
    setDeleting(false);
    if (result.kind === "value") {
      setConfirming(false);
      onDeleted(reportId);
    } else if (result.kind === "down") {
      onDown();
    } else if (result.unauthorized) {
      onSignedOut(result.message);
    } else {
      setDeleteError(result.message);
    }
  }

  const busy = saving !== null;
  return (
    <div className="report-actions">
      <div className="report-action-row">
        <ActionMenu
          label="Download"
          icon={<ArrowDownTrayIcon aria-hidden="true" />}
          items={[
            { key: "md", label: "Markdown", href: reportDownloadUrl(reportId, "md") },
            { key: "pdf", label: "PDF", href: reportDownloadUrl(reportId, "pdf") },
            { key: "docx", label: "DOCX", href: reportDownloadUrl(reportId, "docx") },
          ]}
        />
        <ActionMenu
          label="Save to Drive"
          busyLabel={saving === "pdf" ? "Saving PDF…" : "Saving DOCX…"}
          icon={<DriveIcon />}
          busy={busy}
          items={[
            { key: "docx", label: "As DOCX", icon: <DriveIcon />, onSelect: () => void save("docx") },
            { key: "pdf", label: "As PDF", icon: <DriveIcon />, onSelect: () => void save("pdf") },
          ]}
        />
        <button
          ref={deleteRef}
          type="button"
          className="settings-button settings-danger report-delete"
          onClick={() => {
            setDeleteError(null);
            setConfirming(true);
          }}
        >
          <TrashIcon aria-hidden="true" />
          Delete
        </button>
      </div>
      {confirming ? (
        <ConfirmDialog
          title="Delete this report?"
          body="This removes it from Folio. A copy you saved to Google Drive stays in Drive. This cannot be undone."
          confirmLabel="Delete report"
          error={deleteError}
          busy={deleting}
          onCancel={() => {
            setConfirming(false);
            setDeleteError(null);
            requestAnimationFrame(() => deleteRef.current?.focus());
          }}
          onConfirm={() => void confirmDelete()}
        />
      ) : null}
      <p role="status" className="report-status">
        {saving !== null ? "Saving to Google Drive. This can take a few seconds." : null}
        {saved !== null ? (
          <>
            Saved to Drive in the {saved.folder} folder.{" "}
            <a href={saved.url} target="_blank" rel="noopener noreferrer">
              Open it
            </a>
          </>
        ) : null}
      </p>
      {problem !== null ? (
        <p role="alert" className="rename-error">
          {problem}
          {reconnect ? (
            <>
              {" "}
              <button
                type="button"
                className="quiet"
                onClick={() => window.location.assign(driveConnectUrl())}
              >
                Connect Google Drive
              </button>
            </>
          ) : null}
        </p>
      ) : null}
    </div>
  );
}

type Heading = { id: string; text: string; level: number };

// The question shows two lines. A longer one opens with a button.
function Question({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const [long, setLong] = useState(false);
  const box = useRef<HTMLParagraphElement>(null);
  const id = useId();

  useLayoutEffect(() => {
    const node = box.current;
    if (node === null) return;
    const measure = () => {
      if (!open) setLong(node.scrollHeight > node.clientHeight + 1);
    };
    measure();
    // The box can be hidden when the report loads, and it changes size with the window.
    const watcher = new ResizeObserver(measure);
    watcher.observe(node);
    return () => watcher.disconnect();
  }, [text, open]);

  return (
    <div className="report-question">
      <p ref={box} id={id} data-open={open ? "true" : undefined}>
        <span className="report-question-label">Question</span> {text}
      </p>
      {long || open ? (
        <button
          type="button"
          className="report-more"
          aria-expanded={open}
          aria-controls={id}
          onClick={() => setOpen(!open)}
        >
          {open ? "Show less" : "Show more"}
        </button>
      ) : null}
    </div>
  );
}

// The headings of a long report, to jump around in it. Quiet on a wide screen, a button on a
// narrow one.
function Outline({ headings, active }: { headings: Heading[]; active: string | null }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <nav className="report-outline" aria-label="On this page" data-open={open ? "true" : undefined}>
      <p className="report-outline-title">On this page</p>
      <button
        type="button"
        className="report-outline-toggle"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
      >
        On this page
      </button>
      <ol id={id}>
        {headings.map((heading) => (
          <li key={heading.id} data-level={heading.level}>
            <a
              href={`#${heading.id}`}
              aria-current={heading.id === active ? "location" : undefined}
              onClick={() => setOpen(false)}
            >
              {heading.text}
            </a>
          </li>
        ))}
      </ol>
    </nav>
  );
}

function ReportReader({
  report,
  onSignedOut,
  onDown,
  onBack,
  onDeleted,
  titleRef,
}: {
  report: ReportDetail;
  onSignedOut: (message: string | null) => void;
  onDown: () => void;
  onBack: () => void;
  onDeleted: (id: string) => void;
  titleRef: React.RefObject<HTMLHeadingElement | null>;
}) {
  const text = useRef<HTMLDivElement>(null);
  const [headings, setHeadings] = useState<Heading[]>([]);
  const [active, setActive] = useState<string | null>(null);
  const [hit, setHit] = useState<number | null>(null);
  const body = withoutRepeatedTitle(report.body, report.name);

  // Give each heading of the text an address and list it. The text is drawn by the Markdown
  // component, so this reads it back from the page.
  useLayoutEffect(() => {
    const found = Array.from(
      text.current?.querySelectorAll<HTMLElement>("h1, h2, h3") ?? [],
    );
    setHeadings(
      found.map((node, index) => {
        node.id = `section-${index + 1}`;
        return { id: node.id, text: node.textContent ?? "", level: Number(node.tagName[1]) };
      }),
    );
  }, [body]);

  useEffect(() => {
    if (headings.length < 3 || typeof IntersectionObserver === "undefined") return;
    const seen = new Set<string>();
    const watcher = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) seen.add(entry.target.id);
          else seen.delete(entry.target.id);
        }
        const first = headings.find((heading) => seen.has(heading.id));
        if (first !== undefined) setActive(first.id);
      },
      { rootMargin: "-80px 0px -65% 0px" },
    );
    for (const heading of headings) {
      const node = document.getElementById(heading.id);
      if (node !== null) watcher.observe(node);
    }
    return () => watcher.disconnect();
  }, [headings]);

  // A numbered citation takes the reader to its source and marks it.
  function onCite(event: React.MouseEvent) {
    const link = (event.target as HTMLElement).closest<HTMLAnchorElement>("sup.cite a");
    if (link === null) return;
    event.preventDefault();
    const number = Number(link.hash.replace("#source-", ""));
    const target = document.getElementById(`source-${number}`);
    if (target === null) return;
    setHit(number);
    target.scrollIntoView({ block: "center" });
    target.focus({ preventScroll: true });
  }

  return (
    <article className="report-view" aria-labelledby="report-title">
      <button type="button" className="report-back" onClick={onBack}>
        <ArrowLeftIcon aria-hidden="true" />
        All reports
      </button>
      <header className="report-head">
        <h3 id="report-title" ref={titleRef} tabIndex={-1}>
          {report.name}
        </h3>
        <ReportActions
          key={report.id}
          reportId={report.id}
          onSignedOut={onSignedOut}
          onDown={onDown}
          onDeleted={onDeleted}
        />
      </header>
      <p className="report-meta">
        {report.botName !== null ? `${report.botName} \u00b7 ` : ""}
        {dayText(report.created_at)}
        {" \u00b7 "}
        <a href="#report-stopped">How the research stopped</a>
      </p>
      <Question text={report.question} />
      <div className="report-layout">
        {headings.length >= 3 ? <Outline headings={headings} active={active} /> : null}
        <div className="report-main">
          {/* The click handler only follows citation links, which are real links. */}
          <div className="report-text" ref={text} onClick={onCite}>
            <Markdown text={body} reading />
          </div>
          <section aria-labelledby="report-stopped" className="report-part">
            <h4 id="report-stopped">How this research stopped</h4>
            <p className="report-stop">{report.stop_note}</p>
          </section>
          <section aria-labelledby="report-sources" className="report-part">
            <h4 id="report-sources">Sources</h4>
            <ol aria-label="Sources" className="report-sources">
              {report.sources.map((source) => (
                <Source key={source.position} source={source} hit={hit === source.position} />
              ))}
            </ol>
          </section>
        </div>
      </div>
    </article>
  );
}

export function Reports({ onSignedOut, onDown, reloadKey }: Props) {
  const [items, setItems] = useState<ReportItem[] | null>(null);
  const [itemsError, setItemsError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [report, setReport] = useState<ReportDetail | null>(null);
  const [reportError, setReportError] = useState<string | null>(null);
  // On a phone the list and the report take turns. Wider screens show both.
  const [view, setView] = useState<"list" | "read">("list");
  const titleRef = useRef<HTMLHeadingElement>(null);
  const emptyRef = useRef<HTMLParagraphElement>(null);
  const itemRefs = useRef(new Map<string, HTMLButtonElement>());
  const moveFocus = useRef<"title" | "list" | null>(null);
  const selectedRef = useRef<string | null>(null);
  const generation = useRef(0);
  const choice = useRef(0);
  const reportedDown = useRef(false);
  const reportedSignedOut = useRef(false);

  // A 401 or a down result is handled for the whole screen, once per load.
  // Anything else is a sentence to show in place.
  const section = useCallback(
    (result: ApiDown | ApiMessage): string | null => {
      if (result.kind === "down") {
        if (!reportedDown.current) {
          reportedDown.current = true;
          onDown();
        }
        return null;
      }
      if (result.unauthorized) {
        if (!reportedSignedOut.current) {
          reportedSignedOut.current = true;
          onSignedOut(result.message);
        }
        return null;
      }
      return result.message;
    },
    [onDown, onSignedOut],
  );

  useEffect(() => {
    const mine = ++generation.current;
    reportedDown.current = false;
    reportedSignedOut.current = false;
    const current = () => generation.current === mine;
    void (async () => {
      const listed = await listReports();
      if (!current()) return;
      if (listed.kind !== "value") {
        setItems((previous) => previous ?? []);
        setItemsError(section(listed));
        return;
      }
      setItems(listed.value);
      setItemsError(null);
      const first = listed.value[0];
      // The shown report stays when it still exists. Otherwise the newest one is shown.
      const keep = listed.value.find((item) => item.id === selectedRef.current);
      const target = keep ?? first;
      const chosen = choice.current;
      if (target === undefined) {
        selectedRef.current = null;
        setSelectedId(null);
        setReport(null);
        setReportError(null);
        return;
      }
      let opened = await getReport(target.id);
      // A click while this load ran decides what is shown.
      if (!current() || choice.current !== chosen) return;
      let shown = target;
      const gone = (result: typeof opened) => result.kind === "message" && !result.unauthorized;
      if (gone(opened) && first !== undefined && first !== target) {
        shown = first;
        opened = await getReport(first.id);
        if (!current() || choice.current !== chosen) return;
      }
      selectedRef.current = shown.id;
      setSelectedId(shown.id);
      if (opened.kind === "value") {
        setReport(opened.value);
        setReportError(null);
      } else {
        setReport(null);
        setReportError(section(opened));
      }
    })();
    return () => {
      // A newer load or an unmount makes this one stale.
      if (generation.current === mine) generation.current += 1;
    };
  }, [reloadKey, section]);

  useEffect(() => {
    if (moveFocus.current === "title" && report !== null && report.id === selectedId) {
      moveFocus.current = null;
      titleRef.current?.focus();
    }
  }, [report, selectedId, view]);

  function back() {
    setView("list");
    const id = selectedRef.current;
    requestAnimationFrame(() => (id !== null ? itemRefs.current.get(id)?.focus() : undefined));
  }

  async function choose(item: ReportItem) {
    setView("read");
    moveFocus.current = "title";
    const mine = ++choice.current;
    selectedRef.current = item.id;
    setSelectedId(item.id);
    setReportError(null);
    const opened = await getReport(item.id);
    if (choice.current !== mine) return;
    if (opened.kind === "value") {
      setReport(opened.value);
      return;
    }
    setReport(null);
    setReportError(section(opened));
  }

  // The report is gone. The one now at its place in the list opens, or the one before it when it
  // was last, and with none left the empty state shows.
  async function afterDelete(id: string) {
    const list = items ?? [];
    const at = list.findIndex((item) => item.id === id);
    const rest = list.filter((item) => item.id !== id);
    setItems(rest);
    const next = rest[Math.min(Math.max(at, 0), rest.length - 1)];
    choice.current += 1;
    if (next === undefined) {
      selectedRef.current = null;
      setSelectedId(null);
      setReport(null);
      setReportError(null);
      setView("list");
      requestAnimationFrame(() => emptyRef.current?.focus());
      return;
    }
    await choose(next);
  }

  return (
    <section className="reports" aria-label="Reports">
      <div className="settings-head">
        <h2>Reports</h2>
      </div>

      {items === null ? <p className="settings-note">One moment.</p> : null}
      {items !== null && items.length === 0 && itemsError === null ? (
        <div className="reports-empty">
          <p className="reports-empty-title" ref={emptyRef} tabIndex={-1}>
            No reports yet
          </p>
          <p>Ask a bot to research something. Its report shows up here to read, download or save to Drive.</p>
        </div>
      ) : null}
      {itemsError ? (
        <p role="alert" className="rename-error">
          {itemsError}
        </p>
      ) : null}

      {items !== null && items.length > 0 ? (
        <div className="reports-body" data-view={view}>
          <ul aria-label="Report list" className="reports-list">
            {items.map((item) => (
              <li key={item.id}>
                <button
                  type="button"
                  className="reports-item"
                  ref={(node) => {
                    if (node === null) itemRefs.current.delete(item.id);
                    else itemRefs.current.set(item.id, node);
                  }}
                  aria-current={item.id === selectedId ? "true" : undefined}
                  onClick={() => void choose(item)}
                >
                  <span className="reports-item-name">{item.name}</span>
                  <span className="reports-item-meta">
                    {item.botName !== null ? `${item.botName} \u00b7 ` : ""}
                    {dayText(item.created_at)}
                  </span>
                  <span className="reports-item-question">{preview(item.question)}</span>
                </button>
              </li>
            ))}
          </ul>

          <div className="report-pane">
            {report !== null && report.id === selectedId ? (
              <ReportReader
                key={report.id}
                report={report}
                onSignedOut={onSignedOut}
                onDown={onDown}
                onBack={back}
                onDeleted={(id) => void afterDelete(id)}
                titleRef={titleRef}
              />
            ) : null}
            {reportError ? (
              <p role="alert" className="rename-error">
                {reportError}
              </p>
            ) : null}
          </div>
        </div>
      ) : null}
    </section>
  );
}
