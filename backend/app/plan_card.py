"""The research plan card: A2UI data that a model composes and code checks before anyone sees it.

A card is a surface with a flat list of components from a small catalog and a data model that
holds what the person can change. The same rules run in the frontend (frontend/lib/a2ui/card.ts),
and both read the fixtures in frontend/lib/a2ui/fixtures so they stay in step. Nothing in a card
is code: text is shown as text, and the only action is to submit the answers.
"""

import json
import re
from dataclasses import dataclass, field

CATALOG_ID = "https://folio.khamseaffan.com/a2ui/catalogs/plan-v1"
SUBMIT_ACTION = "submit_answers"
SURFACE_ID = "plan"

MAX_JSON = 12_000
MAX_COMPONENTS = 40
MAX_DEPTH = 5
MAX_CHILDREN = 20
MAX_TEXT = 400
MAX_ALL_TEXT = 3_000
MAX_OPTIONS = 8
MAX_VALUE = 500
# All the text a person types into one card, so the confirmed plan stays well inside the 6,000
# characters a research plan can hold.
MAX_ALL_VALUES = 1_500

_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,31}$")
_POINTER = re.compile(r"^/[A-Za-z][A-Za-z0-9_]{0,31}$")
_OPTION_VALUE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_MARKUP = re.compile(r"<\s*[a-zA-Z/!?]")
_SCHEME = re.compile(r"\b(?:https?|javascript|data|file|vbscript|ftp|blob|mailto|tel):", re.I)
_RELATIVE_HOST = re.compile(r"(?:^|[\s(\[])//\S")

Value = str | bool | list[str]


class CardRejected(Exception):
    """The card broke a rule. The message says which, for the log and for the repair prompt."""


@dataclass(frozen=True)
class Comp:
    id: str
    kind: str
    text: str = ""
    variant: str = "body"
    children: tuple[str, ...] = ()
    label: str = ""
    name: str = ""
    options: tuple[tuple[str, str], ...] = ()
    multiple: bool = False
    child: str = ""


@dataclass(frozen=True)
class Card:
    components: tuple[Comp, ...]
    root: str
    data: dict[str, Value] = field(default_factory=dict)

    def by_id(self) -> dict[str, Comp]:
        return {comp.id: comp for comp in self.components}

    def inputs(self) -> list[Comp]:
        return [comp for comp in self.components if comp.name != ""]


def _no(reason: str) -> CardRejected:
    return CardRejected(reason)


def _unsafe(text: str) -> bool:
    return bool(
        _CONTROL.search(text)
        or _MARKUP.search(text)
        or _SCHEME.search(text)
        or _RELATIVE_HOST.search(text)
    )


def _only(rec: dict, keys: tuple[str, ...], where: str) -> None:
    for key in rec:
        if key not in keys:
            raise _no(f"{where} has a property that is not allowed: {key}")


def _text(value: object, where: str, spent: list[int], limit: int = MAX_TEXT) -> str:
    if not isinstance(value, str):
        raise _no(f"{where} is not text")
    if len(value) > limit:
        raise _no(f"{where} is too long")
    if _unsafe(value):
        raise _no(f"{where} has text that is not allowed")
    spent[0] += len(value)
    return value


def _pointer(value: object, where: str) -> str:
    if not isinstance(value, dict):
        raise _no(f"{where} is not a binding")
    _only(value, ("@path",), where)
    path = value.get("@path")
    if not isinstance(path, str) or not _POINTER.match(path):
        raise _no(f"{where} has a bad path")
    return path[1:]


def _id(value: object, where: str) -> str:
    if not isinstance(value, str) or not _ID.match(value):
        raise _no(f"{where} has a bad id")
    return value


def _component(raw: object, index: int, spent: list[int]) -> Comp:
    if not isinstance(raw, dict):
        raise _no(f"component {index} is not an object")
    cid = _id(raw.get("id"), f"component {index}")
    kind = raw.get("component")
    where = f"component {cid}"
    if kind == "Text":
        _only(raw, ("id", "component", "text", "variant"), where)
        variant = raw.get("variant", "body")
        if variant not in ("body", "heading", "caption"):
            raise _no(f"{where} has a bad variant")
        return Comp(cid, "Text", text=_text(raw.get("text"), where, spent), variant=variant)
    if kind in ("Column", "Row"):
        _only(raw, ("id", "component", "children"), where)
        children = raw.get("children")
        if not isinstance(children, list) or len(children) > MAX_CHILDREN:
            raise _no(f"{where} has bad children")
        return Comp(cid, kind, children=tuple(_id(child, where) for child in children))
    if kind == "Divider":
        _only(raw, ("id", "component"), where)
        return Comp(cid, "Divider")
    if kind in ("CheckBox", "TextField"):
        _only(raw, ("id", "component", "label", "value"), where)
        return Comp(
            cid,
            kind,
            label=_text(raw.get("label"), where, spent),
            name=_pointer(raw.get("value"), where),
        )
    if kind == "ChoicePicker":
        _only(raw, ("id", "component", "label", "variant", "options", "value"), where)
        variant = raw.get("variant", "mutuallyExclusive")
        if variant not in ("mutuallyExclusive", "multipleSelection"):
            raise _no(f"{where} has a bad variant")
        given = raw.get("options")
        if not isinstance(given, list) or not 1 <= len(given) <= MAX_OPTIONS:
            raise _no(f"{where} has bad options")
        options: list[tuple[str, str]] = []
        for item in given:
            if not isinstance(item, dict):
                raise _no(f"{where} has a bad option")
            _only(item, ("label", "value"), where)
            value = item.get("value")
            if not isinstance(value, str) or not _OPTION_VALUE.match(value):
                raise _no(f"{where} has a bad option value")
            options.append((_text(item.get("label"), where, spent), value))
        if len({value for _, value in options}) != len(options):
            raise _no(f"{where} repeats an option value")
        return Comp(
            cid,
            "ChoicePicker",
            label=_text(raw.get("label"), where, spent),
            name=_pointer(raw.get("value"), where),
            options=tuple(options),
            multiple=variant == "multipleSelection",
        )
    if kind == "Button":
        _only(raw, ("id", "component", "child", "action"), where)
        action = raw.get("action")
        event = action.get("event") if isinstance(action, dict) else None
        if (
            not isinstance(action, dict)
            or len(action) != 1
            or not isinstance(event, dict)
            or len(event) != 1
            or event.get("name") != SUBMIT_ACTION
        ):
            raise _no(f"{where} has an action that is not allowed")
        return Comp(cid, "Button", child=_id(raw.get("child"), where))
    raise _no(f"component {cid} is not in the catalog")


def _check_value(comp: Comp, value: object) -> Value:
    where = f"the value of {comp.id}"
    if comp.kind == "CheckBox":
        if not isinstance(value, bool):
            raise _no(f"{where} is not true or false")
        return value
    if comp.kind == "TextField":
        if not isinstance(value, str) or len(value) > MAX_VALUE or _unsafe(value):
            raise _no(f"{where} is not allowed")
        return value
    if comp.kind == "ChoicePicker":
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise _no(f"{where} is not a list")
        allowed = {option for _, option in comp.options}
        if len(set(value)) != len(value) or not all(item in allowed for item in value):
            raise _no(f"{where} has a value the card does not offer")
        if not comp.multiple and len(value) > 1:
            raise _no(f"{where} has more than one choice")
        return list(value)
    raise _no(f"{comp.id} takes no value")


def _check_all(card: Card, values: object, exact: bool) -> dict[str, Value]:
    if not isinstance(values, dict):
        raise _no("the values are not an object")
    fields = card.inputs()
    names = {comp.name for comp in fields}
    if exact and set(values) != names:
        raise _no("the values do not match the card")
    checked: dict[str, Value] = {}
    for comp in fields:
        if comp.name not in values:
            raise _no(f"the data has no value for {comp.name}")
        checked[comp.name] = _check_value(comp, values[comp.name])
    typed = sum(len(value) for value in checked.values() if isinstance(value, str))
    if typed > MAX_ALL_VALUES:
        raise _no("the values have too much text")
    return checked


def _kids(comp: Comp) -> tuple[str, ...]:
    if comp.kind in ("Column", "Row"):
        return comp.children
    if comp.kind == "Button":
        return (comp.child,)
    return ()


def parse_card(payload: object) -> Card:
    """The card inside an A2UI envelope, or CardRejected. Never returns a card that broke a rule."""
    try:
        size = len(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))
    except (TypeError, ValueError) as error:
        raise _no("the card is not data") from error
    if size > MAX_JSON:
        raise _no("the card is too large")
    if not isinstance(payload, dict):
        raise _no("the card is not an object")
    _only(payload, ("version", "createSurface"), "the card")
    if payload.get("version") != "1.0":
        raise _no("the card version is not supported")
    surface = payload.get("createSurface")
    if not isinstance(surface, dict):
        raise _no("the card has no surface")
    _only(surface, ("surfaceId", "catalogId", "components", "dataModel"), "the surface")
    _id(surface.get("surfaceId"), "the surface")
    if surface.get("catalogId") != CATALOG_ID:
        raise _no("the catalog is not the plan catalog")
    listed = surface.get("components")
    if not isinstance(listed, list) or not 1 <= len(listed) <= MAX_COMPONENTS:
        raise _no("the card has a bad number of components")
    spent = [0]
    components = tuple(_component(raw, index, spent) for index, raw in enumerate(listed))
    if spent[0] > MAX_ALL_TEXT:
        raise _no("the card has too much text")
    by_id: dict[str, Comp] = {}
    for comp in components:
        if comp.id in by_id:
            raise _no(f"the id {comp.id} is used twice")
        by_id[comp.id] = comp
    if "root" not in by_id:
        raise _no("the card has no root")

    placed: set[str] = set()
    for comp in components:
        for child in _kids(comp):
            target = by_id.get(child)
            if target is None:
                raise _no(f"{comp.id} points at {child}, which does not exist")
            if child == "root":
                raise _no("the root is placed inside another component")
            if child in placed:
                raise _no(f"{child} is placed twice")
            if comp.kind == "Button" and target.kind != "Text":
                raise _no("a button holds only text")
            placed.add(child)
    for comp in components:
        if comp.id != "root" and comp.id not in placed:
            raise _no(f"{comp.id} is not placed in the card")

    def depth(cid: str, seen: frozenset[str]) -> int:
        if cid in seen:
            raise _no("the card has a loop")
        comp = by_id[cid]
        return 1 + max((depth(child, seen | {cid}) for child in _kids(comp)), default=0)

    if depth("root", frozenset()) > MAX_DEPTH:
        raise _no("the card is nested too deep")
    if sum(1 for comp in components if comp.kind == "Button") != 1:
        raise _no("the card needs exactly one button")
    card = Card(components=components, root="root")
    fields = card.inputs()
    if not fields:
        raise _no("the card has nothing to answer")
    if len({comp.name for comp in fields}) != len(fields):
        raise _no("two inputs share one value")
    model = surface.get("dataModel")
    if not isinstance(model, dict):
        raise _no("the card has no data")
    for key in model:
        if key not in {comp.name for comp in fields}:
            raise _no(f"the data has a key nothing uses: {key}")
    data = _check_all(card, model, exact=True)
    return Card(components=components, root="root", data=data)


def check_values(card: Card, values: object) -> dict[str, Value]:
    """What a person sent back, if it is exactly the card's inputs and each is a valid choice."""
    return _check_all(card, values, exact=True)


def initial_values(card: Card) -> dict[str, Value]:
    return {k: list(v) if isinstance(v, list) else v for k, v in card.data.items()}


def envelope(components: list[dict], data_model: dict) -> dict:
    """What a model returns is the components and the data. Code adds the envelope."""
    return {
        "version": "1.0",
        "createSurface": {
            "surfaceId": SURFACE_ID,
            "catalogId": CATALOG_ID,
            "components": components,
            "dataModel": data_model,
        },
    }


def _line(comp: Comp, values: dict[str, Value], answer: bool) -> str | None:
    if comp.kind == "Text":
        if comp.variant == "caption" and answer:
            return None
        return comp.text
    if comp.kind == "CheckBox":
        return f"{comp.label}: {'yes' if values.get(comp.name) is True else 'no'}"
    if comp.kind == "TextField":
        shown = values.get(comp.name)
        text = shown if isinstance(shown, str) else ""
        if text == "":
            return f"{comp.label}: (no answer)" if answer else f"{comp.label}:"
        return f"{comp.label}: {text}"
    if comp.kind == "ChoicePicker":
        picked = values.get(comp.name)
        chosen = picked if isinstance(picked, list) else []
        labels = [label for label, value in comp.options if value in chosen]
        return f"{comp.label}: {', '.join(labels) if labels else 'none'}"
    return None


def _render(card: Card, values: dict[str, Value], answer: bool) -> str:
    by_id = card.by_id()
    lines: list[str] = []

    def walk(cid: str) -> None:
        comp = by_id[cid]
        if comp.kind in ("Column", "Row"):
            for child in comp.children:
                walk(child)
            return
        line = _line(comp, values, answer)
        if line is not None:
            lines.append(line)

    walk(card.root)
    return "\n".join(lines)


def render_fallback(card: Card) -> str:
    """The card as plain text with its initial values. It is the message body, so a reader that
    cannot show a card, and the model on a later turn, get the same information."""
    return _render(card, card.data, answer=False)


ANSWER_HEADING = "I confirm this plan."


def render_answer(card: Card, values: dict[str, Value]) -> str:
    """The person's answer as a message: the card's lines with the values they confirmed."""
    return f"{ANSWER_HEADING}\n{_render(card, values, answer=True)}"
