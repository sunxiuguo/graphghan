import json
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
import pytest
from PIL import Image
from test_evidence import CHART, CODES, written

from graphghan import exporters, importers
from graphghan.cli import main
from graphghan.export import decode_rows

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "fixtures" / "chart-format"
CRAIGH_TOML = ROOT / "patterns" / "craigh-na-dun" / "pattern.toml"


def load(name):
    return json.loads((FIX / f"{name}.chart.json").read_text(encoding="utf-8"))


def grid(doc):
    return decode_rows(doc["rows"], [p["code"] for p in doc["palette"]])


def test_oxs_round_trips_with_its_own_palette(tmp_path):
    doc = load("two-letter-codes")
    src = tmp_path / "chart.oxs"
    src.write_text(exporters.to_oxs(doc), encoding="utf-8")
    result = importers.import_file(src)
    assert result.kind == "oxs" and np.array_equal(result.grid, grid(doc))
    assert [p["name"] for p in result.palette] == [p["name"] for p in doc["palette"]]
    assert result.codes == [p["code"] for p in doc["palette"]]  # graphghan writes the code as the OXS number
    assert result.hexes == [p["hex"].lower() for p in doc["palette"]]  # OXS has no case to keep
    assert result.rows == doc["rows"]


def test_csv_needs_a_palette_and_round_trips_with_one(tmp_path):
    doc = load("craigh-na-dun")
    src = tmp_path / "chart.csv"
    src.write_text(exporters.to_csv(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="--palette"):
        importers.import_file(src)
    result = importers.import_file(src, palette_toml=CRAIGH_TOML)
    assert result.kind == "csv" and result.rows == doc["rows"]


def test_pixel_png_is_recognised_and_clustered(tmp_path):
    doc = load("craigh-na-dun")
    src = tmp_path / "chart.png"
    exporters.to_png(doc).save(src)
    result = importers.import_file(src)
    assert result.kind == "pixels" and result.grid.shape == grid(doc).shape
    assert sorted(result.hexes) == sorted(p["hex"] for p in doc["palette"])
    # Same picture, whatever the codes came out as.
    want = np.asarray(exporters.to_png(doc))
    got = np.array([tuple(int(h[i : i + 2], 16) for i in (1, 3, 5)) for h in result.hexes], dtype=np.uint8)[
        result.grid
    ]
    assert np.array_equal(got, want)
    with_palette = importers.import_file(src, palette_toml=CRAIGH_TOML)
    assert with_palette.rows == doc["rows"]


def test_picture_of_a_chart_page_is_read_as_a_raster(tmp_path):
    doc = load("craigh-na-dun")
    pdf = pdfium.PdfDocument(str(ROOT / "fixtures" / "import" / "craigh-na-dun-final-sc.pdf"))
    src = tmp_path / "page5.png"
    pdf[4].render(scale=3).to_pil().convert("RGB").save(src)  # Chart 1: columns 1-48, rows 1-62
    result = importers.import_file(src, palette_toml=CRAIGH_TOML)
    assert result.kind == "raster" and (result.width, result.height) == (48, 62)
    a = grid(doc)
    W, H = a.shape[1], a.shape[0]
    assert np.array_equal(result.grid, a[H - 62 : H, W - 48 : W])
    assert result.regions and result.regions[0].startswith("chosen: page 1 region 1")


def test_write_pattern_makes_a_folder_that_renders_and_checks(tmp_path):
    doc = load("two-letter-codes")
    src = tmp_path / "chart.oxs"
    src.write_text(exporters.to_oxs(doc), encoding="utf-8")
    result = importers.import_file(src)
    folder = importers.write_pattern(result, tmp_path / "two-letter", title="Two Letter")
    for name in (
        "pattern.toml",
        "chart.png",
        "design.py",
        "tests/test_design.py",
        "import-report.md",
        "CHANGELOG.md",
    ):
        assert (folder / name).exists(), name
    ok, output = importers.check_folder(folder, ROOT)
    assert ok, output
    rendered = json.loads((folder / "dist" / "chart.json").read_text())
    assert rendered["rows"] == doc["rows"]
    with pytest.raises(FileExistsError):
        importers.write_pattern(result, folder)
    assert importers.write_pattern(result, folder, force=True) == folder


def test_write_pattern_refuses_an_invalid_result(tmp_path):
    doc = load("two-letter-codes")
    src = tmp_path / "chart.oxs"
    src.write_text(exporters.to_oxs(doc), encoding="utf-8")
    result = importers.import_file(src)
    result.palette[0]["code"] = "toolong"
    with pytest.raises(ValueError, match="failed validation"):
        importers.write_pattern(result, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


def test_unknown_suffix_is_refused(tmp_path):
    src = tmp_path / "chart.txt"
    src.write_text("x")
    with pytest.raises(ValueError, match="not a .pdf"):
        importers.import_file(src)


def test_cli_import_writes_and_renders(tmp_path):
    doc = load("craigh-na-dun")
    src = tmp_path / "craigh.png"
    exporters.to_png(doc).save(src)
    into = tmp_path / "craigh-copy"
    assert (
        main(["import", str(src), "--into", str(into), "--palette", str(CRAIGH_TOML), "--title", "Copy"]) == 0
    )
    assert json.loads((into / "dist" / "chart.json").read_text())["rows"] == doc["rows"]
    assert main(["import", str(src), "--into", str(into), "--palette", str(CRAIGH_TOML)]) == 1  # exists


def test_cli_import_dry_run_writes_nothing(tmp_path):
    doc = load("two-letter-codes")
    src = tmp_path / "chart.oxs"
    src.write_text(exporters.to_oxs(doc), encoding="utf-8")
    assert main(["import", str(src), "--into", str(tmp_path / "nothing"), "--dry-run"]) == 0
    assert not (tmp_path / "nothing").exists()


def test_pdf_pages_are_rendered_one_at_a_time(monkeypatch):
    """A long PDF never sits in memory whole: pages stream through the grid search and only the
    chosen page is rendered again."""
    from graphghan import importers as imp

    live = []
    real = imp.iter_pages

    def counting(path, scale=imp.RENDER_SCALE):
        for page_no, img in real(path, scale):
            live.append(page_no)
            yield page_no, img

    monkeypatch.setattr(imp, "iter_pages", counting)
    monkeypatch.setattr(imp, "is_own_pdf", lambda _p: False)
    pdf = ROOT / "fixtures" / "import" / "craigh-na-dun-final-hdc.pdf"
    result = imp.import_file(pdf, page=5)
    assert (result.width, result.height) == (44, 39)
    assert live == list(range(1, imp.page_count(pdf) + 1))


def test_an_oversized_file_is_refused(tmp_path, monkeypatch):
    from graphghan import importers as imp

    monkeypatch.setattr(imp, "MAX_FILE_BYTES", 10)
    src = tmp_path / "big.csv"
    src.write_text("A,A,A,A,A,A,A,A\n")
    with pytest.raises(ValueError, match="the most import reads is 0 MB"):
        imp.import_file(src)


def test_cli_stages_a_request_for_a_foreign_pdf_and_consumes_the_prose(tmp_path, monkeypatch):
    """The two-run flow (spec §6.1) on our own PDF disguised as a foreign one."""
    import shutil

    from graphghan.pdfself import prose_from_own_pdf

    src = tmp_path / "foreign.pdf"
    shutil.copy(ROOT / "fixtures" / "import" / "craigh-na-dun-final-hdc.pdf", src)
    monkeypatch.setattr("graphghan.importers.is_own_pdf", lambda _p: False)
    monkeypatch.setattr("graphghan.cli.find_repo_root", lambda *a, **k: tmp_path)
    into = tmp_path / "patterns" / "foreign"
    # First run: the grid is read (the largest tile), the prose is staged, nothing is written.
    assert main(["import", str(src), "--into", str(into), "--page", "5"]) == 0
    staged = tmp_path / "build" / "import" / "foreign"
    assert (staged / "request.md").exists() and (staged / "grid.json").exists()
    assert (staged / "pages" / "p05.png").exists() and (staged / "pages" / "p05.txt").exists()
    assert not into.exists()
    # The skill writes prose.json; here our own reader stands in for it, restricted to the tile.
    doc = prose_from_own_pdf(src)
    doc["chart"] = {"row1": "bottom-right", "width": 44, "height": 39}
    doc["written_rows"] = [
        {"row": r["row"], "runs": [[c, n] for c, n in r["runs"]]}
        for r in doc["written_rows"]
        if r["row"] <= 39
    ]
    # Tile 1 holds columns 1-44 of 176: keep the rightmost 44 stitches of each row (odd rows read right to left).
    for r in doc["written_rows"]:
        runs = r["runs"] if r["row"] % 2 == 1 else [[c, n] for c, n in reversed(r["runs"])]
        kept, left = [], 44
        for c, n in runs:
            take = min(n, left)
            if take:
                kept.append([c, take])
            left -= take
        r["runs"] = kept if r["row"] % 2 == 1 else [[c, n] for c, n in reversed(kept)]
    (staged / "prose.json").write_text(json.dumps(doc), encoding="utf-8")
    # Second run: the staged prose is picked up, the rows become the chart, the folder is written.
    assert main(["import", str(src), "--into", str(into), "--page", "5"]) == 0
    report = (into / "import-report.md").read_text()
    assert "39 written rows, 0 disagree with the chart" in report
    toml = (into / "pattern.toml").read_text()
    assert (
        'hook = "5 mm (US H-8)"' in toml
        and "hdc = [3.25, 2.5]" in toml
        and 'dedication = "For Meaghan"' in toml
    )


def test_cli_grid_only_skips_the_prose(tmp_path, monkeypatch):
    import shutil

    src = tmp_path / "foreign.pdf"
    shutil.copy(ROOT / "fixtures" / "import" / "craigh-na-dun-final-hdc.pdf", src)
    monkeypatch.setattr("graphghan.importers.is_own_pdf", lambda _p: False)
    monkeypatch.setattr("graphghan.cli.find_repo_root", lambda *a, **k: tmp_path)
    into = tmp_path / "grid-only"
    assert main(["import", str(src), "--into", str(into), "--page", "5", "--grid-only"]) == 0
    assert (into / "chart.png").exists() and "IMPORTED: fill me" in (into / "pattern.toml").read_text()


def test_rows_alone_when_there_is_no_picture(tmp_path):
    """A pattern whose rows are drawn as boxes and that has no chart: the written rows are the chart
    and every colour must come from the key (spec §6 stretch case)."""
    import sys

    sys.path.insert(0, str(ROOT / "tests"))
    from test_rasterchart import draw_box_rows

    src = tmp_path / "rows.png"
    draw_box_rows([["#000000"], ["#ffffff", "#000000", "#ffffff"], ["#000000"]]).save(src)
    result = importers.import_file(src)
    assert result.kind == "no-grid" and result.grid is None and result.width == 0
    prose = {
        "schema": "graphghan-import/1",
        "palette": [
            {"code": "K", "name": "Black", "hex": "#000000"},
            {"code": "W", "name": "White", "hex": "#ffffff"},
        ],
        "chart": {"width": 5, "height": 3, "row1": "bottom-right"},
        "written_rows": [
            {"row": 1, "runs": [["K", 5]]},
            {"row": 2, "runs": [["W", 2], ["K", 1], ["W", 2]]},
            {"row": 3, "runs": [["K", 5]]},
        ],
    }
    with pytest.raises(ValueError, match="chart.width and chart.height"):
        importers.import_file(src, prose={**prose, "chart": {}})
    with pytest.raises(ValueError, match="give every key colour a hex"):
        importers.import_file(src, prose={**prose, "palette": [{"code": "K"}, {"code": "W"}]})
    result = importers.import_file(src, prose=prose)
    assert result.kind == "rows" and result.rows == ["5K", "2W1K2W", "5K"]
    assert "no picture" in result.meta["cross_check"]
    folder = importers.write_pattern(result, tmp_path / "rows-only", title="Rows Only")
    ok, output = importers.check_folder(folder, ROOT)
    assert ok, output


def test_staging_writes_boxes_json_for_box_rows(tmp_path, monkeypatch):
    import sys

    sys.path.insert(0, str(ROOT / "tests"))
    from test_rasterchart import draw_box_rows

    src = tmp_path / "rows.png"
    draw_box_rows([["#000000"], ["#ffffff", "#000000", "#ffffff"]]).resize((1200, 1600)).save(src)
    monkeypatch.setattr("graphghan.cli.find_repo_root", lambda *a, **k: tmp_path)
    assert main(["import", str(src), "--into", str(tmp_path / "p")]) == 0
    staged = tmp_path / "build" / "import" / "rows"
    boxes = json.loads((staged / "boxes.json").read_text())
    assert [len(b["boxes"]) for b in boxes["1"]] == [1, 3] and [b["label"] for b in boxes["1"]] == [
        True,
        True,
    ]
    assert "Rows drawn as coloured boxes" in (staged / "request.md").read_text()
    assert main(["import", str(src), "--into", str(tmp_path / "p"), "--grid-only"]) == 1


def test_an_imported_pattern_passes_graphghan_check(tmp_path):
    """The point of opt-in shape checks (#114): `graphghan check` means the chart is sound, not
    that it looks like a bordered blanket."""
    doc = load("two-letter-codes")
    src = tmp_path / "chart.oxs"
    src.write_text(exporters.to_oxs(doc), encoding="utf-8")
    folder = importers.write_pattern(importers.import_file(src), tmp_path / "imported", title="Imported")
    assert main(["check", str(folder)]) == 0


def test_rows_grid_with_no_grid_stays_a_no_grid_result(tmp_path):
    """--rows grid asks for the picture; with none, the rows must not stand in for it."""
    import sys

    sys.path.insert(0, str(ROOT / "tests"))
    from test_rasterchart import draw_box_rows

    src = tmp_path / "rows.png"
    draw_box_rows([["#000000"], ["#ffffff", "#000000", "#ffffff"], ["#000000"]]).save(src)
    prose = {
        "schema": "graphghan-import/1",
        "palette": [
            {"code": "K", "name": "Black", "hex": "#000000"},
            {"code": "W", "name": "White", "hex": "#ffffff"},
        ],
        "chart": {"width": 5, "height": 3},
        "written_rows": [
            {"row": 1, "runs": [["K", 5]]},
            {"row": 2, "runs": [["W", 2], ["K", 1], ["W", 2]]},
            {"row": 3, "runs": [["K", 5]]},
        ],
    }
    result = importers.import_file(src, prose=prose, rows_source="grid")
    assert result.kind == "no-grid" and result.grid is None
    rows_only = importers.import_file(src, prose=prose)
    report = importers.report_md(rows_only, tmp_path / "p", "Rows Only")
    assert (
        "there was no picture to check them against" in report
        and "the grid was the cross-check" not in report
    )


# ---------- the picture and the written rows as two readings (#264) ----------


def readings(tmp_path, change=None, codes=CODES):
    """A picture of the evidence tests' chart and a prose document of its rows, `change`d first."""
    src = tmp_path / "chart.png"
    draw(CHART).save(src)
    rows = written(CHART)
    if change:
        change(rows)
    prose = {
        "schema": "graphghan-import/1",
        "palette": [{"code": c, "name": f"Colour {c}"} for c in codes],
        "chart": {"width": 12, "height": 8, "row1": "bottom-right"},
        "written_rows": rows,
    }
    return src, prose


def draw(cells):
    rgb = np.array([[0x1E, 0x4D, 0x3A], [0xF2, 0xE8, 0xD5], [0xD9, 0x2B, 0x1B]], dtype=np.uint8)
    return Image.fromarray(rgb[cells])


def recolour(rows):
    """Row 2 all one colour: a misread that keeps its total."""
    rows[1]["runs"] = [[rows[1]["runs"][0][0], rows[1]["total"]]]


def test_the_picture_stands_and_the_row_is_asked_about(tmp_path):
    src, prose = readings(tmp_path, recolour)
    result = importers.import_file(src, prose=prose)
    assert result.codes == CODES and np.array_equal(result.grid, CHART)
    assert [(f.code, f.where) for f in result.findings] == [("src.row", {"row": 2})]
    assert result.record["rows_disagree"] == [2] and result.record["rows_answered"] == []
    assert result.record["readings"] == ["picture", "rows", "totals"]
    report = importers.report_md(result, tmp_path, "Chart")
    assert "## Questions" in report and result.findings[0].message in report and "as drawn" in report


def test_written_and_grid_settle_every_row_at_once(tmp_path):
    src, prose = readings(tmp_path, recolour)
    rows = importers.import_file(src, prose=prose, rows_source="written")
    picture = importers.import_file(src, prose=prose, rows_source="grid")
    assert not np.array_equal(rows.grid, CHART) and np.array_equal(picture.grid, CHART)
    assert rows.record["rows_answered"] == picture.record["rows_answered"] == [2]
    assert [f.code for f in rows.findings] == [f.code for f in picture.findings] == ["src.row"]
    assert "as written" in importers.report_md(rows, tmp_path, "Chart")


def test_a_row_that_does_not_fill_the_chart_no_longer_stops_the_import(tmp_path):
    def short(rows):
        rows[1]["runs"][0][1] += 1
        del rows[1]["total"]

    src, prose = readings(tmp_path, short)
    result = importers.import_file(src, prose=prose)
    assert np.array_equal(result.grid, CHART) and [f.where for f in result.findings] == [{"row": 2}]
    with pytest.raises(ValueError, match="row 2"):
        importers.import_file(src, prose=prose, rows_source="written")


def test_the_wrong_size_for_the_picture_is_one_question(tmp_path):
    src, prose = readings(tmp_path, lambda rows: rows.pop())
    prose["chart"].pop("height")
    result = importers.import_file(src, prose=prose)
    assert np.array_equal(result.grid, CHART) and [f.code for f in result.findings] == ["src.dimensions"]
    assert result.record["problem"] == result.findings[0].message and result.record["rows_checked"] == 0
    assert "not compared" in result.meta["cross_check"]


def test_two_colours_the_rows_call_one_stay_two(tmp_path):
    def merge(rows):
        for r in rows:
            r["runs"] = [["K" if code == "R" else code, n] for code, n in r["runs"]]

    src, prose = readings(tmp_path, merge, codes=["K", "W"])
    result = importers.import_file(src, prose=prose)
    assert [f.code for f in result.findings] == ["src.colours"]
    assert np.array_equal(result.grid, CHART) and result.codes == ["K", "W", "A"]
    rows = importers.import_file(src, prose=prose, rows_source="written")
    assert rows.codes == ["K", "W"]


def test_the_cli_prints_the_question_and_still_imports(tmp_path, monkeypatch, capsys):
    src, prose = readings(tmp_path, recolour)
    path = tmp_path / "prose.json"
    path.write_text(json.dumps(prose), encoding="utf-8")
    into = tmp_path / "asked"
    assert main(["import", str(src), "--into", str(into), "--prose", str(path)]) == 0
    assert "question: Row 2 is drawn as" in capsys.readouterr().out and (into / "chart.png").exists()


def test_a_strip_keeps_the_rows_it_does_not_show(tmp_path):
    src, prose = readings(tmp_path, recolour)
    draw(CHART[5:]).save(src)
    prose["chart"]["pages"] = [{"page": 1, "rows": [1, 3], "cols": [1, 12]}]
    result = importers.import_file(src, prose=prose)
    assert np.array_equal(result.grid, CHART) and result.codes == CODES
    assert "(the picture shows 3 of the 8 rows)" in result.meta["cross_check"]
    assert [f.where for f in result.findings] == [{"row": 2}]
    assert (result.record["check"], result.record["rows_checked"]) == ("stopped", 3)
    assert importers.import_file(src, prose=prose, rows_source="grid").height == 3

    draw(CHART[:3]).save(src)
    prose["chart"]["pages"][0]["rows"] = [6, 8]
    top = importers.import_file(src, prose=prose)
    assert top.findings == [] and (top.record["check"], top.record["rows_checked"]) == ("stopped", 0)


def test_the_record_goes_with_the_chart_until_the_design_changes_it(tmp_path):
    from graphghan.verify import verify_chart

    src, prose = readings(tmp_path, recolour)
    result = importers.import_file(src, prose=prose)
    folder = importers.write_pattern(result, tmp_path / "asked", title="Asked")
    assert main(["render", str(folder)]) == 0
    chart = json.loads((folder / "dist" / "chart.json").read_text())
    assert chart["ext"]["graphghan"]["import"] == {
        "source": "png",
        "grid": True,
        "check": "finished",
        "rows_checked": 8,
        "rows_total": 8,
        "rows_disagree": [2],
        "rows_unread": 0,
        "gauge_printed": False,
        "readings": ["picture", "rows", "totals"],
        "rows_answered": [],
    }
    (why,) = [n.message for n in verify_chart(chart).not_checked if n.code == "src.compare"]
    assert why.endswith("nobody has said which is right: row 2.")

    design = folder / "design.py"
    design.write_text(design.read_text().replace("    return g, ", "    g.a[0, 0] = 1\n    return g, "))
    assert main(["render", str(folder)]) == 0
    assert "import" not in json.loads((folder / "dist" / "chart.json").read_text())["ext"]["graphghan"]


def test_a_row_the_reader_gave_up_on_is_counted_and_left_out(tmp_path):
    def unread(rows):
        rows[7] = {"row": 0, "page": 1, "text": "Row 8: ...", "runs": [], "error": "refused"}

    src, prose = readings(tmp_path, unread)
    result = importers.import_file(src, prose=prose)
    assert result.record["rows_unread"] == 1 and result.record["rows_total"] == 8
    assert "1 couldn't be read" in result.meta["cross_check"]
    assert np.array_equal(result.grid, CHART)


def test_without_a_key_the_rows_name_the_pictures_colours(tmp_path):
    src, prose = readings(tmp_path, recolour, codes=[])
    result = importers.import_file(src, prose=prose)
    assert sorted(result.codes) == sorted(CODES) and [f.where for f in result.findings] == [{"row": 2}]
    assert np.array_equal([result.codes[i] for i in result.grid.ravel()], [CODES[i] for i in CHART.ravel()])


def test_an_import_warns_about_a_size_its_cells_cannot_make(tmp_path):
    src, prose = readings(tmp_path)
    prose["gauge"] = {"stitches": 14, "rows": 16, "over": {"value": 4, "unit": "in"}}
    prose["finished_size"] = {"width": 40, "height": 50, "unit": "in"}
    result = importers.import_file(src, prose=prose)
    assert [f.code for f in result.findings] == ["self.size"]
    assert result.record["readings"] == ["picture", "rows", "totals", "size"]
    report = importers.report_md(result, tmp_path, "Chart")
    assert "## Questions" not in report and result.findings[0].message in report


def test_a_shaped_piece_is_compared_off_its_ground(tmp_path):
    """#202: Orca's panel is 9 stitches wide at row 1 on a 29-wide chart, and no row names the ground."""
    from test_evidence import shaped

    picture = shaped()
    rgb = np.array([[30, 77, 58], [242, 232, 213], [217, 43, 27], [120, 120, 200]], dtype=np.uint8)
    src = tmp_path / "shaped.png"
    Image.fromarray(rgb[picture]).save(src)
    prose = {
        "schema": "graphghan-import/1",
        "palette": [{"code": c, "name": c} for c in CODES],
        "chart": {"row1": "bottom-right"},
        "written_rows": written(picture, codes=[*CODES, "N"], skip=3),
    }
    result = importers.import_file(src, prose=prose)
    assert result.findings == [] and np.array_equal(result.grid, picture)
    assert result.codes[:3] == CODES and result.palette[3]["use"] == "no stitch"
    assert result.record["rows_checked"] == 8
    prose["palette"].append({"code": "N", "name": "Nothing", "hex": "#7878c8"})
    listed = importers.import_file(src, prose=prose)
    assert listed.codes == [*CODES, "N"] and listed.findings == []


def coded_toml(tmp_path, order):
    hexes = {"K": "#1e4d3a", "W": "#f2e8d5", "R": "#d92b1b"}
    path = tmp_path / "palette.toml"
    path.write_text("".join(f'[[colors]]\ncode = "{c}"\nname = "{c}"\nhex = "{hexes[c]}"\n' for c in order))
    return path


def names(result):
    return [[result.codes[i] for i in line] for line in result.grid]


@pytest.mark.parametrize("source", ["auto", "written", "grid"])
@pytest.mark.parametrize("order", ["KWR", "WKR", "RWK"])
def test_a_palette_in_another_order_than_the_key_keeps_every_colour(tmp_path, order, source):
    src, prose = readings(tmp_path)
    result = importers.import_file(
        src, prose=prose, palette_toml=coded_toml(tmp_path, order), rows_source=source
    )
    assert result.findings == [] and names(result) == [[CODES[i] for i in line] for line in CHART]
    hexes = dict(zip(result.codes, result.hexes, strict=True))
    assert hexes == {"K": "#1e4d3a", "W": "#f2e8d5", "R": "#d92b1b"}


def test_a_strip_with_a_palette_in_another_order_keeps_the_rows_it_does_not_show(tmp_path):
    src, prose = readings(tmp_path)
    draw(CHART[5:]).save(src)
    prose["chart"]["pages"] = [{"page": 1, "rows": [1, 3], "cols": [1, 12]}]
    prose["written_rows"][1]["runs"] = [["K", 13]]  # row 2 is in the picture whole, so its count can be off
    del prose["written_rows"][1]["total"]
    result = importers.import_file(src, prose=prose, palette_toml=coded_toml(tmp_path, "WKR"))
    assert names(result) == [[CODES[i] for i in line] for line in CHART]
    report = importers.report_md(result, tmp_path, "Chart")
    assert "as drawn where the picture shows it, and as written elsewhere" in report


def test_a_strip_of_columns_is_never_half_of_each_reading(tmp_path):
    src, prose = readings(tmp_path, recolour)
    draw(CHART[:, 6:]).save(src)
    prose["chart"]["pages"] = [{"page": 1, "rows": [1, 8], "cols": [1, 6]}]
    with pytest.raises(ValueError, match="only part of each row.* row 2"):
        importers.import_file(src, prose=prose)
    assert importers.import_file(src, prose=prose, rows_source="written").width == 12
    src, prose = readings(tmp_path)
    draw(CHART[:, 6:]).save(src)
    prose["chart"]["pages"] = [{"page": 1, "rows": [1, 8], "cols": [1, 6]}]
    assert np.array_equal(importers.import_file(src, prose=prose).grid, CHART)


def test_a_strip_from_another_corner_names_the_corner(tmp_path):
    src, prose = readings(tmp_path)
    prose["written_rows"] = written(CHART, "top-right")
    draw(CHART[:6]).save(src)
    prose["chart"]["pages"] = [{"page": 1, "rows": [1, 6], "cols": [1, 12]}]
    with pytest.raises(ValueError, match="starts at the top right.*chart.row1"):
        importers.import_file(src, prose=prose)


def test_written_rows_from_another_corner_are_never_written_mirrored(tmp_path):
    src, prose = readings(tmp_path)
    prose["written_rows"] = written(CHART, "bottom-left")
    result = importers.import_file(src, prose=prose)
    assert np.array_equal(result.grid, CHART) and [f.code for f in result.findings] == ["src.corner"]
    assert "set `chart.row1`" in importers.report_md(result, tmp_path, "Chart")
    with pytest.raises(ValueError, match="chart.row1"):
        importers.import_file(src, prose=prose, rows_source="written")


def test_a_size_question_still_imports_the_picture_whatever_its_colours(tmp_path):
    src, prose = readings(tmp_path)
    rgb = np.array([[30, 77, 58], [242, 232, 213], [217, 43, 27], [90, 90, 220]], dtype=np.uint8)
    taller = np.vstack([np.full((1, 12), 3), CHART])
    Image.fromarray(rgb[taller]).save(src)
    prose["chart"].pop("height")
    result = importers.import_file(src, prose=prose)
    assert [f.code for f in result.findings] == ["src.dimensions"] and result.height == 9
    assert len(set(result.hexes)) == 4 and any("couldn't be matched" in w for w in result.warnings)


def test_a_picture_read_too_wide_gives_way_to_rows_that_fill_the_stated_size(tmp_path):
    src, prose = readings(tmp_path)
    draw(np.pad(CHART, ((0, 0), (1, 0)))).save(src)
    result = importers.import_file(src, prose=prose, rows_source="written")
    assert (result.width, [f.code for f in result.findings]) == (12, ["src.dimensions"])
    assert names(result) == [[CODES[i] for i in line] for line in CHART]


def record_of(tmp_path, change):
    src, prose = readings(tmp_path, change)
    return importers.import_file(src, prose=prose).record


def test_the_record_claims_only_what_was_compared(tmp_path):
    def every_total_off(rows):
        for r in rows:
            r["total"] += 1

    r = record_of(tmp_path, every_total_off)
    assert (r["check"], r["rows_checked"], r["rows_disagree"]) == ("stopped", 0, list(range(1, 9)))
    r = record_of(tmp_path, lambda rows: rows.pop(3))
    assert (r["rows_checked"], r["rows_total"], r["rows_disagree"]) == (7, 7, [4])
    r = record_of(tmp_path, lambda rows: rows.__setitem__(slice(None), [{"row": 3, "error": "refused"}] * 8))
    assert (r["check"], r["rows_total"], r["rows_unread"]) == ("stopped", 8, 8)


def test_a_drawing_on_the_ground_of_a_shaped_row_is_asked_about(tmp_path):
    from test_evidence import shaped

    from graphghan import evidence

    picture = shaped()
    rows = written(picture, codes=[*CODES, "N"], skip=3)
    full = next(r for r in rows if r["total"] == 12)
    y = 8 - full["row"]
    picture[y, 0] = 1  # one more stitch than the row says
    c = evidence.compare(picture, rows, CODES, "bottom-right", ground=3)
    assert [(f.code, f.where) for f in c.findings] == [("src.row", {"row": full["row"]})]


@pytest.mark.parametrize(
    "change,says",
    [
        ({"written_rows": [{"row": 1, "runs": [["K", 1]], "total": "12 sts"}]}, "total '12 sts'"),
        ({"chart": {"pages": [{"rows": [1], "cols": [1, 2]}]}}, "chart.pages[0].rows"),
        ({"chart": {"pages": "all"}}, "chart.pages[0]"),
    ],
)
def test_a_prose_document_with_a_wrong_value_is_refused_in_words(change, says):
    from graphghan.prose import check_prose

    assert any(says in p for p in check_prose({"schema": "graphghan-import/1", **change}))


def test_a_gauge_of_nothing_gives_no_size_warning(tmp_path):
    src, prose = readings(tmp_path)
    prose["gauge"] = {"stitches": 0.00001, "rows": 16, "over": {"value": 4, "unit": "in"}}
    prose["finished_size"] = {"width": 40, "height": 50, "unit": "in"}
    assert importers.import_file(src, prose=prose).findings == []


def test_a_picture_of_a_grid_warns_about_its_edge_and_a_stray_colour(tmp_path):
    """The warnings reach the import from the page it read."""
    cells = np.kron(CHART, np.ones((3, 3), int))
    cells[10, 10:13] = 3
    rgb = np.array([[30, 77, 58], [242, 232, 213], [217, 43, 27], [90, 90, 220]], dtype=np.uint8)
    size = 24
    img = np.asarray(Image.fromarray(rgb[cells]).resize((36 * size, 24 * size), Image.NEAREST)).copy()
    img[::size] = img[:, ::size] = 0
    paper = np.full((24 * size + 201, 36 * size + 101, 3), 255, dtype=np.uint8)
    paper[100 : 100 + 24 * size, 100 : 100 + 36 * size] = img
    paper[100 + 24 * size, 100:] = 0
    src = tmp_path / "page.png"
    Image.fromarray(paper).save(src)
    result = importers.import_file(src)
    assert (result.width, result.height) == (36, 24)
    assert [f.code for f in result.findings] == ["src.edge", "src.small-colour"]
    boxed = importers.import_file(src, box=(0.0, 0.0, 1.0, 1.0))
    assert [f.code for f in boxed.findings] == ["src.small-colour"]


@pytest.mark.parametrize("source", ["auto", "written"])
def test_a_file_with_codes_of_its_own_takes_the_rows_by_colour(tmp_path, source):
    """An OXS whose floss numbers are no codes, and a palette file in other letters than the key."""
    src, prose = readings(tmp_path)
    toml = tmp_path / "palette.toml"
    toml.write_text(
        "".join(
            f'[[colors]]\ncode = "{c}"\nname = "{n}"\nhex = "{h}"\n'
            for c, n, h in (("Y", "Red", "#d92b1b"), ("Q", "Green", "#1e4d3a"), ("Z", "Cream", "#f2e8d5"))
        )
    )
    result = importers.import_file(src, prose=prose, palette_toml=toml, rows_source=source)
    assert result.findings == [] and names(result) == [["QZY"[i] for i in line] for line in CHART]


def test_a_strip_stops_on_a_question_about_the_whole_chart(tmp_path):
    src, prose = readings(tmp_path)
    draw((np.indices((4, 12)).sum(axis=0) // 2) % 3).save(src)
    prose["chart"]["pages"] = [{"page": 1, "rows": [1, 4], "cols": [1, 12]}]
    with pytest.raises(ValueError, match="same chart.*--rows written or --rows grid"):
        importers.import_file(src, prose=prose)
    assert importers.import_file(src, prose=prose, rows_source="written").height == 8


def test_the_ground_the_prose_names_is_found_a_shade_off(tmp_path):
    from test_evidence import shaped

    picture = shaped()
    picture[0, 0] = picture[7, 0] = 0  # two corners are stitches, so only the prose can name the ground
    rgb = np.array([[30, 77, 58], [242, 232, 213], [217, 43, 27], [120, 120, 200]], dtype=np.uint8)
    src, prose = readings(tmp_path)
    Image.fromarray(rgb[picture]).save(src)
    prose["written_rows"] = written(picture, codes=[*CODES, "N"], skip=3)
    prose["chart"] = {"row1": "bottom-right", "no_stitch": "#7878c9"}
    result = importers.import_file(src, prose=prose)
    assert result.findings == [] and result.palette[3]["use"] == "no stitch"


def test_a_key_colour_is_no_stray_and_its_shade_is_mentioned(tmp_path):
    cells = np.zeros((20, 30), dtype=int)
    cells[3, 3:6] = 1
    src, prose = readings(tmp_path)
    result = importers.ImportResult(
        cells, importers._entries_from_hexes(["#1e4d3a", "#f2e8d5"]), "x.pdf", "pdf"
    )
    key = [{"code": "K", "name": "Green", "hex": "#1e4d3a"}, {"code": "W", "name": "Cream", "hex": "#f4eadf"}]
    assert [f.code for f in importers._likely_mistakes(result, {})] == ["src.small-colour"]
    prose = {"palette": key, "written_rows": written(cells, codes=["K", "W"])}
    importers.apply_prose(result, prose)
    assert importers._likely_mistakes(result, {"palette": key}) == []
    assert any("W is #f4eadf, the chart shows #f2e8d5" in w for w in result.warnings)


def test_a_row_nobody_could_read_in_the_middle_does_not_stop_the_check(tmp_path):
    def unread(rows):
        rows[3] = {"row": 4, "error": "refused"}

    r = record_of(tmp_path, unread)
    assert (r["check"], r["rows_checked"], r["rows_total"], r["rows_unread"]) == ("finished", 8, 8, 1)
    assert r["rows_disagree"] == []


def test_the_key_names_the_colours_of_a_palette_file(tmp_path):
    src, prose = readings(tmp_path)
    result = importers.import_file(src, prose=prose, palette_toml=coded_toml(tmp_path, "WKR"))
    assert [p["name"] for p in result.palette] == ["Colour W", "Colour K", "Colour R"]


def test_a_size_is_width_by_height(tmp_path):
    src, prose = readings(tmp_path)
    prose["gauge"] = {"stitches": 1, "rows": 0.5, "over": {"value": 4, "unit": "in"}}
    prose["finished_size"] = {"width": 48, "height": 64, "unit": "in"}
    assert importers.import_file(src, prose=prose).findings == []


@pytest.mark.parametrize("runs", [None, 1, [["K"]]])
def test_an_unread_rows_runs_are_never_looked_at(tmp_path, runs):
    def unread(rows):
        rows[3] = {"row": 4, "error": "refused", "runs": runs}

    src, prose = readings(tmp_path, unread)
    result = importers.import_file(src, prose=prose)
    result.kind = "raster"
    assert importers._likely_mistakes(result, prose) == []


def test_an_unread_row_is_not_said_to_be_missing(tmp_path):
    def one_unread_and_one_gone(rows):
        rows[3] = {"row": 4, "error": "refused"}
        rows.pop(5)

    r = record_of(tmp_path, one_unread_and_one_gone)
    assert (r["rows_disagree"], r["rows_unread"], r["rows_checked"]) == ([6], 1, 7)


def test_a_stated_size_no_chart_can_have_is_refused_before_anything_is_laid_out(tmp_path):
    src, prose = readings(tmp_path)
    prose["chart"] |= {"width": 1_000_000_000, "pages": [{"rows": [1, 8], "cols": [1, 12]}]}
    with pytest.raises(ValueError, match="chart.width 1000000000 is more than 10000"):
        importers.import_file(src, prose=prose)


def own_oxs(tmp_path, codes):
    """An OXS that carries the evidence chart under codes of its own."""
    colours = zip(codes, ("1e4d3a", "f2e8d5", "d92b1b"), strict=True)
    items = "".join(
        f'<palette_item index="{i}" number="{c}" name="Yarn {c}" color="{h}"/>'
        for i, (c, h) in enumerate(colours, start=1)
    )
    stitches = "".join(
        f'<stitch x="{x}" y="{y}" palindex="{CHART[y, x] + 1}"/>' for y in range(8) for x in range(12)
    )
    src = tmp_path / "own.oxs"
    src.write_text(
        f'<chart><properties chartwidth="12" chartheight="8"/><palette><palette_item index="0" number="cloth" '
        f'name="cloth" color="FFFFFF"/>{items}</palette><fullstitches>{stitches}</fullstitches></chart>',
        encoding="utf-8",
    )
    return src


def test_an_oxs_files_own_codes_stand_even_when_they_are_a_b_c(tmp_path):
    codes = [importers._code(i) for i in range(3)]
    swapped = [codes[1], codes[0], codes[2]]
    _, prose = readings(tmp_path, codes=codes)
    prose["written_rows"] = written(CHART, codes=swapped)
    result = importers.import_file(own_oxs(tmp_path, codes), prose=prose)
    assert result.coded and result.findings != []


def test_a_coded_strip_takes_rows_in_a_colour_it_does_not_show(tmp_path):
    src, prose = readings(tmp_path)
    toml = coded_toml(tmp_path, CODES)
    csv = tmp_path / "strip.csv"
    csv.write_text("\n".join(",".join(CODES[c] for c in line) for line in CHART[6:]) + "\n")
    assert not (CHART[6:] == 2).any()  # no red in rows 1 and 2
    prose["chart"]["pages"] = [{"rows": [1, 2], "cols": [1, 12]}]
    result = importers.import_file(csv, prose=prose, palette_toml=toml)
    assert names(result) == [[CODES[i] for i in line] for line in CHART]


@pytest.mark.parametrize("last", [{"row": 8, "error": "refused"}, "off"])
def test_the_last_row_is_reached_when_it_was_asked_about_or_unread(tmp_path, last):
    def change(rows):
        if last == "off":
            rows[7]["total"] += 1
        else:
            rows[7] = last

    r = record_of(tmp_path, change)
    assert (r["check"], r["rows_checked"], r["rows_total"]) == ("finished", 8, 8)


def test_a_stated_size_that_is_not_the_pictures_is_mentioned(tmp_path):
    src, prose = readings(tmp_path)
    prose["chart"]["width"] = 13
    result = importers.import_file(src, prose=prose)
    assert result.width == 12 and any("13 x 8 cells and the picture has 12 x 8" in w for w in result.warnings)
