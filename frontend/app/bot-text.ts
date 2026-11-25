import type { Bot } from "../lib/api";

// Plain words for a heartbeat interval, or null when the heartbeat is off.
export function heartbeatText(minutes: number | null): string | null {
  if (minutes === null) return null;
  if (minutes === 60) return "every hour";
  if (minutes === 1440) return "once a day";
  if (minutes % 60 === 0) return `every ${minutes / 60} hours`;
  return `every ${minutes} minutes`;
}

// One short line of state for a bot row, from data the app already has.
export function botStatus(bot: Bot): string {
  if (bot.working) return "Working";
  const beat = heartbeatText(bot.heartbeatEveryMinutes);
  return beat === null ? "Ready" : `Wakes ${beat}`;
}
