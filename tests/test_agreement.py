import copy
import json
import time
from pathlib import Path

import pytest

from graphghan import agreement, chartdoc
from graphghan.manifest import manifest
from graphghan.verify import verify_chart

ROOT = Path(__file__).resolve().parents[1]
CHARTS = ROOT / "fixtures" / "chart-format"
GOOD = sorted(CHARTS.glob("**/*chart.json")) + sorted((ROOT / "patterns").glob("*/dist/**/chart.json"))
GOOD = [p for p in GOOD if "refused" not in p.parts]

# `AgreementTests` in GraphghanCore reads the same lines the same way.
LINES = [
    ("Row 1 (RS): 189 Y (189 sts)", (1, 1), (189, "sts")),
    ("R 57 [←]: 9 sc, (White) 15 sc, 1 dec [25]", (57, 57), (25, "")),
    ("R 2 - R 26: ch 1, turn, 6 sc [6].", (2, 26), (6, "")),
    ("Rounds 3–5: 12 sc (12 Stitches)", (3, 5), (12, "stitches")),
    ("Row 6 [WS]: (White) x 4 (52 squares)", (6, 6), (52, "squares")),
    ("Rows 5, 7 and 9: 3 sc", None, None),
    ("Row 3 8 white, (2 sc, inc) x 3", None, None),
    ("ch 1, turn, 6 sc [6]. Check the alignment.", None, None),
    ("dc in row 4: 3 sc (3 dc)", None, None),
    ("Row 4: (inc, 1 sc) x (3)", (4, 4), None),
    ("Row 4: *sc, inc* (18)", (4, 4), (18, "")),
    ("Row 4: 1 black, 3 box (4)", (4, 4), (4, "")),
    ("(6)" + " " * 20_000 + "x", None, None),
    ("", None, None),
]


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def shaped():
    return read(CHARTS / "shaped-basic.chart.json")


def messages(findings):
    return [f.message for f in findings]


@pytest.mark.parametrize(("text", "number", "total"), LINES)
def test_reading_a_line(text, number, total):
    assert agreement.row_number(text) == number
    assert agreement.printed_total(text) == total


@pytest.mark.parametrize("path", GOOD, ids=lambda p: str(p.relative_to(ROOT)))
def test_good_charts_agree_with_themselves(path):
    report = verify_chart(read(path))
    assert [f for f in report.findings if f.severity == "ask"] == []


def test_an_ask_is_proved_and_does_not_refuse():
    doc = shaped()
    doc["stats"]["stitches"] = 1
    (finding,) = agreement.chart_asks(doc)
    assert (finding.severity, finding.certainty) == ("ask", "proved")
    assert chartdoc.validate_document(doc) == []


def test_the_sentences_name_the_row_and_both_sides():
    doc = shaped()
    doc["written"][1] = "R 4: ch 1, turn, 1 inc, 1 sc, 1 inc [9]"
    assert messages(agreement.chart_asks(doc)) == [
        "The words for Row 2 are labelled R 4.",
        "Row 2's words end with a total of 9, but the chart has 5 stitches there.",
    ]


def labelled(*labels):
    """The shaped chart's five rows, labelled so."""
    doc = shaped()
    doc["written"] = [f"{label}: work it" for label in labels]
    return [f.where["index"] for f in agreement.chart_asks(doc)]


def rows_of(*entries):
    """A written-rows document's `(from, to, label)` entries."""
    return {"rows": [{"label": "", "from": a, "to": b, "text": f"{t}: 6 sc"} for a, b, t in entries]}


def asked(doc):
    return [f.where["index"] for f in agreement.rows_asks(doc)]


def test_a_pattern_may_number_its_rows_from_anywhere():
    assert labelled("Row 58", "Row 59", "Row 60", "Row 61", "Row 62") == []
    assert labelled("Row 58", "Row 59", "Row 61", "Row 61", "Row 62") == [2]
    assert labelled("Row 58", "Rows 59-61", "Rows 59-61", "Rows 59-61", "Row 62") == []
    assert labelled("Row 2", "Rows 3-5", "Rows 3-5", "Rows 3-5", "Row 6") == []
    assert labelled("Rows 1-5", "Rows 1-5", "Rows 1-5", "Rows 1-5", "Rows 1-5") == []
    assert labelled("Row 1", "Rows 2-3", "Rows 2-3", "Rows 2-3", "Row 5") == [3]


def test_rows_in_ranges_keep_the_patterns_numbering():
    assert asked(rows_of((1, 1, "R 2"), (2, 26, "R 3 - R 27"), (27, 27, "R 28"))) == []
    assert asked(rows_of((1, 1, "R 1"), (2, 20, "R 2 - R 26"), (21, 26, "R 2 - R 26"))) == []
    assert asked(rows_of((1, 1, "R 1"), (2, 26, "R 2 - R 20"), (27, 27, "R 27"))) == [1]
    assert asked(rows_of((1, 1, "R 1"), (2, None, "R 2"))) == []


def test_a_section_that_starts_again_at_1_has_its_own_numbering():
    sections = [(10 * s + k, 10 * s + k, f"Row {k}") for s in range(3) for k in range(1, 11)]
    assert asked(rows_of(*sections)) == []
    sections[14] = (15, 15, "Row 9")
    assert asked(rows_of(*sections)) == [14]
    # A border of one round after the last row, but not a list printed backwards.
    assert asked(rows_of((1, 1, "Row 1"), (2, 2, "Row 2"), (3, 3, "Row 3"), (4, 4, "Rnd 1"))) == []
    assert asked(rows_of((1, 1, "Row 3"), (2, 2, "Row 2"), (3, 3, "Row 1"))) == [0, 2]


def test_a_total_of_stitches_is_not_compared_with_a_grid_of_blocks():
    doc = read(CHARTS / "filet-blocks.chart.json")  # 12 blocks to a row, 3 stitches each
    doc["written"] = [f"Row {k}: work the blocks (36 sts)" for k in range(1, 7)]
    assert agreement.chart_asks(doc) == []
    doc["written"][0] = "Row 1: work the blocks (11 blocks)"
    assert messages(agreement.chart_asks(doc)) == [
        "Row 1's words end with a total of 11, but the chart has 12 blocks there."
    ]


def test_a_tunisian_rows_two_passes_carry_one_number():
    doc = read(CHARTS / "tunisian-passes.chart.json")
    doc["written"] = [
        "Row 1: Tss across (4)",
        "Row 1: return (4)",
        "Row 2: Tss across (4)",
        "Row 2: return (4)",
    ]
    assert agreement.chart_asks(doc) == []


def test_a_chart_with_no_working_order_is_only_checked_for_blanks():
    doc = read(CHARTS / "unknown-technique.chart.json")
    doc["written"] = ["Row 9: (99)", ""]
    assert [f.code for f in agreement.chart_asks(doc)] == ["self.text"]


def test_a_gauge_in_centimetres_gives_a_size_in_inches():
    doc = shaped()
    doc["gauge"]["over"] = {"value": 10, "unit": "cm"}
    doc["stats"]["size_in"] = [2.0, 1.2]
    assert agreement.chart_asks(doc) == []


def test_malformed_stats_are_asked_about_and_do_not_crash():
    doc = shaped()
    doc["stats"] = {
        "cells": "24",
        "counts": [],
        "size_in": 2,
        "color_changes_per_row": None,
        "stitches": True,
    }
    assert [f.where["key"] for f in agreement.chart_asks(doc)] == [
        "cells",
        "stitches",
        "counts",
        "color_changes_per_row",
        "size_in",
    ]


def test_a_manifests_chart_entry_is_the_grids_numbers():
    doc = shaped()
    entry = manifest([("chart.json", doc)], "")["charts"][0]
    assert (entry["stitches"], entry["colors"]) == (24, 2)  # not the 35 cells and the ground
    assert agreement.manifest_asks(entry, doc) == []
    wrong = {
        "stitches": 2400,
        "colors": 3,
        "width": 8,
        "changes_per_row": {"mean": 0.8, "max": 3},
        "size": {"width": 5, "height": 1.2, "unit": "in"},
    }
    for key, value in wrong.items():
        changed = copy.deepcopy(entry) | {key: value}
        assert [f.where["key"] for f in agreement.manifest_asks(changed, doc)] == [key]


def test_rows_entries_agree_with_their_words():
    doc = read(CHARTS / "pieces-basic" / "pieces" / "strip.rows.json")
    assert agreement.rows_asks(doc) == []
    doc["rows"][0]["text"] = "R 1: ch 7, 6 sc [6]"
    doc["rows"][1]["text"] = "R 2 - R 4: ch 1, turn, 6 sc [8]"
    doc["rows"][2]["text"] = " "
    asks = agreement.rows_asks(doc)
    assert [(f.code, f.where["index"]) for f in asks] == [("self.text", 2), ("self.count", 1)]


def test_numbering_is_looked_for_once_not_once_a_row():
    """100,000 rows that all say Row 1 would be ten billion comparisons, one offset at a time."""
    started = time.perf_counter()
    doc = rows_of(*((k, k, "Row 1") for k in range(1, 100_001)))
    assert len(asked(doc)) == 99_999
    assert time.perf_counter() - started < 20


def test_a_row_without_a_count_or_a_stitch_total_was_not_compared():
    assert (
        agreement.uncompared_rows({"rows": [{"text": "R 1: 6 sc [6]"}, {"text": "6 sc [6]", "count": 6}]})
        == 1
    )
    assert agreement.uncompared_rows({"rows": [{"text": "R 1: 6 sc", "count": 6}, {"text": " "}]}) == 1
    doc = read(CHARTS / "filet-blocks.chart.json")
    doc["written"] = ["Row 1: work the blocks (36 sts)"] * 3 + ["Row 4: work them (12 blocks)"] * 3
    assert agreement.uncompared_written(doc) == 3
    unknown = read(CHARTS / "unknown-technique.chart.json")
    unknown["written"] = ["Row 1: 6 sc [6]"] * len(unknown["rows"])
    assert agreement.uncompared_written(unknown) == len(unknown["rows"])
