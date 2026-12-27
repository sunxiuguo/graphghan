"""Where a pattern contradicts itself: the checks that `ask` (#265, docs/chart-format.md §Verification).

Each finding is proved, because two parts of one document say different things, and none refuses,
because nothing in the document says which part is the mistake. Run them on a document
`chartdoc.chart_findings` or `rowsdoc.rows_findings` does not refuse. The Swift reader's
`Agreement` makes the same comparisons in the same order.
"""

from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from dataclasses import dataclass

from .chartdoc import (
    UnsupportedTechnique,
    cell_kind,
    finished_size,
    no_stitch_code,
    parse_runs,
    sequence,
)
from .findings import Finding

_ROW = r"(?:rows?|rounds?|rnds?|r)"
# "Row 3 (RS):", "R 57 [←]:", "R 2 - R 26:". The colon is what makes it a label and not a word of the
# instruction, and a list ("Rows 5, 7 and 9:") is left alone.
LABEL_RE = re.compile(
    rf"\s*{_ROW}\.?\s*([0-9]{{1,9}})(?:\s*(?:-|–|—|to)\s*(?:{_ROW}\.?\s*)?([0-9]{{1,9}}))?\s*(?:[(\[][^)\]]*[)\]]\s*)*:",
    re.IGNORECASE,
)
PASS_LABEL_RE = re.compile(rf"\s*{_ROW}\.?\s*([0-9]{{1,9}})", re.IGNORECASE)
STITCH_WORDS = ("st", "sts", "stitch", "stitches")
CELL_WORDS = ("box", "boxes", "square", "squares", "block", "blocks", "tile", "tiles")
# A total closes the text: "(189 sts)", "[25]", "(14 boxes).". "(sc, inc) x (3)" is how often, not how many.
TOTAL_RE = re.compile(
    rf"(?<![\s)][x×]\s)(?<![\s)][x×])[(\[]\s*([0-9]{{1,9}})\s*({'|'.join(sorted(STITCH_WORDS + CELL_WORDS, key=len, reverse=True))})?\s*[)\]]\s*\.?\s*$",
    re.IGNORECASE,
)
# How far from the end a total is looked for: a line of ten thousand spaces is not a total.
TOTAL_REACH = 60
# Readers round a half differently (1.25 is 1.2 here and 1.3 on the phone).
ROUNDING = 0.15


def _ask(code: str, message: str, **where) -> Finding:
    return Finding(code, message, "ask", "proved", where)


def row_number(text: str) -> tuple[int, int] | None:
    """The row, or the range of rows, a line of row text says it is."""
    m = LABEL_RE.match(text)
    return (int(m[1]), int(m[2] or m[1])) if m else None


def printed_total(text: str) -> tuple[int, str] | None:
    """The total a line of row text ends with, and the word it counts in ("" for a bare number)."""
    m = TOTAL_RE.search(text.rstrip()[-TOTAL_REACH:])
    return (int(m[1]), (m[2] or "").lower()) if m else None


@dataclass(frozen=True)
class _Numbered:
    """A labelled row: where it is listed, what its label says, and the least and the most the
    pattern's own numbering can be ahead of the listed place for the label to be right."""

    index: int
    label: tuple[int, int]
    low: int
    high: int

    def allows(self, offset: int) -> bool:
        return self.low <= offset <= self.high


def _misnumbered(rows: list[_Numbered]) -> list[int]:
    """The rows whose printed number is off. A pattern may number its rows from anywhere, so the offset
    the most rows allow is its own numbering; where several do as well, the rows are taken to count
    from where they stand. A section that starts again at 1 has a numbering of its own."""
    sections: list[list[_Numbered]] = [[]]
    for i, row in enumerate(rows):
        if i and row.label[0] == 1 and row.label != rows[i - 1].label and _starts_again(rows, i):
            sections.append([])
        sections[-1].append(row)
    out = []
    for section in sections:
        # The rows that allow an offset are those that begin at or before it, less those that end
        # before it: counted in two sorted lists, because a file may hold 100,000 rows.
        lows = sorted(r.low for r in section if r.low <= r.high)
        highs = sorted(r.high for r in section if r.low <= r.high)
        votes = {o: bisect_right(lows, o) - bisect_left(highs, o) for o in {r.low for r in section} | {0}}
        most = max(votes.values())
        best = [o for o, n in votes.items() if n == most]
        usual = best[0] if len(best) == 1 else 0
        out += [r.index for r in section if not r.allows(usual)]
    return out


def _starts_again(rows: list[_Numbered], i: int) -> bool:
    """Whether the rows count up from this 1. When it is the last, whether they counted up to it: rows
    listed backwards end at 1 too."""
    if i + 1 < len(rows):
        return rows[i + 1].allows(rows[i].low)
    return i >= 2 and rows[i - 1].allows(rows[i - 2].low)


def _noun(kind: str) -> str:
    return "stitches" if kind == "stitch" else f"{kind}s"


def _comparable(total: tuple[int, str] | None, kind: str) -> bool:
    """Stitch words and bare numbers count stitches, which a grid of anything else does not give."""
    return total is not None and (kind == "stitch" or total[1] in CELL_WORDS)


def _chain_counts(doc: dict) -> bool:
    boundary = doc["gauge"].get("boundary")
    return isinstance(boundary, dict) and boundary.get("counts_as_stitch") is True


def _written_asks(doc: dict) -> list[Finding]:
    written = doc.get("written")
    if not written:
        return []
    try:
        passes: list[dict | None] = list(sequence(doc))
    except UnsupportedTechnique:
        passes = [None] * len(written)
    kind = cell_kind(doc)
    slack = 1 if _chain_counts(doc) else 0
    names = [(p and p["label"]) or f"Row {i + 1}" for i, p in enumerate(passes)]
    numbered, blank, miscounted = [], [], []
    for i, (text, p) in enumerate(zip(written, passes, strict=True)):
        if not text.strip():
            blank.append(_ask("self.text", f"{names[i]} has no instructions written for it.", index=i))
            continue
        if p is None:
            continue
        label, own = row_number(text), PASS_LABEL_RE.match(p["label"])
        if label and own:
            k = int(own[1])
            numbered.append(_Numbered(i, label, label[0] - k, label[1] - k))
        total = printed_total(text)
        cells = sum(r["count"] for r in p["runs"])
        if _comparable(total, kind) and abs(total[0] - cells) > slack:
            message = f"{names[i]}'s words end with a total of {total[0]}, but the chart has {cells} {_noun(kind)} there."
            miscounted.append(_ask("self.count", message, index=i))
    misnumbered = [
        _ask("self.row-number", f"The words for {names[i]} are labelled {_label(written[i])}.", index=i)
        for i in _misnumbered(numbered)
    ]
    return blank + misnumbered + miscounted


def _label(text: str) -> str:
    return LABEL_RE.match(text)[0].rstrip(": ").strip()


def grid_stats(doc: dict) -> dict:
    """What the grid itself gives for `stats` and a manifest's chart entry. A shaped piece's ground is
    in the grid but is no stitch, so everything but the size leaves it out."""
    ns = no_stitch_code(doc)
    rows = [[(c, n) for c, n in parse_runs(s) if c != ns] for s in doc["rows"]]
    codes = [p["code"] for p in doc["palette"] if p["code"] != ns]
    counts, singles = dict.fromkeys(codes, 0), dict.fromkeys(codes, 0)
    per_row = []
    for runs in rows:
        # A run string may split a run ("2A1A"): the eye sees one.
        joined: list[list] = []
        for c, n in runs:
            if joined and joined[-1][0] == c:
                joined[-1][1] += n
            else:
                joined.append([c, n])
        for c, n in joined:
            counts[c] += n
            singles[c] += n == 1
        per_row.append(max(0, len(joined) - 1))
    return {
        "cells": sum(counts.values()),
        "colors": len(codes),
        "counts": counts,
        "single_stitch_runs": singles,
        "color_changes_per_row": {
            "mean": sum(per_row) / len(per_row),
            "max": max(per_row),
            "per_row": per_row,
        },
        "size": finished_size(doc),
    }


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _near(v, wanted: float, within: float = 0) -> bool:
    try:
        return _number(v) and abs(v - wanted) <= within
    except OverflowError:  # an integer too long for a float is near nothing
        return False


def _changes_agree(stated, grid: dict) -> bool:
    if not isinstance(stated, dict):
        return False
    return (
        _near(stated.get("mean", grid["mean"]), grid["mean"], ROUNDING)
        and _near(stated.get("max", grid["max"]), grid["max"])
        and _each_near(stated.get("per_row", grid["per_row"]), grid["per_row"])
    )


def _each_near(stated, wanted: list[int]) -> bool:
    if not isinstance(stated, list) or len(stated) != len(wanted):
        return False
    return all(_near(v, n) for v, n in zip(stated, wanted, strict=True))


def _by_colour_agrees(stated, grid: dict[str, int]) -> bool:
    """A colour the file leaves out is one it says nothing is worked in."""
    if not isinstance(stated, dict) or not set(stated) <= set(grid):
        return False
    return all(_near(stated.get(code, 0), n) for code, n in grid.items())


def _size(width, height, unit: str) -> str:
    return f"{width} × {height} {unit}"


def _stats_asks(doc: dict) -> list[Finding]:
    stats = doc.get("stats")
    if not isinstance(stats, dict) or not stats:
        return []
    grid, kind = grid_stats(doc), cell_kind(doc)
    out = []

    def ask(key: str, message: str) -> None:
        out.append(_ask("self.stats", message, key=key))

    for key in ("cells", "stitches"):
        if key in stats and not _near(stats[key], grid["cells"]):
            ask(key, f"The file says the chart has {stats[key]} {_noun(kind)}, but it has {grid['cells']}.")
    for key, what in (("counts", "stitches in each colour"), ("single_stitch_runs", "single-stitch runs")):
        if key in stats and not _by_colour_agrees(stats[key], grid[key]):
            ask(key, f"The file's count of {what} isn't what the chart gives.")
    key = "color_changes_per_row"
    if key in stats and not _changes_agree(stats[key], grid[key]):
        ask(key, "The file's count of colour changes isn't what the chart gives.")
    if "size_in" in stats and grid["size"] is not None:
        width, height, unit = grid["size"]
        if unit == "cm":
            width, height = width / 2.54, height / 2.54
        stated = stats["size_in"]
        pair = isinstance(stated, list) and len(stated) == 2
        if not pair or not (_near(stated[0], width, ROUNDING) and _near(stated[1], height, ROUNDING)):
            said = _size(*stated, "in") if pair else stated
            ask("size_in", f"The file says {said}, but the chart and its gauge give {_size(*grid['size'])}.")
    return out


def chart_asks(doc: dict) -> list[Finding]:
    """What a chart document says twice and differently. Not for a document that is refused."""
    return _written_asks(doc) + _stats_asks(doc)


def rows_asks(doc: dict) -> list[Finding]:
    """The same for a written-rows document, whose entries carry their own `count`."""
    numbered, blank, miscounted = [], [], []
    entries = doc["rows"]
    for i, e in enumerate(entries):
        text, name = e["text"], e.get("label") or f"Row {e['from']}"
        if not text.strip():
            blank.append(_ask("self.text", f"{name} has no instructions written for it.", index=i))
            continue
        label = row_number(text)
        if label:
            low = label[0] - e["from"]
            # "R 2 - R 26:" has to reach the entry's last row; "R 2:" only says where it starts.
            reach = label[1] - (e.get("to") or e["from"]) if label[1] > label[0] else low
            numbered.append(_Numbered(i, label, low, reach))
        total = printed_total(text)
        if total and e.get("count") is not None and total[0] != e["count"]:
            message = (
                f"{name}'s words end with a total of {total[0]}, but it is listed with {e['count']} stitches."
            )
            miscounted.append(_ask("self.count", message, index=i))
    misnumbered = [
        _ask(
            "self.row-number",
            f"The words for {_name(entries[i])} are labelled {_label(entries[i]['text'])}.",
            index=i,
        )
        for i in _misnumbered(numbered)
    ]
    return blank + misnumbered + miscounted


def _name(entry: dict) -> str:
    return entry.get("label") or f"Row {entry['from']}"


def uncompared_written(doc: dict) -> int:
    """How many of a chart's written rows had no total that could be compared with its grid."""
    lines = [t for t in doc.get("written") or [] if t.strip()]
    try:
        sequence(doc)
    except UnsupportedTechnique:
        return len(lines)
    return sum(not _comparable(printed_total(t), cell_kind(doc)) for t in lines)


def uncompared_rows(doc: dict) -> int:
    """The same for a written-rows document: a total needs the entry's own `count` to compare with."""
    return sum(
        bool(e["text"].strip()) and (e.get("count") is None or printed_total(e["text"]) is None)
        for e in doc["rows"]
    )


def manifest_asks(entry: dict, doc: dict) -> list[Finding]:
    """What a manifest's `charts[]` entry says about a chart, against the chart. Its yarn estimate is
    not compared: no grid gives one."""
    grid, kind = grid_stats(doc), cell_kind(doc)
    out = []

    def ask(key: str, message: str) -> None:
        out.append(_ask("self.stats", message, key=key, path=entry.get("path")))

    chart = doc["chart"]
    if any(key in entry and not _near(entry[key], chart[key]) for key in ("width", "height")):
        said = f"{entry.get('width')} × {entry.get('height')}"
        ask(
            "width",
            f"The pattern lists this chart as {said}, but it is {chart['width']} × {chart['height']}.",
        )
    if "colors" in entry and not _near(entry["colors"], grid["colors"]):
        ask(
            "colors",
            f"The pattern lists {entry['colors']} colours for this chart, but it has {grid['colors']}.",
        )
    if kind == "stitch" and "stitches" in entry and not _near(entry["stitches"], grid["cells"]):
        ask(
            "stitches",
            f"The pattern lists {entry['stitches']} stitches for this chart, but it has {grid['cells']}.",
        )
    key = "changes_per_row"
    if key in entry and not _changes_agree(entry[key], grid["color_changes_per_row"]):
        ask(key, "The pattern's count of colour changes isn't what this chart gives.")
    size = entry.get("size")
    if isinstance(size, dict) and grid["size"] is not None:
        width, height, unit = grid["size"]
        near = _near(size.get("width"), width, ROUNDING) and _near(size.get("height"), height, ROUNDING)
        if not near or size.get("unit") != unit:
            said = _size(size.get("width"), size.get("height"), size.get("unit"))
            ask(
                "size",
                f"The pattern lists {said} for this chart, but it works out at {_size(width, height, unit)}.",
            )
    return out
