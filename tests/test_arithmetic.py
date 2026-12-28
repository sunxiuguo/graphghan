"""Whether each written row uses up the row below (#266, spec 2026-12-26 §9.3)."""

import json
from pathlib import Path

import pytest

from graphghan.arithmetic import Row, read_row, rows_warnings
from graphghan.rowsdoc import rows_id
from graphghan.verify import verify_rows

ROOT = Path(__file__).resolve().parents[1]
STRIP = ROOT / "fixtures" / "chart-format" / "pieces-basic" / "pieces" / "strip.rows.json"


@pytest.mark.parametrize(
    ("text", "uses", "makes"),
    [
        ("6 sc", 6, 6),
        ("sc 6", 6, 6),
        ("6sc", 6, 6),
        ("1 sc", 1, 1),
        ("ch 1, turn, 6 sc [6]", 6, 6),
        ("R 3 (RS): ch 1, turn, inc, 4 sc, dec. (7)", 7, 7),
        ("Row 2: SC 2, INC", 3, 4),
        ("6 sc 2 inc", 8, 10),
        ("inc x 3", 3, 6),
        ("(sc 2, inc) x 6 (24)", 18, 24),
        ("(sc 2, inc) x6", 18, 24),
        ("[sc 2, inc] 6 times", 18, 24),
        ("*sc, dec* × 4 and hdc", 13, 9),
        ("[sc, (hdc, dc) x 2] x 3", 15, 15),
        ("sk 2, 4 tr", 6, 4),
        ("3 sc, (Black) 3 sc", 6, 6),
        ("6 sc; sl st.", 6, 6),
        ("(sc, dec) 3 x", 9, 6),
        ("3 dc, ch 1, sk 1, 3 dc", 7, None),
        ("(sc, ch 1) x 3", 3, None),
    ],
)
def test_a_line_over_the_table(text, uses, makes):
    row = read_row(text, ["Black", "B"])
    assert (row.uses, row.makes) == (uses, makes)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "5",
        "sl st 3, 4 dc",
        "6 sc, sl st 2",
        "(3 sc, ch 3, sl st) x 4",  # picots
        "sc dec, 6 sc",  # one decrease, in sc
        "4 sc, sk sc, sc 2",
        "sc",  # all the way along
        "inc (12)",
        "sc, inc (18)",
        "sc, inc x 6 (18)",
        "6 sc, turn, 6 sc",  # two rows
        "sc, 2 sc in the second st, 4 sc (7)",
        "dc in the third st, 5 dc",
        "from the second chain from the hook, 6 sc",  # not into a foundation
        "(sc) x 1500, (sc) x 1500",
        "2 sc in next st",
        "sc in each st across",
        "sc2tog, 3 sc",
        "dc3tog",
        "FPdc 4",
        "inv dec, 3 sc",
        "sc 2 inc",  # sc, then 2 inc; or sc 2, then inc
        "dc 3 x 2",
        "(sc, ch 2, sc)",  # perhaps all in one stitch
        "3 sc, (sc, dc), 3 sc",
        "(sc 2, inc x 6",
        "sc 2, inc) x 6",
        "*sc, inc; repeat from * 6 times",
        "3 sc, (turn, 2 sc) x 2",
        "6 sc, leave 2 unworked",
        "(Rust) 6 sc",  # no colour of this key
        "9999999 sc",
        "sc 999999, sc 999999",
        "((((sc) x 2) x 2) x 2) x 2",
        "(" * 5_000,
        "(sc) x 999999",
        "sc, " * 5_000,
    ],
)
def test_a_line_with_anything_else_is_not_read(text):
    assert read_row(text, ["Black"]) is None


def test_a_colour_named_like_a_stitch_is_not_taken_for_one():
    assert read_row("(DC) 6 sc", ["Dusty coral", "DC"]) is None


@pytest.mark.parametrize(
    "text",
    [
        "(Black) ch 7, from the second chain from the hook, 6 sc [6]",
        "(B) ch 7, from the hook’s second chain, 6 sc",
        "ch 7, in the 2nd ch from hook, 6 sc",
        "ch 8, starting in the third ch, 6 sc",
        "ch 9, from the fourth stitch from the hook, 6 sc",
    ],
)
def test_the_row_into_the_foundation(text):
    row = read_row(text, ["Black", "B"], first=True)
    assert (row.uses, row.makes) == (6, 6)
    assert read_row(text, ["Black", "B"]) is None


def test_chains_alone_use_nothing():
    assert read_row("ch 10, turn") == Row(0, 0, 10)


def test_the_chains_at_either_end_are_kept_apart():
    assert read_row("ch 3, turn, 5 dc") == Row(5, 5, 3, 0)
    assert read_row("5 dc, ch 3, turn") == Row(5, 5, 0, 3)


def rows(*entries):
    """A rows document: (text, count) for each row, or (text, count, last row, or "open")."""
    out, at = [], 1
    for text, count, *to in entries:
        e = {"label": f"R {at}", "from": at, "text": text}
        if to == ["open"]:
            e["repeat"] = "until long enough"
        else:
            e["to"] = to[0] if to else at
            at = e["to"] + 1
        if count is not None:
            e["count"] = count
        out.append(e)
    doc = json.loads(STRIP.read_text(encoding="utf-8")) | {"rows": out}
    return doc | {"id": rows_id(out)}


def said(doc):
    report = verify_rows(doc)
    assert not report.refused and all(f.severity == "warn" for f in report.findings)
    return [(f.code, f.where["index"]) for f in report.findings]


CASES = {
    "all is well": ([("ch 7, 6 sc", 6), ("6 sc", 6), ("inc, 4 sc, inc", 8), ("dec, 4 sc, dec", 6)], []),
    "one stitch too few": ([("ch 7, 6 sc", 6), ("5 sc", None)], [("self.uses", 1)]),
    "without counts": ([("ch 7, 6 sc", None), ("ch 1, turn, 8 sc", None)], [("self.uses", 1)]),
    "a wrong count": ([("ch 7, 6 sc", 6), ("4 sc, 2 inc", 9)], [("self.makes", 1)]),
    "the count and not the words is what the next row has": (
        [("ch 7, 6 sc", 7), ("7 sc", 7)],
        [],  # seven chains may stand for a stitch
    ),
    "a turning chain that stands for a stitch": ([("6 dc", 6), ("ch 3, turn, 5 dc", 6)], []),
    "and one that doesn't": ([("6 dc", 6), ("ch 3, turn, 6 dc", 6)], []),
    "chained at the end of the row before": ([("6 dc, ch 3, turn", 6), ("5 dc", None)], []),
    "a chain of one is no stitch": ([("6 sc", 6), ("ch 1, turn, 5 sc", None)], [("self.uses", 1)]),
    "two over": ([("6 dc", 6), ("ch 3, turn, 4 dc", None)], [("self.uses", 1)]),
    "after a row nobody can read": ([("6 sc", 6), ("shell in each st", None), ("40 sc", None)], []),
    "whose count may leave out its chain spaces": (
        [("6 sc", 6), ("V-stitch across", 4), ("7 sc", None)],
        [],
    ),
    "after a row that reads two ways and states its count": (
        [("6 sc", 6), ("sc 2, inc", 8), ("9 sc", None)],
        [("self.uses", 2)],
    ),
    "after a chain space": ([("6 sc", 6), ("2 sc, ch 2, sk 2, 2 sc", None), ("5 sc", None)], []),
    "an entry for many rows": ([("ch 7, 6 sc", 6), ("6 sc", 6, 26)], []),
    "each of which grows": ([("ch 7, 6 sc", None), ("inc, 5 sc", None, 4), ("9 sc", None)], []),
    "each of which grows, with one count": ([("ch 8, 7 sc", 7), ("inc, 5 sc", 10, 4), ("10 sc", 10)], []),
    "many rows whose count they don't use": (
        [("ch 7, 6 sc", 6), ("6 sc", 7, 9)],
        [("self.makes", 1), ("self.uses", 1)],
    ),
    "a closed round": ([("6 sc", 6), ("ch 1, inc x 6, sl st (12)", 12), ("(sc, inc) x 6, sl st", 18)], []),
    "a closed round of a taller stitch": ([("12 dc", 12), ("ch 3, 12 dc, sl st (12)", 12)], []),
    "a closed round that is wrong": ([("6 sc", 6), ("ch 1, inc x 5, sl st", 99)], [("self.makes", 1)]),
    "a slip stitch that is the last stitch": ([("10 sc", 10), ("9 sc, sl st", 10)], []),
    "the chain before counts in what a row makes": (
        [("ch 8, 6 dc, ch 3, turn", 6), ("5 dc, ch 3, turn", 6)],
        [],
    ),
    "a foundation of its own": ([("ch 21", 21), ("20 sc", 20), ("20 sc", 20)], []),
    "one of a taller stitch": ([("ch 22", 22), ("from the fourth chain from the hook, 19 dc", 20)], []),
    "mesh whose chains nobody counts": (
        [
            ("7 sc", 7),
            ("ch 1, turn, 1 sc, (ch 1, sk 1, sc) x 3", 4),
            ("ch 1, turn, 1 sc, (ch 1, sk 1, sc) x 3", 4),
        ],
        [],
    ),
    "stitches added at the edge": (
        [("6 sc", 6), ("6 sc, ch 5", 6), ("10 sc", 10), ("ch 7, turn, 16 sc", 16)],
        [],
    ),
    "a treble's chain is a turning chain": ([("6 tr", 6), ("ch 4, turn, 4 tr", None)], [("self.uses", 1)]),
    "all the way along": ([("6 sc", 6), ("sc 2, inc", 8), ("sc 3, inc", 10)], []),
    "a chain of two may stand for a stitch": ([("6 hdc", 6), ("ch 2, turn, 5 hdc", 6)], []),
    "an entry whose chain comes last": ([("ch 8, 6 dc, ch 3, turn", 6), ("5 dc, ch 3, turn", 6, 9)], []),
    "an open end": ([("ch 7, 6 sc", 6), ("7 sc", 7, "open")], [("self.uses", 1)]),
}


@pytest.mark.parametrize("name", CASES)
def test_rows_against_the_row_below(name):
    entries, expected = CASES[name]
    assert said(rows(*entries)) == expected


def test_what_is_said():
    (finding,) = verify_rows(rows(("ch 7, 6 sc", 6), ("ch 1, turn, 5 sc", None))).findings
    assert finding.message == "R 2 uses 5 stitches, but the row below has 6."
    (finding,) = verify_rows(rows(("4 dc", None), ("ch 3, 8 dc", None), ("ch 1, 4 sc", None))).findings[1:]
    assert finding.message == "R 3 uses 4 stitches, but the row below has 8."  # or 9: the least is said
    (finding,) = verify_rows(rows(("ch 7, 6 sc", 6), ("5 sc, inc", 8))).findings
    assert finding.message == "R 2's words make 7 stitches, but it is listed with 8."


def test_the_rows_nobody_worked_out_are_counted():
    def unchecked(doc):
        return {n.code: n.message for n in verify_rows(doc).not_checked}

    read = unchecked(rows(("ch 7, 6 sc", 6), ("6 sc", 6)))
    assert "self.uses" not in read and "self.written" not in read
    some = unchecked(rows(("ch 7, 6 sc", 6), ("bobble in each st", 6)))
    assert some["self.uses"].startswith("The stitches of 1 of 2 written rows")
    unmatched = unchecked(rows(("6 sc", 6), ("shell in each st", None), ("40 sc", None), ("40 sc", None)))
    assert unmatched["self.uses"].startswith("The stitches of 2 of 4 written rows")


@pytest.mark.parametrize(
    "path", sorted((ROOT / "fixtures" / "chart-format").glob("*/pieces/*.rows.json")), ids=lambda p: p.name
)
def test_good_rows_have_no_warnings(path):
    assert rows_warnings(json.loads(path.read_text(encoding="utf-8")))[0] == []


def test_a_colour_goes_by_its_name_or_its_code():
    for words in ("(Rust) 5 sc", "(Z) 5 sc"):
        doc = rows(("ch 7, 6 sc", 6), (words, None))
        doc["palette"] = [{"code": "Z", "name": "Rust", "hex": "#a0522d"}]
        assert said(doc) == [("self.uses", 1)]
