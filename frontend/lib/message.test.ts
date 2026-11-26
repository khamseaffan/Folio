import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import { messageFrom } from "./message.ts";

const good = JSON.parse(
  readFileSync(join(import.meta.dirname, "a2ui", "fixtures", "good-plan.json"), "utf8"),
) as unknown;

const line = {
  id: "m1",
  role: "assistant",
  kind: "plan_card",
  body: "Plan\n1. One\n2. Two",
  created_at: "2026-11-25T10:00:00+00:00",
  peer_name: null,
};

test("a message of an old kind parses as it did", () => {
  const parsed = messageFrom({ ...line, kind: "chat" });
  assert.equal(parsed?.kind, "chat");
  assert.equal(parsed?.card, undefined);
});

test("a plan card message with no card field is a plain line of text", () => {
  const parsed = messageFrom(line);
  assert.equal(parsed?.kind, "plan_card");
  assert.equal(parsed?.body, line.body);
  assert.equal(parsed?.card, undefined);
});

test("an unknown kind with extra fields still parses", () => {
  const parsed = messageFrom({ ...line, kind: "something_new", card: { x: 1 }, extra: true });
  assert.equal(parsed?.kind, "something_new");
  assert.equal(parsed?.card, undefined);
});

test("an old heartbeat message parses as a plain line of text", () => {
  const parsed = messageFrom({ ...line, kind: "heartbeat", body: "Checked the notes." });
  assert.equal(parsed?.kind, "heartbeat");
  assert.equal(parsed?.body, "Checked the notes.");
  assert.equal(parsed?.card, undefined);
});

test("a plan card message with a good card carries the card", () => {
  const parsed = messageFrom({ ...line, card: { payload: good, state: "open", values: null } });
  assert.equal(parsed?.card?.state, "open");
});

test("a bad card never rejects the message, it stays text", () => {
  for (const card of [
    { payload: { hello: "world" }, state: "open", values: null },
    { payload: good, state: "weird", values: null },
    { payload: good, state: "answered", values: null },
    { payload: good, state: "answered", values: { depth: ["bogus"] } },
    "text",
    null,
  ]) {
    const parsed = messageFrom({ ...line, card });
    assert.notEqual(parsed, null);
    assert.equal(parsed?.card, undefined);
    assert.equal(parsed?.body, line.body);
  }
});

test("a card on a message that is not an assistant plan card is ignored", () => {
  const parsed = messageFrom({
    ...line,
    role: "person",
    card: { payload: good, state: "open", values: null },
  });
  assert.equal(parsed?.card, undefined);
});
