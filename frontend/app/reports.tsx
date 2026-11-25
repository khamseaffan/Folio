"use client";

import { ArrowDownTrayIcon, CloudArrowUpIcon } from "@heroicons/react/24/outline";
import { useCallback, useEffect, useRef, useState } from "react";
import {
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
import { Markdown } from "./markdown";

type Props = {
  // The message is the sentence to show on the public page.
  onSignedOut: (message: string | null) => void;
  onDown: () => void;
  // Raised by the shell each time a chat turn ends or the open thread gets a new message.
  reloadKey: number;
};

const NO_REPORTS = "No reports yet. Ask Folio to research something.";

function whenText(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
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

function Source({ source }: { source: ReportSource }) {
  const href = source.kind === "page" ? webAddress(source.url) : null;
  return (
    <li value={source.position} className="report-source">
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
}: {
  reportId: string;
  onSignedOut: (message: string | null) => void;
  onDown: () => void;
}) {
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

  const busy = saving !== null;
  return (
    <div className="report-actions">
      <div role="group" aria-label="Download this report" className="report-action-row">
        <span className="report-action-label" aria-hidden="true">
          Download
        </span>
        <a className="report-download" href={reportDownloadUrl(reportId, "md")} download>
          <ArrowDownTrayIcon aria-hidden="true" />
          Markdown
        </a>
        <a className="report-download" href={reportDownloadUrl(reportId, "pdf")} download>
          <ArrowDownTrayIcon aria-hidden="true" />
          PDF
        </a>
        <a className="report-download" href={reportDownloadUrl(reportId, "docx")} download>
          <ArrowDownTrayIcon aria-hidden="true" />
          DOCX
        </a>
      </div>
      <div role="group" aria-label="Save this report to Google Drive" className="report-action-row">
        <span className="report-action-label" aria-hidden="true">
          Save to your Drive
        </span>
        <button
          type="button"
          className="quiet"
          disabled={busy}
          aria-busy={saving === "docx"}
          onClick={() => void save("docx")}
        >
          <CloudArrowUpIcon aria-hidden="true" />
          {saving === "docx" ? "Saving DOCX…" : "Save DOCX to Drive"}
        </button>
        <button
          type="button"
          className="quiet"
          disabled={busy}
          aria-busy={saving === "pdf"}
          onClick={() => void save("pdf")}
        >
          <CloudArrowUpIcon aria-hidden="true" />
          {saving === "pdf" ? "Saving PDF…" : "Save PDF to Drive"}
        </button>
      </div>
      <p role="status" className="settings-note">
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

export function Reports({ onSignedOut, onDown, reloadKey }: Props) {
  const [items, setItems] = useState<ReportItem[] | null>(null);
  const [itemsError, setItemsError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [report, setReport] = useState<ReportDetail | null>(null);
  const [reportError, setReportError] = useState<string | null>(null);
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

  async function choose(item: ReportItem) {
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

  return (
    <section className="reports" aria-label="Reports">
      <div className="settings-head">
        <h2>Reports</h2>
      </div>

      {items === null ? <p className="settings-note">One moment.</p> : null}
      {items !== null && items.length === 0 && itemsError === null ? (
        <p className="settings-note">{NO_REPORTS}</p>
      ) : null}
      {itemsError ? (
        <p role="alert" className="rename-error">
          {itemsError}
        </p>
      ) : null}

      {items !== null && items.length > 0 ? (
        <div className="reports-body">
          <ul aria-label="Report list" className="reports-list">
            {items.map((item) => (
              <li key={item.id}>
                <button
                  type="button"
                  className="reports-item"
                  aria-current={item.id === selectedId ? "true" : undefined}
                  onClick={() => void choose(item)}
                >
                  <span className="reports-item-name">{item.name}</span>
                  {item.botName !== null ? (
                    <span className="reports-item-bot">By {item.botName}</span>
                  ) : null}
                  <span className="reports-item-question">{item.question}</span>
                  <span className="reports-item-time">{whenText(item.created_at)}</span>
                </button>
              </li>
            ))}
          </ul>

          <div className="report-pane">
            {report !== null && report.id === selectedId ? (
              <article className="report-view" aria-labelledby="report-title">
                <div className="report-head">
                  <h3 id="report-title">{report.name}</h3>
                </div>
                <ReportActions
                  key={report.id}
                  reportId={report.id}
                  onSignedOut={onSignedOut}
                  onDown={onDown}
                />
                <p className="report-question">Question: {report.question}</p>
                <p className="settings-note">
                  {whenText(report.created_at)}
                  {report.botName !== null ? ` · By ${report.botName}` : ""}
                </p>
                <div className="report-text">
                  <Markdown text={report.body} />
                </div>
                <section aria-labelledby="report-stopped" className="report-part">
                  <h4 id="report-stopped">How this research stopped</h4>
                  <p className="report-stop">{report.stop_note}</p>
                </section>
                <section aria-labelledby="report-sources" className="report-part">
                  <h4 id="report-sources">Sources</h4>
                  <ol aria-label="Sources" className="report-sources">
                    {report.sources.map((source) => (
                      <Source key={source.position} source={source} />
                    ))}
                  </ol>
                </section>
              </article>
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
