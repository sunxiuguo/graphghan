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
CHAIN, SLIP, TURN = "ch", "sl st", "turn"
SEPARATORS = (",", ";", ".", "and")
FROM_HOOK_RE = re.compile(
    r"\b(?:starting\s+)?(?:in|from)\s+the\s+(?:hook's\s+)?(?:second|third|fourth|2nd|3rd|4th)\s+"
    r"(?:(?:ch|chain)(?:\s+from(?:\s+the)?\s+hook)?|(?:st|stitch)\s+from(?:\s+the)?\s+hook)\b"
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
# A turning chain is as tall as a stitch: four for a treble. More are stitches added at the edge.
TALLEST = 4


@dataclass(frozen=True)
class Row:
    uses: int
    # None when a chain in the middle leaves the next row a choice.
    makes: int | None
    # The chains before the first stitch and after the last: a turning chain may stand for a stitch.
    starts: int = 0
    ends: int = 0
    # It ends with one slip stitch, which closes a round or is the last stitch of a row.
    slips: bool = False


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
        # Whether the line says how many of anything, and whether `inc x 6` stands in it: beside another
        # stitch that is as likely the whole line six times.
        self.numbered = self.multiplied = False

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
                out.append((TURN, 1))
                continue
            if t in CLOSES and depth < DEEPEST:
                inside = self.items(CLOSES[t], depth + 1)
                self.at += 1
                times = self.times()
                if times is None or not inside:  # it may mean all of it in one stitch
                    raise _Unread
                if len(out) + len(inside) * times > LONGEST:
                    raise _Unread
                self.numbered = True
                out += inside * times
            elif t.isdigit() and self._stitch(self.next()):
                out.append((self.next(), int(t)))
                self.at += 1
                self.numbered |= out[-1][0] != CHAIN
                self._apart()
            elif self._stitch(t):
                out.append((t, self._how_many()))
                self._apart()
            else:  # any other word, or the text ran out inside a bracket
                raise _Unread
        return out

    def _how_many(self) -> int:
        """The number after a stitch, `sc 6` or `inc x 6`."""
        by = self.next() == "x"
        n = self.next(1 if by else 0)
        if not n.isdigit():
            if by:
                raise _Unread
            return 1
        self.at += 2 if by else 1
        if self.tokens[self.at - (3 if by else 2)] != CHAIN:
            self.numbered = True
            self.multiplied |= by
        return int(n)

    def _apart(self) -> None:
        """`sc 2 inc` reads two ways, and `sc dec` is one decrease: words that run on aren't read."""
        if self._stitch(self.next()) or self.next() in ("times", "x"):
            raise _Unread

    @staticmethod
    def _stitch(t: str) -> bool:
        return t in STITCHES or t in (CHAIN, SLIP)


def read_row(text: str, colours: Collection[str] = (), first: bool = False) -> Row | None:
    """What a line of row text uses and makes, or None when any of it is not in the table or could be read
    two ways. `first` is the row worked into the foundation, the only one that counts chains from the hook."""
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
    if first:
        text = FROM_HOOK_RE.sub(",", text)
    try:
        reader = _Reader(_tokens(text))
        items = reader.items("", 0)
    except _Unread:
        return None
    worked = [i for i, (stitch, _) in enumerate(items) if stitch in STITCHES]
    if not worked:
        chains = sum(n for stitch, n in items if stitch == CHAIN)
        only = chains and all(stitch in (CHAIN, TURN) for stitch, _ in items)
        return Row(0, 0, chains) if only else None
    # With no number anywhere, `inc (12)` and `sc, inc (18)` mean it all the way along.
    if not reader.numbered or (reader.multiplied and len(worked) > 1):
        return None
    before, middle, after = items[: worked[0]], items[worked[0] : worked[-1] + 1], items[worked[-1] + 1 :]
    slips = [n for stitch, n in after if stitch == SLIP]
    if any(stitch == SLIP for stitch, _ in before + middle) or slips not in ([], [1]):
        return None
    if any(stitch == TURN for stitch, _ in middle):  # two rows in one line
        return None
    uses = sum(STITCHES[stitch][0] * n for stitch, n in middle if stitch in STITCHES)
    makes = sum(STITCHES[stitch][1] * n for stitch, n in middle if stitch in STITCHES)
    if max(uses, makes) > MOST:
        return None
    starts, ends = (sum(n for stitch, n in part if stitch == CHAIN) for part in (before, after))
    sure = all(stitch != CHAIN for stitch, _ in middle)
    return Row(uses, makes if sure else None, starts, ends, bool(slips))


def _warn(code: str, message: str, index: int) -> Finding:
    return Finding(code, message, "warn", "likely", {"index": index})


def _may_be(n: int, chains: int, slips: bool) -> set[int]:
    """A turning chain of two or more stands for a stitch in some patterns and not in others, and so does
    the slip stitch at the end of a line."""
    most = n + (chains >= 2) + slips
    return set(range(n, most + 1))


def _stitches(n: int) -> str:
    return f"{n} stitch{'' if n == 1 else 'es'}"


def rows_warnings(doc: dict) -> tuple[list[Finding], int]:
    """The rows that use or make another number of stitches than they should, in a rows document nothing
    refuses, and how many of its entries were not held to all there is to hold them to."""
    colours = [p[key] for p in doc.get("palette") or [] for key in ("name", "code")]
    out, unread = [], 0
    # What the row below may have, and the chains it ends with; None when nobody can say.
    below: set[int] | None = None
    trailing = 0
    foundation = True  # until something has been worked into it
    for i, e in enumerate(doc["rows"]):
        name = e.get("label") or f"Row {e['from']}"
        count = None if e.get("count") is None else int(e["count"])
        row = read_row(e["text"], colours, foundation)
        sure = row is not None and row.makes is not None
        if row is not None and not row.uses:  # chains alone: the next row works into them
            below, trailing = None, row.starts
            continue
        if row is not None and not foundation and max(row.starts, trailing) > TALLEST:
            row = None  # stitches are added at the edge
        if row is not None and row.makes and count and count > row.makes and count % row.makes == 0:
            row = None  # `sc 2, inc (24)`: as likely all the way along
        several = e.get("to") is None or e["to"] > e["from"]
        if row is not None and several and count is not None and row.uses != row.makes:
            row = None  # one text for rows that grow: the count may be the last one's
        if row is None:
            unread += 1
            # Its count may leave out chain spaces that the next row works into, unless its words were read.
            below = {count} if sure and count is not None else None
            trailing, foundation = 0, False
            continue
        made = None if row.makes is None else _may_be(row.makes, max(row.starts, trailing), row.slips)
        if count is not None and made is not None and count not in made:
            message = f"{name}'s words make {_stitches(row.makes)}, but it is listed with {count}."
            out.append(_warn("self.makes", message, i))
        # Past chains in the middle, a count doesn't say what the next row finds to work into.
        has = made if made is None or count is None else {count}
        # One text for several rows is short for "and so on", so it is held to a count and not to its words.
        within = has if several and count is not None else None
        for under, chains in ((below, trailing), (within, row.ends)):
            uses = _may_be(row.uses, max(row.starts, chains), row.slips)
            if under is not None and not uses & under:
                message = f"{name} uses {_stitches(row.uses)}, but the row below has {min(under)}."
                out.append(_warn("self.uses", message, i))
                break
        if made is None or (below is None and not foundation):
            unread += 1
        grows = several and count is None and row.uses != row.makes
        below, trailing, foundation = None if grows else has, row.ends, False
    return out, unread
