// A bot's face: its first letter on one of four tints. The name is always written next to it,
// so colour is never the only way to tell bots apart.
export type BotTone = 1 | 2 | 3 | 4;

export function toneFor(id: string): BotTone {
  let sum = 0;
  for (let index = 0; index < id.length; index += 1) sum = (sum + id.charCodeAt(index) * (index + 1)) % 4;
  return (sum + 1) as BotTone;
}

type Props = { name: string; tone: BotTone; size?: "sm" | "md" | "lg" };

export function BotAvatar({ name, tone, size = "md" }: Props) {
  const letter = Array.from(name.trim())[0]?.toUpperCase() ?? "F";
  return (
    <span className="bot-avatar" data-tone={tone} data-size={size} aria-hidden="true">
      {letter}
    </span>
  );
}
