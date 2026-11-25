"use client";

import type { Bot } from "../lib/api";
import { BotAvatar, toneFor } from "./bot-avatar";

type Props = {
  bots: Bot[];
  openBotId: string | null;
  disabled: boolean;
  onOpen: (botId: string) => void;
};

// On a phone the sidebar is a menu, so the bots also sit in a row above the conversation:
// one tap switches bot, and a bot that is working shows it without opening the menu.
export function BotStrip({ bots, openBotId, disabled, onOpen }: Props) {
  return (
    <nav className="bot-strip" aria-label="Bots">
      {bots.map((bot) => (
        <button
          key={bot.id}
          type="button"
          className="strip-chip"
          aria-current={bot.id === openBotId ? "true" : undefined}
          disabled={disabled}
          onClick={() => onOpen(bot.id)}
        >
          <BotAvatar name={bot.name} tone={toneFor(bot.id)} size="sm" />
          <span className="strip-name">{bot.name}</span>
          {bot.working ? <span className="strip-working">Working</span> : null}
        </button>
      ))}
    </nav>
  );
}
