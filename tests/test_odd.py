"""Likely mistakes in a chart nothing refuses (#266, spec 2026-12-26 §9.2)."""

import copy
import json
from pathlib import Path

import pytest

from graphghan import chartdoc
from graphghan.rowsdoc import rows_id
from graphghan.verify import verify_chart, verify_pattern

ROOT = Path(__file__).resolve().parents[1]
CHARTS = ROOT / "fixtures" / "chart-format"


def chart(name="minimal-rows", **changes):
    """A good chart with parts replaced, and its id worked out again."""
    doc = json.loads((CHARTS / f"{name}.chart.json").read_text(encoding="utf-8")) | changes
    codes = [p["code"] for p in doc["palette"]]
    doc["chart"]["height"] = len(doc["rows"])
    ns = chartdoc.no_stitch_code(doc)
    doc["chart"]["id"] = chartdoc.chart_id(codes, doc["rows"], doc["technique"], None, None, ns)
    return doc


def odd(doc):
    findings = verify_chart(doc).findings
    assert all((f.severity, f.certainty) == ("warn", "likely") for f in findings if f.code.startswith("odd."))
    return [f.code for f in findings if f.code.startswith("odd.")]


BASE = chart()["palette"]


def test_two_colours_with_one_hex():
    twin = {**BASE[1], "hex": "#AABBCC"}
    doc = chart(palette=[{**BASE[0], "hex": "#aabbcc"}, twin])
    assert odd(doc) == ["odd.colour-twice"]
    assert all(p["name"] in verify_chart(doc).findings[0].message for p in doc["palette"])


def test_a_colour_no_stitch_uses():
    extra = {"code": "Z", "name": "Rust", "hex": "#a0522d"}
    assert odd(chart(palette=[*BASE, extra])) == ["odd.colour-unused"]


def test_a_run_of_none_is_no_stitch():
    extra = {"code": "Z", "name": "Rust", "hex": "#a0522d"}
    rows = ["0Z14A", *chart()["rows"][1:]]
    assert odd(chart(palette=[*BASE, extra], rows=rows)) == ["odd.colour-unused"]
    assert odd(shaped("4A3N0A", "4N3B")) == ["odd.row-apart"]


def test_the_ground_of_a_shaped_piece_is_no_colour():
    doc = chart("shaped-basic")
    ground = next(p for p in doc["palette"] if p.get("stitch") is False)
    ground["hex"] = doc["palette"][0]["hex"]
    assert odd(chart("shaped-basic", palette=doc["palette"])) == []


def shaped(*rows):
    return chart("shaped-basic", rows=list(rows), written=None, stats=None, foundation=None)


def test_a_row_that_hangs_from_nothing():
    doc = shaped("4A3B", "4N3B", "4A3N", "4A3B")
    assert odd(doc) == ["odd.row-apart"]
    assert verify_chart(doc).findings[0].where == {"grid_row": 1}
    on_the_diagonal = shaped("4N3B", "4A3N")
    there_and_back = shaped("4N3B", "4A3N")
    there_and_back["technique"] = {"type": "tunisian"}
    assert odd(chart("shaped-basic", **there_and_back)) == ["odd.row-apart"]
    on_the_diagonal["technique"] = {"type": "c2c"}
    assert odd(chart("shaped-basic", **on_the_diagonal)) == []
    assert odd(shaped("3N3B1N", "4A3N")) == []  # one column is enough
    assert odd(shaped("4A3B")) == []


@pytest.mark.parametrize(
    ("typ", "codes"),
    [
        ("Rows", ["odd.technique"]),
        ("C2C", ["odd.technique"]),
        ("filet", []),
        ("tunisian", []),
        ("rounds", []),
    ],
)
def test_a_technique_in_other_letters(typ, codes):
    assert odd(chart(technique={"type": typ})) == codes


def test_a_refused_chart_gets_no_warnings_on_top():
    doc = chart(palette=[*BASE, {"code": "Z", "name": "Rust", "hex": "#a0522d"}])
    doc["chart"]["id"] = "sha256:0"
    assert [f.code for f in verify_chart(doc).findings] == ["form.id"]


def test_the_pieces_of_a_pattern_share_a_key():
    folder = CHARTS / "pieces-basic"
    manifest = json.loads((folder / "pattern.json").read_text(encoding="utf-8"))
    path = manifest["charts"][0]["path"]
    documents = {path: json.loads((folder / path).read_text(encoding="utf-8"))}
    extra = {"code": "Z", "name": "Rust", "hex": "#a0522d"}

    def with_key(doc, rows=None, as_ground=False):
        doc = copy.deepcopy(doc)
        if as_ground:
            doc["palette"] = [p for p in doc["palette"] if p.get("stitch") is not False]
            rows = [r.replace("N", "Z") for r in doc["rows"]]
        doc["palette"].append(extra | ({"stitch": False} if as_ground else {}))
        doc["rows"] = rows or doc["rows"]
        doc.pop("written", None), doc.pop("stats", None)
        ns = chartdoc.no_stitch_code(doc)
        codes = [p["code"] for p in doc["palette"]]
        doc["chart"]["id"] = chartdoc.chart_id(codes, doc["rows"], doc["technique"], None, None, ns)
        return doc

    def unused(second_rows=None, **key):
        one, two = with_key(documents[path]), with_key(documents[path], second_rows, **key)
        entry = manifest["charts"][0]
        charts = [
            entry | {"id": one["chart"]["id"]},
            entry | {"id": two["chart"]["id"], "path": "b.json", "default": False},
        ]
        pieces = [{"id": k, "title": k, "chart": c["id"]} for k, c in zip("ab", charts, strict=True)]
        report = verify_pattern(manifest | {"charts": charts, "pieces": pieces}, {path: one, "b.json": two})
        return [f.code for f in report.every_finding() if f.code == "odd.colour-unused"]

    strip = {"id": "c", "title": "c", "rows": "c.rows.json"}

    def beside_a_strip(**entry):
        doc = json.loads((folder / "pieces" / "strip.rows.json").read_text(encoding="utf-8"))
        doc["palette"] = [extra]
        doc["rows"][0] |= {"code": None, **entry}
        for e in doc["rows"][1:]:
            e.pop("code", None)
        doc["id"] = rows_id(doc["rows"])
        one = with_key(documents[path])
        entry = manifest["charts"][0] | {"id": one["chart"]["id"]}
        pieces = [{"id": "a", "title": "a", "chart": one["chart"]["id"]}, strip | {"rows_id": doc["id"]}]
        report = verify_pattern(
            manifest | {"charts": [entry], "pieces": pieces}, {path: one, "c.rows.json": doc}
        )
        assert not report.refused
        return [f.code for f in report.every_finding() if f.code == "odd.colour-unused"]

    assert beside_a_strip() == ["odd.colour-unused"]
    assert beside_a_strip(code="Z") == []
    assert beside_a_strip(text="With rust, ch 7, 6 sc [6]") == []
    assert beside_a_strip(text="Trust the count, ch 7, 6 sc [6]") == ["odd.colour-unused"]

    rows = documents[path]["rows"]
    assert len(unused([*rows[:-1], "2N3B2N"])) == 2  # neither piece uses rust
    assert unused([*rows[:-1], "2N3Z2N"]) == []  # the second does
    assert len(unused(as_ground=True)) == 1  # what nobody works is no use of it
    assert len(unused([*rows[:-1], "0Z2N3B2N"])) == 2
