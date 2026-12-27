"""How the pieces go together (#271). `fixtures/verify/joins.json` is the contract with the Swift reader:
`JoinsTests` runs the same cases."""

import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from graphghan import joins, manifestdoc, verify
from graphghan.joins import Body, check, side_length
from graphghan.rowsdoc import rows_findings
from graphghan.verify import verify_pattern

ROOT = Path(__file__).resolve().parents[1]
PIECES = ROOT / "fixtures" / "chart-format" / "pieces-basic"
CASES = json.loads((ROOT / "fixtures" / "verify" / "joins.json").read_text(encoding="utf-8"))["cases"]

SEVERITY = {
    "join.place": ("refuse", "proved"),
    "join.count": ("ask", "proved"),
    "join.length": ("warn", "likely"),
    "join.apart": ("warn", "likely"),
    "join.none": ("info", "proved"),
}


def schema(name):
    return json.loads((ROOT / "schema" / f"{name}.schema.json").read_text(encoding="utf-8"))


def body(piece):
    title, make, gauge = piece["title"], piece.get("make", 1), piece["gauge"]
    size, unit = None, "cm"
    if gauge is not None:
        stitches, rows, value, unit = gauge
        size, unit = joins.gauge_size(
            {"stitches": stitches, "rows": rows, "over": {"value": value, "unit": unit}}
        )
    if piece.get("not_rows"):
        return Body(title, make, why=joins.NOT_ROWS)
    if "spans" in piece:
        spans = tuple((lo, hi) for n, lo, hi in piece["spans"] for _ in range(n))
        return Body(title, make, spans=spans, stitch=size, unit=unit)
    return Body(title, make, entries=tuple(map(tuple, piece["entries"])), stitch=size, unit=unit)


def bodies(case):
    return {p["id"]: body(p) for p in case["pieces"]}


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_the_shared_cases(case):
    made = bodies(case)
    findings, notes = check(case["assembly"], made)
    assert [f.code for f in findings] == case["findings"]
    assert [n.code for n in notes] == case["not_checked"]
    if "where" in case:
        assert [findings[0].where["step"], findings[0].where["join"]] == case["where"]
    if "pages" in case:
        assert case["pages"] in notes[0].message
    if "loose" in case:
        assert all(title in findings[-1].message for title in case["loose"])
    if "says" in case:
        assert case["says"] in findings[0].message
    if "lengths" in case:
        join = case["assembly"][0]["joins"][0]
        assert [side_length(join[k], made) for k in ("a", "b")] == pytest.approx(case["lengths"], abs=1e-3)
    assert all((f.severity, f.certainty) == SEVERITY[f.code] for f in findings)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_the_shared_cases_follow_the_schema(case):
    steps = schema("manifest")["properties"]["assembly"] | {"$defs": schema("manifest")["$defs"]}
    assert Draft202012Validator(steps).is_valid(case["assembly"])
    assert joins.step_findings(case["assembly"], [{"make": 1, **p} for p in case["pieces"]]) == []


def test_a_slope_is_longer_than_its_rows():
    spans = tuple((20 - i, 30) for i in range(20))
    piece = {"p": Body("Panel", spans=spans, stitch=(0.5, 0.5))}
    assert side_length([{"piece": "p", "edge": "left"}], piece) == pytest.approx(0.5 + 19 * 0.70711, abs=1e-3)
    assert side_length([{"piece": "p", "edge": "right"}], piece) == pytest.approx(10)


def test_the_strips_gauge_schema_is_the_charts():
    assert schema("rows")["properties"]["gauge"] == schema("chart")["properties"]["gauge"]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def pattern():
    documents = {
        str(p.relative_to(PIECES)): read(p)
        for d in ("charts", "pieces")
        for p in PIECES.glob(f"{d}/**/*.json")
    }
    return read(PIECES / "pattern.json"), documents


GAUGE = {"stitches": 14, "rows": 16, "over": {"value": 4, "unit": "in"}}


def test_a_rows_document_with_a_gauge_keeps_its_id():
    doc = read(PIECES / "pieces" / "strip.rows.json") | {"gauge": GAUGE}
    assert rows_findings(doc) == [] and Draft202012Validator(schema("rows")).is_valid(doc)
    doc["gauge"] = None
    assert rows_findings(doc) == []


@pytest.mark.parametrize(
    ("gauge", "code"),
    [
        (GAUGE | {"rows": 0}, "form.gauge"),
        ({"stitches": 14, "rows": 16}, "form.gauge"),
        ("14 by 16", "form.gauge"),
        (GAUGE | {"unit": "loops"}, "form.gauge"),
        (GAUGE | {"hook": 5}, "form.unreadable"),
    ],
)
def test_a_bad_gauge_on_a_strip_is_refused(gauge, code):
    doc = read(PIECES / "pieces" / "strip.rows.json") | {"gauge": gauge}
    assert [f.code for f in rows_findings(doc)] == [code]
    assert not Draft202012Validator(schema("rows")).is_valid(doc)


def stretch(**more):
    return {"piece": "strip", "edge": "left", **more}


GOOD = {"a": [stretch()], "b": [{"piece": "panel", "edge": "left"}], "match": "stitch"}
# What is wrong with each, and whether the schema can say so.
MALFORMED = {
    "an empty side": (GOOD | {"a": []}, True),
    "an unknown match": (GOOD | {"match": "rows"}, True),
    "an unknown fit": (GOOD | {"fit": "loose"}, True),
    "an unknown edge": (GOOD | {"a": [stretch(edge="top")]}, True),
    "a stitch on a side edge": (GOOD | {"a": [stretch(from_stitch=1)]}, True),
    "row 0": (GOOD | {"a": [stretch(**{"from": 0})]}, True),
    "backwards": (GOOD | {"a": [stretch(**{"from": 4, "to": 2})]}, False),
    "another piece": (GOOD | {"a": [stretch(piece="belt")]}, False),
    "copy 0": (GOOD | {"a": [stretch(copy=0)]}, True),
    "copy 2 of 1": (GOOD | {"a": [stretch(copy=2)]}, False),
}


@pytest.mark.parametrize("name", MALFORMED)
def test_a_join_that_means_nothing_is_refused(name):
    join, schema_says = MALFORMED[name]
    manifest, documents = pattern()
    manifest["assembly"][0]["joins"] = [GOOD, join]
    report = verify_pattern(manifest, documents)
    assert [(f.code, f.where) for f in report.findings] == [("join.place", {"step": 0, "join": 1})]
    assert report.refused and manifestdoc.validate_manifest(manifest)
    assert Draft202012Validator(schema("manifest")).is_valid(manifest) != schema_says


@pytest.mark.parametrize(
    "bad", ["x", [3], [{}], [{"a": []}], [GOOD | {"a": [{"piece": "strip"}]}], [GOOD | {"hardware": "yes"}]]
)
def test_joins_of_the_wrong_type_are_unreadable(bad):
    manifest, documents = pattern()
    manifest["assembly"][0]["joins"] = bad
    assert [f.code for f in verify_pattern(manifest, documents).findings] == ["form.unreadable"]


def test_a_pattern_of_one_chart_can_still_be_wrong_about_its_joins():
    manifest, documents = pattern()
    manifest |= {"schema": 1, "pieces": None}
    manifest["assembly"][0]["joins"] = [GOOD]
    assert [f.code for f in verify_pattern(manifest, documents).findings] == ["join.place"]


def test_a_missing_file_is_said_once_and_no_join_is_blamed():
    manifest, documents = pattern()
    manifest["assembly"][0]["joins"] = [GOOD]
    del documents["pieces/strip.rows.json"]
    report = verify_pattern(manifest, documents)
    assert [f.code for f in report.findings] == ["form.file"]
    assert any("couldn't be read" in n.message for n in report.not_checked if n.code == "join.count")


def upside_down(doc):
    from graphghan.chartdoc import chart_id, no_stitch_code

    doc["technique"]["start"] = "top"
    codes = [p["code"] for p in doc["palette"]]
    doc["chart"]["id"] = chart_id(codes, doc["rows"], doc["technique"], None, None, no_stitch_code(doc))
    return doc


def test_row_1_is_the_first_row_worked():
    chart = read(PIECES / "charts" / "final-sc" / "chart.json")
    chart["rows"][0] = "3N1A3N"
    piece = {"title": "Panel", "make": 1}
    from_bottom, from_top = (
        joins.chart_body(piece, chart),
        joins.chart_body(piece, upside_down(copy.deepcopy(chart))),
    )
    assert (from_bottom.stitches(1), from_bottom.stitches(5)) == (3, 1)
    assert (from_top.stitches(1), from_top.stitches(5)) == (1, 3)


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (lambda d: d["technique"].update(type="rounds"), joins.NOT_ROWS),
        (lambda d: d["technique"].update(type="c2c"), joins.NOT_ROWS),
        (lambda d: d["technique"].update(type="tunisian"), joins.NO_ORDER),
        (lambda d: d["technique"].pop("start"), None),
        (lambda d: d["chart"].update(cell={"kind": "tile"}), joins.NOT_ROWS),
    ],
)
def test_only_rows_of_stitches_are_measured(change, why):
    chart = read(PIECES / "charts" / "final-sc" / "chart.json")
    change(chart)
    assert joins.chart_body({"title": "Panel", "make": 1}, chart).why == why


def test_a_gauge_that_counts_something_else_gives_no_length():
    chart = read(PIECES / "charts" / "final-sc" / "chart.json")
    chart["gauge"]["unit"] = "repeats"
    assert joins.chart_body({"title": "Panel", "make": 1}, chart).stitch is None
    strip = read(PIECES / "pieces" / "strip.rows.json")
    assert (
        joins.written_body({"title": "Strip", "make": 1}, strip | {"gauge": GAUGE | {"unit": "tiles"}}).stitch
        is None
    )
    assert joins.written_body({"title": "Strip", "make": 1}, strip | {"gauge": GAUGE}).stitch is not None


@pytest.mark.parametrize("label", ["Rnd 1", "Round 1:", "rnds 2-4"])
def test_a_written_piece_in_rounds_has_no_sides(label):
    strip = read(PIECES / "pieces" / "strip.rows.json")
    strip["rows"][1]["label"] = label
    assert joins.written_body({"title": "Strip", "make": 1}, strip).why == joins.NOT_ROWS
    strip["rows"][1] |= {"label": "R 2", "text": f"{label}: 6 sc"}
    assert joins.written_body({"title": "Strip", "make": 1}, strip).why == joins.NOT_ROWS
    strip["rows"][1] |= {"label": "Roundel row 1", "text": "6 sc"}
    assert joins.written_body({"title": "Strip", "make": 1}, strip).why is None


def with_passes(order):
    """The panel with its working order written out, one pass to each grid row in this order."""
    from graphghan.chartdoc import sequence

    chart = read(PIECES / "charts" / "final-sc" / "chart.json")
    chart["rows"][0] = "3N1A3N"
    by_row = {p["grid_row"]: p for p in sequence(chart)}
    del chart["technique"]["start"]
    chart["passes"] = [by_row[y] for y in order]
    return joins.chart_body({"title": "Panel", "make": 1}, chart)


def test_the_passes_say_which_row_is_the_first():
    """`start` only matters to a chart that leaves its order to be worked out."""
    down, up = with_passes([0, 1, 2, 3, 4]), with_passes([4, 3, 2, 1, 0])
    assert (down.stitches(1), down.stitches(5)) == (1, 3)
    assert (up.stitches(1), up.stitches(5)) == (3, 1)
    assert with_passes([4, 4, 3, 3, 2, 2, 1, 1, 0, 0]) == up  # Tunisian: there and back
    assert with_passes([2, 1, 0, 3, 4]).why == joins.NO_ORDER  # from the middle out
    assert with_passes([4, 3, 4, 3, 2, 2, 1, 1, 0, 0]).why == joins.NO_ORDER  # back to a row already worked


def test_a_manifest_without_pieces_measures_its_chart():
    manifest, documents = pattern()
    manifest |= {"schema": 1, "pieces": None}
    side = {"piece": "chart", "edge": "left", "from": 1, "to": 9}
    manifest["assembly"] = [{"title": "Fold it", "joins": [{"a": [side], "b": [side | {"edge": "right"}]}]}]
    (finding,) = verify_pattern(manifest, documents).findings
    assert finding.code == "join.place" and "5 rows" in finding.message


def test_one_grid_at_two_gauges_is_measured_at_the_default():
    """A chart's id leaves its gauge out, so a pattern can list one id twice."""
    manifest, documents = pattern()
    (chart,) = manifest["charts"]
    gauge = documents[chart["path"]]["gauge"]
    documents["charts/other/chart.json"] = documents[chart["path"]] | {
        "gauge": gauge | {"rows": gauge["rows"] * 4}
    }
    other = chart | {"path": "charts/other/chart.json", "default": False}
    manifest |= {"schema": 1, "pieces": None}
    bodies = []
    for charts in ([chart, other], [other, chart]):
        reports = [(c["path"], verify.verify_chart(documents[c["path"]])) for c in charts]
        bodies.append(verify._bodies(manifest | {"charts": charts}, documents, reports)["chart"])
    assert (
        bodies[0]
        == bodies[1]
        == joins.chart_body({"title": manifest["title"], "make": 1}, documents[chart["path"]])
    )


def test_another_files_rows_are_not_blamed():
    manifest, documents = pattern()
    join = {"a": [stretch(**{"to": 5})], "b": [{"piece": "panel", "edge": "left"}]}
    manifest["assembly"][0]["joins"] = [join]
    documents["pieces/strip.rows.json"] = documents["pieces/fin.rows.json"]
    assert [f.code for f in verify_pattern(manifest, documents).findings] == ["form.id"]


def test_a_refused_manifest_still_says_nobody_looked_at_the_seams():
    manifest, documents = pattern()
    manifest["id"] = "Not A Slug"
    assert "join.seams" in {n.code for n in verify_pattern(manifest, documents).not_checked}


def test_a_number_no_reader_can_hold_is_unreadable():
    manifest, documents = pattern()
    manifest["assembly"][0]["joins"] = [GOOD | {"a": [stretch(**{"to": 1e300})]}]
    assert [f.code for f in verify_pattern(manifest, documents).findings] == ["form.unreadable"]


def test_pages_nobody_checks_do_no_harm():
    manifest, documents = pattern()
    manifest["assembly"] = [{"title": "Sew", "pages": [-5, 2**63 - 1, 3.0]}]
    assert any("-5, 3 and" in n.message for n in verify_pattern(manifest, documents).not_checked)
