"use client";

// The research plan card. It draws a card the validator accepted (lib/a2ui/card.ts) with native
// controls, so the catalog is eight small pieces and there is no renderer library. Every string is
// put on the page as text by React, never as markup.
import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { initialValues, type Card, type Comp, type Value, type Values } from "../../lib/a2ui/card";
import type { CardState } from "../../lib/message";

type Props = {
  card: Card;
  state: CardState;
  // What the person confirmed, on an answered card.
  answered: Values | null;
  // The plain text of the plan, shown when the card is stale.
  body: string;
  speaker: string;
  // Another turn is running, so a second answer must wait.
  busy: boolean;
  onSubmit: (values: Values) => void;
};

export default function PlanCard({ card, state, answered, body, speaker, busy, onSubmit }: Props) {
  const group = useId();
  const [values, setValues] = useState<Values>(() => answered ?? initialValues(card));
  const [sent, setSent] = useState(false);
  const [refused, setRefused] = useState(false);
  const status = useRef<HTMLParagraphElement>(null);
  const wasBusy = useRef(false);
  const byId = new Map(card.components.map((comp) => [comp.id, comp]));
  const locked = state !== "open";
  const titled = card.components.some((comp) => comp.kind === "Text" && comp.variant === "heading");

  // A send that ended with the card still open was refused. Say so and let the person try again.
  useEffect(() => {
    if (busy) {
      wasBusy.current = true;
      return;
    }
    if (wasBusy.current && sent && state === "open") {
      wasBusy.current = false;
      setSent(false);
      setRefused(true);
    }
  }, [busy, sent, state]);

  if (state === "stale") {
    return (
      <section className="plan-card" data-state="stale" aria-label="Research plan">
        <p className="plan-tag">Replaced by your reply</p>
        <p className="plan-plain">{body}</p>
      </section>
    );
  }

  function change(name: string, next: Value) {
    setValues((current) => ({ ...current, [name]: next }));
  }

  function submit() {
    if (locked || sent || busy) return;
    setSent(true);
    setRefused(false);
    onSubmit(values);
    // The button is about to disable. Keep focus on the line that announces the result.
    status.current?.focus();
  }

  function enter(event: KeyboardEvent<HTMLTextAreaElement>) {
    // Enter ends a line edit. It does not confirm the plan; the button does.
    if (event.key === "Enter") event.preventDefault();
  }

  function draw(comp: Comp): ReactNode {
    switch (comp.kind) {
      case "Text": {
        if (comp.variant === "heading") {
          return (
            <h3 key={comp.id} className="plan-heading" id={`${group}-title`}>
              {comp.text}
            </h3>
          );
        }
        return (
          <p key={comp.id} className={comp.variant === "caption" ? "plan-caption" : "plan-line"}>
            {comp.text}
          </p>
        );
      }
      case "Column":
      case "Row":
        return (
          <div key={comp.id} className={comp.kind === "Row" ? "plan-row" : "plan-col"}>
            {comp.children.map((child) => {
              const found = byId.get(child);
              return found === undefined ? null : draw(found);
            })}
          </div>
        );
      case "Divider":
        return <hr key={comp.id} className="plan-rule" />;
      case "CheckBox":
        return (
          <label key={comp.id} className="plan-check">
            <input
              type="checkbox"
              checked={values[comp.name] === true}
              disabled={locked}
              onChange={(event) => change(comp.name, event.target.checked)}
            />
            <span>{comp.label}</span>
          </label>
        );
      case "TextField": {
        const current = values[comp.name];
        return (
          <label key={comp.id} className="plan-text">
            <span>{comp.label}</span>
            <textarea
              rows={2}
              value={typeof current === "string" ? current : ""}
              maxLength={500}
              disabled={locked}
              onKeyDown={enter}
              // One paragraph: a pasted line break would fail the card's own text rules.
              onChange={(event) => change(comp.name, event.target.value.replace(/[\r\n\t]+/g, " "))}
            />
          </label>
        );
      }
      case "ChoicePicker": {
        const current = Array.isArray(values[comp.name]) ? (values[comp.name] as string[]) : [];
        return (
          <fieldset key={comp.id} className="plan-choice" disabled={locked}>
            <legend>{comp.label}</legend>
            <div className="plan-options">
              {comp.options.map((option) => {
                const on = current.includes(option.value);
                return (
                  <label key={option.value} className="plan-option" data-on={on}>
                    <input
                      type={comp.multiple ? "checkbox" : "radio"}
                      name={`${group}-${comp.name}`}
                      checked={on}
                      onChange={() =>
                        change(
                          comp.name,
                          comp.multiple
                            ? on
                              ? current.filter((item) => item !== option.value)
                              : [...current, option.value]
                            : [option.value],
                        )
                      }
                    />
                    <span>{option.label}</span>
                  </label>
                );
              })}
            </div>
          </fieldset>
        );
      }
      case "Button": {
        const label = byId.get(comp.child);
        return (
          <button
            key={comp.id}
            type="submit"
            className="primary plan-confirm"
            disabled={locked || sent || busy}
          >
            {label?.kind === "Text" ? label.text : "Confirm"}
          </button>
        );
      }
    }
  }

  const root = byId.get(card.root);
  const message = locked
    ? `Answered. ${speaker} has your plan.`
    : sent
      ? `Plan confirmed. ${speaker} is starting the research.`
      : refused
        ? "That did not go through. Your choices are still here, so you can confirm again."
        : "";

  return (
    <section
      className="plan-card"
      data-state={state}
      {...(titled
        ? { "aria-labelledby": `${group}-title` }
        : { "aria-label": "Research plan" })}
    >
      {locked ? <p className="plan-tag">Answered</p> : null}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        {root === undefined ? null : draw(root)}
      </form>
      <p ref={status} className="plan-status" role="status" aria-live="polite" tabIndex={-1}>
        {message}
      </p>
    </section>
  );
}
