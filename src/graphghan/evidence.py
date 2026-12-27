"""How far two readings of one chart agree: the picture of it, and the rows written out (#264,
docs/superpowers/specs/2026-12-26-verification-design.md §6).

Each reading is a witness, and neither is the truth: this says where they differ and which single cause
explains it, and never picks a side. The picture is palette indexes in display order, top row first;
the rows are prose rows, `{"row", "runs": [[code, count], ...], "total"?}`, in working order.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

import numpy as np

from .findings import Finding
from .prose import grid_row, reads_right_to_left

CORNERS = ("bottom-right", "bottom-left", "top-right", "top-left")
# A row is like its picture when nine cells in ten are the same: a misread cell or two, not another row.
ALIKE = 0.9
# A printed size is off when either side is out by more than a tenth and by more than an inch: a border, or
# rounding to whole inches, is neither.
SIZE_TOLERANCE, SIZE_SLACK = 0.10, 1.0
# As few cells as this, on a chart this big, is more often a smudge than a yarn someone buys.
FEW_CELLS, SMALL_CHART = 6, 400
# A grid's outer line this close to the picture's edge, in pixels, is at it; paper is at least this light.
FLUSH, BLANK = 2, 215


@dataclass
class Comparison:
    findings: list[Finding]
    compared: list[int] = field(default_factory=list)  # row numbers, whether or not they agree
    # The picture's colour -> the key's. Empty when nothing says which is which.
    pairing: dict[int, int] = field(default_factory=dict)
    ground: int | None = None  # the picture's colour that is a shaped piece's ground, if it is one


@dataclass(frozen=True)
class Layout:
    """How the rows are laid on the grid: where row 1 starts, and whether the work turns after a row."""

    corner: str
    turns: bool = True

    def y(self, row: int, height: int) -> int:
        return grid_row(row, height, self.corner)

    def leftward(self, row: int) -> bool:
        return reads_right_to_left(row if self.turns else 1, self.corner)


@dataclass
class _Fit:
    layout: Layout
    ground: int | None
    pairing: dict[int, int]
    exact: list[int]
    differ: list[int]
    unfit: dict[int, int]  # a row that does not have its picture row's stitches -> how many that has
    alike: int


@dataclass
class _Chart:
    """What every layout is tried against."""

    picture: np.ndarray
    codes: list[str]
    height: int
    width: int
    shown: dict[str, tuple[slice, slice]] | None
    expected: dict[int, int]  # the picture's colour -> the key's, where their hexes or codes say so
    hexed: frozenset[int]  # the key's colours that have a hex of their own

    def window(self, corner: str) -> tuple[slice, slice]:
        return self.shown[corner] if self.shown else (slice(0, self.height), slice(0, self.width))


def _ask(code: str, message: str, /, **where) -> Finding:
    return Finding(code, message, "ask", "proved", where)


def _sum(row: dict) -> int:
    return sum(int(n) for _, n in row["runs"])


def _runs(cells: list[int], codes: list[str]) -> str:
    out: list[list] = []
    for c in cells:
        code = codes[c] if 0 <= c < len(codes) else "?"
        if out and out[-1][0] == code:
            out[-1][1] += 1
        else:
            out.append([code, 1])
    return ", ".join(f"{n} {code}" for code, n in out)


def _stitches(n: int) -> str:
    return f"{n} stitch" if n == 1 else f"{n} stitches"


def _words(corner: str) -> str:
    return corner.replace("-", " ")


def compare(
    picture: np.ndarray,
    rows: list[dict],
    codes: list[str],
    row1: str,
    *,
    colours: list[str] | None = None,
    ground: int | None = None,
    size: tuple[int, int] | None = None,
    shown: dict[str, tuple[slice, slice]] | None = None,
    unread: int = 0,
    unread_rows: frozenset[int] = frozenset(),
    expected: dict[int, int] | None = None,
    hexed: frozenset[int] = frozenset(),
) -> Comparison:
    """Compare the picture with the written rows. `codes` is the key's, which the rows use; `colours`
    names the picture's own for a person (a hex). `ground` is the picture's index that may be a shaped
    piece's ground, which no row mentions: it counts as one only when the rows fit better that way.
    When the picture shows only part of the chart, `size` is the whole chart's (height, width) and `shown`
    where the part is, for row 1 at each corner. `unread` rows are there but nobody could read them,
    and `unread_rows` are the numbers of those whose number is known.
    `expected` pairs colours that a hex or a code already pairs, and `hexed` are the key's colours that
    have a hex; rows that only fit some other pairing are asked about."""
    if not rows:
        return Comparison([], pairing=expected or {})
    height, width = size or picture.shape
    colours = colours or [str(i) for i in range(int(picture.max(initial=0)) + 1)]
    single, findings = _usable(rows, codes, height, unread, unread_rows)
    faults = {f.where.get("row") for f in findings}
    usable = [r for r in single if r["row"] not in faults]
    expected = expected or {}
    if tall := _height(rows, height, unread, unread_rows):
        return Comparison([f for f in findings if f.code == "src.total"] + [tall], pairing=expected)
    chart = _Chart(picture, codes, height, width, shown, expected, hexed)
    grounds = [None] if ground is None else [None, ground]
    stated = max((_fit(chart, usable, Layout(row1), g, True) for g in grounds), key=_worth)
    seen = len(stated.exact) + len(stated.differ) + len(stated.unfit)
    if not seen:
        return Comparison(findings, pairing=expected)

    # Every other way to lay the rows, the likeliest mistake first, so that it wins a tie.
    corners = [c for c in CORNERS if c != row1]
    layouts = [Layout(row1), *map(Layout, corners), *(Layout(c, turns=False) for c in (row1, *corners))]
    fits = [
        _fit(chart, usable, layout, g, by_hex)
        for by_hex in ((True, False) if expected else (True,))
        for layout in layouts
        for g in grounds
    ]
    best = max(fits, key=_worth)
    # One misreading of the whole chart, only when it explains most of what the stated reading leaves
    # over: rows read one way agree with half of any corner.
    if len(best.exact) * 2 > seen + len(stated.exact):
        whole = _whole_asks(best, stated, row1, seen, chart, colours)
        return Comparison([*findings, *whole], pairing={**best.pairing, **expected}, ground=best.ground)
    # Only now: a shaped piece read from the wrong corner has rows of the wrong width too.
    if stated.ground is None and (wide := _width(usable, width)):
        return Comparison([*findings, wide], pairing=expected)
    likeliest = max(fit.alike for fit in fits)
    if likeliest * 2 < seen:
        message = (
            f"The rows and the picture don't look like the same chart: at most {likeliest} of {seen} "
            "rows are close, whichever corner row 1 starts in."
        )
        return Comparison([*findings, _ask("src.unrelated", message)], pairing=expected)
    findings += _row_asks(chart, usable, stated)
    findings.sort(key=lambda f: f.where.get("row", 0))
    findings += _shared(stated, chart, colours)
    compared = sorted([*stated.exact, *stated.differ, *stated.unfit])
    return Comparison(findings, compared, stated.pairing, stated.ground)


def _worth(fit: _Fit) -> tuple[int, int]:
    return len(fit.exact), fit.alike


def _whole_asks(best: _Fit, stated: _Fit, row1: str, seen: int, chart: _Chart, colours) -> list[Finding]:
    """What is different about the reading that fits: the corner, the direction, or the colours."""
    out = []
    n, was = len(best.exact), len(stated.exact)
    start = _words(best.layout.corner)
    score = f"{n} of {seen} rows match exactly that way, and {was} from the {_words(row1)}"
    if not best.layout.turns:
        way = "right to left" if best.layout.leftward(1) else "left to right"
        message = f"The rows match the picture if every row is read {way}, starting at the {start}: {score}."
        out.append(_ask("src.direction", message, corner=best.layout.corner, every_row=way))
    elif best.layout.corner != row1:
        message = f"The rows match the picture better if row 1 starts at the {start}: {score}."
        out.append(_ask("src.corner", message, corner=best.layout.corner))
    crossed = {g: k for g, k in best.pairing.items() if chart.expected.get(g, k) != k}
    if crossed:
        told = " and ".join(
            f"{chart.codes[k]} where the picture has {colours[g]}" for g, k in crossed.items()
        )
        key = " and ".join(f"{colours[g]} is {chart.codes[chart.expected[g]]}" for g in crossed)
        out.append(
            _ask("src.colours", f"The rows say {told}, but by the key {key}.", codes=_codes(crossed, chart))
        )
    return out + ([] if crossed else _shared(best, chart, colours))


def _codes(pairing: dict[int, int], chart: _Chart) -> list[str]:
    return sorted({chart.codes[k] for k in pairing.values()})


def _shared(fit: _Fit, chart: _Chart, colours: list[str]) -> list[Finding]:
    """Colours the picture tells apart and the rows do not."""
    by_code: dict[int, list[int]] = {}
    for g, k in fit.pairing.items():
        by_code.setdefault(k, []).append(g)
    return [
        _ask(
            "src.colours",
            f"The picture has {' and '.join(colours[g] for g in several)} where the rows say {chart.codes[k]}.",
            codes=[chart.codes[k]],
        )
        for k, several in sorted(by_code.items())
        if len(several) > 1
    ]


def _usable(
    rows: list[dict], codes: list[str], height: int, unread: int, unread_rows: frozenset[int]
) -> tuple[list[dict], list[Finding]]:
    """The rows that can be laid on a grid at all, once each, and what is wrong with the rest."""
    findings: list[Finding] = []
    printed = Counter(r["row"] for r in rows)
    for n, times in sorted(printed.items()):
        if times > 1:
            findings.append(_ask("src.row", f"Row {n} is written {times} times.", row=n))
        elif n > height:
            findings.append(_ask("src.row", f"Row {n} is past the picture's {height} rows.", row=n))
    missing = [n for n in range(1, height + 1) if n not in printed and n not in unread_rows]
    if len(missing) > unread - len(unread_rows):
        findings += [_ask("src.row", f"Row {n} isn't among the written rows.", row=n) for n in missing]
    single = [r for r in rows if printed[r["row"]] == 1 and r["row"] <= height]
    for r in single:
        total, stated = _sum(r), r.get("total")
        unknown = [code for code, _ in r["runs"] if code not in codes]
        if stated is not None and int(stated) != total:
            message = f"Row {r['row']} is written as {_stitches(total)}, but ends with a total of {stated}."
            findings.append(_ask("src.total", message, row=r["row"]))
        elif unknown:
            message = f"Row {r['row']} uses {unknown[0]}, which isn't in the colour key."
            findings.append(_ask("src.row", message, row=r["row"]))
    return single, findings


def _height(rows: list[dict], height: int, unread: int, unread_rows: frozenset[int]) -> Finding | None:
    """Another number of rows than the picture's. One row number read wrong leaves its own number out, so
    it is that row's question and not this one."""
    numbers = {r["row"] for r in rows} | unread_rows  # an unread row still counts as written
    if not numbers:
        return None
    past = [n for n in numbers if n > height]
    missing = height - len(numbers) + len(past)
    misread = past and len(past) <= missing and len(past) * 4 <= len(numbers)
    short = not past and height not in numbers and missing > unread - len(unread_rows)
    if (past and not misread) or short:
        message = f"The pattern writes {max(numbers)} rows, but the picture has {height}."
        return _ask("src.dimensions", message)
    return None


def _width(usable: list[dict], width: int) -> Finding | None:
    off, many = Counter(_sum(r) - width for r in usable).most_common(1)[0]
    if off == 0 or len(usable) < 2 or many * 2 <= len(usable):
        return None
    which = "Every written row is" if many == len(usable) else f"{many} of {len(usable)} written rows are"
    message = (
        f"{which} {_stitches(abs(off))} {'longer' if off > 0 else 'shorter'} than the picture, which is "
        f"{width} wide."
    )
    return _ask("src.dimensions", message)


def _fit(chart: _Chart, rows: list[dict], layout: Layout, ground: int | None, by_hex: bool) -> _Fit:
    """The rows laid on the picture this way, and its colours paired with the key's: as expected
    (`by_hex`), and otherwise by which code the rows put on most of each one's cells."""
    picture, codes = chart.picture, chart.codes
    index = {c: i for i, c in enumerate(codes)}
    ys, xs = chart.window(layout.corner)
    laid = np.full((chart.height, chart.width), -1)
    lines: dict[int, int] = {}  # row number -> line of the picture
    unfit: dict[int, int] = {}
    for r in rows:
        y = layout.y(r["row"], chart.height)
        if not ys.start <= y < ys.stop:
            continue
        columns = np.arange(chart.width)
        if ground is not None and _sum(r) != chart.width:
            columns = np.flatnonzero(picture[y - ys.start] != ground) + xs.start
        if len(columns) != _sum(r):  # before the runs are written out: a misread count can be a million
            unfit[r["row"]] = len(columns)
            continue
        cells = [index[c] for c, n in r["runs"] for _ in range(int(n))]
        if layout.leftward(r["row"]):
            cells.reverse()
        laid[y, columns] = cells
        lines[r["row"]] = y - ys.start
    laid = laid[ys, xs]
    pairing = _pair(chart, laid, ground, chart.expected if by_hex else {})
    drawn = np.array([pairing.get(g, -1) for g in range(int(picture.max(initial=0)) + 1)])[picture]
    exact, differ, alike = [], [], 0
    for n, y in lines.items():
        same = (laid[y] < 0) | (drawn[y] == laid[y])  # a shaped row says nothing about the ground
        (exact if same.all() else differ).append(n)
        alike += same.mean() >= ALIKE
    return _Fit(layout, ground, pairing, exact, differ, unfit, alike)


def _pair(chart: _Chart, laid: np.ndarray, ground: int | None, known: dict[int, int]) -> dict[int, int]:
    pairing: dict[int, int] = {}
    votes = {}
    for g in np.unique(chart.picture):
        g = int(g)
        under = laid[(chart.picture == g) & (laid >= 0)]
        if g == ground or not (under.size or g in known):
            continue
        count = np.bincount(under, minlength=len(chart.codes)) if under.size else np.zeros(1, dtype=int)
        pairing[g] = known.get(g, int(count.argmax()))
        votes[g] = int(count.max())
    # A colour drawn only where a row was misread takes that row's code. When the key has one code to
    # spare, with no hex to say otherwise, and the picture one colour too many, they are each other's.
    twice = [
        g
        for g, k in pairing.items()
        if g not in known and any(pairing[o] == k and votes[o] > votes[g] for o in pairing)
    ]
    spare = set(range(len(chart.codes))) - set(pairing.values())
    if len(twice) == len(spare) == 1 and not spare & chart.hexed:
        pairing[twice[0]] = spare.pop()
    return pairing


def _row_asks(chart: _Chart, rows: list[dict], fit: _Fit) -> list[Finding]:
    ys, xs = chart.window(fit.layout.corner)
    by_number = {r["row"]: r for r in rows}
    out = []
    for n, wanted in fit.unfit.items():
        message = f"Row {n} is written as {_stitches(_sum(by_number[n]))}, but drawn as {wanted}."
        out.append(_ask("src.row", message, row=n))
    for n in fit.differ:
        line = chart.picture[fit.layout.y(n, chart.height) - ys.start]
        cells = [fit.pairing.get(int(g), -1) for g in line if int(g) != fit.ground]
        if fit.layout.leftward(n):
            cells.reverse()
        words = ", ".join(f"{count} {code}" for code, count in by_number[n]["runs"])
        part = " in the part shown" if (xs.start, xs.stop) != (0, chart.width) else ""
        message = f"Row {n} is drawn as {_runs(cells, chart.codes)}{part} and written as {words}."
        out.append(_ask("src.row", message, row=n))
    return out


# ---------- likely mistakes, with nothing to compare against ----------


def _warn(code: str, message: str, /, **where) -> Finding:
    return Finding(code, message, "warn", "likely", where)


def edge_warning(
    image: np.ndarray, bbox: tuple[int, int, int, int], pitch: tuple[float, float]
) -> Finding | None:
    """The grid runs to the edge of the page image (RGB), so there may be more of it. A cut goes through a
    cell as often as along a line, so what lies past the last line counts when it is narrower than a cell
    and is not blank margin."""
    height, width = image.shape[:2]
    x0, y0, x1, y1 = bbox
    dx, dy = pitch
    past = {
        "left": (x0, dx, image[y0:y1, : max(x0 - 1, 0)]),
        "top": (y0, dy, image[: max(y0 - 1, 0), x0:x1]),
        "right": (width - 1 - x1, dx, image[y0:y1, x1 + 2 :]),
        "bottom": (height - 1 - y1, dy, image[y1 + 2 :, x0:x1]),
    }
    flush = [side for side, (gap, _, _) in past.items() if gap <= FLUSH]
    if len(flush) == 4:  # a picture cropped to its chart on purpose
        return None
    cut = [
        side
        for side, (gap, cell, strip) in past.items()
        if side in flush or (gap < cell and strip.size and int(strip.min()) < BLANK)
    ]
    if not cut:
        return None
    message = f"The chart runs to the {' and '.join(cut)} edge of the picture, so part of it may be cut off."
    return _warn("src.edge", message, sides=cut)


def small_colour_warnings(picture: np.ndarray, palette: list[dict], named: set[str]) -> list[Finding]:
    """Colours on only a handful of cells. `named` codes are in the key or the written rows, so they are
    real."""
    if picture.size < SMALL_CHART:
        return []
    cells = np.bincount(picture.ravel(), minlength=len(palette))
    out = []
    for entry, n in zip(palette, cells, strict=False):
        if 0 < n <= FEW_CELLS and entry["code"] not in named:
            many = "1 cell" if n == 1 else f"{n} cells"
            message = f"{entry['name']} ({entry['code']}) is on only {many}: it may be a misread colour."
            out.append(_warn("src.small-colour", message, code=entry["code"]))
    return out


def size_warning(
    width: int, height: int, per_inch: tuple[float, float], stated: tuple[float, float]
) -> Finding | None:
    """The printed size (inches) against the cells and the gauge (stitches and rows to the inch)."""
    if min(per_inch) <= 0:
        return None
    made = width / per_inch[0], height / per_inch[1]

    def fits(size):
        return all(abs(a - b) <= max(SIZE_SLACK, SIZE_TOLERANCE * b) for a, b in zip(made, size, strict=True))

    if fits(stated) or fits(stated[::-1]):  # some patterns print the height first
        return None
    message = (
        f"The pattern says {stated[0]:g} x {stated[1]:g} in, but {width} x {height} cells at its gauge make "
        f"about {made[0]:.0f} x {made[1]:.0f} in. A border can explain it."
    )
    return _warn("self.size", message)
