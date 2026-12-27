import copy

import numpy as np
import pytest

from graphghan import evidence
from graphghan import prose as pr

# 12 wide, 8 tall, with no symmetry in either direction. K, W and R are the key's codes.
CODES = ["K", "W", "R"]
CHART = np.array(
    [
        [0, 0, 1, 1, 1, 1, 0, 0, 0, 0, 0, 2],
        [0, 1, 1, 0, 0, 1, 0, 0, 0, 0, 2, 2],
        [0, 1, 0, 0, 0, 1, 1, 0, 0, 0, 2, 0],
        [1, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0],
        [1, 0, 0, 0, 2, 2, 1, 0, 0, 0, 0, 0],
        [1, 0, 0, 2, 2, 0, 1, 1, 0, 0, 0, 0],
        [1, 1, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0],
        [0, 1, 1, 1, 0, 0, 0, 0, 1, 1, 0, 0],
    ]
)


def written(chart, row1="bottom-right", codes=CODES, skip=None):
    """The rows a pattern would print for this chart, from this corner. `skip` is a ground nobody works."""
    out = []
    for n in range(1, len(chart) + 1):
        cells = [int(c) for c in chart[pr.grid_row(n, len(chart), row1)] if c != skip]
        if pr.reads_right_to_left(n, row1):
            cells.reverse()
        runs = []
        for c in cells:
            if runs and runs[-1][0] == codes[c]:
                runs[-1][1] += 1
            else:
                runs.append([codes[c], 1])
        out.append({"row": n, "runs": runs, "total": len(cells)})
    return out


def codes_of(c):
    return [f.code for f in c.findings]


@pytest.mark.parametrize("row1", evidence.CORNERS)
def test_rows_that_match_say_nothing(row1):
    c = evidence.compare(CHART, written(CHART, row1), CODES, row1)
    assert c.findings == [] and c.corner == row1
    assert c.compared == list(range(1, 9)) and c.pairing == {0: 0, 1: 1, 2: 2}


def test_the_pictures_colours_need_not_be_in_the_keys_order():
    shuffled = np.array([2, 0, 1])[CHART]
    c = evidence.compare(shuffled, written(CHART), CODES, "bottom-right")
    assert c.findings == [] and c.pairing == {2: 0, 0: 1, 1: 2}


def misread(rows, n, runs):
    out = copy.deepcopy(rows)
    out[n - 1]["runs"] = runs
    return out


def test_one_misread_row_is_asked_about_with_both_readings():
    rows = misread(written(CHART), 1, [["K", 2], ["W", 3], ["K", 3], ["W", 3], ["K", 1]])
    c = evidence.compare(CHART, rows, CODES, "bottom-right")
    (f,) = c.findings
    assert (f.code, f.severity, f.certainty, f.where) == ("src.row", "ask", "proved", {"row": 1})
    assert f.message == ("Row 1 is drawn as 2 K, 2 W, 4 K, 3 W, 1 K and written as 2 K, 3 W, 3 K, 3 W, 1 K.")
    assert c.compared == list(range(1, 9))


def test_two_misread_rows_of_eight_are_two_misread_rows():
    rows = misread(written(CHART), 1, [["K", 12]])
    rows = misread(rows, 5, [["W", 12]])
    c = evidence.compare(CHART, rows, CODES, "bottom-right")
    assert [(f.code, f.where["row"]) for f in c.findings] == [("src.row", 1), ("src.row", 5)]


@pytest.mark.parametrize("really", ["bottom-left", "top-right", "top-left"])
def test_the_wrong_corner_is_named_once(really):
    rows = misread(written(CHART, really), 3, [["R", 12]])  # and a misread row does not hide it
    c = evidence.compare(CHART, rows, CODES, "bottom-right")
    (f,) = c.findings
    assert (f.code, f.where) == ("src.corner", {"corner": really})
    assert really.replace("-", " ") in f.message and c.corner == really and c.compared == []


def test_a_symmetric_chart_keeps_its_corner():
    chart = np.concatenate([CHART, CHART[:, ::-1]], axis=1)
    rows = misread(written(chart), 4, [["K", 24]])
    c = evidence.compare(chart, rows, CODES, "bottom-right")
    assert [(f.code, f.where["row"]) for f in c.findings] == [("src.row", 4)]


def test_rows_all_read_one_way_do_not_blame_the_corner():
    rows = written(CHART)
    for r in rows[1::2]:
        r["runs"].reverse()
    c = evidence.compare(CHART, rows, CODES, "bottom-right")
    assert "src.corner" not in codes_of(c) and c.findings


def test_rows_that_are_all_longer_are_one_question():
    rows = written(np.pad(CHART, ((0, 0), (1, 1))))
    c = evidence.compare(CHART, rows, CODES, "bottom-right")
    (f,) = c.findings
    assert f.code == "src.dimensions" and "2 stitches longer" in f.message and c.compared == []


def test_missing_rows_at_an_edge_are_one_question():
    c = evidence.compare(CHART[2:], written(CHART), CODES, "bottom-right")
    (f,) = c.findings
    assert f.code == "src.dimensions" and "8 rows" in f.message and "6" in f.message


def test_another_chart_altogether_is_one_question():
    other = (np.indices(CHART.shape).sum(axis=0) // 2) % 3
    c = evidence.compare(CHART, written(other), CODES, "bottom-right")
    assert codes_of(c) == ["src.unrelated"] and c.compared == []


def test_a_total_that_is_not_its_rows_is_asked_about_and_the_row_left_out():
    rows = written(CHART)
    rows[3]["runs"][0][1] += 1
    c = evidence.compare(CHART, rows, CODES, "bottom-right")
    (f,) = c.findings
    assert (f.code, f.where) == ("src.total", {"row": 4})
    assert "13" in f.message and "12" in f.message
    assert 4 not in c.compared and len(c.compared) == 7


def test_one_row_of_another_length_is_about_that_row():
    rows = written(CHART)
    rows[3]["runs"][0][1] += 1
    rows[3]["total"] += 1
    c = evidence.compare(CHART, rows, CODES, "bottom-right")
    assert [(f.code, f.where) for f in c.findings] == [("src.row", {"row": 4})]
    assert "13" in c.findings[0].message


def test_a_row_printed_twice_or_not_at_all_is_named():
    rows = written(CHART)
    rows[4] = copy.deepcopy(rows[2])
    c = evidence.compare(CHART, rows, CODES, "bottom-right")
    assert [(f.code, f.where) for f in c.findings] == [("src.row", {"row": 3}), ("src.row", {"row": 5})]


def test_a_colour_the_key_does_not_have_is_about_that_row():
    rows = misread(written(CHART), 2, [["Q", 12]])
    c = evidence.compare(CHART, rows, CODES, "bottom-right")
    assert [(f.code, f.where) for f in c.findings] == [("src.row", {"row": 2})] and "Q" in c.findings[
        0
    ].message


def shaped():
    ground = np.pad(CHART, ((0, 0), (2, 2)), constant_values=3)
    ground[0, 2:4] = ground[7, 11:14] = ground[3, 2] = 3
    return ground


def test_a_shaped_piece_is_compared_off_its_ground():
    picture = shaped()
    rows = written(picture, codes=[*CODES, "N"], skip=3)
    c = evidence.compare(picture, rows, CODES, "bottom-right", background=3)
    assert c.findings == [] and len(c.compared) == 8 and 3 not in c.pairing
    rows[0]["runs"][0][1] += 1
    rows[0]["total"] += 1
    c = evidence.compare(picture, rows, CODES, "bottom-right", background=3)
    assert [(f.code, f.where) for f in c.findings] == [("src.row", {"row": 1})]


def test_a_strip_of_the_chart_is_compared_where_it_shows():
    ys, xs = slice(5, 8), slice(4, 12)  # rows 1 to 3, columns 1 to 8 from the right
    rows = misread(written(CHART), 2, [["K", 12]])
    rows = misread(rows, 7, [["K", 12]])  # outside the strip: nothing to compare it with
    c = evidence.compare(CHART[ys, xs], rows, CODES, "bottom-right", size=CHART.shape, shown=(ys, xs))
    assert [(f.code, f.where) for f in c.findings] == [("src.row", {"row": 2})] and c.compared == [1, 2, 3]


def test_a_colour_drawn_only_on_a_misread_row_keeps_its_own_code():
    chart = np.where(CHART == 2, 0, CHART)
    chart[0, 9:] = 2
    rows = misread(written(chart), 8, [["K", 6], ["W", 4], ["K", 2]])
    c = evidence.compare(chart, rows, CODES, "bottom-right")
    assert c.pairing == {0: 0, 1: 1, 2: 2}
    assert [(f.code, f.where) for f in c.findings] == [("src.row", {"row": 8})] and "3 R" in c.findings[
        0
    ].message


def test_a_size_the_cells_cannot_make_is_likely_wrong():
    f = evidence.size_warning(12, 8, (3.5, 4), (40, 50))
    assert (f.code, f.severity, f.certainty) == ("self.size", "warn", "likely")
    assert "40 x 50 in" in f.message and "3 x 2 in" in f.message
    assert evidence.size_warning(12, 8, (3.5, 4), (3.5, 2)) is None
    assert evidence.size_warning(175, 200, (3.5, 4), (54, 52)) is None  # a border's worth
    assert evidence.size_warning(140, 200, (3.5, 4), (50, 40)) is None  # height first
    assert evidence.size_warning(140, 200, (3.5, 4), (50, 60)) is not None


def test_a_chart_at_the_edge_of_the_page_may_be_cut_off():
    page, pitch = (800, 1000), (20.0, 20.0)
    f = evidence.edge_warning((100, 100, 799, 900), page, pitch)
    assert (f.code, f.where) == ("src.edge", {"sides": ["right"]}) and "right edge" in f.message
    assert evidence.edge_warning((100, 100, 700, 900), page, pitch) is None
    assert evidence.edge_warning((0, 0, 799, 999), page, pitch) is None  # cropped to the chart


def test_a_colour_on_a_handful_of_cells_is_likely_a_misread():
    picture = np.zeros((29, 35), dtype=int)
    picture[3, 3:9] = 1
    palette = [{"code": "K", "name": "Black"}, {"code": "E", "name": "Grey"}]
    (f,) = evidence.small_colour_warnings(picture, palette, set())
    assert (f.code, f.where) == ("src.small-colour", {"code": "E"}) and "6 cells" in f.message
    assert evidence.small_colour_warnings(picture, palette, {"E"}) == []
    assert evidence.small_colour_warnings(picture[:8, :12], palette, set()) == []
