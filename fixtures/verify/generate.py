"""Generate the verification fixtures into this directory (docs/chart-format.md §Verification).

    uv run python fixtures/verify/generate.py

Each `<name>.chart.json` is a conformance chart changed one way, with `chart.id` recomputed so nothing
else is wrong. `expected.json` names the code every reader refuses it with, or for one that opens the
codes of everything said about it, and the codes of the charts already in `../chart-format/refused/`.
The expected codes are written by hand, not taken from graphghan.verify.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

from graphghan.chartdoc import chart_id, no_stitch_code, sequence
from graphghan.rowsdoc import rows_id

HERE = Path(__file__).resolve().parent
CHARTS = HERE.parent / "chart-format"
BASE = CHARTS / "minimal-rows.chart.json"
# The one with `written` rows and `stats` to contradict: 3, 5, 7, 6 and 3 stitches, 22 A and 2 B.
SHAPED = CHARTS / "shaped-basic.chart.json"


def setter(*path_and_value):
    *path, key, value = path_and_value

    def change(doc):
        for step in path:
            doc = doc[step]
        doc[key] = value

    return change


def worked_out(doc) -> list[dict]:
    """The chart's own working order, written out as explicit `passes`."""
    return copy.deepcopy(sequence(doc))


def passes(change):
    """The working order written out, then changed: `change` gets the list and returns the new one."""

    def apply(doc):
        doc["passes"] = change(worked_out(doc))

    return apply


def without(*keys, of=lambda p: p["runs"]):
    """The passes with these keys left out of every run, or of whatever `of` picks."""

    def change(listed):
        for p in listed:
            for holder in of(p):
                for key in keys:
                    holder.pop(key)
        return listed

    return passes(change)


def second_half_unplaced(listed):
    """Row 3 worked in two halves. The second starts mid-row and does not say so, which puts its
    first run at the row's edge, over the wrong colour."""
    first, second = copy.deepcopy(listed[2]), listed[2]  # right to left: 2A 10B 2A
    first["runs"], second["runs"] = first["runs"][:1], [{"code": "B", "count": 10}, second["runs"][2]]
    return listed[:2] + [first, second] + listed[3:]


def far_away(listed):
    """`x0` as low as a 64-bit number goes. The run after it is placed from there."""
    first, *rest = listed[2]["runs"]  # right to left
    listed[2]["runs"] = [
        {**first, "x0": -(2**63)},
        {"code": rest[0]["code"], "count": rest[0]["count"]},
        *rest[1:],
    ]
    return listed


def wrong_colour_unplaced(listed):
    listed[0]["runs"] = [{"code": "B", "count": 14}]  # row 1 is all A
    return listed


def part_of_a_row(listed):
    listed[0]["runs"] = [{"code": "A", "count": 2, "x0": 12}]
    return listed


# name -> (the change, the code)
BROKEN = {
    "gauge-zero-stitches": (setter("gauge", "stitches", 0), "form.gauge"),
    "gauge-negative-rows": (setter("gauge", "rows", -16), "form.gauge"),
    "gauge-stitches-a-string": (setter("gauge", "stitches", "14"), "form.gauge"),
    "gauge-over-zero": (setter("gauge", "over", "value", 0), "form.gauge"),
    "gauge-over-unit": (setter("gauge", "over", "unit", "mm"), "form.gauge"),
    "gauge-over-missing": (lambda doc: doc["gauge"].pop("over"), "form.gauge"),
    "gauge-over-unit-a-number": (setter("gauge", "over", "unit", 4), "form.gauge"),
    "gauge-unit-a-number": (setter("gauge", "unit", 4), "form.gauge"),
    "gauge-unit-empty": (setter("gauge", "unit", ""), "form.gauge"),
    "technique-start": (setter("technique", "start", "Bottom"), "form.technique"),
    "technique-first-side": (setter("technique", "first_side", "XX"), "form.technique"),
    "technique-rs-direction": (setter("technique", "rs_direction", "up"), "form.technique"),
    "technique-without-type": (lambda doc: doc["technique"].pop("type"), "form.technique"),
    "passes-not-a-list": (setter("passes", {"0": "x"}), "form.passes"),
    # Valid to the schema, which cannot count rows. The run leaves out `x0`, so nothing else looks.
    "passes-grid-row-outside": (
        setter("passes", [{"label": "Row 1", "grid_row": 99, "runs": [{"code": "A", "count": 14}]}]),
        "work.passes",
    ),
    "foundation-chain-a-string": (setter("foundation", {"chain": "15"}), "form.foundation"),
    "foundation-first-stitch-a-string": (
        setter("foundation", {"chain": 15, "first_stitch_in": "2"}),
        "form.foundation",
    ),
    "palette-name-empty": (setter("palette", 1, "name", ""), "form.palette"),
    "schema-unknown": (setter("schema", 99), "form.schema"),
    "size-too-wide": (setter("chart", "width", 2**62), "form.size"),
    "foundation-into-far-away": (
        setter("foundation", {"chain": 15, "first_stitch_in": 2**63 - 1}),
        "work.foundation",
    ),
    # What row 1 needs is more than a 64-bit number holds.
    "foundation-past-the-largest-number": (
        setter("foundation", {"chain": 2**63 - 1, "first_stitch_in": 2**63 - 1}),
        "work.foundation",
    ),
    "pattern-without-a-version": (lambda doc: doc["pattern"].pop("version"), "form.unreadable"),
    "passes-one-missing": (passes(lambda listed: listed[:-1]), "work.cover"),
    "passes-empty": (passes(lambda listed: []), "work.cover"),
    "passes-part-of-a-row": (passes(part_of_a_row), "work.cover"),
    "passes-a-row-twice": (passes(lambda listed: listed + [listed[0]]), "work.cover"),
    "passes-a-pass-with-no-runs": (
        passes(lambda listed: listed + [{"label": "Finish off", "runs": []}]),
        "work.passes",
    ),
    "passes-x0-far-away": (passes(far_away), "work.passes"),
    # On no row, wherever the pass is. The count is one a reader must not add to.
    "passes-run-too-long": (
        passes(lambda listed: [{"label": "Row 1", "runs": [{"code": "A", "count": 2**62}]}] + listed[1:]),
        "work.passes",
    ),
    "passes-wrong-colour-unplaced": (passes(wrong_colour_unplaced), "work.passes"),
    "passes-second-half-unplaced": (passes(second_half_unplaced), "work.passes"),
    "passes-per-row-zero": (
        lambda doc: (setter("passes", worked_out(doc))(doc), setter("technique", "passes_per_row", 0)(doc)),
        "form.technique",
    ),
    # Valid to the schema: only the chart as a whole says there is nothing to count.
    "passes-per-row-without-passes": (setter("technique", "passes_per_row", 2), "form.technique"),
}


def tile_foundation(doc):
    """A corner-to-corner blanket starts `ch 6` whatever its width: a cell is no stitch."""
    doc["chart"]["cell"] = {"kind": "tile"}
    doc["gauge"]["unit"] = "tiles"
    doc["foundation"] = {"chain": 6, "first_stitch_in": 4}


# name -> (the change, the codes of what the report says about it; none of them refuses)
OPENS = {
    "foundation-on-a-tile-chart": (tile_foundation, []),
    "rows-with-leading-zeros": (
        lambda doc: doc.update(rows=["0" * 12 + r for r in doc["rows"]]),
        [],
    ),
    "passes-without-x0": (without("x0"), []),
    "passes-without-grid-row": (without("grid_row", of=lambda p: [p]), []),
    "passes-without-direction": (
        lambda doc: (
            without("x0")(doc),
            [p.pop("direction") for p in doc["passes"]],
        ),
        [],
    ),
}


def rewrite(doc, change) -> None:
    doc["written"] = [change(k, text) for k, text in enumerate(doc["written"], start=1)]


# The same, from the shaped chart.
SHAPED_OPENS = {
    "written-blank": (setter("written", 2, "  "), ["self.text"]),
    # The middle row keeps its number. Rows 2 and 4 also swap their totals, 6 for 5.
    "written-reversed": (
        lambda doc: doc["written"].reverse(),
        ["self.row-number"] * 4 + ["self.count"] * 2,
    ),
    "written-total": (setter("written", 1, "R 2: ch 1, turn, 1 inc, 1 sc, 1 inc [9]"), ["self.count"]),
    "written-total-with-the-chain": (
        lambda doc: (
            setter("written", 1, "R 2: ch 1, turn, 1 inc, 1 sc, 1 inc [6]")(doc),
            setter("gauge", "boundary", {"kind": "turn", "chain": 1, "counts_as_stitch": True})(doc),
        ),
        [],
    ),
    "written-total-without-the-chain": (
        setter("written", 1, "R 2: ch 1, turn, 1 inc, 1 sc, 1 inc [6]"),
        ["self.count"],
    ),
    "written-from-row-58": (
        lambda doc: rewrite(doc, lambda k, text: text.replace(f"R {k}:", f"R {57 + k}:")),
        [],
    ),
    "written-from-row-58-in-ranges": (
        lambda doc: rewrite(
            doc, lambda k, text: f"{['R 58', *['R 59 - R 61'] * 3, 'R 62'][k - 1]}:{text.partition(':')[2]}"
        ),
        [],
    ),
    "written-without-totals": (lambda doc: rewrite(doc, lambda k, text: text[: text.rindex("[")]), []),
    "stats-stitches": (setter("stats", "stitches", 1), ["self.stats"]),
    "stats-counts": (setter("stats", "counts", {"A": 20, "B": 4}), ["self.stats"]),
    "stats-size": (setter("stats", "size_in", [54, 46]), ["self.stats"]),
    "stats-size-of-three": (lambda doc: doc["stats"]["size_in"].append("wide"), ["self.stats"]),
    # `false` is no count, though Python takes it for 0.
    "stats-colour-changes-false": (
        lambda doc: (
            setter("stats", "color_changes_per_row", "per_row", [0, 2, 2, 0, 0])(doc),
            setter("stats", "color_changes_per_row", "per_row", 0, False)(doc),
        ),
        ["self.stats"],
    ),
    # The gauge gives no size a number can hold, so the stated one is compared with nothing.
    "stats-size-without-a-gauge-that-gives-one": (
        lambda doc: (
            setter("gauge", "stitches", 1e-300)(doc),
            setter("gauge", "rows", 1e-300)(doc),
            setter("gauge", "over", "value", 1e300)(doc),
        ),
        [],
    ),
    "stats-colour-changes": (setter("stats", "color_changes_per_row", "max", 9), ["self.stats"]),
}

PIECES = CHARTS / "pieces-basic"
STRIP = PIECES / "pieces" / "strip.rows.json"


def texts(*lines):
    def change(doc):
        for entry, text in zip(doc["rows"], lines, strict=True):
            entry["text"] = text

    return change


# A written-rows document, from the strip: row 1, rows 2 to 4 and row 5, 6 stitches each.
ROWS = {
    "rows-text-blank": (texts("ch 7, 6 sc [6]", "", "ch 1, turn, 6 sc [6]"), ["self.text"]),
    "rows-row-number": (
        texts("R 1: ch 7, 6 sc [6]", "R 2 - R 4: ch 1, turn, 6 sc [6]", "R 6: ch 1, turn, 6 sc [6]"),
        ["self.row-number"],
    ),
    "rows-total": (texts("ch 7, 6 sc [6]", "ch 1, turn, 6 sc [8]", "ch 1, turn, 6 sc [6]"), ["self.count"]),
    "rows-too-many": (
        lambda doc: (texts("6 sc", "6 sc", "6 sc")(doc), setter("rows", 2, "to", 2**63 - 1)(doc)),
        ["form.entries"],
    ),
    # 1.0 is 1 to JSON, and to the id.
    "rows-whole-number-float": (
        lambda doc: (setter("rows", 0, "from", 1.0)(doc), setter("rows", 0, "count", 6.0)(doc)),
        [],
    ),
    "rows-from-row-58": (texts("R 58: 6 sc", "R 59 - R 61: 6 sc", "R 62: 6 sc"), []),
    "rows-schema": (setter("schema", 99), ["form.schema"]),
    "rows-gauge": (setter("gauge", {"stitches": 14, "rows": 16, "over": {"value": 4, "unit": "in"}}), []),
    "rows-gauge-zero": (
        setter("gauge", {"stitches": 0, "rows": 16, "over": {"value": 4, "unit": "in"}}),
        ["form.gauge"],
    ),
}


def another_chart(doc):
    """The entry and its piece agree on an id the chart file does not have."""
    doc["charts"][0]["id"] = doc["pieces"][0]["chart"] = "sha256:" + "0" * 64


def joined(a, b, **more):
    """The first step joins `a` to `b`, each `(piece, edge, from, to)`; the second still says nothing."""

    def side(piece, edge, start, end):
        return [{"piece": piece, "edge": edge, "from": start, "to": end}]

    return setter("assembly", 0, "joins", [{"a": side(*a), "b": side(*b), "match": "stitch", **more}])


def nothing_joined(doc):
    for step in doc["assembly"]:
        step["joins"] = []


# A manifest over the files of `../chart-format/pieces-basic/`.
MANIFESTS = {
    "joins-row-for-row": (joined(("strip", "left", 1, 5), ("panel", "left", 1, 5)), []),
    "joins-too-few-rows": (joined(("strip", "left", 1, 4), ("panel", "left", 1, 5)), ["join.count"]),
    "joins-a-row-too-far": (joined(("strip", "left", 1, 5), ("panel", "face", 2, 6)), ["join.place"]),
    "joins-a-stitch-too-far": (joined(("fin", "first", 1, 2), ("panel", "last", 3, 4)), ["join.place"]),
    "joins-another-piece": (joined(("strip", "left", 1, 5), ("panels", "left", 1, 5)), ["join.place"]),
    "joins-another-copy": (
        lambda doc: (
            joined(("fin", "first", 1, 2), ("panel", "first", 1, 2))(doc),
            setter("assembly", 0, "joins", 0, "a", 0, "copy", 3)(doc),
        ),
        ["join.place"],
    ),
    "joins-an-unknown-edge": (joined(("strip", "side", 1, 5), ("panel", "left", 1, 5)), ["join.place"]),
    "joins-backwards": (joined(("strip", "left", 5, 1), ("panel", "left", 1, 5)), ["join.place"]),
    "joins-an-edge-a-number": (joined(("strip", 1, 1, 5), ("panel", "left", 1, 5)), ["form.unreadable"]),
    "joins-nothing": (nothing_joined, ["join.apart"]),
    "joins-no-steps": (lambda doc: doc.pop("assembly"), ["join.none"]),
    "manifest-stitches": (setter("charts", 0, "stitches", 2400), ["self.stats"]),
    "manifest-size": (setter("charts", 0, "size", "width", 20.0), ["self.stats"]),
    "manifest-another-chart": (another_chart, ["form.id"]),
    "manifest-another-strip": (setter("pieces", 1, "rows_id", "sha256:" + "0" * 64), ["form.id"]),
    "manifest-missing-file": (setter("pieces", 1, "rows", "pieces/gone.rows.json"), ["form.file"]),
    "manifest-schema": (setter("schema", 99), ["form.schema"]),
    "manifest-id": (setter("id", "Pieces Basic"), ["form.manifest"]),
    "manifest-no-default": (setter("charts", 0, "default", False), ["form.manifest"]),
    "manifest-piece-id": (setter("pieces", 1, "id", "The Strip"), ["form.pieces"]),
    "manifest-copies": (setter("pieces", 1, "make", 2**62), ["form.pieces"]),
    "manifest-piece-without-a-title": (lambda doc: doc["pieces"][1].pop("title"), ["form.unreadable"]),
    "manifest-no-pieces": (setter("pieces", []), ["form.pieces"]),
}

REFUSED_ROWS = {"rows-gap": "form.entries", "rows-open-not-last": "form.entries"}
REFUSED_MANIFESTS = {
    "piece-names-missing-chart": "form.pieces",
    "chart-no-piece-names": "form.pieces",
    "default-not-first-chart-piece": "form.pieces",
}

REFUSED = {
    "foundation-too-short": "work.foundation",
    "gap-in-row": "work.row-gap",
    "row-without-stitches": "work.row-empty",
    "two-no-stitch-codes": "form.no-stitch",
    "written-wrong-length": "form.written",
}


def changed(base: Path, changes: dict) -> dict[str, dict]:
    original = json.loads(base.read_text(encoding="utf-8"))
    out = {}
    for name, (change, _) in changes.items():
        doc = copy.deepcopy(original)
        change(doc)
        listed = doc.get("passes") if isinstance(doc.get("passes"), list) else None
        codes = [p["code"] for p in doc["palette"]]
        doc["chart"]["id"] = chart_id(
            codes, doc["rows"], doc["technique"], listed, doc["chart"].get("cell"), no_stitch_code(doc)
        )
        out[name] = doc
    return out


def charts() -> dict[str, dict]:
    return changed(BASE, {**BROKEN, **OPENS}) | changed(SHAPED, SHAPED_OPENS)


def edited(base: Path, changes: dict) -> dict[str, dict]:
    original = json.loads(base.read_text(encoding="utf-8"))
    out = {}
    for name, (change, _) in changes.items():
        out[name] = copy.deepcopy(original)
        change(out[name])
    return out


def rows_documents() -> dict[str, dict]:
    out = edited(STRIP, ROWS)
    for doc in out.values():
        doc["id"] = rows_id(doc["rows"])
    return out


def dump(obj) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def main(out_dir: Path) -> None:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, doc in charts().items():
        (out_dir / f"{name}.chart.json").write_text(dump(doc), encoding="utf-8")
    for name, doc in rows_documents().items():
        (out_dir / f"{name}.rows.json").write_text(dump(doc), encoding="utf-8")
    for name, doc in edited(PIECES / "pattern.json", MANIFESTS).items():
        (out_dir / f"{name}.pattern.json").write_text(dump(doc), encoding="utf-8")
    expected = {
        "charts": {name: code for name, (_, code) in BROKEN.items()},
        "opens": {name: codes for name, (_, codes) in {**OPENS, **SHAPED_OPENS}.items()},
        "rows": {name: codes for name, (_, codes) in ROWS.items()},
        "manifests": {name: codes for name, (_, codes) in MANIFESTS.items()},
        "refused": REFUSED,
        "refused_rows": REFUSED_ROWS,
        "refused_manifests": REFUSED_MANIFESTS,
    }
    (out_dir / "expected.json").write_text(dump(expected), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
    print(f"wrote fixtures to {HERE}")
