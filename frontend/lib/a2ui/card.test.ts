import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import { checkValues, initialValues, parseCard } from "./card.ts";

const dir = join(import.meta.dirname, "fixtures");
const load = (name: string): unknown => JSON.parse(readFileSync(join(dir, name), "utf8"));

test("a good plan card is accepted", () => {
  const result = parseCard(load("good-plan.json"));
  assert.equal(result.ok, true);
  if (!result.ok) return;
  assert.equal(result.card.root, "root");
  assert.deepEqual(initialValues(result.card).depth, ["standard"]);
});

for (const name of readdirSync(dir).filter((file) => file.startsWith("bad-"))) {
  test(`${name} is rejected`, () => {
    const result = parseCard(load(name));
    assert.equal(result.ok, false);
    if (!result.ok) assert.notEqual(result.reason, "");
  });
}

test("a null, a string and an array are rejected without throwing", () => {
  for (const value of [null, "card", 4, [], undefined]) {
    assert.equal(parseCard(value).ok, false);
  }
});

test("answers are checked against the card", () => {
  const parsed = parseCard(load("good-plan.json"));
  assert.equal(parsed.ok, true);
  if (!parsed.ok) return;
  const values = { ...initialValues(parsed.card), q1inc: false, focus: ["cost", "cold"] };
  assert.deepEqual(checkValues(parsed.card, values), values);
  assert.equal(checkValues(parsed.card, { ...values, depth: ["bogus"] }), null);
  assert.equal(checkValues(parsed.card, { ...values, extra: "x" }), null);
  assert.equal(checkValues(parsed.card, { ...values, q1inc: "yes" }), null);
  assert.equal(checkValues(parsed.card, { ...values, q1: "x".repeat(600) }), null);
  assert.equal(checkValues(parsed.card, { ...values, depth: ["quick", "deep"] }), null);
});
