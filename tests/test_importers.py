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
    assert result.record["rows_unread"] == 1 and result.record["rows_total"] == 7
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
