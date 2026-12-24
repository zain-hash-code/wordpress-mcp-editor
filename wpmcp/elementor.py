"""Pure functions over Elementor page data (the JSON in _elementor_data).

A field is addressed by a stable ref built from Elementor's own ids:
    a1b2c3d.title                      a widget setting
    a1b2c3d.icon_list[f00ba4].text     a field inside a repeater item
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import Any, Iterator

from .markup import has_words, skeleton, text_only

REF = re.compile(r"^(?P<el>[\w-]+)\.(?P<key>[\w-]+)(?:\[(?P<item>[\w-]+)\]\.(?P<sub>[\w-]+))?$")


class EditError(ValueError):
    """The request can't be done safely. The message is written for the model to act on."""


@dataclass(frozen=True)
class Field:
    ref: str
    widget: str
    kind: str  # text | html | image | gallery | url
    value: Any
    dynamic: bool = False
    is_default: bool = False


def walk(elements: list[dict]) -> Iterator[dict]:
    for el in elements:
        yield el
        yield from walk(el.get("elements") or [])


def _settings(el: dict) -> dict:
    s = el.get("settings")
    return s if isinstance(s, dict) else {}  # Elementor stores empty settings as []


def fields(elements: list[dict], schema: dict) -> list[Field]:
    out: list[Field] = []
    for el in walk(elements):
        if el.get("elType") != "widget":
            continue
        spec = schema.get(el["widgetType"]) or {}
        settings = _settings(el)
        dynamic = settings.get("__dynamic__") or {}
        defaults = spec.get("defaults") or {}
        for key, kind in (spec.get("fields") or {}).items():
            if key in settings:
                out.append(Field(f"{el['id']}.{key}", el["widgetType"], kind, settings[key], key in dynamic))
            elif key in defaults:
                out.append(Field(f"{el['id']}.{key}", el["widgetType"], kind, defaults[key], False, True))
        for rep, subs in (spec.get("repeaters") or {}).items():
            for item in settings.get(rep) or []:
                for key, kind in subs.items():
                    if key in item:
                        out.append(Field(f"{el['id']}.{rep}[{item.get('_id')}].{key}", el["widgetType"], kind,
                                         item[key], key in (item.get("__dynamic__") or {})))
    return out


def unsupported(elements: list[dict], schema: dict) -> list[dict]:
    return [{"element": el["id"], "widget": el["widgetType"]} for el in walk(elements)
            if el.get("elType") == "widget" and not (schema.get(el["widgetType"]) or {}).get("supported")]


def text_fields(elements: list[dict], schema: dict) -> list[Field]:
    return [f for f in fields(elements, schema)
            if f.kind in ("text", "html") and not f.dynamic and isinstance(f.value, str)
            and has_words(text_only(f.value))]


def image_fields(elements: list[dict], schema: dict) -> list[Field]:
    return [f for f in fields(elements, schema) if f.kind == "image" and not f.dynamic and isinstance(f.value, dict)]


def get_field(elements: list[dict], schema: dict, ref: str) -> Field:
    for f in fields(elements, schema):
        if f.ref == ref:
            return f
    raise EditError(f"No field '{ref}' on this page. Call get_page to see the current refs.")


def set_values(elements: list[dict], changes: dict[str, Any]) -> list[dict]:
    """Return a copy with the given refs set. Nothing else is touched."""
    out = copy.deepcopy(elements)
    index = {el["id"]: el for el in walk(out)}
    for ref, value in changes.items():
        m = REF.match(ref)
        el = index.get(m["el"]) if m else None
        if el is None:
            raise EditError(f"No element for ref '{ref}'")
        if not isinstance(el.get("settings"), dict):
            el["settings"] = {}
        if m["item"] is None:
            el["settings"][m["key"]] = value
            continue
        item = next((i for i in el["settings"].get(m["key"]) or [] if i.get("_id") == m["item"]), None)
        if item is None:
            raise EditError(f"No repeater item for ref '{ref}'")
        item[m["sub"]] = value
    return out


def check_text(field: Field, new: str) -> None:
    """Refuse text that would change the design: different tags, or markup in a plain field."""
    if not isinstance(new, str) or not new.strip():
        raise EditError(f"{field.ref}: the new text is empty")
    before, after = skeleton(field.value), skeleton(new)
    if before != after:
        raise EditError(
            f"{field.ref}: keep the same HTML tags, links and classes, and change only the words. "
            f"Expected {before or 'no tags'}, got {after or 'no tags'}.")


def design_fingerprint(elements: list[dict], schema: dict) -> list:
    """Everything that defines the layout: element tree, ids, widget types and every non-text setting."""
    text = {f.ref for f in fields(elements, schema) if f.kind in ("text", "html")}
    links = {f.ref for f in fields(elements, schema) if f.kind == "url"}

    def settings(el: dict) -> dict:
        kept = {}
        for key, value in sorted(_settings(el).items()):
            ref = f"{el['id']}.{key}"
            if ref in text:
                kept[key] = skeleton(str(value), urls=False)
            elif ref in links:
                kept[key] = "link"
            elif isinstance(value, list) and value and isinstance(value[0], dict):
                kept[key] = [{k: ("text" if f"{ref}[{i.get('_id')}].{k}" in text else
                                  "link" if f"{ref}[{i.get('_id')}].{k}" in links else v)
                              for k, v in sorted(i.items())} for i in value]
            else:
                kept[key] = value
        return kept

    return [[el.get("id"), el.get("elType"), el.get("widgetType"), settings(el),
             design_fingerprint_children(el, settings)] for el in elements]


def design_fingerprint_children(el: dict, settings) -> list:
    return [[c.get("id"), c.get("elType"), c.get("widgetType"), settings(c),
             design_fingerprint_children(c, settings)] for c in el.get("elements") or []]


def rewrite_links(elements: list[dict], schema: dict, mapping: dict[str, str]) -> tuple[list[dict], int]:
    """Point internal links at their translated pages. `mapping` is old URL -> new URL."""
    changes: dict[str, Any] = {}
    count = 0
    for f in fields(elements, schema):
        if f.kind == "url" and isinstance(f.value, dict) and f.value.get("url"):
            new = map_url(f.value["url"], mapping)
            if new != f.value["url"]:
                changes[f.ref] = {**f.value, "url": new}
                count += 1
        elif f.kind == "html" and isinstance(f.value, str):
            new, n = map_hrefs(f.value, mapping)
            if n:
                changes[f.ref] = new
                count += n
    return set_values(elements, changes), count


def map_url(url: str, mapping: dict[str, str]) -> str:
    base, sep, tail = re.match(r"^([^?#]*)([?#]?)(.*)$", url, re.S).groups()
    for old, new in mapping.items():
        if base.rstrip("/") and base.rstrip("/") in (old.rstrip("/"), re.sub(r"^https?://[^/]+", "", old).rstrip("/")):
            return new + sep + tail
    return url


def map_hrefs(markup: str, mapping: dict[str, str]) -> tuple[str, int]:
    count = 0

    def sub(m: re.Match) -> str:
        nonlocal count
        new = map_url(m[2], mapping)
        count += new != m[2]
        return m[1] + new + m[3]

    out = re.sub(r"""(\bhref=["'])([^"']*)(["'])""", sub, markup)
    out = re.sub(r'(<!-- wp:navigation-(?:link|submenu) [^>]*?"url":")([^"]*)(")', sub, out)
    return out, count
