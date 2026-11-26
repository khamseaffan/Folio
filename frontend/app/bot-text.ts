import type { Bot } from "../lib/api";

// One short line of state for a bot row, from data the app already has.
export function botStatus(bot: Bot): string {
  return bot.working ? "Working" : "Ready";
}
