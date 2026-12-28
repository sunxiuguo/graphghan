import copy
import json
import runpy
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from graphghan import chartdoc
from graphghan.findings import Finding
from graphghan.verify import CHART_CODES, PATTERN_CODES, ROWS_CODES, verify_chart, verify_pattern, verify_rows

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
    "passes-run-too-long",
    "foundation-into-far-away",
    "foundation-past-the-largest-number",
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
    by_hand = {"evidence.json", "joins.json"}
    assert generated == {p.name: p.read_bytes() for p in FIX.glob("*.json") if p.name not in by_hand}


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
    # A warning on a good chart is looked at before it lands (spec 2026-12-26 §11).
    assert [f for f in report.findings if f.severity == "warn"] == []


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
    modules = ("chartdoc.py", "agreement.py", "arithmetic.py", "rowsdoc.py", "manifestdoc.py", "joins.py")
    source = "\n".join((ROOT / "src" / "graphghan" / m).read_text(encoding="utf-8") for m in modules)
    prefixes = ("form.", "work.", "odd.", "self.", "join.")
    used = {w for w in source.replace('"', "\n").split("\n") if w.startswith(prefixes) and " " not in w}
    used -= {"join.seams", "join.fit"}  # only ever said to be unchecked
    # `form.file` belongs to the pattern as a whole, so `verify.py` gives it.
    assert used | {"form.file"} == set(CHART_CODES) | set(ROWS_CODES) | set(PATTERN_CODES)
    doc = (ROOT / "docs" / "chart-format.md").read_text(encoding="utf-8")
    assert [c for c in used | {"form.file"} if f"`{c}`" not in doc] == []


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


def load_pattern(directory):
    """A pattern's manifest and every document beside it, keyed the way the manifest names them."""
    documents = {
        str(p.relative_to(directory)): read(p)
        for d in ("charts", "pieces")
        for p in directory.glob(f"{d}/**/*.json")
    }
    return read(directory / "pattern.json"), documents


def codes_of(report):
    return [f.code for f in report.every_finding()]


@pytest.mark.parametrize("name", sorted(EXPECTED["rows"]))
def test_rows_documents(name):
    report = verify_rows(read(FIX / f"{name}.rows.json"))
    assert [f.code for f in report.findings] == EXPECTED["rows"][name]


@pytest.mark.parametrize("name", sorted(EXPECTED["manifests"]))
def test_manifests(name):
    _, documents = load_pattern(CHARTS / "pieces-basic")
    report = verify_pattern(read(FIX / f"{name}.pattern.json"), documents)
    assert codes_of(report) == EXPECTED["manifests"][name]
    refused = {c for c in EXPECTED["manifests"][name] if c.startswith("form.") or c == "join.place"}
    assert report.refused == bool(refused)


@pytest.mark.parametrize(("suffix", "key"), [("rows", "refused_rows"), ("pattern", "refused_manifests")])
def test_refused_rows_and_manifests_have_codes(suffix, key):
    names = {p.name[: -len(f".{suffix}.json")] for p in (CHARTS / "refused").glob(f"*.{suffix}.json")}
    assert names == set(EXPECTED[key])
    for name in names:
        doc = read(CHARTS / "refused" / f"{name}.{suffix}.json")
        report = verify_rows(doc) if suffix == "rows" else verify_pattern(doc, {})
        assert report.findings[0].code == EXPECTED[key][name], name


@pytest.mark.parametrize("name", ["pieces-basic", "phone-pieced"])
def test_a_good_pattern_has_a_quiet_report(name):
    report = verify_pattern(*load_pattern(CHARTS / name))
    assert codes_of(report) == []
    assert "join.seams" in {n.code for n in report.not_checked}


def test_a_pattern_of_one_piece_has_no_seams():
    from graphghan.manifest import manifest, published_docs

    published = published_docs(ROOT / "patterns" / "craigh-na-dun")
    report = verify_pattern(manifest(published, ""), dict(published))
    assert codes_of(report) == [] and len(report.documents) == 2
    assert "join.seams" not in {n.code for n in report.not_checked}


def test_a_missing_document_is_named():
    manifest, documents = load_pattern(CHARTS / "pieces-basic")
    del documents["pieces/strip.rows.json"]
    (finding,) = verify_pattern(manifest, documents).findings
    assert (finding.code, finding.where["path"]) == ("form.file", "pieces/strip.rows.json")


def test_a_broken_document_is_reported_where_it_is():
    manifest, documents = load_pattern(CHARTS / "pieces-basic")
    documents["pieces/strip.rows.json"]["rows"][0]["text"] = 7
    report = verify_pattern(manifest, documents)
    assert report.findings == () and report.refused
    assert {path: [f.code for f in r.findings] for path, r in report.documents if r.findings} == {
        "pieces/strip.rows.json": ["form.unreadable"]
    }


@pytest.mark.parametrize(
    "bad", [[], None, {"charts": 3}, {"charts": [3]}, {"pieces": {}}, {"pieces": [None]}, {"assembly": "x"}]
)
def test_json_that_is_no_manifest_is_unreadable(bad):
    manifest, documents = load_pattern(CHARTS / "pieces-basic")
    report = verify_pattern(manifest | bad if isinstance(bad, dict) else bad, documents)
    assert [f.code for f in report.findings] == ["form.unreadable"]


@pytest.mark.parametrize("bad", [[], None, {"rows": 3}, {"rows": [None]}, {"rows": [{"from": "1"}]}])
def test_json_that_is_no_rows_document_is_unreadable(bad):
    doc = read(CHARTS / "pieces-basic" / "pieces" / "strip.rows.json")
    report = verify_rows(doc | bad if isinstance(bad, dict) else bad)
    assert [f.code for f in report.findings] == ["form.unreadable"]


NEEDED = [
    (verify_chart, "charts/final-sc/chart.json", ("pattern",)),
    (verify_chart, "charts/final-sc/chart.json", ("pattern", "version")),
    (verify_chart, "charts/final-sc/chart.json", ("palette", 0, "name")),
    (verify_rows, "pieces/strip.rows.json", ("piece",)),
    (verify_rows, "pieces/strip.rows.json", ("rows", 0, "label")),
    (verify_pattern, "pattern.json", ("title",)),
    (verify_pattern, "pattern.json", ("pieces", 0, "title")),
    (verify_pattern, "pattern.json", ("charts", 0, "preview")),
    (verify_pattern, "pattern.json", ("charts", 0, "yards_est")),
]


@pytest.mark.parametrize(
    ("verify", "path", "at"), NEEDED, ids=lambda v: ".".join(map(str, v)) if isinstance(v, tuple) else None
)
def test_what_the_phone_cannot_open_is_refused_here(verify, path, at):
    """A key the Swift reader decodes, left out. It opens nothing then, so no report here is clean."""
    _, documents = load_pattern(CHARTS / "pieces-basic")
    doc = read(CHARTS / "pieces-basic" / path)
    holder = doc
    for key in at[:-1]:
        holder = holder[key]
    del holder[at[-1]]
    report = verify(doc, documents) if verify is verify_pattern else verify(doc)
    assert [f.code for f in report.findings] == ["form.unreadable"]
    assert at[-1] in report.findings[0].message


@pytest.mark.parametrize(
    "path", ["charts/./chart.json", "/chart.json", "../chart.json", "pattern.json/chart.json"]
)
def test_a_path_outside_the_pattern_is_refused(path):
    manifest, documents = load_pattern(CHARTS / "pieces-basic")
    documents[path] = documents[manifest["charts"][0]["path"]]
    manifest["charts"][0]["path"] = path
    assert [f.code for f in verify_pattern(manifest, documents).findings] == ["form.manifest"]


def test_a_null_reads_as_absent():
    manifest, documents = load_pattern(CHARTS / "pieces-basic")
    manifest["pieces"][0]["rows"] = manifest["pieces"][1]["chart"] = None
    documents["pieces/strap.rows.json"]["rows"][1]["to"] = None
    documents["pieces/strip.rows.json"]["rows"][0]["repeat"] = None
    assert codes_of(verify_pattern(manifest, documents)) == []
    manifest = read(CHARTS / "pieces-basic" / "pattern.json") | {"schema": 1, "pieces": None}
    assert not verify_pattern(manifest, documents).refused


def test_a_file_that_asks_for_too_much_is_refused():
    doc = minimal()
    doc["rows"][0] = "9" * 5000 + "A"
    assert "form.rows" in refusals(doc)
    doc = minimal()
    doc["chart"]["width"] = 999_999_999
    doc["rows"] = ["999999999A"] * doc["chart"]["height"]
    doc["chart"]["id"] = chartdoc.chart_id(["A", "B"], doc["rows"], doc["technique"])
    assert refusals(doc) == {"form.size"}


def test_a_pattern_report_is_json():
    d = json.loads(json.dumps(verify_pattern(*load_pattern(CHARTS / "pieces-basic")).to_dict()))
    assert d["subject"] == {"kind": "pattern", "id": "pieces-basic"}
    assert [(x["path"], x["subject"]["kind"]) for x in d["documents"]] == [
        ("charts/final-sc/chart.json", "chart"),
        ("pieces/strip.rows.json", "rows"),
        ("pieces/fin.rows.json", "rows"),
        ("pieces/strap.rows.json", "rows"),
    ]
    assert d["findings"] == [] and d["checked"] and d["not_checked"]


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


def places(doc, at=()):
    yield at
    inside = doc.items() if isinstance(doc, dict) else enumerate(doc) if isinstance(doc, list) else ()
    for key, value in inside:
        yield from places(value, (*at, key))


ODD_VALUES = [None, [], {}, "", "x", 0, -1, 1.5, True, [1], {"a": 1}, "[9]", 10**400]


@pytest.mark.parametrize(
    ("verify", "path"),
    [
        (verify_chart, CHARTS / "shaped-basic.chart.json"),
        (verify_chart, CHARTS / "tunisian-passes.chart.json"),
        (verify_chart, CHARTS / "layers-stitch.chart.json"),
        (verify_rows, CHARTS / "pieces-basic" / "pieces" / "strip.rows.json"),
        (verify_pattern, CHARTS / "pieces-basic" / "pattern.json"),
    ],
    ids=lambda v: v.name if isinstance(v, Path) else None,
)
def test_no_wrong_value_anywhere_crashes_a_report(verify, path):
    """A model writes these files: whatever it puts in a field, the answer is a report."""
    more = [load_pattern(path.parent)[1]] if verify is verify_pattern else []
    original = read(path)
    for at in list(places(original))[1:]:
        for value in ODD_VALUES:
            doc = copy.deepcopy(original)
            holder = doc
            for key in at[:-1]:
                holder = holder[key]
            holder[at[-1]] = value
            json.dumps(verify(doc, *more).to_dict())


@pytest.mark.parametrize(
    "record,says",
    [
        (None, "document alone"),
        ({"grid": True, "check": "none", "rows_total": 0}, "no written rows"),
        ({"grid": False, "check": "none", "rows_total": 9}, "written rows alone"),
        (
            {"grid": True, "check": "finished", "rows_checked": 0, "rows_total": 9, "problem": "x"},
            "imported: x",
        ),
        ({"grid": True, "check": "stopped", "rows_checked": 4, "rows_total": 9}, "only up to row 4."),
        (
            {"grid": True, "check": "finished", "rows_checked": 9, "rows_total": 9, "rows_disagree": [3]},
            "row 3.",
        ),
        (
            {
                "grid": True,
                "check": "finished",
                "rows_checked": 9,
                "rows_total": 9,
                "rows_disagree": [3],
                "rows_answered": [3],
            },
            None,
        ),
        ({"grid": True, "check": "finished", "rows_checked": 9, "rows_total": 9, "rows_disagree": []}, None),
        (
            {"grid": True, "check": [], "rows_checked": "9", "rows_total": True, "rows_disagree": 7},
            "no written",
        ),
        ({"grid": True, "check": "finished", "rows_checked": 1, "rows_total": 9}, "only up to row 1."),
        ({"grid": True, "check": "finished", "rows_checked": 9999, "rows_total": 10000}, None),
        ("nonsense", "document alone"),
        ({"grid": True, "check": "finished", "rows_checked": 9, "rows_total": 9, "rows_unread": 2}, "2 of 9"),
        ({"grid": True, "check": "stopped", "rows_checked": 0, "rows_total": 9, "rows_unread": 9}, "9 of 9"),
        (
            {"grid": True, "check": "stopped", "rows_checked": 3, "rows_total": 8, "rows_disagree": [2]},
            "up to row 3. The picture and the written rows disagree, and nobody has said which is right: row 2.",
        ),
    ],
)
def test_a_report_says_what_the_import_did_not_compare(record, says):
    doc = json.loads((ROOT / "fixtures/chart-format/two-letter-codes.chart.json").read_text())
    doc["ext"] = {"graphghan": {"import": record}} if record is not None else {}
    said = [n.message for n in verify_chart(doc).not_checked if n.code == "src.compare"]
    assert len(said) == (says is not None) and all(says in m for m in said)


@pytest.mark.parametrize("chart", [None, [], {}, {"height": "tall"}])
def test_an_import_record_in_a_broken_chart_is_still_read(chart):
    record = {"grid": True, "check": "finished", "rows_checked": 3, "rows_total": 9}
    doc = {"chart": chart, "ext": {"graphghan": {"import": record}}}
    assert any("only up to row 3." in n.message for n in verify_chart(doc).not_checked)
