"""The on-device reader (spec §9): only where Apple's model answers; skipped everywhere else."""

import os
from pathlib import Path

import pytest

from graphghan import applereader as ar
from graphghan.prose import check_prose

ROOT = Path(__file__).resolve().parents[1]


def test_row_blocks_rejoin_wrapped_lines_and_skip_prose():
    text = "Written rows\nRow 1 (RS): 189 Y (189 sts)\nRow 2 (WS): ch 1, turn, 2 Y, 3 G,\n4 Y (9 sts)\nCraigh Page 17\n"
    assert ar._row_blocks(text) == [
        "Row 1 (RS): 189 Y (189 sts)",
        "Row 2 (WS): ch 1, turn, 2 Y, 3 G, 4 Y (9 sts)",
    ]


def test_clean_runs_drops_chains_and_maps_names():
    class R:
        def __init__(self, count, code):
            self.count, self.code = count, code

    runs = [R(1, "ch"), R(1, "turn"), R(9, "Black"), R(2, "White"), R(3, "White")]
    assert ar._clean_runs(runs, {"black": "A", "white": "B"}) == [["A", 9], ["B", 5]]
    assert ar._clean_runs([R(4, "Gd")], {}) == [["Gd", 4]]


@pytest.mark.parametrize("one,other", [("c1", "c2"), ("White", "Whisper"), ("1", "2"), ("White", "Whi")])
def test_two_colours_that_start_alike_stay_two(one, other):
    class R:
        def __init__(self, count, code):
            self.count, self.code = count, code

    codes = {"black": "A"}
    first = ar._clean_runs([R(1, one), R(2, other), R(3, "Black"), R(1, one.lower()), R(1, one)], codes)
    a, b = first[0][0], first[1][0]
    assert a.lower() != b.lower() and "A" not in (a, b)
    assert first == [[a, 1], [b, 2], ["A", 3], [a, 2]]
    assert ar._clean_runs([R(5, other), R(1, one)], codes) == [[b, 5], [a, 1]]  # and in the next row


def test_available_answers_without_the_sdk(monkeypatch):
    import builtins

    real = builtins.__import__

    def no_sdk(name, *a, **k):
        if name == "apple_fm_sdk":
            raise ImportError
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_sdk)
    ok, reason = ar.available()
    assert not ok and "apple-fm-sdk is not installed" in reason


@pytest.mark.skipif(
    not os.environ.get("GRAPHGHAN_APPLE_TESTS") or not ar.available()[0],
    reason="set GRAPHGHAN_APPLE_TESTS=1 on a Mac with Apple Intelligence: this takes the model half an hour",
)
def test_reads_our_own_pdf_into_a_valid_document():
    doc = ar.prose_from_pdf(ROOT / "fixtures" / "import" / "craigh-na-dun-final-hdc.pdf")
    assert check_prose(doc) == []
    rows = doc["written_rows"]
    assert len(rows) >= 100 and rows[0]["row"] == 1 and rows[0]["runs"] == [["Y", 176]]


def test_a_row_the_model_fails_on_keeps_its_printed_number():
    assert [ar._row_number(b) for b in ("Row 12 (RS): 9 Y", "R.3: 2 K, 7 W")] == [12, 3]
