"use client";

import { ChevronDownIcon } from "@heroicons/react/24/outline";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";

export type MenuItem = {
  key: string;
  label: string;
  icon?: ReactNode;
  // An item with an href is a download link. Any other item is a button.
  href?: string;
  onSelect?: () => void;
};

type Props = {
  label: string;
  busyLabel?: string;
  icon: ReactNode;
  busy?: boolean;
  // A busy menu keeps its button, but its items do nothing until the work is done.
  items: MenuItem[];
};

// A small menu button: the button opens a list, the arrow keys move in it, Escape closes it and
// puts focus back on the button, and so does choosing an item or tabbing away.
export function ActionMenu({ label, busyLabel, icon, busy = false, items }: Props) {
  const [open, setOpen] = useState(false);
  const [start, setStart] = useState<"first" | "last">("first");
  const wrap = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const id = useId();

  useEffect(() => {
    if (!open) return;
    const found = menu.current?.querySelectorAll<HTMLElement>('[role="menuitem"]');
    if (found === undefined || found.length === 0) return;
    (start === "last" ? found[found.length - 1] : found[0])?.focus();
  }, [open, start]);

  useEffect(() => {
    if (!open) return;
    function outside(event: PointerEvent) {
      if (wrap.current !== null && !wrap.current.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);

  function close(returnFocus: boolean) {
    setOpen(false);
    if (returnFocus) trigger.current?.focus();
  }

  function openAt(where: "first" | "last") {
    setStart(where);
    setOpen(true);
  }

  function onTriggerKey(event: React.KeyboardEvent) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      openAt("first");
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      openAt("last");
    }
  }

  function onMenuKey(event: React.KeyboardEvent) {
    const nodes = Array.from(
      menu.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? [],
    );
    const at = nodes.indexOf(document.activeElement as HTMLElement);
    const move = (to: number) => {
      event.preventDefault();
      nodes[(to + nodes.length) % nodes.length]?.focus();
    };
    if (event.key === "ArrowDown") move(at + 1);
    else if (event.key === "ArrowUp") move(at - 1);
    else if (event.key === "Home") move(0);
    else if (event.key === "End") move(nodes.length - 1);
    else if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      close(true);
    } else if (event.key === "Tab") {
      setOpen(false);
    }
  }

  return (
    <div className="action-menu-wrap" ref={wrap}>
      <button
        ref={trigger}
        type="button"
        className="quiet action-menu-button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        aria-busy={busy || undefined}
        onClick={() => (open ? close(false) : openAt("first"))}
        onKeyDown={onTriggerKey}
      >
        {icon}
        {busy && busyLabel !== undefined ? busyLabel : label}
        <ChevronDownIcon aria-hidden="true" className="action-menu-chevron" />
      </button>
      {open ? (
        <div
          ref={menu}
          id={id}
          role="menu"
          aria-label={label}
          className="action-menu"
          onKeyDown={onMenuKey}
        >
          {items.map((item) =>
            item.href !== undefined ? (
              <a
                key={item.key}
                role="menuitem"
                tabIndex={-1}
                href={item.href}
                download
                onClick={() => close(true)}
              >
                {item.icon}
                {item.label}
              </a>
            ) : (
              <button
                key={item.key}
                type="button"
                role="menuitem"
                tabIndex={-1}
                aria-disabled={busy || undefined}
                onClick={() => {
                  if (busy) return;
                  close(true);
                  item.onSelect?.();
                }}
              >
                {item.icon}
                {item.label}
              </button>
            ),
          )}
        </div>
      ) : null}
    </div>
  );
}
