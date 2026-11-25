"use client";
// THROWAWAY SPIKE. Not wired into the app. Do not merge.
import { useCallback, useEffect, useRef, useState } from "react";
import { SafeSurface } from "./safe-surface";
import { scenarios } from "./messages";

export function Spike() {
  const [id, setId] = useState("progress");
  const [log, setLog] = useState<string[]>([]);
  const scenario = scenarios.find((s) => s.id === id) ?? scenarios[0]!;
  const push = useRef<((m: unknown) => void) | null>(null);
  const onReady = useCallback((p: (m: unknown) => void) => {
    push.current = p;
  }, []);
  const onAction = useCallback((t: string) => setLog((l) => [...l, t]), []);

  useEffect(() => {
    if (id !== "progress") return;
    const start = Date.now();
    const timer = window.setInterval(() => {
      const s = Math.floor((Date.now() - start) / 1000);
      push.current?.({
        version: "1.0",
        updateDataModel: {
          surfaceId: "run-1",
          path: "/elapsed",
          value: `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`,
        },
      });
    }, 1000);
    return () => window.clearInterval(timer);
  }, [id]);

  return (
    <main className="spike-page">
      <h1>A2UI spike</h1>
      <p className="spike-banner">Throwaway prototype. Hard-coded messages, no backend, not part of Folio.</p>
      <div className="spike-tabs" role="group" aria-label="Scenario">
        {scenarios.map((s) => (
          <button key={s.id} type="button" aria-pressed={s.id === id} onClick={() => setId(s.id)}>
            {s.label}
          </button>
        ))}
      </div>
      <p>{scenario.note}</p>
      <SafeSurface
        key={scenario.id}
        messages={scenario.messages}
        fallback="This card could not be shown."
        onAction={onAction}
        onReady={onReady}
      />
      <h2>Actions sent back to the agent</h2>
      <p className="spike-log" aria-live="polite">
        {log.length === 0 ? "None yet." : log.join("\n")}
      </p>
    </main>
  );
}
