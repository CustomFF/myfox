"""The wiki's Markdown as text for a terminal: headings, paragraphs, lists,
tables and code, fitted to a width; colors only if asked for. The text
comes from the network, so control characters never reach the terminal."""

from __future__ import annotations

import itertools
import re
import textwrap
import unicodedata
from typing import Callable

# SGR parameters.
BOLD, CODE, HEADING, DIM = "1", "36", "1;33", "2"
MIN_WIDTH = 20
# A table with narrower columns than this is printed row by row instead.
MIN_COLUMN = 8

# A line is a list of these.
Span = "tuple[str, str]"  # (text, SGR or "")
# (text, target, in a table) -> what is printed instead of [text](target)
Link = Callable[[str, str, bool], str]

_BIDI = dict.fromkeys([*range(0x202A, 0x202F), *range(0x2066, 0x206A), 0x200E, 0x200F, 0x061C])
_HEADING = re.compile(r"(#{1,6})\s+(.*?)\s*#*$")
_FENCE = re.compile(r"\s*(```+|~~~+)")
_ITEM = re.compile(r"(\s*)([-*+]|\d+[.)])\s+(.*)")
_TABLE_RULE = re.compile(r"\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")
_INLINE = re.compile(r"(?P<tick>`+)(?P<code>.+?)(?P=tick)"
                     r"|\[\[(?P<wiki>[^\]|]+)(?:\|(?P<page>[^\]]+))?\]\]"
                     r"|\[(?P<text>[^\]]+)\]\((?P<target>[^)\s]+)\)"
                     r"|\*\*(?P<bold>.+?)\*\*")


def clean(text: str) -> str:
    """Without control and text-direction characters."""
    text = text.replace("\r\n", "\n").expandtabs(4).translate(_BIDI)
    return "".join(c for c in text if c == "\n" or unicodedata.category(c) not in ("Cc", "Cs"))


def slug(heading: str) -> str:
    """The anchor GitHub gives a heading."""
    return re.sub(r"[^\w\- ]", "", heading.lower()).strip().replace(" ", "-")


def section(text: str, anchor: str) -> str | None:
    """The section under that heading, subsections included."""
    out: list[str] = []
    level, fenced = 0, False
    for line in text.split("\n"):
        if _FENCE.match(line):
            fenced = not fenced
        m = None if fenced else _HEADING.match(line)
        if m and level and len(m[1]) <= level:
            break
        if m and not level and slug(m[2]) == anchor:
            level = len(m[1])
        if level:
            out.append(line)
    return "\n".join(out) if out else None


def _spans(text: str, link: Link, table: bool = False, style: str = "") -> list[Span]:
    out, end = [], 0
    for m in _INLINE.finditer(text):
        out.append((text[end:m.start()], style))
        end = m.end()
        if m["code"] is not None:
            out.append((m["code"], CODE))
        elif m["bold"] is not None:
            out += _spans(m["bold"], link, table, BOLD)
        else:
            label = m["text"] or m["wiki"]
            target = m["target"] or (m["page"] or m["wiki"]).replace(" ", "-")
            out += _spans(link(label, target, table), lambda t, _target, _table: t, table, style)
    out.append((text[end:], style))
    return [(t, s) for t, s in out if t]


def _width(spans: list[Span]) -> int:
    return sum(len(t) for t, _ in spans)


def _words(spans: list[Span]) -> list[list[Span]]:
    words: list[list[Span]] = [[]]
    for text, style in spans:
        for i, part in enumerate(re.split(r"\s+", text)):
            if i:
                words.append([])
            if part:
                words[-1].append((part, style))
    return [w for w in words if w]


def _wrap(spans: list[Span], width: int) -> list[list[Span]]:
    lines: list[list[Span]] = [[]]
    for word in _words(spans):
        if lines[-1] and _width(lines[-1]) + 1 + _width(word) <= width:
            # One style over the space too, so a code's words stay together.
            same = lines[-1][-1][1] == word[0][1]
            lines[-1].append((" ", word[0][1] if same else ""))
        elif lines[-1]:
            lines.append([])
        for text, style in word:
            while _width(lines[-1]) + len(text) > width:
                room = width - _width(lines[-1])
                if room:
                    lines[-1].append((text[:room], style))
                    text = text[room:]
                lines.append([])
            if text:
                lines[-1].append((text, style))
    return lines


def _longest_word(spans: list[Span]) -> int:
    return max((_width(w) for w in _words(spans)), default=0)


def _column_widths(rows: list[list[list[Span]]], width: int) -> list[int] | None:
    """None if the columns don't fit."""
    count = len(rows[0])
    full = [max(1, max(_width(r[c]) for r in rows)) for c in range(count)]
    room = width - 2 * (count - 1)
    if sum(full) <= room:
        return full
    least = [min(full[c], MIN_COLUMN) for c in range(count)]
    # Words whole, as far as that leaves the other columns some room.
    words = [max(least[c], min(max(_longest_word(r[c]) for r in rows), room // count)) for c in range(count)]
    if sum(least) > room:
        return None
    widths = words if sum(words) <= room else least
    while sum(widths) < room:
        # The column that misses the most gets the next character.
        c = max(range(count), key=lambda c: full[c] - widths[c])
        widths[c] += 1
    return widths


def _cells(line: str) -> list[str]:
    line = line.strip()
    line = line[1:] if line.startswith("|") else line
    line = line[:-1] if line.endswith("|") and not line.endswith("\\|") else line
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)]


class _Renderer:
    def __init__(self, width: int, color: bool, link: Link) -> None:
        self.width, self.color, self.link = max(width, MIN_WIDTH), color, link
        self.out: list[str] = []

    def paint(self, spans: list[Span]) -> str:
        if not self.color:
            return "".join(t for t, _ in spans)
        runs = [("".join(t for t, _ in run), s) for s, run in itertools.groupby(spans, lambda span: span[1])]
        return "".join(f"\033[{s}m{t}\033[0m" if s else t for t, s in runs)

    def blank(self) -> None:
        if self.out and self.out[-1]:
            self.out.append("")

    def heading(self, level: int, text: str) -> None:
        self.blank()
        spans = [(t, "") for t, _ in _spans(text, self.link, table=True)]
        for line in _wrap(spans, self.width):
            plain = "".join(t for t, _ in line)
            self.out.append(self.paint([(plain, HEADING if level < 3 else BOLD)]))
            if not self.color:
                self.out.append(("=" if level < 3 else "-") * len(plain))
        self.blank()

    def paragraph(self, text: str, first: str = "", rest: str = "") -> None:
        spans = _spans(text, self.link)
        for i, line in enumerate(_wrap(spans, max(self.width - len(rest), 1))):
            self.out.append((rest if i else first) + self.paint(line))

    def code(self, lines: list[str]) -> None:
        self.blank()
        for line in textwrap.dedent("\n".join(lines)).split("\n"):
            command, hash_, comment = line.partition(" # ")
            if line.startswith("# "):
                command, hash_, comment = "", "# ", line[2:]
            self.out.append(("    " + self.paint([s for s in ((command, CODE), (hash_ + comment, DIM)) if s[0]])).rstrip())
        self.blank()

    def table(self, lines: list[str]) -> None:
        head, *body = [_cells(line) for line in lines if line]
        rows = [[_spans(t, self.link, table=True, style=BOLD if i == 0 else "")
                 for t in (cells + [""] * len(head))[:len(head)]] for i, cells in enumerate([head, *body])]
        self.blank()
        widths = _column_widths(rows, self.width)
        if widths is None:
            for row in rows[1:]:
                for c, cell in enumerate(row):
                    for line in _wrap(cell, self.width - (2 if c else 0)):
                        self.out.append(("  " if c else "") + self.paint(line))
            self.blank()
            return
        wrapped = [[_wrap(cell, widths[c]) for c, cell in enumerate(row)] for row in rows]
        # A row of several lines needs air around it.
        loose = any(len(cell) > 1 for row in wrapped for cell in row)
        for i, row in enumerate(wrapped):
            for n in range(max(len(cell) for cell in row)):
                line = ""
                for c, cell in enumerate(row):
                    spans = cell[n] if n < len(cell) else []
                    line += self.paint(spans) + " " * (widths[c] - _width(spans) + 2)
                self.out.append(line.rstrip())
            if i == 0:
                self.out.append("  ".join("─" * w for w in widths))
            elif loose and i < len(wrapped) - 1:
                self.out.append("")
        self.blank()

    def render(self, text: str) -> list[str]:
        lines, i = clean(text).split("\n"), 0
        while i < len(lines):
            line = lines[i]
            fence, heading, item = _FENCE.match(line), _HEADING.match(line), _ITEM.match(line)
            if fence:
                end = i + 1
                while end < len(lines) and not lines[end].strip().startswith(fence[1]):
                    end += 1
                self.code(lines[i + 1:end])
                i = end + 1
            elif heading:
                self.heading(len(heading[1]), heading[2])
                i += 1
            elif "|" in line and i + 1 < len(lines) and "|" in lines[i + 1] and _TABLE_RULE.match(lines[i + 1]):
                end = i + 2
                while end < len(lines) and "|" in lines[end]:
                    end += 1
                self.table([line, *lines[i + 2:end]])
                i = end
            elif not line.strip():
                self.blank()
                i += 1
            else:
                first = rest = ""
                parts = [line.strip()]
                if item:
                    marker = "•" if item[2] in "-*+" else item[2]
                    first = f"{item[1]}  {marker} "
                    rest, parts = " " * len(first), [item[3]]
                i += 1
                while i < len(lines) and lines[i].strip() and not (
                        _FENCE.match(lines[i]) or _HEADING.match(lines[i]) or _ITEM.match(lines[i])):
                    parts.append(lines[i].strip())
                    i += 1
                self.paragraph(" ".join(parts), first, rest)
        while self.out and not self.out[-1]:
            self.out.pop()
        return self.out


def render(text: str, width: int, color: bool = False, link: Link = lambda text, target, table: text) -> list[str]:
    return _Renderer(width, color, link).render(text)
