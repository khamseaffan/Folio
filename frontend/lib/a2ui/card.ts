// The research plan card. A model composes it as A2UI v1.0 data (a surface with a flat list of
// components and a data model); this file decides whether the data is safe to show. The backend
// runs the same rules (backend/app/plan_card.py) and both read the fixtures in ./fixtures, so the
// two stay in step. No imports: a card is data, and this file is read by the node test runner.

export const CATALOG_ID = "https://folio.khamseaffan.com/a2ui/catalogs/plan-v1";
export const SUBMIT_ACTION = "submit_answers";

export const LIMITS = {
  json: 12_000,
  components: 40,
  depth: 5,
  children: 20,
  text: 400,
  allText: 3_000,
  options: 8,
  value: 500,
  // All the text a person types into one card, so the confirmed plan stays inside 6,000 characters.
  allValues: 1_500,
} as const;

export type Variant = "body" | "heading" | "caption";

export type Option = { label: string; value: string };

export type Comp =
  | { id: string; kind: "Text"; text: string; variant: Variant }
  | { id: string; kind: "Column" | "Row"; children: string[] }
  | { id: string; kind: "Divider" }
  | { id: string; kind: "CheckBox"; label: string; name: string }
  | {
      id: string;
      kind: "ChoicePicker";
      label: string;
      name: string;
      options: Option[];
      multiple: boolean;
    }
  | { id: string; kind: "TextField"; label: string; name: string }
  | { id: string; kind: "Button"; child: string };

export type Value = string | boolean | string[];
export type Values = Record<string, Value>;

export type Card = {
  components: Comp[];
  root: string;
  data: Values;
};

export type Parsed = { ok: true; card: Card } | { ok: false; reason: string };

class Reject extends Error {}

function no(reason: string): never {
  throw new Reject(reason);
}

type Rec = Record<string, unknown>;

function isRec(value: unknown): value is Rec {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

const ID = /^[A-Za-z][A-Za-z0-9_]{0,31}$/;
const POINTER = /^\/[A-Za-z][A-Za-z0-9_]{0,31}$/;
const OPTION_VALUE = /^[A-Za-z0-9_-]{1,40}$/;
// Control characters, markup, URL schemes and protocol relative paths. Text is also rendered as
// text, never as markup, so this is a second line and not the only one.
const CONTROL = /[\u0000-\u001f\u007f]/;
const MARKUP = /<\s*[a-zA-Z/!?]/;
const SCHEME = /\b(?:https?|javascript|data|file|vbscript|ftp|blob|mailto|tel):/i;
const RELATIVE_HOST = /(?:^|[\s(\[])\/\/\S/;

function unsafe(text: string): boolean {
  return CONTROL.test(text) || MARKUP.test(text) || SCHEME.test(text) || RELATIVE_HOST.test(text);
}

function only(rec: Rec, keys: string[], where: string): void {
  for (const key of Object.keys(rec)) {
    if (!keys.includes(key)) no(`${where} has a property that is not allowed: ${key}`);
  }
}

let spent = 0;

function text(value: unknown, where: string, max: number = LIMITS.text): string {
  if (typeof value !== "string") return no(`${where} is not text`);
  if (value.length > max) no(`${where} is too long`);
  if (unsafe(value)) no(`${where} has text that is not allowed`);
  spent += value.length;
  return value;
}

function pointer(value: unknown, where: string): string {
  if (!isRec(value)) return no(`${where} is not a binding`);
  only(value, ["@path"], where);
  const path = value["@path"];
  if (typeof path !== "string" || !POINTER.test(path)) return no(`${where} has a bad path`);
  return path.slice(1);
}

function id(value: unknown, where: string): string {
  if (typeof value !== "string" || !ID.test(value)) return no(`${where} has a bad id`);
  return value;
}

function component(raw: unknown, index: number): Comp {
  if (!isRec(raw)) return no(`component ${index} is not an object`);
  const cid = id(raw.id, `component ${index}`);
  const kind = raw.component;
  const where = `component ${cid}`;
  switch (kind) {
    case "Text": {
      only(raw, ["id", "component", "text", "variant"], where);
      const variant = raw.variant ?? "body";
      if (variant !== "body" && variant !== "heading" && variant !== "caption") {
        return no(`${where} has a bad variant`);
      }
      return { id: cid, kind, text: text(raw.text, where), variant };
    }
    case "Column":
    case "Row": {
      only(raw, ["id", "component", "children"], where);
      if (!Array.isArray(raw.children) || raw.children.length > LIMITS.children) {
        return no(`${where} has bad children`);
      }
      return { id: cid, kind, children: raw.children.map((child) => id(child, where)) };
    }
    case "Divider":
      only(raw, ["id", "component"], where);
      return { id: cid, kind };
    case "CheckBox":
      only(raw, ["id", "component", "label", "value"], where);
      return {
        id: cid,
        kind,
        label: text(raw.label, where),
        name: pointer(raw.value, where),
      };
    case "TextField":
      only(raw, ["id", "component", "label", "value"], where);
      return {
        id: cid,
        kind,
        label: text(raw.label, where),
        name: pointer(raw.value, where),
      };
    case "ChoicePicker": {
      only(raw, ["id", "component", "label", "variant", "options", "value"], where);
      const variant = raw.variant ?? "mutuallyExclusive";
      if (variant !== "mutuallyExclusive" && variant !== "multipleSelection") {
        return no(`${where} has a bad variant`);
      }
      const given = raw.options;
      if (!Array.isArray(given) || given.length < 1 || given.length > LIMITS.options) {
        return no(`${where} has bad options`);
      }
      const options = given.map((item): Option => {
        if (!isRec(item)) return no(`${where} has a bad option`);
        only(item, ["label", "value"], where);
        const value = item.value;
        if (typeof value !== "string" || !OPTION_VALUE.test(value)) {
          return no(`${where} has a bad option value`);
        }
        return { label: text(item.label, where), value };
      });
      if (new Set(options.map((option) => option.value)).size !== options.length) {
        no(`${where} repeats an option value`);
      }
      return {
        id: cid,
        kind,
        label: text(raw.label, where),
        name: pointer(raw.value, where),
        options,
        multiple: variant === "multipleSelection",
      };
    }
    case "Button": {
      only(raw, ["id", "component", "child", "action"], where);
      const action = raw.action;
      const event = isRec(action) ? action.event : undefined;
      if (!isRec(action) || Object.keys(action).length !== 1 || !isRec(event)) {
        return no(`${where} has an action that is not allowed`);
      }
      if (Object.keys(event).length !== 1 || event.name !== SUBMIT_ACTION) {
        return no(`${where} has an action that is not allowed`);
      }
      return { id: cid, kind, child: id(raw.child, where) };
    }
    default:
      return no(`component ${cid} is not in the catalog`);
  }
}

function checkValue(comp: Comp, value: unknown): Value {
  const where = `the value of ${comp.id}`;
  if (comp.kind === "CheckBox") {
    if (typeof value !== "boolean") return no(`${where} is not true or false`);
    return value;
  }
  if (comp.kind === "TextField") {
    if (typeof value !== "string" || value.length > LIMITS.value || unsafe(value)) {
      return no(`${where} is not allowed`);
    }
    return value;
  }
  if (comp.kind === "ChoicePicker") {
    if (!Array.isArray(value) || !value.every((item) => typeof item === "string")) {
      return no(`${where} is not a list`);
    }
    const allowed = new Set(comp.options.map((option) => option.value));
    const picked = value as string[];
    if (new Set(picked).size !== picked.length || !picked.every((item) => allowed.has(item))) {
      return no(`${where} has a value the card does not offer`);
    }
    if (!comp.multiple && picked.length > 1) return no(`${where} has more than one choice`);
    return picked;
  }
  return no(`${comp.id} takes no value`);
}

function typedTotal(values: Values): void {
  let total = 0;
  for (const value of Object.values(values)) if (typeof value === "string") total += value.length;
  if (total > LIMITS.allValues) no("the values have too much text");
}

function inputs(components: Comp[]): Extract<Comp, { name: string }>[] {
  return components.filter((comp): comp is Extract<Comp, { name: string }> => "name" in comp);
}

function build(input: unknown): Card {
  spent = 0;
  if (JSON.stringify(input).length > LIMITS.json) no("the card is too large");
  if (!isRec(input)) return no("the card is not an object");
  only(input, ["version", "createSurface"], "the card");
  if (input.version !== "1.0") no("the card version is not supported");
  const surface = input.createSurface;
  if (!isRec(surface)) return no("the card has no surface");
  only(surface, ["surfaceId", "catalogId", "components", "dataModel"], "the surface");
  id(surface.surfaceId, "the surface");
  if (surface.catalogId !== CATALOG_ID) no("the catalog is not the plan catalog");
  const list = surface.components;
  if (!Array.isArray(list) || list.length < 1 || list.length > LIMITS.components) {
    return no("the card has a bad number of components");
  }
  const components = list.map(component);
  if (spent > LIMITS.allText) no("the card has too much text");
  const byId = new Map<string, Comp>();
  for (const comp of components) {
    if (byId.has(comp.id)) no(`the id ${comp.id} is used twice`);
    byId.set(comp.id, comp);
  }
  if (!byId.has("root")) no("the card has no root");

  // Every child is placed once, the root is nobody's child, and nothing is left out.
  const placed = new Map<string, string>();
  for (const comp of components) {
    const kids = comp.kind === "Column" || comp.kind === "Row" ? comp.children : [];
    const own = comp.kind === "Button" ? [comp.child] : kids;
    for (const child of own) {
      const target = byId.get(child);
      if (target === undefined) no(`${comp.id} points at ${child}, which does not exist`);
      if (child === "root") no("the root is placed inside another component");
      if (placed.has(child)) no(`${child} is placed twice`);
      if (comp.kind === "Button" && target?.kind !== "Text") no("a button holds only text");
      placed.set(child, comp.id);
    }
  }
  for (const comp of components) {
    if (comp.id !== "root" && !placed.has(comp.id)) no(`${comp.id} is not placed in the card`);
  }
  const depthOf = (cid: string, seen: Set<string>): number => {
    if (seen.has(cid)) return no("the card has a loop");
    seen.add(cid);
    const comp = byId.get(cid);
    if (comp === undefined) return 0;
    const kids =
      comp.kind === "Column" || comp.kind === "Row"
        ? comp.children
        : comp.kind === "Button"
          ? [comp.child]
          : [];
    return 1 + Math.max(0, ...kids.map((child) => depthOf(child, new Set(seen))));
  };
  if (depthOf("root", new Set()) > LIMITS.depth) no("the card is nested too deep");

  const buttons = components.filter((comp) => comp.kind === "Button");
  if (buttons.length !== 1) no("the card needs exactly one button");
  const fields = inputs(components);
  if (fields.length < 1) no("the card has nothing to answer");
  const names = fields.map((field) => field.name);
  if (new Set(names).size !== names.length) no("two inputs share one value");

  const model = surface.dataModel;
  if (!isRec(model)) return no("the card has no data");
  const known = new Set(names);
  for (const key of Object.keys(model)) {
    if (!known.has(key)) no(`the data has a key nothing uses: ${key}`);
  }
  const data: Values = {};
  for (const field of fields) {
    if (!(field.name in model)) no(`the data has no value for ${field.name}`);
    data[field.name] = checkValue(field, model[field.name]);
  }
  typedTotal(data);
  return { components, root: "root", data };
}

export function parseCard(input: unknown): Parsed {
  try {
    return { ok: true, card: build(input) };
  } catch (error) {
    if (error instanceof Reject) return { ok: false, reason: error.message };
    return { ok: false, reason: "the card could not be read" };
  }
}

export function initialValues(card: Card): Values {
  return structuredClone(card.data);
}

/** The values when they are exactly the card's inputs, each of the right kind. Otherwise null. */
export function checkValues(card: Card, values: unknown): Values | null {
  if (!isRec(values)) return null;
  const fields = inputs(card.components);
  if (Object.keys(values).length !== fields.length) return null;
  try {
    const checked: Values = {};
    for (const field of fields) {
      if (!(field.name in values)) return null;
      checked[field.name] = checkValue(field, values[field.name]);
    }
    typedTotal(checked);
    return checked;
  } catch {
    return null;
  }
}
