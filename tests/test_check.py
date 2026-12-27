"""`graphghan check --json` (#266, spec 2026-12-26 §9.1)."""

import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from graphghan.check import MOST_BYTES, CannotCheck, report_for
from graphghan.cli import main

ROOT = Path(__file__).resolve().parents[1]
PIECES = ROOT / "fixtures" / "chart-format" / "pieces-basic"


def check(capsys, *args):
    code = main(["check", *map(str, args), "--json"])
    out = capsys.readouterr()
    return code, json.loads(out.out) if out.out else None, out.err


def test_the_published_pattern_is_clean(capsys):
    code, report, _ = check(capsys, "craigh-na-dun")
    assert (code, report["clean"], report["findings"]) == (0, True, [])
    assert [d["path"] for d in report["documents"]] == [
        "charts/final-sc/chart.json",
        "charts/final-hdc/chart.json",
    ]


def test_it_is_the_report_of_what_is_committed():
    """Built in memory, each chart at its own gauge, it says what the committed files say."""
    from graphghan.manifest import manifest, published_docs
    from graphghan.verify import verify_pattern

    folder = ROOT / "patterns" / "craigh-na-dun"
    published = published_docs(folder)
    assert report_for(folder) == verify_pattern(manifest(published, ""), dict(published))


@pytest.fixture
def pieces(tmp_path):
    return shutil.copytree(PIECES, tmp_path / "bag")


def spoil(folder, name, change):
    path = folder / name
    doc = json.loads(path.read_text(encoding="utf-8"))
    change(doc)
    path.write_text(json.dumps(doc), encoding="utf-8")


def bundle(folder, path):
    with zipfile.ZipFile(path, "w") as z:
        for file in folder.rglob("*"):
            if file.is_file():
                z.write(file, file.relative_to(folder).as_posix())
    return path


def test_a_folder_a_bundle_and_a_manifest_say_the_same(capsys, pieces, tmp_path):
    spoil(pieces, "pattern.json", lambda d: d["charts"][0].update(stitches=99))
    answers = [
        check(capsys, t) for t in (pieces, pieces / "pattern.json", bundle(pieces, tmp_path / "x.graphghan"))
    ]
    assert answers[0][0] == 1 and not answers[0][1]["clean"]
    assert [f["code"] for f in answers[0][1]["findings"]] == ["self.stats"]
    assert answers[0] == answers[1] == answers[2]


def test_one_document(capsys):
    chart = ROOT / "fixtures" / "verify" / "written-total.chart.json"
    rows = ROOT / "fixtures" / "verify" / "rows-total.rows.json"
    for path, kind in ((chart, "chart"), (rows, "rows")):
        code, report, _ = check(capsys, path)
        assert (code, report["subject"]["kind"]) == (1, kind)
        assert "self.count" in {f["code"] for f in report["findings"]}


def test_a_warning_is_no_failure(capsys, tmp_path):
    from test_odd import BASE, chart

    doc = chart(palette=[*BASE, {"code": "Z", "name": "Rust", "hex": "#a0522d"}])
    (tmp_path / "c.json").write_text(json.dumps(doc), encoding="utf-8")
    code, report, _ = check(capsys, tmp_path / "c.json")
    assert (code, report["clean"]) == (0, True)
    assert [f["severity"] for f in report["findings"]] == ["warn"]


def test_a_refused_document_is_not_clean(capsys):
    code, report, _ = check(capsys, ROOT / "fixtures" / "verify" / "gauge-zero-stitches.chart.json")
    assert (code, report["clean"], report["findings"][0]["severity"]) == (1, False, "refuse")


def test_a_pattern_with_a_wrong_chart_fails_the_plain_check_too(capsys, monkeypatch):
    from graphghan import cli
    from graphghan.verify import verify_chart

    bad = verify_chart(json.loads((ROOT / "fixtures" / "verify" / "written-total.chart.json").read_text()))
    monkeypatch.setattr(cli, "report_for", lambda target: bad)
    assert main(["check", "craigh-na-dun"]) == 1
    assert "FAIL self.count" in capsys.readouterr().out


def test_a_warning_reads_as_one_and_each_line_is_said_once(capsys, tmp_path, pieces):
    from test_odd import BASE, chart

    doc = chart(palette=[*BASE, {"code": "Z", "name": "Rust", "hex": "#a0522d"}])
    (tmp_path / "c.json").write_text(json.dumps(doc), encoding="utf-8")
    assert main(["check", str(tmp_path / "c.json")]) == 0
    assert "look odd.colour-unused" in capsys.readouterr().out
    assert main(["check", str(pieces)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == len(set(lines))


@pytest.mark.parametrize("name", ["a\u0000b.json", "a\ud800b.json", "x" * 5000])
def test_a_name_no_file_can_have_is_a_file_that_is_not_there(capsys, pieces, name):
    spoil(pieces, "pattern.json", lambda d: d["pieces"][1].update(rows=name))
    code, report, _ = check(capsys, pieces)
    assert code == 1 and "form.file" in {f["code"] for f in report["findings"]}
    assert main(["check", str(pieces)]) == 1


def test_half_a_letter_is_printed_as_json_spells_it(capsys, pieces):
    def change(doc):
        doc["rows"][0] |= {"label": "R \ud800", "text": ""}

    path = pieces / "pieces" / "strip.rows.json"
    spoil(pieces, "pieces/strip.rows.json", change)
    code, report, _ = check(capsys, path)
    assert code == 1 and report["subject"]["kind"] == "rows"


def test_a_design_that_runs_a_program_leaves_the_report_alone(tmp_path):
    folder = shutil.copytree(ROOT / "patterns" / "craigh-na-dun", tmp_path / "p")
    design = folder / "design.py"
    design.write_text(design.read_text() + "\nimport os\nos.system('echo from a program')\nprint('hello')\n")
    done = subprocess.run(
        [sys.executable, "-m", "graphghan.cli", "check", str(folder), "--json"],
        capture_output=True,
        text=True,
    )
    assert json.loads(done.stdout)["clean"] and "from a program" in done.stderr and "hello" in done.stderr


def test_a_file_the_manifest_names_outside_the_folder_is_not_read(pieces, tmp_path):
    (tmp_path / "outside.json").write_text("{}", encoding="utf-8")
    spoil(pieces, "pattern.json", lambda d: d["pieces"][1].update(rows="../outside.json"))
    assert {f.code for f in report_for(pieces).findings} == {"form.manifest", "form.file"}


def broken(tmp_path, name):
    path = tmp_path / name
    if name == "design":
        path.mkdir()
        shutil.copy(ROOT / "patterns" / "craigh-na-dun" / "pattern.toml", path)
        (path / "design.py").write_text("print('half a report')\nraise RuntimeError('no moon')\n")
    elif name == "empty.graphghan":
        zipfile.ZipFile(path, "w").close()
    elif name == "folder":
        path.mkdir()
    elif name == "manifest-a-folder":
        (path / "pattern.json").mkdir(parents=True)
    elif name == "a-pipe":
        os.mkfifo(path)
    elif name == "exits":
        path.mkdir()
        shutil.copy(ROOT / "patterns" / "craigh-na-dun" / "pattern.toml", path)
        (path / "design.py").write_text("raise SystemExit(0)\n")
    elif name == "deep.json":
        path.write_text("[" * 500_000)
    elif name in ("damaged.graphghan", "locked.graphghan"):
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("pattern.json", json.dumps({"id": "x" * 500, "n": list(range(500))}))
        data = bytearray(path.read_bytes())
        if name == "damaged.graphghan":
            data[60:200] = b"\xff" * 140
        else:  # the bit that says a password is needed, in both headers
            data[6] |= 1
            data[data.index(b"PK\x01\x02") + 8] |= 1
        path.write_bytes(data)
    elif name in ("big.json", "big.graphghan"):
        if name == "big.json":
            with path.open("wb") as f:
                f.truncate(MOST_BYTES + 1)
        else:
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("pattern.json", b"0" * (MOST_BYTES + 1))
    elif name != "missing.json":
        path.write_text("not one")
    return path


@pytest.mark.parametrize(
    "name",
    [
        "missing.json",
        "words.json",
        "deep.json",
        "big.json",
        "no-zip.graphghan",
        "empty.graphghan",
        "damaged.graphghan",
        "locked.graphghan",
        "big.graphghan",
        "folder",
        "manifest-a-folder",
        "a-pipe",
        "design",
        "exits",
    ],
)
def test_nothing_to_check_is_said_and_no_half_report_printed(capsys, tmp_path, name):
    code, report, err = check(capsys, broken(tmp_path, name))
    assert (code, report) == (2, None) and err


def test_a_design_that_raises_says_what(tmp_path):
    with pytest.raises(CannotCheck, match="no moon"):
        report_for(broken(tmp_path, "design"))


def test_without_json_it_is_said_in_words(capsys, pieces):
    assert main(["check", str(pieces)]) == 0
    out = capsys.readouterr().out
    assert "not checked, join.seams" in out and "nothing proved wrong" in out
    spoil(pieces, "pattern.json", lambda d: d["charts"][0].update(stitches=99))
    assert main(["check", str(pieces)]) == 1
    assert "FAIL self.stats" in capsys.readouterr().out
