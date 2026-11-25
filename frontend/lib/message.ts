// A message of a thread as the API sends it, read strictly. A plan card message carries a card
// beside its plain text body. A card that is missing or does not pass the card rules is dropped
// and the message stays what it always was: a line of text. A bad card never rejects the thread.
import { checkValues, parseCard, type Card, type Values } from "./a2ui/card.ts";

export type CardState = "open" | "answered" | "stale";

export type PlanCardView = {
  card: Card;
  state: CardState;
  // What the person confirmed, on an answered card.
  values: Values | null;
};

// Besides chat, failure and the other kinds, a thread holds inline lines: "handoff_in" (a
// message from another bot), "handoff_out" (a message sent to another bot), "heartbeat", and
// "plan_card" (the research plan as a card, its body being the plan as plain text).
export type ThreadMessage = {
  id: string;
  role: string;
  kind: string;
  body: string;
  created_at: string;
  // The other bot's name at the time, on a handoff line.
  peerName?: string | null;
  // Only on a "plan_card" message whose card passed the rules.
  card?: PlanCardView;
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function textField(body: Record<string, unknown>, key: string): string | null {
  const value = body[key];
  return typeof value === "string" ? value : null;
}

export function cardFrom(body: unknown): PlanCardView | null {
  if (!isRecord(body)) return null;
  const parsed = parseCard(body.payload);
  if (!parsed.ok) return null;
  const state = body.state;
  if (state !== "open" && state !== "answered" && state !== "stale") return null;
  let values: Values | null = null;
  if (body.values !== null && body.values !== undefined) {
    values = checkValues(parsed.card, body.values);
    if (values === null) return null;
  }
  if (state === "answered" && values === null) return null;
  return { card: parsed.card, state, values };
}

export function messageFrom(body: unknown): ThreadMessage | null {
  if (!isRecord(body)) return null;
  const id = textField(body, "id");
  const role = textField(body, "role");
  const kind = textField(body, "kind");
  const messageBody = textField(body, "body");
  const createdAt = textField(body, "created_at");
  if (
    id === null ||
    id === "" ||
    role === null ||
    kind === null ||
    messageBody === null ||
    createdAt === null
  ) {
    return null;
  }
  const peerName = body.peer_name;
  if (peerName !== undefined && peerName !== null && typeof peerName !== "string") return null;
  const view = kind === "plan_card" && role === "assistant" ? cardFrom(body.card) : null;
  return {
    id,
    role,
    kind,
    body: messageBody,
    created_at: createdAt,
    ...(peerName === undefined ? {} : { peerName }),
    ...(view === null ? {} : { card: view }),
  };
}
