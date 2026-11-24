"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  getKnowledge,
  listAbilities,
  listKnowledge,
  listSchedules,
  type AbilityItem,
  type ApiDown,
  type ApiMessage,
  type KnowledgeFile,
  type KnowledgeItem,
  type ScheduleItem,
} from "../lib/api";

type Props = {
  // The message is the sentence to show on the public page.
  onSignedOut: (message: string | null) => void;
  onDown: () => void;
  // Raised by the shell each time a chat turn ends.
  reloadKey: number;
  // The selected bot: the panel shows its own notes and abilities and the shared ones.
  botId: string | null;
  botName: string | null;
};

const PROFILE_FILE = "profile.md";
const NO_KNOWLEDGE = "Nothing is stored yet. Tell Folio something about you, and it appears here.";
const NO_ABILITIES = "No abilities yet.";
const NO_SCHEDULES = "No schedules yet. Tell Folio when something should happen.";

function whenText(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function profileFirst(items: KnowledgeItem[]): KnowledgeItem[] {
  const profile = items.filter((item) => item.name === PROFILE_FILE);
  const rest = items.filter((item) => item.name !== PROFILE_FILE);
  return [...profile, ...rest];
}

// A shared note or ability is read by every bot, so it carries a mark. A bot's own has none.
// The flag, not the owner label, decides: a bot can be named "shared".
function SharedMark({ shared }: { shared: boolean }) {
  if (!shared) return null;
  return (
    <>
      {" "}
      <span className="shared-mark">shared</span>
    </>
  );
}

export function ProfilePanel({ onSignedOut, onDown, reloadKey, botId, botName }: Props) {
  const [items, setItems] = useState<KnowledgeItem[] | null>(null);
  const [itemsError, setItemsError] = useState<string | null>(null);
  const [abilities, setAbilities] = useState<AbilityItem[] | null>(null);
  const [abilitiesError, setAbilitiesError] = useState<string | null>(null);
  const [schedules, setSchedules] = useState<ScheduleItem[] | null>(null);
  const [schedulesError, setSchedulesError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [file, setFile] = useState<KnowledgeFile | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const selectedRef = useRef<string | null>(null);
  const generation = useRef(0);
  const choice = useRef(0);
  const reportedDown = useRef(false);
  const reportedSignedOut = useRef(false);

  // A 401 or a down result is handled for the whole screen, once per load.
  // Anything else is a sentence for the section.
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
      const abilityList = await listAbilities(botId);
      if (!current()) return;
      if (abilityList.kind === "value") {
        setAbilities(abilityList.value);
        setAbilitiesError(null);
      } else {
        setAbilities((previous) => previous ?? []);
        setAbilitiesError(section(abilityList));
      }
      const scheduleList = await listSchedules();
      if (!current()) return;
      if (scheduleList.kind === "value") {
        setSchedules(scheduleList.value);
        setSchedulesError(null);
      } else {
        setSchedules((previous) => previous ?? []);
        setSchedulesError(section(scheduleList));
      }
      // The second pass runs only when the file to show was gone, so there is at most one extra list request.
      for (let pass = 0; pass < 2; pass += 1) {
        const listed = await listKnowledge(botId);
        if (!current()) return;
        if (listed.kind !== "value") {
          setItems((previous) => previous ?? []);
          setItemsError(section(listed));
          return;
        }
        const ordered = profileFirst(listed.value);
        setItems(ordered);
        setItemsError(null);
        const first = ordered[0];
        // The shown file stays when it still exists. Otherwise the first one is shown.
        const keep = ordered.find((item) => item.id === selectedRef.current);
        const target = keep ?? first;
        const chosen = choice.current;
        if (target === undefined) {
          selectedRef.current = null;
          setSelectedId(null);
          setFile(null);
          setFileError(null);
          return;
        }
        let opened = await getKnowledge(target.id, botId);
        // A click while this load ran decides what is shown.
        if (!current() || choice.current !== chosen) return;
        let shown = target;
        const gone = (result: typeof opened) => result.kind === "message" && !result.unauthorized;
        if (gone(opened) && first !== undefined && first !== target) {
          shown = first;
          opened = await getKnowledge(first.id, botId);
          if (!current() || choice.current !== chosen) return;
        }
        if (gone(opened) && pass === 0) {
          // The first file is gone too, so the list is stale. Read it again once.
          selectedRef.current = null;
          continue;
        }
        selectedRef.current = shown.id;
        setSelectedId(shown.id);
        if (opened.kind === "value") {
          setFile(opened.value);
          setFileError(null);
        } else {
          setFile(null);
          setFileError(section(opened));
        }
        return;
      }
    })();
    return () => {
      // A newer load or an unmount makes this one stale.
      if (generation.current === mine) generation.current += 1;
    };
  }, [reloadKey, section, botId]);

  async function choose(item: KnowledgeItem) {
    const mine = ++choice.current;
    selectedRef.current = item.id;
    setSelectedId(item.id);
    setFileError(null);
    const opened = await getKnowledge(item.id, botId);
    if (choice.current !== mine) return;
    if (opened.kind === "value") {
      setFile(opened.value);
      return;
    }
    setFile(null);
    setFileError(section(opened));
  }

  return (
    <section className="profile" aria-label="Profile">
      <div className="settings-head">
        <h2>Profile</h2>
      </div>
      <p className="settings-note">
        {botName === null
          ? "You change these by telling Folio in the chat."
          : `${botName}'s own notes and abilities, and the shared ones every bot reads. You change them by telling ${botName} in the chat.`}
      </p>

      <section className="settings-section" aria-labelledby="profile-knowledge">
        <h3 id="profile-knowledge">Knowledge</h3>
        {items === null ? <p className="settings-note">One moment.</p> : null}
        {items !== null && items.length === 0 && itemsError === null ? (
          <p className="settings-note">{NO_KNOWLEDGE}</p>
        ) : null}
        {items !== null && items.length > 0 ? (
          <ul aria-label="Knowledge files" className="profile-files">
            {items.map((item) => (
              <li key={item.id}>
                <button
                  type="button"
                  className="profile-file"
                  aria-current={item.id === selectedId ? "true" : undefined}
                  onClick={() => void choose(item)}
                >
                  {item.name}
                  <SharedMark shared={item.shared} />
                </button>
              </li>
            ))}
          </ul>
        ) : null}
        {itemsError ? (
          <p role="alert" className="rename-error">
            {itemsError}
          </p>
        ) : null}
        {file !== null && file.id === selectedId ? (
          <div className="profile-text">
            <h4>
              {file.name}
              <SharedMark shared={file.shared} />
            </h4>
            <p className="settings-note">Updated {whenText(file.updated_at)}</p>
            <pre>{file.body}</pre>
          </div>
        ) : null}
        {fileError ? (
          <p role="alert" className="rename-error">
            {fileError}
          </p>
        ) : null}
      </section>

      <section className="settings-section" aria-labelledby="profile-abilities">
        <h3 id="profile-abilities">Abilities</h3>
        {abilities === null ? <p className="settings-note">One moment.</p> : null}
        {abilities !== null && abilities.length === 0 && abilitiesError === null ? (
          <p className="settings-note">{NO_ABILITIES}</p>
        ) : null}
        {abilities !== null && abilities.length > 0 ? (
          <ul aria-label="Abilities" className="profile-abilities">
            {abilities.map((ability) => (
              <li key={ability.id}>
                <strong>
                  {ability.name}
                  <SharedMark shared={ability.shared} />
                </strong>
                <pre>{ability.body}</pre>
              </li>
            ))}
          </ul>
        ) : null}
        {abilitiesError ? (
          <p role="alert" className="rename-error">
            {abilitiesError}
          </p>
        ) : null}
      </section>

      <section className="settings-section" aria-labelledby="profile-schedules">
        <h3 id="profile-schedules">Schedules</h3>
        {schedules === null ? <p className="settings-note">One moment.</p> : null}
        {schedules !== null && schedules.length === 0 && schedulesError === null ? (
          <p className="settings-note">{NO_SCHEDULES}</p>
        ) : null}
        {schedules !== null && schedules.length > 0 ? (
          <ul aria-label="Schedules" className="profile-schedules">
            {schedules.map((schedule) => (
              <li key={schedule.id}>
                <strong>{schedule.task}</strong>
                <span className="settings-note">{schedule.when_text}</span>
                <span className="settings-note">
                  Next: {schedule.next_run_at === null ? "No next time" : whenText(schedule.next_run_at)}
                </span>
                <span className="settings-note">In: {schedule.thread_name}</span>
              </li>
            ))}
          </ul>
        ) : null}
        {schedulesError ? (
          <p role="alert" className="rename-error">
            {schedulesError}
          </p>
        ) : null}
      </section>
    </section>
  );
}
