"""Chart documents, schemas 2 and 3: run strings, chart ids, technique sequencing, validation, derived sizes.

Everything here works on plain dicts (the JSON document), never on the numpy grid, so the same
rules can be re-implemented from the spec (docs/chart-format.md) in any language.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from itertools import islice

from .findings import Finding
from .shape import Each, Maybe, misfit

RUN_RE = re.compile(r"(\d+)([A-Za-z]{1,3})")
# No real run needs ten digits, and Python takes no number of thousands of them.
# Leading zeros are no digits of it.
ROW_RE = re.compile(r"^((?:0+|0*[1-9][0-9]{0,8})[A-Za-z]{1,3})+$")
CODE_RE = re.compile(r"^[A-Za-z]{1,3}$")
HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

TECHNIQUE_ROWS = {"type": "rows", "start": "bottom", "first_side": "RS", "rs_direction": "rtl", "turn": True}

BOUNDARY_KINDS = ("turn", "join", "rejoin", "spiral", "return")
CHAIN_COLORS = ("next", "current")

# What one grid cell is. Absent means `stitch` (docs/chart-format.md §Cells); a reader that does
# not implement a kind still opens the chart and withholds the stitch-derived numbers (#44).
CELL_KINDS = ("stitch", "block", "tile", "motif", "pair")

# The chart schemas this reader knows, and the most colours a chart holds (the Swift reader keeps a
# cell in one byte).
SCHEMAS = (2, 3)
MAX_COLORS = 255
# Per side. A blanket of 10,000 stitches is 70 feet wide; a file that says more is no blanket, and a
# reader that believed it would ask for the memory.
MAX_SIDE = 10_000

# What `gauge.stitches` and `gauge.rows` count, and the technique values a reader acts on. These
# enums are closed: a value outside one is refused, never read as the default (#65, #263).
GAUGE_UNITS = ("stitches", "tiles", "repeats", "rounds")
OVER_UNITS = ("in", "cm")
TECHNIQUE_ENUMS = {"start": ("bottom", "top"), "first_side": ("RS", "WS"), "rs_direction": ("rtl", "ltr")}


def cell_kind(doc: dict) -> str:
    """What one cell is: `stitch` when the chart declares nothing. A declared kind this reader does
    not know comes back as written, and one it cannot read as `unknown`, so anything that asks
    "is a cell a stitch?" of an unvalidated document hears no (#60)."""
    chart = doc.get("chart")
    if not isinstance(chart, dict) or "cell" not in chart:
        return "stitch"
    cell = chart["cell"]
    kind = cell.get("kind") if isinstance(cell, dict) else None
    return kind if isinstance(kind, str) and kind else "unknown"


# `gauge.unit` says what `gauge.stitches` and `gauge.rows` count; `chart.cell.kind` says what one
# grid cell is. Dividing the grid by the gauge is valid exactly when they name the same thing, so
# these two are the pairs a finished size can be derived from (#48). `repeats` waits on #39 and
# `rounds` on a stated relationship between a round and a cell; both withhold.
UNIT_FOR_KIND = {"stitch": "stitches", "tile": "tiles"}


def size_derives(doc: dict) -> bool:
    gauge = doc.get("gauge")
    unit = gauge.get("unit") if isinstance(gauge, dict) else None
    if unit is None:  # absent; any other value must be in the enum, "" included (#65)
        unit = "stitches"
    kind_unit = UNIT_FOR_KIND.get(cell_kind(doc))
    return kind_unit is not None and kind_unit == unit


def no_stitch_code(doc: dict) -> str | None:
    """The palette code marked `"stitch": false` (schema 3): a shaped piece's ground, kept in the
    palette so the grid stays the picture, and worked by nobody. The first when a document marks
    more than one, which validate_document refuses."""
    for p in doc.get("palette") or []:
        if isinstance(p, dict) and p.get("stitch") is False:
            return p.get("code")
    return None


class UnsupportedTechnique(ValueError):
    """The document has no derivable working order (unknown/reserved technique and no passes)."""


def parse_runs(s: str) -> list[tuple[str, int]]:
    return [(code, int(n)) for n, code in RUN_RE.findall(s)]


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def chart_id(
    codes: list[str],
    rows: list[str],
    technique: dict,
    passes: list[dict] | None = None,
    cell: dict | None = None,
    no_stitch: str | None = None,
) -> str:
    obj = {"codes": list(codes), "rows": list(rows), "technique": technique}
    if passes is not None:
        obj["passes"] = passes
    if isinstance(cell, dict):  # presence-and-type, exactly as `passes` is guarded at the call site
        obj["cell"] = cell
    if no_stitch is not None:  # it changes the sequence, so it changes the id (spec §5.1)
        obj["no_stitch"] = no_stitch
    return "sha256:" + hashlib.sha256(_canonical(obj)).hexdigest()


def _other_side(s: str) -> str:
    return "WS" if s == "RS" else "RS"


def _flip(d: str) -> str:
    return "ltr" if d == "rtl" else "rtl"


def _normalize_pass(p: dict) -> dict:
    return {
        "label": str(p.get("label", "")),
        "side": p.get("side"),
        "direction": p.get("direction"),
        "grid_row": p.get("grid_row"),
        "runs": [{"code": r["code"], "count": int(r["count"]), "x0": r.get("x0")} for r in p["runs"]],
    }


def sequence(doc: dict) -> list[dict]:
    """Passes in working order. Explicit `passes` win; else derive from `technique`."""
    if isinstance(doc.get("passes"), list):
        return [_normalize_pass(p) for p in doc["passes"]]
    t = doc.get("technique") or {}
    typ = t.get("type")
    if typ not in ("rows", "rounds"):
        raise UnsupportedTechnique(
            f"technique {typ!r} has no derivable working order and the chart has no passes"
        )
    rows = doc["rows"]
    ns = no_stitch_code(doc)
    h = len(rows)
    start = t.get("start", "bottom")
    first_side = t.get("first_side", "RS")
    rs_direction = t.get("rs_direction", "rtl")
    label = "Row" if typ == "rows" else "Round"
    out = []
    for k in range(1, h + 1):
        y = h - k if start == "bottom" else k - 1
        if typ == "rows":
            side = first_side if k % 2 == 1 else _other_side(first_side)
            direction = rs_direction if side == "RS" else _flip(rs_direction)
        else:
            side, direction = first_side, rs_direction
        runs, x = [], 0
        for code, n in parse_runs(rows[y]):
            if code != ns:  # a shaped piece's ground is no stitch: nothing to work (spec §5.1)
                runs.append({"code": code, "count": n, "x0": x})
            x += n
        if direction == "rtl":
            runs.reverse()
        out.append(
            {"label": f"{label} {k}", "side": side, "direction": direction, "grid_row": y, "runs": runs}
        )
    return out


def stitched_span(runs: list[dict]) -> tuple[int, int] | None:
    """The grid columns a pass's runs cover, `(lo, hi)` with `hi` exclusive; None without `x0`."""
    if not runs or any(r.get("x0") is None for r in runs):
        return None
    return min(r["x0"] for r in runs), max(r["x0"] + r["count"] for r in runs)


def shaping(passes: list[dict]) -> list[dict | None]:
    """Per pass, the cells gained (positive) or lost (negative) at each edge against the pass
    before, named in the pass's own reading direction: `start` is the right edge of an `rtl` pass
    and the left of an `ltr` one (spec §5.1). Derived, never stored. None for pass 1 and wherever
    a pass has no grid columns or no direction."""
    out: list[dict | None] = []
    for k, p in enumerate(passes):
        cur = stitched_span(p["runs"])
        prev = stitched_span(passes[k - 1]["runs"]) if k else None
        d = p.get("direction")
        if cur is None or prev is None or d not in ("rtl", "ltr"):
            out.append(None)
            continue
        left, right = prev[0] - cur[0], cur[1] - prev[1]
        out.append({"start": left, "end": right} if d == "ltr" else {"start": right, "end": left})
    return out


def cell_aspect(doc: dict) -> float:
    g = doc["gauge"]
    return round(g["stitches"] / g["rows"], 4)


def finished_size(doc: dict) -> tuple[float, float, str] | None:
    """Finished width and height at the design gauge, or None when the gauge and the grid do not
    count the same thing (#48), or give a size no number holds. A wrong size is worse than none."""
    if not size_derives(doc):
        return None
    g = doc["gauge"]
    per = g["over"]["value"]
    try:
        w = doc["chart"]["width"] / (g["stitches"] / per)
        h = doc["chart"]["height"] / (g["rows"] / per)
    except (ZeroDivisionError, OverflowError):
        return None
    if not (math.isfinite(w) and math.isfinite(h)):
        return None
    return round(w, 1), round(h, 1), g["over"]["unit"]


def _pass_1_stitches(doc: dict, width: int, ns: str | None) -> int:
    """Stitches in the grid row pass 1 works: the chart's width unless the chart is shaped.
    Explicit `passes` win here exactly as they win in `sequence`: pass 1's own run counts are
    used, since its grid row need not be the technique-derived one at all. Otherwise the bottom
    row unless `technique.start` says otherwise, as `sequence` derives it. Falls back to `width`
    wherever the shape doesn't parse cleanly; validate_document reports the real problem there."""
    if ns is None:
        return width
    passes = doc.get("passes")
    if isinstance(passes, list) and passes:
        p0 = passes[0]
        runs = p0.get("runs") if isinstance(p0, dict) and p0 else None
        if isinstance(runs, list):
            counts = [r.get("count") if isinstance(r, dict) else None for r in runs]
            if counts and all(isinstance(c, int) and not isinstance(c, bool) for c in counts):
                return sum(counts)
        return width
    rows = doc.get("rows") or []
    if not rows:
        return width
    t = doc.get("technique")
    if not isinstance(t, dict):
        return width
    s = rows[len(rows) - 1] if t.get("start", "bottom") == "bottom" else rows[0]
    if not isinstance(s, str) or not ROW_RE.match(s):
        return width
    return sum(n for code, n in parse_runs(s) if code != ns)


def _whole(v) -> int | None:
    """`v` as an integer when it is a whole number, as JSON Schema and the Swift reader count one
    (190.0 is 190); None for anything else, `true` and "190" included."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    return int(v) if isinstance(v, float) and v.is_integer() else None


def _positive(v) -> bool:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    try:  # an integer too large for a float is no gauge either: the Swift reader cannot hold it
        return math.isfinite(v) and v > 0
    except OverflowError:
        return False


def gauge_findings(gauge, refuse) -> None:
    """The rules of §Gauge, for a chart and for a written piece that states one."""
    if not isinstance(gauge, dict):
        refuse("form.gauge", f"gauge is {type(gauge).__name__}, not an object")
    else:
        over = gauge.get("over")
        numbers = {"stitches": gauge.get("stitches"), "rows": gauge.get("rows")}
        if isinstance(over, dict):
            numbers["over.value"] = over.get("value")
        else:
            refuse("form.gauge", f"gauge.over is {type(over).__name__}, not an object", key="over")
        for key, v in numbers.items():
            if not _positive(v):
                refuse("form.gauge", f"gauge.{key} {v!r} is not a number above zero", key=key)
        if isinstance(over, dict) and over.get("unit") not in OVER_UNITS:
            refuse(
                "form.gauge",
                f"gauge.over.unit {over.get('unit')!r} is not one of {OVER_UNITS}",
                key="over.unit",
            )
        unit = gauge.get("unit")
        if unit is not None and unit not in GAUGE_UNITS:
            refuse("form.gauge", f"gauge.unit {unit!r} is not one of {GAUGE_UNITS}", key="unit")


def boundary_findings(gauge, refuse) -> None:
    boundary = gauge.get("boundary") if isinstance(gauge, dict) else None
    if boundary is not None:
        if not isinstance(boundary, dict):
            refuse("form.boundary", "gauge.boundary is not an object")
        else:
            if boundary.get("kind") not in BOUNDARY_KINDS:
                refuse(
                    "form.boundary",
                    f"gauge.boundary.kind {boundary.get('kind')!r} is not one of {BOUNDARY_KINDS}",
                )
            chain = boundary.get("chain")
            if isinstance(chain, bool) or not isinstance(chain, int) or chain < 0:
                refuse("form.boundary", f"gauge.boundary.chain {chain!r} is not an integer >= 0")
            if "color" in boundary and boundary["color"] not in CHAIN_COLORS:
                refuse(
                    "form.boundary",
                    f"gauge.boundary.color {boundary['color']!r} is not one of {CHAIN_COLORS}",
                )


def _form_findings(doc: dict, refuse) -> None:
    """Rules the JSON Schema states too. Nothing that ships runs the schema, so a rule that only
    lives there holds in tests alone (#263)."""
    for i, p in enumerate(doc.get("palette") or []):
        name = p.get("name") if isinstance(p, dict) else None
        if isinstance(p, dict) and (not isinstance(name, str) or not name):
            refuse("form.palette", f"palette[{i}].name {name!r} is not a name", index=i)
    gauge_findings(doc.get("gauge"), refuse)
    technique = doc.get("technique")
    if not isinstance(technique, dict):
        refuse("form.technique", f"technique is {type(technique).__name__}, not an object")
    else:
        typ = technique.get("type")
        if not isinstance(typ, str) or not typ:
            refuse("form.technique", f"technique.type {typ!r} is not a technique", key="type")
        for key, allowed in TECHNIQUE_ENUMS.items():
            # Read as a default, a bad value works the chart upside down or from the wrong side.
            if key in technique and technique[key] not in allowed:
                refuse(
                    "form.technique", f"technique.{key} {technique[key]!r} is not one of {allowed}", key=key
                )
        if "passes_per_row" in technique:
            n = technique["passes_per_row"]
            if not isinstance(n, int) or isinstance(n, bool) or n < 1:
                refuse(
                    "form.technique",
                    f"technique.passes_per_row {n!r} is not a whole number above zero",
                    key="passes_per_row",
                )
            elif not isinstance(doc.get("passes"), list):
                refuse(
                    "form.technique",
                    "technique.passes_per_row needs `passes`: a derived order works each row once",
                    key="passes_per_row",
                )
    passes = doc.get("passes")
    if passes is not None and not isinstance(passes, list):
        refuse("form.passes", f"passes is {type(passes).__name__}, not a list")
    foundation = doc.get("foundation")
    if foundation is not None and not isinstance(foundation, dict):
        refuse("form.foundation", f"foundation is {type(foundation).__name__}, not an object")
    elif foundation is not None:
        for key in ("chain", "first_stitch_in"):
            v = foundation.get(key)
            if v is None and key == "first_stitch_in":
                continue
            if (_whole(v) or 0) < 1:
                refuse("form.foundation", f"foundation.{key} {v!r} is not a whole number above zero", key=key)


def _advice(doc: dict, out: list[Finding]) -> None:
    """What is worth saying about a document that may still be opened."""
    folded: dict[str, str] = {}
    for p in doc.get("palette") or []:
        code = p.get("code") if isinstance(p, dict) else None
        if not isinstance(code, str):
            continue
        other = folded.setdefault(code.lower(), code)
        if other != code:
            message = f"palette codes {other} and {code} differ only by case; easy to misread at the hook"
            out.append(Finding("odd.palette", message, "warn", "likely", {"codes": [other, code]}))
    technique = doc.get("technique")
    typ = technique.get("type") if isinstance(technique, dict) else None
    if (
        isinstance(typ, str)
        and typ
        and typ not in ("rows", "rounds")
        and not isinstance(doc.get("passes"), list)
    ):
        message = f"technique {typ!r} has no working order: the chart can be looked at but not worked"
        out.append(Finding("work.order", message, "info"))


KNOWN_TECHNIQUES = ("rows", "rounds", "c2c", "tunisian")


def _likely(doc: dict) -> list[Finding]:
    """What is probably a slip in a chart nothing refuses (#266). Likely, so it is for a person to look at."""
    out: list[Finding] = []

    def warn(code: str, message: str, **where) -> None:
        out.append(Finding(code, message, "warn", "likely", where))

    ns = no_stitch_code(doc)
    colours = [p for p in doc["palette"] if p["code"] != ns]
    seen: dict[str, dict] = {}
    for p in colours:
        other = seen.setdefault(p["hex"].lower(), p)
        if other is not p:
            message = f"{other['name']} ({other['code']}) and {p['name']} ({p['code']}) are the same colour, {p['hex']}"
            warn("odd.colour-twice", message, codes=[other["code"], p["code"]])
    spans, used = [], set()
    for text in doc["rows"]:
        x, worked = 0, []
        for code, n in parse_runs(text):
            if n and code != ns:  # `0A` is a run of nothing
                used.add(code)
                worked += [x, x + n]
            x += n
        spans.append((worked[0], worked[-1]))
    for p in colours:
        if p["code"] not in used:
            warn("odd.colour-unused", f"no stitch uses {p['name']} ({p['code']})", codes=[p["code"]])
    # Worked on the diagonal, or round and round, a grid row does not hang from the one below it.
    in_rows = doc["technique"].get("type") in ("rows", "tunisian")
    for y in range(1, len(spans) if in_rows else 0):
        (lo, hi), (below_lo, below_hi) = spans[y - 1], spans[y]
        if hi <= below_lo or below_hi <= lo:
            message = f"grid rows {y - 1} and {y} share no column, so one hangs from nothing"
            warn("odd.row-apart", message, grid_row=y - 1)
    typ = doc["technique"].get("type")
    if typ not in KNOWN_TECHNIQUES and typ.lower() in KNOWN_TECHNIQUES:
        warn(
            "odd.technique",
            f"technique {typ!r} is read as unknown; {typ.lower()!r} is the known one",
            key="type",
        )
    return out


def _cells(row: str) -> list[str]:
    """The row's cells, as far as a chart may be wide."""
    return list(islice((c for c, n in parse_runs(row) for _ in range(n)), MAX_SIDE))


def _index(v) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def run_columns(runs: list[dict], direction: str | None, row: list[str], ns: str | None) -> list[int | None]:
    """The leftmost grid column of each run of a pass over `row`, its cells' codes.

    A run says where it is with `x0`. One that does not starts where the run before it ended, and
    the pass's first starts at the edge of the row's stitches its `direction` begins from. None
    where that needs a direction the pass does not state."""
    stitched = [x for x, c in enumerate(row) if c != ns]
    out: list[int | None] = []
    # The column the next run starts from: its right edge (exclusive) reading right to left.
    at: int | None = None
    if stitched and direction in ("rtl", "ltr"):
        at = stitched[-1] + 1 if direction == "rtl" else stitched[0]
    for r in runs:
        x0 = _index(r.get("x0"))
        if x0 is None and at is not None:
            x0 = at - r["count"] if direction == "rtl" else at
        out.append(x0)
        if x0 is not None and direction in ("rtl", "ltr"):
            at = x0 if direction == "rtl" else x0 + r["count"]
    return out


def _worked(doc: dict) -> list[list[int]] | None:
    """How many times the explicit passes work each cell, by grid row; None when a pass does not say
    which row it works or where in it."""
    rows = [_cells(s) for s in doc["rows"]]
    ns = no_stitch_code(doc)
    worked = [[0] * len(row) for row in rows]
    for p in doc["passes"]:
        gy = _index(p.get("grid_row"))
        if gy is None:
            return None
        for r, x0 in zip(p["runs"], run_columns(p["runs"], p.get("direction"), rows[gy], ns), strict=True):
            if x0 is None:
                return None
            for x in range(x0, x0 + r["count"]):
                worked[gy][x] += 1
    return worked


def passes_are_placed(doc: dict) -> bool:
    """Whether the explicit passes say enough to count how often each stitch is worked. Only for a
    document `chart_findings` does not refuse for anything but that count."""
    return _worked(doc) is not None


def _cover(doc: dict, refuse) -> None:
    """Every stitched cell is worked `passes_per_row` times, no more and no fewer (#265)."""
    worked = _worked(doc)
    if worked is None:
        return
    wanted = passes_per_row(doc)
    ns = no_stitch_code(doc)
    for y, row in enumerate(doc["rows"]):
        times = [n for n, c in zip(worked[y], _cells(row), strict=True) if c != ns]
        missed = sum(n < wanted for n in times)
        extra = sum(n > wanted for n in times)
        often = "once" if wanted == 1 else f"{wanted} times"
        said = [f"miss {missed} of its {len(times)} stitches"] if missed else []
        if extra:
            said.append(f"work {extra} of its {len(times)} stitches more than {often}")
        if said:
            refuse("work.cover", f"the passes over grid row {y} {' and '.join(said)}", grid_row=y)


def passes_per_row(doc: dict) -> int:
    """How many passes work each grid row: 1 unless the chart states another number, as Tunisian
    does with 2. Only a chart that lists its `passes` may state one."""
    technique = doc.get("technique")
    n = technique.get("passes_per_row", 1) if isinstance(technique, dict) else 1
    return n if isinstance(n, int) and not isinstance(n, bool) and n >= 1 else 1


_OWN_WORDS = ("author", "license", "dedication", "quote", "url", "craft", "language")
# What the Swift reader decodes before any rule runs. The parts with rules of their own (`gauge`,
# `technique`, `passes`, `foundation`, `chart.cell`) are refused by those, with their own codes.
CHART_SHAPE = {
    "schema": "whole",
    "pattern": {"id": "text", "title": "text", "version": "text", **dict.fromkeys(_OWN_WORDS, Maybe("text"))},
    "chart": {
        "id": "text",
        "width": "whole",
        "height": "whole",
        "variant": Maybe("text"),
        "gauge_key": Maybe("text"),
    },
    "generator": Maybe({"name": Maybe("text"), "version": Maybe("text")}),
    "palette": [
        {
            "code": "text",
            "name": "text",
            "hex": "text",
            "yarn": Maybe(Each("text")),
            "thread": Maybe({"system": "text", "number": "text"}),
            "use": Maybe("text"),
            "symbol": Maybe("text"),
            "stitch": Maybe("true or false"),
        }
    ],
    "rows": ["text"],
    "layers": Maybe(Each({"legend": Each("text"), "rows": ["text"]})),
    "instructions": Maybe([{"title": "text", "text": "text"}]),
    "written": Maybe(["text"]),
}
GAUGE_WORDS = dict.fromkeys(("stitch", "hook", "yarn_weight", "stitch_name"), Maybe("text"))


def _unreadable(doc) -> str | None:
    """Why this JSON is no chart document at all: nothing past the first wrong type means anything."""
    wrong = misfit(doc, CHART_SHAPE)
    for key, words in (("gauge", GAUGE_WORDS), ("foundation", {"note": Maybe("text")})):
        if wrong is None and isinstance(doc.get(key), dict):
            wrong = misfit(doc[key], words, key)
    return wrong


def validate_document(doc: dict) -> list[str]:
    """Why this document must not be written or opened, as sentences; empty when it may be."""
    return [f.message for f in chart_findings(doc) if f.severity == "refuse"]


def chart_findings(doc: dict) -> list[Finding]:
    """Every check on one chart document, as findings with the codes both readers share
    (docs/chart-format.md §Verification)."""
    out: list[Finding] = []

    def refuse(code: str, message: str, **where) -> None:
        out.append(Finding(code, message, where=where))

    unreadable = _unreadable(doc)
    if unreadable is not None:
        refuse("form.unreadable", unreadable)
        return out
    if doc.get("schema") not in SCHEMAS:
        refuse("form.schema", f"schema {doc.get('schema')!r} is not one of {SCHEMAS}")
    palette = doc.get("palette", [])
    if len(palette) > MAX_COLORS:
        refuse("form.limits", f"palette has {len(palette)} colours; a chart holds at most {MAX_COLORS}")
    codes = [p.get("code") if isinstance(p, dict) else None for p in palette]
    seen: set[str] = set()
    for i, p in enumerate(palette):
        if not isinstance(p, dict):
            refuse("form.palette", f"palette[{i}] is not an object", index=i)
            continue
        code = p.get("code", "")
        if not isinstance(code, str) or not CODE_RE.match(code):
            refuse("form.palette", f"palette[{i}].code {code!r} is not 1-3 letters", index=i)
        else:  # only a well-formed code can be a duplicate of another
            if code in seen:
                refuse("form.palette", f"palette[{i}].code {code!r} is a duplicate", index=i)
            seen.add(code)
        if not HEX_RE.match(str(p.get("hex", ""))):
            refuse("form.palette", f"palette[{i}].hex {p.get('hex')!r} is not #RRGGBB", index=i)
    marked = [p.get("code") for p in palette if isinstance(p, dict) and p.get("stitch") is False]
    ns = marked[0] if marked else None
    if len(marked) > 1:
        refuse(
            "form.no-stitch",
            f'palette marks {len(marked)} colours "stitch": false; at most one may be marked',
        )
    if ns is not None and doc.get("schema") != 3:
        # A schema-2 reader would count these cells as stitches: writers MUST NOT, readers refuse.
        refuse(
            "form.no-stitch",
            f'palette code {ns!r} is "stitch": false, which needs schema 3, not {doc.get("schema")!r}',
        )
    width = doc.get("chart", {}).get("width")
    height = doc.get("chart", {}).get("height")
    rows = doc.get("rows", [])
    if not all(1 <= n <= MAX_SIDE for n in (width, height)):
        refuse("form.size", f"chart is {width} x {height}; a side is 1 to {MAX_SIDE} long")
        return out
    if height != len(rows):
        refuse("form.rows", f"chart.height {height} does not match {len(rows)} rows")
    known = set(seen)
    for y, s in enumerate(rows):
        if not isinstance(s, str) or not ROW_RE.match(s):
            refuse("form.rows", f"row {y} {s!r} is not a run string", grid_row=y)
            continue
        total = 0
        for code, n in parse_runs(s):
            if code not in known:
                refuse("form.rows", f"row {y} uses unknown code {code!r}", grid_row=y)
            total += n
        if total != width:
            refuse("form.rows", f"row {y} sums to {total}, not chart.width {width}", grid_row=y)
        if ns is not None:
            cells_y = _cells(s)
            stitched = [x for x, c in enumerate(cells_y) if c != ns]
            if not stitched:
                refuse(
                    "work.row-empty",
                    f"row {y} has no stitches: every cell is the no-stitch colour {ns!r}",
                    grid_row=y,
                )
            elif stitched[-1] - stitched[0] + 1 != len(stitched):
                refuse(
                    "work.row-gap",
                    f"row {y} has a no-stitch cell between stitches (one stitched span per row)",
                    grid_row=y,
                )
    layers = doc.get("layers") or {}
    if not isinstance(layers, dict):
        refuse("form.layers", f"layers is {type(layers).__name__}, not an object")
        layers = {}
    for name, layer in layers.items():
        lrows = layer.get("rows", []) if isinstance(layer, dict) else None
        legend = (layer.get("legend") or {}) if isinstance(layer, dict) else None
        if not isinstance(lrows, list) or not isinstance(legend, dict):
            refuse("form.layers", f"layers.{name} is not a legend and rows", layer=name)
            continue
        if len(lrows) != len(rows):
            refuse("form.layers", f"layers.{name} has {len(lrows)} rows, chart has {len(rows)}", layer=name)
        for y, s in enumerate(lrows):
            if not isinstance(s, str) or not ROW_RE.match(s):
                refuse("form.layers", f"layers.{name} row {y} is not a run string", layer=name)
                continue
            if sum(n for _, n in parse_runs(s)) != width:
                refuse("form.layers", f"layers.{name} row {y} does not sum to chart.width", layer=name)
            for code, _ in parse_runs(s):
                if code not in legend:
                    refuse(
                        "form.layers",
                        f"layers.{name} row {y} uses code {code!r} missing from legend",
                        layer=name,
                    )
    passes = doc.get("passes")
    if isinstance(passes, list):
        cells = [_cells(s) for s in rows]
        for i, p in enumerate(passes):
            if not isinstance(p, dict):
                refuse("work.passes", f"passes[{i}] is not an object", index=i)
                continue
            runs = p.get("runs")
            if not isinstance(runs, list):
                refuse("work.passes", f"passes[{i}].runs is not a list", index=i)
                continue
            if not runs:
                refuse("work.passes", f"passes[{i}].runs is empty", index=i)
                continue
            gy = _index(p.get("grid_row"))
            # A run with an `x0` reports this itself, below.
            stated = any(isinstance(r, dict) and r.get("x0") is not None for r in runs)
            outside = gy is not None and not 0 <= gy < len(rows)
            if outside and not stated:
                refuse("work.passes", f"passes[{i}].grid_row {gy} is outside the chart's rows", index=i)
            workable = []
            for j, r in enumerate(runs):
                if not isinstance(r, dict):
                    refuse("work.passes", f"passes[{i}].runs[{j}] is not an object", index=i)
                    continue
                if not isinstance(r.get("code"), str) or r["code"] not in known:
                    refuse(
                        "work.passes", f"passes[{i}].runs[{j}] uses unknown code {r.get('code')!r}", index=i
                    )
                    continue
                if ns is not None and r.get("code") == ns:
                    refuse(
                        "work.passes",
                        f"passes[{i}].runs[{j}] is the no-stitch colour; passes list stitched runs only",
                        index=i,
                    )
                    continue
                count = r.get("count")
                if not isinstance(count, int) or isinstance(count, bool) or count < 1:
                    refuse(
                        "work.passes",
                        f"passes[{i}].runs[{j}].count {count!r} is not a positive integer",
                        index=i,
                    )
                    continue
                if isinstance(width, int) and count > width:  # on no row, wherever the pass is
                    refuse("work.passes", f"passes[{i}].runs[{j}] is longer than the chart is wide", index=i)
                    continue
                workable.append((j, r))
            if gy is None or (outside and not stated):
                continue
            row = [] if outside else cells[gy]
            # With a malformed run in the pass, what follows it has no position: only what states one.
            whole = len(workable) == len(runs)
            columns = run_columns([r for _, r in workable], p.get("direction") if whole else None, row, ns)
            for (j, r), x0 in zip(workable, columns, strict=True):
                if x0 is None:
                    continue
                # Bound against the row as parsed, not chart.width: a short row with an in-width
                # pass must report "outside the grid" rather than IndexError on the cell check.
                if x0 < 0 or x0 + r["count"] > len(row):
                    refuse("work.passes", f"passes[{i}].runs[{j}] lies outside the grid", index=i)
                    break  # what follows may be placed from here
                if any(c != r["code"] for c in row[x0 : x0 + r["count"]]):
                    refuse(
                        "work.passes",
                        f"passes[{i}].runs[{j}] does not match the cells at grid_row {gy}, x0 {x0}",
                        index=i,
                    )
    boundary_findings(doc.get("gauge"), refuse)
    foundation = doc.get("foundation")
    # The chain is counted in stitches, so the rule holds only where a cell is one (#265).
    if isinstance(foundation, dict) and isinstance(width, int) and cell_kind(doc) == "stitch":
        chain = _whole(foundation.get("chain"))
        into = foundation.get("first_stitch_in")
        into = 1 if into is None else _whole(into)
        if chain is not None and into is not None:  # a value that is no whole number: form.foundation
            first = _pass_1_stitches(doc, width, ns)
            needed = first + into - 1
            if chain < needed:  # row 1 could not be worked: refuse, never warn (#50)
                refuse(
                    "work.foundation",
                    f"foundation.chain {chain} is shorter than the {needed} chains row 1 needs "
                    f"({first} stitches in row 1 + first_stitch_in {into} - 1)",
                )
    chart = doc.get("chart")
    cell = chart.get("cell") if isinstance(chart, dict) else None
    if isinstance(chart, dict) and "cell" in chart:
        if not isinstance(cell, dict):
            refuse("form.cell-kind", f"chart.cell is {type(cell).__name__}, not an object")
        elif cell.get("kind") not in CELL_KINDS:
            refuse("form.cell-kind", f"chart.cell.kind {cell.get('kind')!r} is not one of {CELL_KINDS}")
    kind = cell_kind(doc)
    if kind != "stitch" and kind in CELL_KINDS:  # an unknown kind is refused above, once
        st = doc.get("stats")
        if isinstance(st, dict):
            for key in ("stitches", "yards_est", "skeins_364yd"):
                if key in st:
                    refuse(
                        "form.stats", f"stats.{key} counts stitches, but chart.cell.kind is {kind!r}", key=key
                    )
    written = doc.get("written")
    if written is not None:
        n_passes = len(passes) if isinstance(passes, list) else len(rows)
        if not isinstance(written, list) or not all(isinstance(w, str) for w in written):
            refuse("form.written", "written is not a list of strings")
        elif len(written) != n_passes:
            refuse("form.written", f"written has {len(written)} entries, the chart has {n_passes} passes")
    expected = chart_id(
        codes,
        rows,
        doc.get("technique") or {},
        passes if isinstance(passes, list) else None,
        cell,
        ns,
    )
    actual = doc.get("chart", {}).get("id")
    if actual != expected:
        refuse("form.id", f"chart.id {actual!r} does not match content ({expected})")
    _form_findings(doc, refuse)
    # Only over a document nothing above refused: counting stitches in a broken grid proves nothing.
    if not out and isinstance(passes, list):
        _cover(doc, refuse)
    if not out:
        out += _likely(doc)
    _advice(doc, out)
    return out
