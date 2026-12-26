"""Generate the verification fixtures into this directory (docs/chart-format.md §Verification).

    uv run python fixtures/verify/generate.py

Each `<name>.chart.json` is the minimal-rows conformance chart broken one way, with `chart.id`
recomputed so nothing else is wrong. `expected.json` names the code every reader refuses it with,
and the codes of the charts already in `../chart-format/refused/`. The expected codes are written
by hand, not taken from graphghan.verify.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

from graphghan.chartdoc import chart_id

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "chart-format" / "minimal-rows.chart.json"


def setter(*path_and_value):
    *path, key, value = path_and_value

    def change(doc):
        for step in path:
            doc = doc[step]
        doc[key] = value

    return change


# name -> (the change, the code)
BROKEN = {
    "gauge-zero-stitches": (setter("gauge", "stitches", 0), "form.gauge"),
    "gauge-negative-rows": (setter("gauge", "rows", -16), "form.gauge"),
    "gauge-stitches-a-string": (setter("gauge", "stitches", "14"), "form.gauge"),
    "gauge-over-zero": (setter("gauge", "over", "value", 0), "form.gauge"),
    "gauge-over-unit": (setter("gauge", "over", "unit", "mm"), "form.gauge"),
    "gauge-unit-empty": (setter("gauge", "unit", ""), "form.gauge"),
    "technique-start": (setter("technique", "start", "Bottom"), "form.technique"),
    "technique-first-side": (setter("technique", "first_side", "XX"), "form.technique"),
    "technique-rs-direction": (setter("technique", "rs_direction", "up"), "form.technique"),
    "technique-without-type": (lambda doc: doc["technique"].pop("type"), "form.technique"),
    "passes-not-a-list": (setter("passes", {"0": "x"}), "form.passes"),
    "foundation-chain-a-string": (setter("foundation", {"chain": "15"}), "form.foundation"),
    "foundation-first-stitch-a-string": (
        setter("foundation", {"chain": 15, "first_stitch_in": "2"}),
        "form.foundation",
    ),
    "palette-name-empty": (setter("palette", 1, "name", ""), "form.palette"),
}

REFUSED = {
    "foundation-too-short": "work.foundation",
    "gap-in-row": "work.row-gap",
    "row-without-stitches": "work.row-empty",
    "two-no-stitch-codes": "form.no-stitch",
    "written-wrong-length": "form.written",
}


def broken_charts() -> dict[str, dict]:
    base = json.loads(BASE.read_text(encoding="utf-8"))
    out = {}
    for name, (change, _) in BROKEN.items():
        doc = copy.deepcopy(base)
        change(doc)
        doc["chart"]["id"] = chart_id([p["code"] for p in doc["palette"]], doc["rows"], doc["technique"])
        out[name] = doc
    return out


def dump(obj) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def main(out_dir: Path) -> None:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, doc in broken_charts().items():
        (out_dir / f"{name}.chart.json").write_text(dump(doc), encoding="utf-8")
    expected = {"charts": {name: code for name, (_, code) in BROKEN.items()}, "refused": REFUSED}
    (out_dir / "expected.json").write_text(dump(expected), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
    print(f"wrote fixtures to {HERE}")
