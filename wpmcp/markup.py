"""HTML helpers: compare structure, and list/replace the human-readable text in markup.

Everything works on the original string by offset, so untouched markup stays byte-for-byte the same.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass

TOKEN = re.compile(r"<!--.*?-->|<(script|style)\b.*?</\1\s*>|<[^>]*>", re.S | re.I)
TAG = re.compile(r"</?\s*([a-zA-Z][\w:-]*)")
ATTR = re.compile(r"""\b(alt|title|placeholder|aria-label)\s*=\s*("([^"]*)"|'([^']*)')""", re.I)
URL_ATTR = re.compile(r"""\b(href|src|srcset|id|class|style)\s*=\s*("[^"]*"|'[^']*')""", re.I)
BLOCK_LABEL = re.compile(r'"(label|placeholder|buttonText)":("(?:[^"\\]|\\.)*")')


def skeleton(markup: str, urls: bool = True) -> list[str]:
    """Tag sequence plus the attributes that affect layout or destination, ignoring all text."""
    out = []
    for m in TOKEN.finditer(markup):
        tok = m.group(0)
        if tok.startswith("<!--"):
            out.append(BLOCK_LABEL.sub(r'"\1":""', tok))
        elif m.group(1):
            out.append(tok)
        else:
            name = TAG.match(tok)
            attrs = sorted(f"{a.lower()}={v}" for a, v in URL_ATTR.findall(tok)) if urls else []
            closing = "/" if tok.startswith("</") else ""
            out.append(closing + (name.group(1).lower() if name else "?") + ("[" + ";".join(attrs) + "]" if attrs else ""))
    return out


def text_only(markup: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(TOKEN.sub(" ", markup))).strip()


def has_words(text: str) -> bool:
    return bool(re.search(r"[^\W\d_]", html.unescape(text)))


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    text: str
    kind: str  # text | attr | json


def spans(markup: str) -> list[Span]:
    """Every translatable run in block or classic markup: text nodes, alt/title attributes, block labels."""
    found: list[Span] = []

    def text(start: int, end: int) -> None:
        raw = markup[start:end]
        core = raw.strip()
        if core and has_words(core):
            begin = start + raw.index(core)
            found.append(Span(begin, begin + len(core), html.unescape(core), "text"))

    pos = 0
    for m in TOKEN.finditer(markup):
        text(pos, m.start())
        pos = m.end()
        tok = m.group(0)
        if tok.startswith("<!--"):
            for a in BLOCK_LABEL.finditer(tok):
                value = json.loads(a.group(2))
                if has_words(value):
                    found.append(Span(m.start() + a.start(2), m.start() + a.end(2), value, "json"))
        elif not m.group(1):
            for a in ATTR.finditer(tok):
                value = a.group(3) if a.group(3) is not None else a.group(4)
                if value and has_words(value):
                    s = m.start() + a.start(2) + 1
                    found.append(Span(s, s + len(value), html.unescape(value), "attr"))
    text(pos, len(markup))
    return sorted(found, key=lambda s: s.start)


def replace_spans(markup: str, new: dict[int, str]) -> str:
    """Replace spans by index. Text is escaped for the place it goes into."""
    out, pos = [], 0
    for i, span in enumerate(spans(markup)):
        out.append(markup[pos:span.start])
        if i in new:
            if span.kind == "json":
                # Same escaping as WordPress' serialize_block_attributes(), so "--" can't end the comment.
                value = json.dumps(new[i], ensure_ascii=False)
                value = (value.replace("--", "\\u002d\\u002d").replace("<", "\\u003c")
                         .replace(">", "\\u003e").replace("&", "\\u0026"))
            else:
                value = html.escape(new[i], quote=span.kind == "attr")
            out.append(value)
        else:
            out.append(markup[span.start:span.end])
        pos = span.end
    out.append(markup[pos:])
    return "".join(out)
