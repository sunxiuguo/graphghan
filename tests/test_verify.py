import copy
import json
import runpy
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from graphghan import chartdoc
from graphghan.findings import Finding
from graphghan.verify import CHART_CODES, verify_chart

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "fixtures" / "verify"
CHARTS = ROOT / "fixtures" / "chart-format"
SCHEMA = json.loads((ROOT / "schema" / "chart.schema.json").read_text(encoding="utf-8"))
EXPECTED = json.loads((FIX / "expected.json").read_text(encoding="utf-8"))
GOOD = sorted(CHARTS.glob("*.chart.json")) + sorted((ROOT / "patterns").glob("*/dist/**/chart.json"))


# Rules about the chart as a whole, which a JSON Schema has no way to count.
SCHEMA_CANNOT_SAY = {
    "passes-grid-row-outside",
    "passes-per-row-without-passes",
    "passes-one-missing",
    "passes-empty",
    "passes-part-of-a-row",
    "passes-a-row-twice",
    "passes-wrong-colour-unplaced",
    "passes-second-half-unplaced",
}


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def minimal():
    return read(CHARTS / "minimal-rows.chart.json")


def refusals(doc):
    return {f.code for f in verify_chart(doc).findings if f.severity == "refuse"}


def test_fixtures_are_fresh(tmp_path):
    runpy.run_path(str(FIX / "generate.py"), run_name="verify_generate")["main"](tmp_path)
    generated = {p.name: p.read_bytes() for p in tmp_path.glob("*.json")}
    assert generated == {p.name: p.read_bytes() for p in FIX.glob("*.json")}


@pytest.mark.parametrize("name", sorted(EXPECTED["charts"]))
def test_broken_chart_is_refused_without_the_schema(name):
    doc = read(FIX / f"{name}.chart.json")
    # The rule is the schema's own, but for the few it cannot express.
    assert Draft202012Validator(SCHEMA).is_valid(doc) == (name in SCHEMA_CANNOT_SAY)
    assert refusals(doc) == {EXPECTED["charts"][name]}
    if name != "passes-empty":  # which says so for every row
        assert len(chartdoc.validate_document(doc)) == 1


@pytest.mark.parametrize("name", sorted(EXPECTED["opens"]))
def test_documents_that_open(name):
    doc = read(FIX / f"{name}.chart.json")
    assert Draft202012Validator(SCHEMA).is_valid(doc)
    report = verify_chart(doc)
    assert not report.refused
    assert [f.code for f in report.findings] == EXPECTED["opens"][name]


@pytest.mark.parametrize(
    "doc",
    [[], "x", None, {}, {"chart": []}, {**minimal(), "rows": "2A"}, {**minimal(), "palette": {}}],
    ids=["list", "string", "null", "empty", "chart-a-list", "rows-a-string", "palette-an-object"],
)
def test_json_that_is_no_chart_is_unreadable(doc):
    assert refusals(doc) == {"form.unreadable"}


def test_a_palette_holds_255_colours():
    letters = [a + b for a in "ABCDEFGHIJKLMNOP" for b in "ABCDEFGHIJKLMNOP"]
    for n, codes in ((255, set()), (256, {"form.limits"})):
        doc = minimal()
        doc["palette"] = [{"code": c, "name": c, "hex": "#000000"} for c in letters[:n]]
        doc["rows"] = ["14AA"] * doc["chart"]["height"]
        doc["chart"]["id"] = chartdoc.chart_id(letters[:n], doc["rows"], doc["technique"])
        assert refusals(doc) == codes
        assert Draft202012Validator(SCHEMA).is_valid(doc) == (not codes)


def test_an_empty_grid_is_refused():
    doc = minimal()
    doc["rows"], doc["chart"]["height"] = [], 0
    doc["chart"]["id"] = chartdoc.chart_id(["A", "B"], [], doc["technique"])
    assert refusals(doc) == {"form.size"}


def test_passes_per_row_is_a_json_integer():
    """`2.0` hashes differently from `2` in Python and not in Swift, so neither accepts it."""
    for value in (2.0, True, "2", None):
        doc = minimal()
        doc["passes"] = chartdoc.sequence(doc)
        doc["technique"]["passes_per_row"] = value
        doc["chart"]["id"] = chartdoc.chart_id(["A", "B"], doc["rows"], doc["technique"], doc["passes"])
        assert refusals(doc) == {"form.technique"}


@pytest.mark.parametrize("name", sorted(EXPECTED["refused"]))
def test_refused_charts_have_codes(name):
    """The first finding: a second no-stitch colour also leaves gaps in the rows it takes over."""
    report = verify_chart(read(CHARTS / "refused" / f"{name}.chart.json"))
    assert report.findings[0].code == EXPECTED["refused"][name]


def test_every_refused_chart_is_expected():
    assert {p.name[: -len(".chart.json")] for p in (CHARTS / "refused").glob("*.chart.json")} == set(
        EXPECTED["refused"]
    )


@pytest.mark.parametrize("path", GOOD, ids=lambda p: str(p.relative_to(ROOT)))
def test_good_charts_are_not_refused(path):
    report = verify_chart(read(path))
    assert not report.refused, report.findings


def test_a_gauge_that_is_not_a_number_is_refused():
    """Python's parser accepts the NaN and Infinity tokens, and the schema lets NaN through."""
    for token in ("NaN", "Infinity", "1" + "0" * 400, "-1" + "0" * 400):
        doc = minimal()
        doc["gauge"]["stitches"] = json.loads(token)
        assert refusals(doc) == {"form.gauge"}


def test_only_a_proved_finding_may_refuse():
    with pytest.raises(ValueError):
        Finding("odd.shape", "a wide row", "refuse", "likely")


def test_every_code_a_check_uses_is_listed():
    modules = ("chartdoc.py", "agreement.py")
    source = "\n".join((ROOT / "src" / "graphghan" / m).read_text(encoding="utf-8") for m in modules)
    prefixes = ("form.", "work.", "odd.", "self.")
    used = {w for w in source.replace('"', "\n").split("\n") if w.startswith(prefixes) and " " not in w}
    assert used == set(CHART_CODES)
    doc = (ROOT / "docs" / "chart-format.md").read_text(encoding="utf-8")
    assert [c for c in CHART_CODES if f"`{c}`" not in doc] == []


def test_enums_match_the_schema():
    props = SCHEMA["properties"]
    gauge = props["gauge"]["properties"]
    assert list(chartdoc.GAUGE_UNITS) == gauge["unit"]["enum"]
    assert list(chartdoc.OVER_UNITS) == gauge["over"]["properties"]["unit"]["enum"]
    for key, allowed in chartdoc.TECHNIQUE_ENUMS.items():
        assert list(allowed) == props["technique"]["properties"][key]["enum"]


def test_whole_number_floats_are_whole_numbers():
    """190.0 is an integer to JSON Schema and to Swift, so it is one here."""
    doc = minimal()  # 14 wide
    doc["foundation"] = {"chain": 15.0, "first_stitch_in": 2.0}
    assert refusals(doc) == set()
    doc["foundation"] = {"chain": 14.0, "first_stitch_in": 2.0}
    assert refusals(doc) == {"work.foundation"}
    doc["foundation"] = {"chain": True}
    assert refusals(doc) == {"form.foundation"}


def test_a_likely_mistake_warns_and_does_not_refuse():
    doc = minimal()
    doc["palette"][1]["code"] = "a"
    doc["rows"] = [r.replace("B", "a") for r in doc["rows"]]
    doc["chart"]["id"] = chartdoc.chart_id(["A", "a"], doc["rows"], doc["technique"])
    report = verify_chart(doc)
    assert [(f.code, f.severity, f.certainty) for f in report.findings] == [("odd.palette", "warn", "likely")]
    assert not report.refused and chartdoc.validate_document(doc) == []


def test_a_chart_with_no_working_order_says_so():
    report = verify_chart(read(CHARTS / "unknown-technique.chart.json"))
    assert [(f.code, f.severity) for f in report.findings] == [("work.order", "info")]
    assert verify_chart(read(CHARTS / "explicit-passes.chart.json")).findings == ()


def unchecked(doc):
    return {n.code for n in verify_chart(doc).not_checked}


def test_what_was_compared_is_not_listed_as_unchecked():
    assert not unchecked(read(CHARTS / "shaped-basic.chart.json")) & {"self.count", "self.stats"}
    assert "self.count" in unchecked(read(FIX / "written-without-totals.chart.json"))
    refused = read(CHARTS / "shaped-basic.chart.json")
    refused["chart"]["id"] = "sha256:0"
    assert {"self.count", "self.stats"} <= unchecked(refused)


def test_the_report_says_what_was_not_checked():
    codes = {n.code for n in verify_chart(minimal()).not_checked}
    assert codes == {"src.compare", "out.gauge", "odd.shape"}
    shaped = {n.code for n in verify_chart(read(CHARTS / "shaped-basic.chart.json")).not_checked}
    assert "self.written" in shaped


@pytest.mark.parametrize(
    ("path", "unchecked"),
    [
        (CHARTS / "explicit-passes.chart.json", False),
        (CHARTS / "tunisian-passes.chart.json", False),
        (FIX / "passes-without-x0.chart.json", False),
        (FIX / "passes-without-grid-row.chart.json", True),
        (FIX / "passes-without-direction.chart.json", True),
        (FIX / "passes-not-a-list.chart.json", True),
        (FIX / "passes-grid-row-outside.chart.json", True),
        (FIX / "passes-one-missing.chart.json", False),
    ],
    ids=lambda v: v.name.split(".")[0] if isinstance(v, Path) else str(v),
)
def test_a_pass_that_cannot_be_placed_is_not_guessed_at(path, unchecked):
    codes = {n.code for n in verify_chart(read(path)).not_checked}
    assert ("work.cover" in codes) == unchecked


def test_cover_says_which_row_and_what_is_wrong():
    doc = read(FIX / "passes-part-of-a-row.chart.json")
    (finding,) = verify_chart(doc).findings
    assert finding.where == {"grid_row": 11}
    assert "12 of its 14" in finding.message
    doc = read(CHARTS / "tunisian-passes.chart.json")
    del doc["passes"][1]
    codes = [p["code"] for p in doc["palette"]]
    doc["chart"]["id"] = chartdoc.chart_id(codes, doc["rows"], doc["technique"], doc["passes"])
    (finding,) = verify_chart(doc).findings
    assert (finding.code, finding.where) == ("work.cover", {"grid_row": 1})


def test_a_shaped_row_starts_at_its_stitches_not_at_the_grids_edge():
    doc = read(CHARTS / "shaped-basic.chart.json")
    doc["passes"] = chartdoc.sequence(doc)
    for p in doc["passes"]:
        for r in p["runs"]:
            del r["x0"]
    codes = [p["code"] for p in doc["palette"]]
    ns = chartdoc.no_stitch_code(doc)
    doc["chart"]["id"] = chartdoc.chart_id(codes, doc["rows"], doc["technique"], doc["passes"], None, ns)
    assert refusals(doc) == set()


def test_the_report_is_json():
    doc = copy.deepcopy(minimal())
    doc["gauge"]["stitches"] = 0
    d = json.loads(json.dumps(verify_chart(doc).to_dict()))
    assert d["subject"] == {"kind": "chart", "id": doc["chart"]["id"]}
    assert d["findings"] == [
        {
            "code": "form.gauge",
            "severity": "refuse",
            "certainty": "proved",
            "where": {"key": "stitches"},
            "message": "gauge.stitches 0 is not a number above zero",
        }
    ]
    assert d["checked"] and d["not_checked"]
