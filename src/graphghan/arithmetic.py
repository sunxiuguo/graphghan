"""Whether each written row uses up the row below (#266, docs/chart-format.md §Verification).

A line of row text is read over a closed table of stitches, whole or not at all: patterns define
stitches of their own (docs/research/claims.md, claim 5), so any word that is not in the table leaves
the line unread. What is read is still only likely, because a maker may leave stitches unworked and say
so nowhere. Hence every finding here warns.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass

from .agreement import LABEL_RE, TOTAL_RE, TOTAL_REACH
from .findings import Finding

# For each stitch, how many of the row below it uses and how many it makes.
STITCHES = {
    "sc": (1, 1),
    "hdc": (1, 1),
    "dc": (1, 1),
    "tr": (1, 1),
    "inc": (1, 2),
    "dec": (2, 1),
    "sk": (1, 0),
}
CHAIN, SLIP = "ch", "sl st"
SEPARATORS = (",", ";", ".", "and")
FROM_HOOK_RE = re.compile(
    r"\b(?:starting\s+)?(?:in|from)\s+the\s+(?:hook's\s+)?(?:second|third|fourth|2nd|3rd|4th)\s+"
    r"(?:ch|chain|st|stitch)(?:\s+from(?:\s+the)?\s+hook)?\b"
)
TOKEN_RE = re.compile(
    r"\s*(?:(sl\s*st)(?![a-z0-9])|(x(?=[0-9])|[a-z]+(?![a-z0-9]))|([0-9]{1,6})(?![0-9])|([,;.()\[\]*×]))"
)
CLOSES = {"(": ")", "[": "]", "*": "*"}
# Nobody writes brackets inside brackets inside brackets inside brackets.
DEEPEST = 3
# A line of row text; past this it is no line.
LONGEST = 2_000
MOST = 1_000_000


@dataclass(frozen=True)
class Row:
    uses: int
    # None when a chain or a slip stitch leaves the next row a choice.
    makes: int | None
    # The chains before the first stitch and after the last: a turning chain may stand for a stitch.
    starts: int = 0
    ends: int = 0


class _Unread(Exception):
    pass


def _tokens(text: str) -> list[str]:
    out, at = [], 0
    text = text.rstrip()
    while at < len(text):
        m = TOKEN_RE.match(text, at)
        if m is None:
            raise _Unread
        slip, word, number, mark = m.groups()
        out.append(SLIP if slip else word or number or ("x" if mark == "×" else mark))
        at = m.end()
    return out


class _Reader:
    def __init__(self, tokens: list[str]):
        self.tokens, self.at = tokens, 0

    def next(self, ahead: int = 0) -> str:
        i = self.at + ahead
        return self.tokens[i] if i < len(self.tokens) else ""

    def times(self) -> int | None:
        """`x 6`, `x6` or `6 times`, right after a bracket."""
        a, b = self.next(), self.next(1)
        if (a == "x" and b.isdigit()) or (a.isdigit() and b in ("times", "x")):
            self.at += 2
            return int(b if a == "x" else a)
        return None

    def items(self, close: str, depth: int) -> list[tuple[str, int]]:
        """The stitches up to `close`, in order, as (stitch, how many)."""
        out: list[tuple[str, int]] = []
        while (t := self.next()) != close:
            self.at += 1
            if t in SEPARATORS:
                continue
            if t == "turn" and depth == 0:
                continue
            if t in CLOSES and depth < DEEPEST:
                inside = self.items(CLOSES[t], depth + 1)
                self.at += 1
                times = self.times()
                if times is None or not inside:  # it may mean all of it in one stitch
                    raise _Unread
                if len(inside) * times > LONGEST:
                    raise _Unread
                out += inside * times
            elif t.isdigit() and self._stitch(self.next()):
                out.append((self.next(), int(t)))
                self.at += 1
            elif self._stitch(t):
                out.append((t, self._how_many()))
            else:  # any other word, or the text ran out inside a bracket
                raise _Unread
        return out

    def _how_many(self) -> int:
        """The number after a stitch, `sc 6` or `inc x 6`. `sc 2 inc` reads two ways, so it isn't read."""
        by = self.next() == "x"
        n = self.next(1 if by else 0)
        if not n.isdigit():
            if by:
                raise _Unread
            return 1
        self.at += 2 if by else 1
        after = self.next()
        if self._stitch(after) or after in ("times", "x"):
            raise _Unread
        return int(n)

    @staticmethod
    def _stitch(t: str) -> bool:
        return t in STITCHES or t in (CHAIN, SLIP)


def read_row(text: str, colours: Collection[str] = ()) -> Row | None:
    """What a line of row text uses and makes, or None when any of it is not in the table."""
    if len(text) > LONGEST:
        return None
    if label := LABEL_RE.match(text):
        text = text[label.end() :]
    text = text.rstrip()
    if total := TOTAL_RE.search(text[-TOTAL_REACH:]):
        text = text[: len(text) - len(text[-TOTAL_REACH:]) + total.start()]
    text = text.lower().replace("’", "'")
    for name in (c.lower() for c in colours):
        if name not in STITCHES and name not in (CHAIN, SLIP):  # a colour called DC is still a dc here
            text = text.replace(f"({name})", ",")
    text = FROM_HOOK_RE.sub(",", text)
    try:
        items = _Reader(_tokens(text)).items("", 0)
    except _Unread:
        return None
    worked = [i for i, (stitch, _) in enumerate(items) if stitch != CHAIN]
    if not worked:
        return None
    first, last = worked[0], worked[-1]
    uses = makes = 0
    sure = True
    for stitch, n in items[first : last + 1]:
        if stitch in STITCHES:
            uses += STITCHES[stitch][0] * n
            makes += STITCHES[stitch][1] * n
        else:
            sure = False
            uses += n if stitch == SLIP else 0
    if max(uses, makes) > MOST:
        return None
    chains = [sum(n for _, n in part) for part in (items[:first], items[last + 1 :])]
    return Row(uses, makes if sure else None, *chains)


def _warn(code: str, message: str, index: int) -> Finding:
    return Finding(code, message, "warn", "likely", {"index": index})


def _may_be(n: int, chains: int) -> set[int]:
    """A turning chain of two or more stands for a stitch in some patterns and not in others."""
    return {n, n + 1} if chains >= 2 else {n}


def _stitches(n: int) -> str:
    return f"{n} stitch{'' if n == 1 else 'es'}"


def rows_warnings(doc: dict) -> tuple[list[Finding], int]:
    """The rows that use or make another number of stitches than they should, in a rows document nothing
    refuses, and how many of its entries nobody could read."""
    colours = [p[key] for p in doc.get("palette") or [] for key in ("name", "code")]
    out, unread = [], 0
    # What the row below may have, and the chains it ends with; None when nobody can say.
    below: set[int] | None = None
    trailing = 0
    for i, e in enumerate(doc["rows"]):
        name, count = e.get("label") or f"Row {e['from']}", e.get("count")
        row = read_row(e["text"], colours)
        if row is None:
            unread += 1
            below, trailing = ({int(count)} if count is not None else None), 0
            continue
        several = e.get("to") is None or e["to"] > e["from"]
        made = None if row.makes is None else _may_be(row.makes, row.starts)
        if count is not None and made is not None and count not in made:
            message = f"{name}'s words make {_stitches(row.makes)}, but it is listed with {int(count)}."
            out.append(_warn("self.makes", message, i))
        has = {int(count)} if count is not None else made
        # Row 1 works into a chain, and an entry for several rows works into its own from the second on.
        # One text for several rows is short for "and so on", so it is held to a count and not to its words.
        within = has if several and count is not None else None
        for under, chains in ((below, trailing), (within, row.ends)):
            uses = _may_be(row.uses, max(row.starts, chains))
            if under is not None and not uses & under:
                message = f"{name} uses {_stitches(row.uses)}, but the row below has {min(under)}."
                out.append(_warn("self.uses", message, i))
                break
        grows = several and count is None and row.uses != row.makes
        below, trailing = (None if grows else has), row.ends
    return out, unread
