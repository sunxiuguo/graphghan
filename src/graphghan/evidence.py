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


@dataclass
class Comparison:
    findings: list[Finding]
    # The corner row 1 starts in, as far as the readings show: the stated one unless another fits better.
    corner: str
    compared: list[int] = field(default_factory=list)  # row numbers, whether or not they agree
    pairing: dict[int, int] = field(default_factory=dict)  # the picture's colour -> the key's


@dataclass
class _Fit:
    corner: str
    pairing: dict[int, int]
    exact: list[int]
    differ: list[int]
    unfit: dict[int, int]  # a row that does not have its picture row's stitches -> how many that has
    alike: int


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


def compare(
    picture: np.ndarray,
    rows: list[dict],
    codes: list[str],
    row1: str,
    background: int | None = None,
    size: tuple[int, int] | None = None,
    shown: tuple[slice, slice] | None = None,
    unread: int = 0,
) -> Comparison:
    """Compare the picture with the written rows. `codes` is the key's, which the rows use; `background`
    is the picture's index for a shaped piece's ground, which no row mentions. When the picture shows
    only part of the chart, `size` is the whole chart's (height, width) and `shown` where the part is.
    `unread` rows are there but nobody could read them, so as many missing numbers are no question."""
    height, width = size or picture.shape
    window = shown or (slice(0, height), slice(0, width))
    single, findings = _usable(rows, codes, height, unread)
    faults = {f.where.get("row") for f in findings}
    usable = [r for r in single if r["row"] not in faults]
    whole = _dimensions(rows, usable, height, width, background, unread)
    if whole is not None:
        return Comparison([*findings, whole], row1)
    # Every corner is tried, the stated one first, so that it wins a tie: a symmetric chart fits two.
    fits = [
        _fit(picture, usable, codes, c, background, height, width, window)
        for c in sorted(CORNERS, key=lambda c: c != row1)
    ]
    stated = fits[0]
    seen = len(stated.exact) + len(stated.differ) + len(stated.unfit)
    if not seen:
        return Comparison(findings, row1)
    best = max(fits, key=lambda f: (len(f.exact), f.alike))
    likeliest = max(fits, key=lambda f: f.alike)
    if len(best.exact) > len(stated.exact) and best.alike * 2 >= seen:
        message = (
            f"The rows match the picture better if row 1 starts at the {best.corner.replace('-', ' ')}: "
            f"{len(best.exact)} of {seen} rows match exactly from there, and {len(stated.exact)} from the "
            f"{row1.replace('-', ' ')}."
        )
        where = {"corner": best.corner}
        return Comparison([*findings, _ask("src.corner", message, **where)], best.corner, [], best.pairing)
    if likeliest.alike * 2 < seen:
        message = (
            f"The rows and the picture don't look like the same chart: at most {likeliest.alike} of {seen} "
            "rows are close, whichever corner row 1 starts in."
        )
        return Comparison([*findings, _ask("src.unrelated", message)], row1)
    findings += _row_asks(picture, usable, codes, stated, height, width, window)
    findings.sort(key=lambda f: f.where.get("row", 0))
    compared = sorted([*stated.exact, *stated.differ, *stated.unfit])
    return Comparison(findings, row1, compared, stated.pairing)


def _usable(rows: list[dict], codes: list[str], height: int, unread: int) -> tuple[list[dict], list[Finding]]:
    """The rows that can be laid on a grid at all, once each, and what is wrong with the rest."""
    findings: list[Finding] = []
    printed = Counter(r["row"] for r in rows)
    for n, times in sorted(printed.items()):
        if times > 1:
            findings.append(_ask("src.row", f"Row {n} is written {times} times.", row=n))
    missing = [n for n in range(1, height + 1) if n not in printed]
    if height in printed and len(missing) > unread:
        findings += [_ask("src.row", f"Row {n} isn't among the written rows.", row=n) for n in missing]
    single = [r for r in rows if printed[r["row"]] == 1]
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


def _dimensions(rows, usable, height: int, width: int, background: int | None, unread: int) -> Finding | None:
    """One size for the picture and another for the words, whatever the rows say cell by cell."""
    last = max((r["row"] for r in rows), default=0)
    if last > height or (last and last < height and height - len({r["row"] for r in rows}) > unread):
        message = f"The pattern writes {last} rows, but the picture has {height}."
        return _ask("src.dimensions", message)
    off = {_sum(r) - width for r in usable}
    if background is None and len(usable) > 1 and len(off) == 1 and off != {0}:
        by = off.pop()
        message = (
            f"Every written row is {_stitches(abs(by))} {'longer' if by > 0 else 'shorter'} than the "
            f"picture, which is {width} wide."
        )
        return _ask("src.dimensions", message)
    return None


def _fit(picture, rows, codes, corner, background, height, width, window) -> _Fit:
    """The rows laid on the picture with row 1 at this corner, and its colours paired with the key's by
    which code the rows put on most of each one's cells."""
    index = {c: i for i, c in enumerate(codes)}
    ys, xs = window
    laid = np.full((height, width), -1)
    lines: dict[int, int] = {}  # row number -> grid row
    unfit: dict[int, int] = {}
    for r in rows:
        y = grid_row(r["row"], height, corner)
        if not ys.start <= y < ys.stop:
            continue
        cells = [index[c] for c, n in r["runs"] for _ in range(int(n))]
        if reads_right_to_left(r["row"], corner):
            cells.reverse()
        columns = np.arange(width)
        if background is not None and len(cells) != width:
            columns = np.flatnonzero(picture[y - ys.start] != background) + xs.start
        if len(columns) != len(cells):
            unfit[r["row"]] = len(columns)
            continue
        laid[y, columns] = cells
        lines[r["row"]] = y - ys.start
    laid = laid[ys, xs]
    pairing: dict[int, int] = {}
    votes = {}
    for g in np.unique(picture):
        under = laid[(picture == g) & (laid >= 0)]
        if under.size and g != background:
            count = np.bincount(under, minlength=len(codes))
            pairing[int(g)] = int(count.argmax())
            votes[int(g)] = int(count.max())
    # A colour drawn only where a row was misread takes that row's code. When the key has one code to
    # spare and the picture one colour too many, they are each other's.
    twice = [g for g, k in pairing.items() if any(pairing[o] == k and votes[o] > votes[g] for o in pairing)]
    spare = set(range(len(codes))) - set(pairing.values())
    if len(twice) == len(spare) == 1:
        pairing[twice[0]] = spare.pop()
    drawn = np.array([pairing.get(g, -1) for g in range(int(picture.max(initial=0)) + 1)])[picture]
    exact, differ, alike = [], [], 0
    for n, y in lines.items():
        said = laid[y] >= 0
        # A shaped row says nothing about the ground, but a stitch drawn there would be one it missed.
        same = np.where(said, drawn[y] == laid[y], drawn[y] < 0)
        (exact if same.all() else differ).append(n)
        alike += same.mean() >= ALIKE
    return _Fit(corner, pairing, exact, differ, unfit, alike)


def _row_asks(picture, rows, codes, fit: _Fit, height, width, window) -> list[Finding]:
    ys, xs = window
    by_number = {r["row"]: r for r in rows}
    out = []
    for n, wanted in fit.unfit.items():
        message = f"Row {n} is written as {_stitches(_sum(by_number[n]))}, but drawn as {wanted}."
        out.append(_ask("src.row", message, row=n))
    for n in fit.differ:
        line = picture[grid_row(n, height, fit.corner) - ys.start]
        cells = [fit.pairing[int(g)] for g in line if int(g) in fit.pairing]
        if reads_right_to_left(n, fit.corner):
            cells.reverse()
        words = ", ".join(f"{count} {code}" for code, count in by_number[n]["runs"])
        part = " in the part shown" if (xs.start, xs.stop) != (0, width) else ""
        message = f"Row {n} is drawn as {_runs(cells, codes)}{part} and written as {words}."
        out.append(_ask("src.row", message, row=n))
    return out


# ---------- likely mistakes, with nothing to compare against ----------


def _warn(code: str, message: str, /, **where) -> Finding:
    return Finding(code, message, "warn", "likely", where)


def edge_warning(
    bbox: tuple[int, int, int, int], size: tuple[int, int], pitch: tuple[float, float]
) -> Finding | None:
    """The grid runs to the edge of the page image, so there may be more of it. All in pixels."""
    x0, y0, x1, y1 = bbox
    width, height = size
    near_x, near_y = pitch[0] / 4, pitch[1] / 4
    sides = [
        name
        for name, touches in (
            ("left", x0 <= near_x),
            ("top", y0 <= near_y),
            ("right", x1 >= width - 1 - near_x),
            ("bottom", y1 >= height - 1 - near_y),
        )
        if touches
    ]
    # All four is a picture cropped to its chart on purpose.
    if not sides or len(sides) == 4:
        return None
    where = " and ".join(sides)
    message = f"The chart runs to the {where} edge of the picture, so part of it may be cut off."
    return _warn("src.edge", message, sides=sides)


def small_colour_warnings(picture: np.ndarray, palette: list[dict], named: set[str]) -> list[Finding]:
    """Colours on only a handful of cells. `named` codes are used by the written rows, so they are real."""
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
