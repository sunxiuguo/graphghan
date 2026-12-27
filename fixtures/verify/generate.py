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
    "passes-one-missing": (passes(lambda listed: listed[:-1]), "work.cover"),
    "passes-empty": (passes(lambda listed: []), "work.cover"),
    "passes-part-of-a-row": (passes(part_of_a_row), "work.cover"),
    "passes-a-row-twice": (passes(lambda listed: listed + [listed[0]]), "work.cover"),
    "passes-a-pass-with-no-runs": (
        passes(lambda listed: listed + [{"label": "Finish off", "runs": []}]),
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
    "written-without-totals": (lambda doc: rewrite(doc, lambda k, text: text[: text.rindex("[")]), []),
    "stats-stitches": (setter("stats", "stitches", 1), ["self.stats"]),
    "stats-counts": (setter("stats", "counts", {"A": 20, "B": 4}), ["self.stats"]),
    "stats-size": (setter("stats", "size_in", [54, 46]), ["self.stats"]),
    "stats-colour-changes": (setter("stats", "color_changes_per_row", "max", 9), ["self.stats"]),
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


def dump(obj) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def main(out_dir: Path) -> None:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, doc in charts().items():
        (out_dir / f"{name}.chart.json").write_text(dump(doc), encoding="utf-8")
    expected = {
        "charts": {name: code for name, (_, code) in BROKEN.items()},
        "opens": {name: codes for name, (_, codes) in {**OPENS, **SHAPED_OPENS}.items()},
        "refused": REFUSED,
    }
    (out_dir / "expected.json").write_text(dump(expected), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
    print(f"wrote fixtures to {HERE}")
