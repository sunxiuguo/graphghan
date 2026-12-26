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
    # The rule is the schema's own, but for the one it cannot express.
    assert Draft202012Validator(SCHEMA).is_valid(doc) == (name == "passes-grid-row-outside")
    assert refusals(doc) == {EXPECTED["charts"][name]}
    assert len(chartdoc.validate_document(doc)) == 1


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
    source = (ROOT / "src" / "graphghan" / "chartdoc.py").read_text(encoding="utf-8")
    prefixes = ("form.", "work.", "odd.")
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


def test_the_report_says_what_was_not_checked():
    codes = {n.code for n in verify_chart(minimal()).not_checked}
    assert codes == {"src.compare", "out.gauge", "odd.shape"}
    shaped = {n.code for n in verify_chart(read(CHARTS / "shaped-basic.chart.json")).not_checked}
    assert {"self.written", "self.stats"} <= shaped
    explicit = {n.code for n in verify_chart(read(CHARTS / "explicit-passes.chart.json")).not_checked}
    assert "work.cover" in explicit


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
