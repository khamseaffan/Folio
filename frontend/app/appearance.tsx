"use client";

import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { applyTheme, readTheme, saveTheme, type ThemeChoice } from "./theme";

const CHOICES: { id: ThemeChoice; label: string; hint: string }[] = [
  { id: "light", label: "Light", hint: "Bright, the default." },
  { id: "dark", label: "Dark", hint: "Easier in a dim room." },
  { id: "system", label: "System", hint: "Follow this device." },
];

// The theme is a per-browser choice, so nothing here touches the account or the API.
export function Appearance() {
  const [choice, setChoice] = useState<ThemeChoice>("light");
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);

  useEffect(() => {
    const stored = readTheme();
    // Reading the browser's stored choice after mount keeps the first render the same as the server's.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setChoice(stored);
  }, []);

  // While System is chosen, follow the device when it flips.
  useEffect(() => {
    if (choice !== "system") return;
    const query = window.matchMedia("(prefers-color-scheme: dark)");
    const follow = () => applyTheme("system");
    query.addEventListener("change", follow);
    return () => query.removeEventListener("change", follow);
  }, [choice]);

  function pick(next: ThemeChoice) {
    setChoice(next);
    saveTheme(next);
  }

  function onKey(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const step = event.key === "ArrowRight" || event.key === "ArrowDown" ? 1 : event.key === "ArrowLeft" || event.key === "ArrowUp" ? -1 : 0;
    if (step === 0) return;
    event.preventDefault();
    const target = (index + step + CHOICES.length) % CHOICES.length;
    pick(CHOICES[target]!.id);
    buttons.current[target]?.focus();
  }

  return (
    <div className="appearance" role="radiogroup" aria-label="Theme">
      {CHOICES.map((item, index) => (
        <button
          key={item.id}
          ref={(node) => {
            buttons.current[index] = node;
          }}
          type="button"
          role="radio"
          aria-checked={choice === item.id}
          aria-label={`${item.label}. ${item.hint}`}
          tabIndex={choice === item.id ? 0 : -1}
          className="appearance-choice"
          onClick={() => pick(item.id)}
          onKeyDown={(event) => onKey(event, index)}
        >
          <span className="appearance-label">{item.label}</span>
          <span className="appearance-hint" aria-hidden="true">
            {item.hint}
          </span>
        </button>
      ))}
    </div>
  );
}
