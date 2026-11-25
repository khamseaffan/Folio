"use client";
// THROWAWAY SPIKE. Renders A2UI messages with the Folio catalog and fails safe.
// Mount it with a `key` per message set: the processor is built once per mount.
import { useEffect, useState, useSyncExternalStore } from "react";
import { MessageProcessor } from "@a2ui/web_core";
import { injectBasicCatalogStyles } from "@a2ui/web_core/catalogs/basic/v1";
import { A2uiSurface } from "@a2ui/react";
import { ALLOWED_COMPONENTS, folioCatalog } from "./catalog";
import "./theme.css";

type Props = {
  messages: unknown[];
  fallback: string;
  onAction: (text: string) => void;
  /** Called with a pusher so code can stream data model updates. */
  onReady?: (push: (msg: unknown) => void) => void;
};

type Built = { processor: MessageProcessor; errors: string[]; push: (m: unknown) => void };

function disallowed(m: unknown): string[] {
  if (typeof m !== "object" || m === null) return [];
  const rec = m as Record<string, { components?: { component?: unknown }[] } | undefined>;
  const list = rec.createSurface?.components ?? rec.updateComponents?.components ?? [];
  return list
    .map((c) => String(c?.component))
    .filter((name) => !ALLOWED_COMPONENTS.includes(name));
}

type Part = { id?: string; component?: unknown; child?: unknown; children?: unknown };

/** Ids a component points at. A template child list ({ path, componentId }) points at one id. */
function refs(c: Part): string[] {
  const out: string[] = [];
  if (typeof c.child === "string") out.push(c.child);
  if (Array.isArray(c.children)) out.push(...c.children.filter((x): x is string => typeof x === "string"));
  else if (typeof c.children === "object" && c.children !== null) {
    const id = (c.children as { componentId?: unknown }).componentId;
    if (typeof id === "string") out.push(id);
  }
  return out;
}

/** A card with a part missing is worse than no card, so a dangling id rejects the whole card. */
function dangling(m: unknown): string[] {
  if (typeof m !== "object" || m === null) return [];
  const create = (m as { createSurface?: { components?: Part[] } }).createSurface;
  if (!create?.components) return [];
  const ids = new Set(create.components.map((c) => c.id));
  const missing = create.components.flatMap(refs).filter((id) => !ids.has(id));
  if (!ids.has("root")) missing.push("root");
  return missing;
}

function build(messages: unknown[], onAction: (t: string) => void): Built {
  const errors: string[] = [];
  const processor = new MessageProcessor(
    [folioCatalog],
    (a) => onAction(`${a.name} ${JSON.stringify(a.context)} from ${a.sourceComponentId}`),
    {
      errorHandler: (e) => errors.push(JSON.stringify(e).slice(0, 300)),
      reportErrorsOnly: true,
    },
  );
  const push = (m: unknown) => {
    // The library drops an unknown component without an error, which would show a
    // half card. A card that is missing a part is worse than no card, so reject it.
    const bad = disallowed(m);
    if (bad.length > 0) {
      errors.push(`Component not allowed: ${bad.join(", ")}`);
      return;
    }
    const gone = dangling(m);
    if (gone.length > 0) {
      errors.push(`Component missing: ${gone.join(", ")}`);
      return;
    }
    try {
      processor.processMessages([m] as never);
    } catch (e) {
      errors.push(String(e).slice(0, 300));
    }
  };
  messages.forEach(push);
  return { processor, errors, push };
}

export function SafeSurface({ messages, fallback, onAction, onReady }: Props) {
  const [built] = useState(() => build(messages, onAction));
  const [, setTick] = useState(0);
  // A2uiSurface has no server snapshot, so it only renders on the client.
  const client = useSyncExternalStore(
    () => () => {},
    () => true,
    () => false,
  );

  useEffect(() => {
    injectBasicCatalogStyles();
    const bump = () => setTick((n) => n + 1);
    const a = built.processor.onSurfaceCreated(bump);
    const b = built.processor.onSurfaceDeleted(bump);
    onReady?.(built.push);
    bump();
    return () => {
      a.unsubscribe();
      b.unsubscribe();
    };
  }, [built, onReady]);

  if (!client) return <div className="a2ui-folio" aria-busy="true" />;
  const surfaces = Array.from(built.processor.model.surfacesMap.values());
  if (built.errors.length > 0 || surfaces.length === 0) {
    return (
      <div className="spike-fallback" role="status">
        <p>{fallback}</p>
        <ul className="spike-errors">
          {built.errors.map((e, i) => (
            <li key={i}>{e}</li>
          ))}
        </ul>
      </div>
    );
  }
  return (
    <div className="a2ui-folio">
      {surfaces.map((s) => (
        <A2uiSurface key={s.id} surface={s as never} />
      ))}
    </div>
  );
}
