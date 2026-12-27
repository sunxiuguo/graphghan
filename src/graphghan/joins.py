"""How the pieces of a pattern go together (#271, docs/chart-format.md §Joins).

A maker's hands settle most of what makes a seam right, so little here is proved: a join to a row that
does not exist, and two edges joined stitch for stitch with different counts. Two edges of different
lengths and a piece nothing holds on are likely mistakes. Everything else is listed as not checked.

The checks see a `Body`, which is what a join can measure of one piece, and never a document.
`ios/.../Joins.swift` makes the same ones, and `fixtures/verify/joins.json` holds the two together.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass

from .chartdoc import cell_kind, no_stitch_code, parse_runs, size_derives
from .findings import Finding

ROW_EDGES = ("left", "right")
STITCH_EDGES = ("first", "last")
EDGES = (*STITCH_EDGES, *ROW_EDGES, "face")
MATCHES = ("stitch", "length")
FITS = ("eased", "adjusted")
JOIN_CODES = ("join.apart", "join.count", "join.length", "join.none", "join.place")
# How much longer one edge may be before a seam by length is worth a second look.
LONGER = 1.15
CM = {"cm": 1.0, "in": 2.54}
WORKED_IN_ROWS = ("rows", "tunisian")
ROUND_RE = re.compile(r"\s*(?:rounds?|rnds?)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Body:
    """What a join can measure of one piece. `why` says why it can be nothing at all."""

    title: str
    make: int = 1
    # A chart: for each row from row 1, the columns its stitches start at and stop before.
    spans: tuple[tuple[int, int], ...] | None = None
    # A written piece: its entries as (from, to, stitches), the last `to` None when it is open-ended.
    entries: tuple[tuple[int, int | None, int | None], ...] = ()
    # One stitch across and one row up, in centimetres, and the unit the pattern measures in.
    stitch: tuple[float, float] | None = None
    unit: str = "cm"
    why: str | None = None

    @property
    def rows(self) -> int | None:
        """How many rows it has; None when nobody can say."""
        if self.why is not None:
            return None
        return len(self.spans) if self.spans is not None else self.entries[-1][1]

    def stitches(self, row: int) -> int | None:
        if self.why is not None:
            return None
        if self.spans is not None:
            lo, hi = self.spans[row - 1]
            return hi - lo
        return next(
            (n for start, end, n in self.entries if start <= row and (end is None or row <= end)), None
        )

    def steps(self, edge: str, first: int, last: int) -> Iterator[tuple[int, float, bool] | None]:
        """From each row of a side edge to the next: how many times, how far the edge moves in stitches,
        and whether that is known to be at most one. None where a written row states no count."""
        if self.spans is not None:
            i = ROW_EDGES.index(edge)
            for row in range(first, last):
                step = abs(self.spans[row][i] - self.spans[row - 1][i])
                yield 1, step, step <= 1
            return
        before = None
        for start, end, n in self.entries:
            lo, hi = max(start, first), min(end or last, last)
            if lo > hi:
                continue
            if n is None:
                yield None
                return
            if before is not None:
                # Only the count is written down, so either side may have moved, or both by half.
                yield 1, abs(n - before) / 2, abs(n - before) <= 1
            if hi > lo:
                yield hi - lo, 0, True
            before = n


def gauge_size(gauge) -> tuple[tuple[float, float], str]:
    over = gauge["over"]
    side = over["value"] * CM[over["unit"]]
    return (side / gauge["stitches"], side / gauge["rows"]), over["unit"]


def chart_body(piece: dict, doc: dict) -> Body:
    """A chart piece, from a document nothing refuses."""
    title, make = piece["title"], piece["make"]
    if doc["technique"].get("type") not in WORKED_IN_ROWS or cell_kind(doc) != "stitch":
        return Body(title, make, why=NOT_ROWS)
    ns, spans = no_stitch_code(doc), []
    for text in doc["rows"]:
        x, worked = 0, []
        for code, n in parse_runs(text):
            if code != ns:
                worked += [x, x + n]
            x += n
        spans.append((worked[0], worked[-1]))
    if doc["technique"].get("start", "bottom") == "bottom":
        spans.reverse()
    size, unit = gauge_size(doc["gauge"]) if size_derives(doc) else (None, "cm")
    return Body(title, make, spans=tuple(spans), stitch=size, unit=unit)


def written_body(piece: dict, doc: dict) -> Body:
    """A written piece, from a document nothing refuses."""
    title, make = piece["title"], piece["make"]
    if any(ROUND_RE.match(e[key]) for e in doc["rows"] for key in ("label", "text")):
        return Body(title, make, why=NOT_ROWS)
    gauge = doc.get("gauge")
    counts_stitches = gauge is not None and (gauge.get("unit") or "stitches") == "stitches"
    size, unit = gauge_size(gauge) if counts_stitches else (None, "cm")
    entries = tuple((e["from"], e.get("to"), e.get("count")) for e in doc["rows"])
    return Body(title, make, entries=entries, stitch=size, unit=unit)


NOT_ROWS = "isn't worked in rows of stitches"
NOT_READ = "couldn't be read"


def unread_body(piece: dict) -> Body:
    return Body(piece["title"], piece["make"], why=NOT_READ)


# --- what the manifest alone can say


def _name(steps: list[dict], i: int) -> str:
    return steps[i]["title"].strip() or f"Step {i + 1}"


def _list(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _joins(steps: list[dict]) -> Iterator[tuple[int, int, dict]]:
    for i, step in enumerate(steps):
        for j, join in enumerate(step.get("joins") or []):
            yield i, j, join


def _wrong(join: dict, make: Mapping[str, int]) -> str | None:
    """Why a join means nothing in a pattern with these pieces, without looking inside any of them."""
    for key, allowed in (("match", MATCHES), ("fit", FITS)):
        if join.get(key) is not None and join[key] not in allowed:
            return f"{key} {join[key]!r} is not one of {allowed}"
    for key in ("a", "b"):
        if not join[key]:
            return f"side {key} names no edge"
        for s in join[key]:
            piece, edge, copy = s["piece"], s["edge"], s.get("copy")
            if piece not in make:
                return f"it names a piece {piece!r} that the pattern doesn't have"
            if copy is not None and not 1 <= copy <= make[piece]:
                return f"it names copy {copy} of {piece!r}, which is made {make[piece]} times"
            if edge not in EDGES:
                return f"edge {edge!r} is not one of {EDGES}"
            slant = (s.get("from_stitch"), s.get("to_stitch"))
            if edge != "face" and slant != (None, None):
                return "from_stitch and to_stitch belong to a face"
            if any(n is not None and n < 1 for n in (s.get("from"), s.get("to"), *slant)):
                return "rows and stitches are counted from 1"
            if s.get("from") is not None and s.get("to") is not None and s["from"] > s["to"]:
                return f"it goes from {s['from']} to {s['to']}, which is backwards"
    return None


def step_findings(steps: list[dict], pieces: list[dict]) -> list[Finding]:
    """The joins that mean nothing, whatever is in the files."""
    make, out = {p["id"]: p["make"] for p in pieces}, []
    for i, j, join in _joins(steps):
        why = _wrong(join, make)
        if why is not None:
            message = f"{_name(steps, i)}: this join can't be read, because {why}."
            out.append(Finding("join.place", message, where={"step": i, "join": j}))
    return out


# --- what the pieces say


class _Unknown(Exception):
    """Why an edge has no count or no length: said to a person, and never a finding."""


@dataclass(frozen=True)
class NotCompared:
    code: str
    message: str


def _place(s: dict, body: Body) -> tuple[str | None, str | None]:
    """What this stretch names that its piece does not have, and what it names that nobody can look for."""
    title, rows = body.title, body.rows
    ends = [n for n in (s.get("from"), s.get("to")) if n is not None]
    if s["edge"] in STITCH_EDGES:
        row = 1 if s["edge"] == "first" else rows
        named = [(max(ends), row)] if ends else []
    else:
        if ends and rows is None:
            why = body.why or "has no last row"
            return None, f"{title} {why}, so row {max(ends)} wasn't looked for"
        if ends and max(ends) > rows:
            return f"it names row {max(ends)}, but {title} has {rows} row{'' if rows == 1 else 's'}", None
        slant = ((s.get("from_stitch"), s.get("from") or 1), (s.get("to_stitch"), s.get("to") or rows))
        named = [(n, row) for n, row in slant if n is not None]
    for stitch, row in named:
        has = None if row is None else body.stitches(row)
        if has is None:
            why = body.why or ("has no last row" if row is None else f"states no stitch count for row {row}")
            return None, f"{title} {why}, so stitch {stitch} wasn't looked for"
        if stitch > has:
            many = f"{has} stitch{'' if has == 1 else 'es'}"
            return f"it names stitch {stitch} of row {row}, but {title} has {many} there", None
    return None, None


def _reach(s: dict, body: Body) -> tuple[int, int]:
    """The first and last row or stitch of a stretch, once the piece is known to have both."""
    if body.why is not None:
        raise _Unknown(f"{body.title} {body.why}")
    if s["edge"] == "face":
        raise _Unknown(f"it is sewn to the face of {body.title}")
    if body.rows is None:
        raise _Unknown(f"{body.title} has no last row")
    if s["edge"] in ROW_EDGES:
        most = body.rows
    else:
        row = 1 if s["edge"] == "first" else body.rows
        most = body.stitches(row)
        if most is None:
            raise _Unknown(f"{body.title} states no stitch count for row {row}")
    return s.get("from") or 1, s.get("to") or most


def _steps(s: dict, body: Body, first: int, last: int) -> list[tuple[int, float, bool]]:
    steps = list(body.steps(s["edge"], first, last))
    if None in steps:
        raise _Unknown(f"{body.title} doesn't state every row's stitch count")
    return steps


def _count(side: list[dict], bodies: Mapping[str, Body]) -> int:
    """The stitches and row ends along one side."""
    total = 0
    for s in side:
        body = bodies[s["piece"]]
        first, last = _reach(s, body)
        if s["edge"] in ROW_EDGES and not all(ok for _, _, ok in _steps(s, body, first, last)):
            moves = "moves" if body.spans is not None else "may move"
            raise _Unknown(f"the edge of {body.title} {moves} by more than one stitch in a row")
        total += last - first + 1
    return total


def side_length(side: list[dict], bodies: Mapping[str, Body]) -> float:
    """One side in centimetres at its pieces' gauges, along the slope where it is shaped."""
    total = 0.0
    for s in side:
        body = bodies[s["piece"]]
        first, last = _reach(s, body)
        if body.stitch is None:
            raise _Unknown(f"{body.title} has no gauge for its stitches")
        across, up = body.stitch
        if s["edge"] in STITCH_EDGES:
            total += (last - first + 1) * across
        else:
            total += up + sum(n * math.hypot(up, by * across) for n, by, _ in _steps(s, body, first, last))
    return total


def _names(side: list[dict], bodies: Mapping[str, Body]) -> str:
    return _list(list(dict.fromkeys(bodies[s["piece"]].title for s in side)))


def _compare(join: dict, bodies: Mapping[str, Body]) -> Finding | NotCompared | None:
    """Whether the two sides of a well-placed join agree. The messages lack the step's name."""
    match, fit = join.get("match"), join.get("fit")
    if join.get("hardware"):
        return None
    a, b = _names(join["a"], bodies), _names(join["b"], bodies)
    code = "join.count" if match == "stitch" else "join.length"
    if match is None:
        why = "the pattern doesn't say whether the edges meet stitch for stitch or by length"
        return NotCompared(code, f"{why}, so they weren't compared.")
    if fit == "adjusted":
        return NotCompared(code, "rows are added or undone until it fits, so the edges weren't compared.")
    if fit == "eased" and match == "length":
        return NotCompared(code, "one side is stretched or gathered to fit, so the lengths weren't compared.")
    try:
        if match == "stitch":
            one, other = _count(join["a"], bodies), _count(join["b"], bodies)
            if one == other:
                return None
            message = f"it is joined stitch for stitch, but {a} has {one} there and {b} has {other}."
            return Finding(code, message, "ask")
        one, other = side_length(join["a"], bodies), side_length(join["b"], bodies)
    except _Unknown as why:
        what = "stitches weren't counted" if match == "stitch" else "lengths weren't compared"
        return NotCompared(code, f"the {what}, because {why}.")
    if max(one, other) <= min(one, other) * LONGER:
        return None
    unit = bodies[join["a"][0]["piece"]].unit
    said = [f"{x / CM[unit]:.1f}".removesuffix(".0") for x in (one, other)]
    message = f"the edge on {a} is about {said[0]} {unit}, but on {b} it is about {said[1]} {unit}."
    return Finding(code, message, "warn", "likely")


def _loose(steps: list[dict], bodies: Mapping[str, Body]) -> list[str]:
    """The pieces no join holds to the rest, when every step says what it joins. A copy no join names
    goes with its piece's other copies, wherever a join names the piece and no copy."""
    named: dict[str, set[int]] = {p: set() for p in bodies}
    whole: set[str] = set()
    links = []
    for _, _, join in _joins(steps):
        ends = [(s["piece"], s.get("copy")) for s in join["a"] + join["b"]]
        links.append(ends)
        for piece, copy in ends:
            if copy is None:
                whole.add(piece)
            else:
                named[piece].add(copy)
    # A million copies need no node each: those nobody names are one, or two when nothing holds them.
    nodes: dict[tuple[str, int], str] = {}
    for piece, body in bodies.items():
        rest = body.make - len(named[piece])
        for copy in sorted(named[piece]):
            nodes[piece, copy] = f"{body.title} {copy}" if body.make > 1 else body.title
        for k in range(min(rest, 1 if piece in whole else 2)):
            nodes[piece, -k] = body.title
    of_piece: dict[str, list] = {p: [n for n in nodes if n[0] == p] for p in bodies}
    group = {n: n for n in nodes}

    def root(n):
        while group[n] != n:
            group[n] = group[group[n]]
            n = group[n]
        return n

    for ends in links:
        held = [n for piece, copy in ends for n in of_piece[piece] if copy in (None, n[1])]
        for n in held[1:]:
            group[root(n)] = root(held[0])
    groups: dict[tuple[str, int], list] = {}
    for n in nodes:
        groups.setdefault(root(n), []).append(n)
    if len(groups) < 2:
        return []
    most = max(groups.values(), key=len)  # the first of them when several are as large
    return list(dict.fromkeys(nodes[n] for n in nodes if n not in most))


def _pages(steps: list[dict]) -> str:
    pages = sorted({n for step in steps for n in step.get("pages") or []})
    if not pages:
        return ""
    if len(pages) == 1:
        where = f"page {pages[0]}"
    elif pages[-1] - pages[0] == len(pages) - 1:
        where = f"pages {pages[0]} to {pages[-1]}"
    else:
        where = f"pages {_list([str(n) for n in pages])}"
    return f" The pattern shows it on {where}."


def check(steps: list[dict], bodies: Mapping[str, Body]) -> tuple[list[Finding], list[NotCompared]]:
    """Everything about how these pieces go together, for a manifest nothing refuses. `bodies` has every
    piece, by its id and in the pattern's order. Nothing at all for a pattern that is one piece."""
    copies = sum(b.make for b in bodies.values())
    if not steps and copies < 2:
        return [], []
    out: list[Finding] = []
    notes: list[NotCompared] = []
    silent = [step for step in steps if step.get("joins") is None]
    if not steps:
        message = "This pattern has several pieces and doesn't say how they go together."
        out.append(Finding("join.none", message, "info"))
    if silent or not steps:
        what = "How the pieces go together wasn't checked."
        if len(silent) < len(steps):
            what = "Some steps don't say what they join, so those seams weren't checked."
        message = f"{what}{_pages(silent)}"
        notes.append(NotCompared("join.seams", message))
    refused = False
    for i, j, join in _joins(steps):
        where = {"step": i, "join": j}
        places = [_place(s, bodies[s["piece"]]) for s in join["a"] + join["b"]]
        notes += [NotCompared("join.place", f"{_name(steps, i)}: {why}.") for _, why in places if why]
        wrong = next((w for w, _ in places if w), None)
        if wrong is not None:
            refused = True
            out.append(Finding("join.place", f"{_name(steps, i)}: {wrong}.", where=where))
            continue
        found = _compare(join, bodies)
        if isinstance(found, Finding):
            message = f"{_name(steps, i)}: {found.message}"
            out.append(Finding(found.code, message, found.severity, found.certainty, where))
        elif found is not None:
            notes.append(NotCompared(found.code, f"{_name(steps, i)}: {found.message}"))
    if steps and not silent and not refused and copies > 1:
        if not any(True for _ in _joins(steps)):
            message = "Every step says that it joins no crochet, so nothing holds the pieces together."
            out.append(Finding("join.apart", message, "warn", "likely"))
        elif loose := _loose(steps, bodies):
            message = f"Nothing joins {_list(loose)} to the rest."
            out.append(Finding("join.apart", message, "warn", "likely"))
    notes.append(NotCompared("join.fit", "Nothing here can tell how the pieces sit once they're sewn."))
    return out, list(dict.fromkeys(notes))
