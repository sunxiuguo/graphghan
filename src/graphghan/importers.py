"""Importers: OXS, CSV, PNG (one pixel per cell, or a picture of a chart) and the chart pages of a
PDF into a pattern folder (spec §5 of docs/superpowers/specs/2026-09-19-pattern-pdf-import-export-design.md).

`import_file` reads any of them into an `ImportResult` (a grid of palette indexes plus the
palette) without touching the disk; `write_pattern` validates it and writes the folder. A PDF
that this package wrote (`Creator` = graphghan) is stitched back together from its chart page
headers; any other PDF is read page by page by the raster grid reader and the largest grid wins
unless the caller picks one.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
from PIL import Image

from . import evidence as ev
from . import prose as pr
from . import rasterchart as rc
from .chartdoc import CODE_RE, TECHNIQUE_ROWS, chart_id, size_derives, validate_document
from .export import chart_png, palette_entries, rows_sha256, rows_to_strings
from .exporters import read_csv, read_oxs, read_png
from .findings import Finding
from .palette import Palette
from .pattern import IMPORT_FILE
from .pdf import CHART_HEADER, KEY_TITLE

HEADER_RE = re.compile(
    re.escape(CHART_HEADER)
    .replace(r"\{k\}", r"(?P<k>\d+)")
    .replace(r"\{n\}", r"(?P<n>\d+)")
    .replace(r"\{a\}", r"(?P<a>\d+)")
    .replace(r"\{b\}", r"(?P<b>\d+)")
    .replace(r"\{W\}", r"(?P<W>\d+)")
    .replace(r"\{c\}", r"(?P<c>\d+)")
    .replace(r"\{d\}", r"(?P<d>\d+)")
    .replace(r"\{H\}", r"(?P<H>\d+)")
)
KEY_RE = re.compile(r"^(?P<code>[A-Za-z]{1,3}) (?P<name>.+?) (?P<hex>#[0-9a-fA-F]{6})(?: (?P<yarn>.*))?$")
RENDER_SCALE = 4  # 288 dpi: a 10 pt cell is 40 px, a 0.3 pt line is a clean edge
MAX_FILE_BYTES = 200 * 1024 * 1024  # a pattern PDF is a few MB; the Orca bag, all photos, is 18 MB
TEMPLATES = Path(__file__).parent / "templates"


@dataclass
class ImportResult:
    grid: np.ndarray | None  # (height, width) palette indexes; None until the prose supplies them
    palette: list[dict]  # chart-format entries: code, name, hex, yarn, use
    source: str
    kind: str  # oxs | csv | pixels | raster | pdf | graphghan-pdf
    regions: list[str] = field(default_factory=list)  # every grid found, as text, chosen first
    warnings: list[str] = field(default_factory=list)
    meta: dict = field(default_factory=dict)  # title and friends when the source carries them
    findings: list[Finding] = field(default_factory=list)  # where the readings disagree, and what looks off
    record: dict | None = None  # what was read and compared: `ext.graphghan.import` (#264)
    coded: bool = False  # the palette's codes are the pattern's or the person's own, not made up here

    @property
    def width(self) -> int:
        return 0 if self.grid is None else int(self.grid.shape[1])

    @property
    def height(self) -> int:
        return 0 if self.grid is None else int(self.grid.shape[0])

    @property
    def codes(self) -> list[str]:
        return [p["code"] for p in self.palette]

    @property
    def rows(self) -> list[str]:
        return [] if self.grid is None else rows_to_strings(self.grid, self.codes)

    @property
    def hexes(self) -> list[str]:
        return [p["hex"] for p in self.palette]


# ---------- helpers ----------


def _entries_from_toml(path: Path) -> list[dict]:
    return palette_entries(Palette.from_toml(path))


def _entries_from_hexes(hexes: list[str], names: list[str] | None = None) -> list[dict]:
    out = []
    for i, hx in enumerate(hexes):
        code = _code(i)
        name = names[i] if names and i < len(names) and names[i] else rc.name_colour(hx)
        out.append({"code": code, "name": name, "hex": hx, "yarn": {}, "use": ""})
    return out


def _code(i: int) -> str:
    """A, B, ..., Z, AA, AB, ...: 1-3 letters, never two that differ only by case."""
    letters = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        letters = chr(ord("A") + r) + letters
    return letters


def _indexes(samples: np.ndarray, palette: list[dict] | None) -> tuple[np.ndarray, list[dict], list[str]]:
    if palette is not None:
        return rc.snap_to_palette(samples, [p["hex"] for p in palette]), palette, []
    idx, hexes, warnings = rc.cluster_palette(samples)
    return idx, _entries_from_hexes(hexes), warnings


def _oxs_palette(text: str, names: list[str]) -> tuple[list[dict], bool]:
    """OXS palette items: `color` (RRGGBB), `name`, and `number`, which graphghan writes as the
    code (a floss system writes "DMC 310" there, so a number that is not a code is not used). Also
    whether the codes are the file's own."""
    root = ET.fromstring(text)
    items = sorted(
        (int(i.attrib["index"]), i.attrib) for i in root.find("palette") if int(i.attrib["index"]) != 0
    )
    hexes = ["#" + a["color"].lower() for _, a in items]
    numbers = [a.get("number", "") for _, a in items]
    entries = _entries_from_hexes(hexes, names)
    own = all(CODE_RE.match(n) for n in numbers) and len(set(numbers)) == len(numbers)
    if own:
        for entry, code in zip(entries, numbers, strict=True):
            entry["code"] = code
    return entries, own


def load_chart_png(path: str | Path, palette: Palette) -> np.ndarray:
    """The grid behind an imported pattern's design.py: chart.png, one pixel per cell."""
    return read_png(Image.open(path), palette_entries(palette))


def page_count(pdf_path: str | Path) -> int:
    return len(pdfium.PdfDocument(str(pdf_path)))


def render_page(pdf_path: str | Path, page_no: int, scale: int = RENDER_SCALE) -> Image.Image:
    """One page (1-based) as an RGB image; a page is about 8 megapixels at the default scale."""
    pdf = pdfium.PdfDocument(str(pdf_path))
    return pdf[page_no - 1].render(scale=scale).to_pil().convert("RGB")


def iter_pages(pdf_path: str | Path, scale: int = RENDER_SCALE) -> Iterator[tuple[int, Image.Image]]:
    """(page number, image) one page at a time, so a long PDF never sits in memory whole."""
    pdf = pdfium.PdfDocument(str(pdf_path))
    for i in range(len(pdf)):
        yield i + 1, pdf[i].render(scale=scale).to_pil().convert("RGB")


def page_texts(pdf_path: str | Path) -> list[str]:
    pdf = pdfium.PdfDocument(str(pdf_path))
    return [pdf[i].get_textpage().get_text_range().replace("\r\n", "\n") for i in range(len(pdf))]


def is_own_pdf(pdf_path: str | Path) -> bool:
    return pdfium.PdfDocument(str(pdf_path)).get_metadata_value("Creator") == "graphghan"


# ---------- our own PDF ----------


def read_key(texts: list[str]) -> list[dict]:
    """The palette from the key page(s): rows in the KEY_ROW grammar, parsed off their hex."""
    entries = []
    for text in texts:
        if not text.startswith(KEY_TITLE + "\n"):
            continue
        for line in text.splitlines()[1:]:
            m = KEY_RE.match(line.strip())
            if m:
                yarn = {"note": m.group("yarn")} if m.group("yarn") else {}
                entries.append(
                    {
                        "code": m.group("code"),
                        "name": m.group("name"),
                        "hex": m.group("hex"),
                        "yarn": yarn,
                        "use": "",
                    }
                )
    return entries


def stitch_own_pdf(pdf_path: str | Path) -> ImportResult:
    """Read a graphghan-made PDF back: tiles placed by their headers, palette from the key."""
    texts = page_texts(pdf_path)
    palette = read_key(texts)
    if not palette:
        raise ValueError(f"{pdf_path}: no key page in the graphghan layout")
    grid = None
    covered = None
    regions: list[str] = []
    warnings: list[str] = []
    for page_no, text in enumerate(texts, start=1):
        m = HEADER_RE.match(text)
        if not m:
            continue
        img = render_page(pdf_path, page_no)
        a, b, W, c, d, H = (int(m.group(g)) for g in ("a", "b", "W", "c", "d", "H"))
        if grid is None:
            grid = np.zeros((H, W), dtype=np.uint8)
            covered = np.zeros((H, W), dtype=bool)
        found = rc.find_regions(img)
        regions += [f"page {page_no} region {i + 1}: {r.describe()}" for i, r in enumerate(found)]
        if not found:
            raise ValueError(f"page {page_no}: header says a chart tile but no grid was found")
        region = found[0]
        if (region.cols, region.rows) != (b - a + 1, d - c + 1):
            raise ValueError(
                f"page {page_no}: header says {b - a + 1}x{d - c + 1} cells but the grid reads "
                f"{region.cols}x{region.rows}"
            )
        samples = rc.read_region(img, region)
        idx = rc.snap_to_palette(samples, [p["hex"] for p in palette])
        grid[H - d : H - c + 1, W - b : W - a + 1] = idx
        covered[H - d : H - c + 1, W - b : W - a + 1] = True
        warnings += [f"page {page_no}: {w}" for w in region.warnings]
    if grid is None:
        raise ValueError(f"{pdf_path}: no chart pages in the graphghan layout")
    if not covered.all():
        raise ValueError(f"{pdf_path}: {int((~covered).sum())} cells are on no chart page")
    title = pdfium.PdfDocument(str(pdf_path)).get_metadata_value("Title")
    return ImportResult(
        grid, palette, str(pdf_path), "graphghan-pdf", regions, warnings, {"title": title}, coded=True
    )


# ---------- any image or PDF ----------


class NoGridFound(ValueError):
    """No grid on any page (or the chosen one): the prose may still supply the chart."""


def _pick(
    candidates: list[tuple[int, int, rc.Region]],
    page: int | None,
    region: int | None,
) -> tuple[int, int, rc.Region]:
    if not candidates:
        raise NoGridFound("no grid found on any page")
    if page is not None:
        candidates = [c for c in candidates if c[0] == page]
        if not candidates:
            raise NoGridFound(f"no grid found on page {page}")
    if region is not None:
        by_index = [c for c in candidates if c[1] == region]
        if not by_index:
            raise ValueError(f"no region {region} (have 1..{max(c[1] for c in candidates)})")
        return by_index[0]
    return max(candidates, key=lambda c: c[2].cells)


def _crop(img: Image.Image, box: tuple[float, float, float, float] | None) -> tuple[Image.Image, int, int]:
    if box is None:
        return img, 0, 0
    x0, y0, x1, y1 = (
        int(round(v * s)) for v, s in zip(box, (img.width, img.height, img.width, img.height), strict=True)
    )
    return img.crop((x0, y0, x1, y1)), x0, y0


def read_raster(
    pages: Iterator[tuple[int, Image.Image]] | list[tuple[int, Image.Image]],
    render: Callable[[int], Image.Image],
    *,
    palette: list[dict] | None = None,
    cells: tuple[int, int] | None = None,
    page: int | None = None,
    region: int | None = None,
    box: tuple[float, float, float, float] | None = None,
) -> tuple[np.ndarray, list[dict], list[str], list[str], list[Finding]]:
    """Every grid on every page; the chosen one sampled and clustered or snapped. Pages arrive one
    at a time and are dropped after their grids are noted; `render(page_no)` brings the chosen
    one back, so memory holds one page however long the PDF is."""
    candidates = []
    descriptions = []
    for page_no, img in pages:
        if page is not None and page_no != page:
            continue
        cropped, ox, oy = _crop(img, box)
        for i, r in enumerate(rc.find_regions(cropped), start=1):
            if ox or oy:
                r = rc.Region([x + ox for x in r.xs], [y + oy for y in r.ys], r.noise, r.warnings)
            candidates.append((page_no, i, r))
            descriptions.append(f"page {page_no} region {i}: {r.describe()}")
    page_no, i, chosen = _pick(candidates, page, region)
    img = render(page_no)
    descriptions.insert(0, f"chosen: page {page_no} region {i}")
    samples = rc.read_region(img, chosen, cells)
    idx, entries, warnings = _indexes(samples, palette)
    # Someone who drew a box around the chart has seen its edges.
    edge = ev.edge_warning(np.asarray(img), chosen.bbox, chosen.pitch) if box is None else None
    warnings = [f"page {page_no}: {w}" for w in chosen.warnings] + warnings
    return idx, entries, descriptions, warnings, [edge] if edge else []


PIXEL_CHART_MAX = 512  # a 1-px-per-cell chart is at most this wide or tall; a picture of a chart is bigger


def _looks_like_pixels(img: Image.Image) -> bool:
    """A 1-px-per-cell chart is small and has no grid covering it; a picture of a chart is big, or
    has a grid over most of it."""
    if max(img.width, img.height) > PIXEL_CHART_MAX:
        return False
    regions = rc.find_regions(img)
    if not regions:
        return True
    x0, y0, x1, y1 = regions[0].bbox
    return (x1 - x0) * (y1 - y0) < 0.5 * img.width * img.height


def import_file(
    path: str | Path,
    *,
    palette_toml: str | Path | None = None,
    cells: tuple[int, int] | None = None,
    mode: str = "auto",
    page: int | None = None,
    region: int | None = None,
    box: tuple[float, float, float, float] | None = None,
    prose: dict | str | Path | None = None,
    rows_source: str = "auto",
) -> ImportResult:
    """Read the file into an ImportResult. `prose` is a prose.json document or its path; a
    graphghan-made PDF supplies its own when none is given. Where the picture and the written rows
    disagree the picture stands (`rows_source` auto), and `findings` asks; `written` and `grid` are the
    answer for every row at once."""
    if rows_source not in ("auto", "written", "grid"):
        raise ValueError(f"rows_source must be auto, written or grid, not {rows_source!r}")
    path = Path(path)
    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        raise ValueError(
            f"{path.name} is {size / 1_048_576:.0f} MB; the most import reads is {MAX_FILE_BYTES // 1_048_576} MB"
        )
    if isinstance(prose, (str, Path)):
        prose = pr.load_prose(prose)
    elif prose is not None:
        problems = pr.check_prose(prose)
        if problems:
            raise ValueError("prose.json: " + "; ".join(problems))
    result = _read_grid(
        path, palette_toml=palette_toml, cells=cells, mode=mode, page=page, region=region, box=box
    )
    if prose is None and result.kind == "graphghan-pdf" and rows_source != "grid":
        from .pdfself import prose_from_own_pdf  # local: pdfself imports this module

        prose = prose_from_own_pdf(path)
    if prose is not None:
        apply_prose(result, prose, rows_source)
    elif result.grid is not None:
        result.record = _record(result, [], ["picture"], None, rows_source)
    if result.grid is not None:
        result.findings += _likely_mistakes(result, prose or {})
    return result


def _likely_mistakes(result: ImportResult, doc: dict) -> list[Finding]:
    out = []
    if result.kind in ("raster", "pdf", "raster+rows", "pdf+rows"):  # colours read off a picture of a grid
        rows = [r for r in doc.get("written_rows") or [] if not r.get("error")]
        named = {code for r in rows for code, _ in r["runs"]}
        named |= {p["code"] for p in doc.get("palette") or [] if p.get("hex")}
        out += ev.small_colour_warnings(result.grid, result.palette, named)
    gauge, stated = result.meta.get("gauge"), result.meta.get("size_in")
    cell = {"cell": result.meta["cell"]} if result.meta.get("cell") else {}
    measured = {"gauge": {"unit": result.meta.get("unit")}, "chart": cell}
    if gauge and stated and size_derives(measured):
        size = ev.size_warning(result.width, result.height, gauge, stated)
        out += [size] if size else []
    return out


def _read_grid(
    path: Path,
    *,
    palette_toml: str | Path | None = None,
    cells: tuple[int, int] | None = None,
    mode: str = "auto",
    page: int | None = None,
    region: int | None = None,
    box: tuple[float, float, float, float] | None = None,
) -> ImportResult:
    palette = _entries_from_toml(Path(palette_toml)) if palette_toml else None
    suffix = path.suffix.lower()
    if suffix == ".oxs":
        text = path.read_text(encoding="utf-8")
        names, grid = read_oxs(text)
        coded = True
        if palette is None:
            palette, coded = _oxs_palette(text, names)
        return ImportResult(grid, palette, str(path), "oxs", coded=coded)
    if suffix == ".csv":
        if palette is None:
            raise ValueError("a CSV carries codes, not colours: pass --palette <pattern.toml>")
        return ImportResult(
            read_csv(path.read_text(encoding="utf-8"), palette), palette, str(path), "csv", coded=True
        )
    if suffix == ".pdf":
        if mode == "auto" and is_own_pdf(path):
            return stitch_own_pdf(path)
        try:
            idx, entries, regions, warnings, findings = read_raster(
                iter_pages(path),
                lambda n: render_page(path, n),
                palette=palette,
                cells=cells,
                page=page,
                region=region,
                box=box,
            )
        except NoGridFound as e:
            return ImportResult(None, [], str(path), "no-grid", [], [str(e)])
        return ImportResult(
            idx, entries, str(path), "pdf", regions, warnings, findings=findings, coded=palette is not None
        )
    if suffix in (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"):
        img = Image.open(path).convert("RGB")
        pixels = mode == "pixels" or (mode == "auto" and cells is None and _looks_like_pixels(img))
        if pixels:
            if palette is not None:
                return ImportResult(read_png(img, palette), palette, str(path), "pixels", coded=True)
            idx, hexes, warnings = rc.cluster_palette(np.asarray(img), radius=2.0)
            return ImportResult(idx, _entries_from_hexes(hexes), str(path), "pixels", [], warnings)
        try:
            idx, entries, regions, warnings, findings = read_raster(
                [(1, img)], lambda _n: img, palette=palette, cells=cells, region=region, box=box
            )
        except NoGridFound as e:
            return ImportResult(None, [], str(path), "no-grid", [], [str(e)])
        return ImportResult(
            idx, entries, str(path), "raster", regions, warnings, findings=findings, coded=palette is not None
        )
    raise ValueError(f"cannot import {path.name}: not a .pdf, .png/.jpg, .oxs or .csv file")


# ---------- the prose half ----------


def _match_palette(result: ImportResult, entries: list[dict]) -> list[str]:
    """Rewrite the grid's cluster indexes onto the prose palette's order. Entries with a hex claim
    the nearest cluster; without hexes the orders must simply agree. Returns warnings."""
    warnings: list[str] = []
    n_prose, n_grid = len(entries), len(result.palette)
    if n_prose == n_grid and all(e["hex"] for e in entries):
        grid_hexes = result.hexes
        d = np.linalg.norm(
            rc._to_lab(np.array([[int(h[i : i + 2], 16) for i in (1, 3, 5)] for h in grid_hexes]))[:, None, :]
            - rc._to_lab(np.array([[int(e["hex"][i : i + 2], 16) for i in (1, 3, 5)] for e in entries]))[
                None, :, :
            ],
            axis=2,
        )
        claim = [int(k) for k in d.argmin(axis=1)]  # each grid cluster's nearest prose entry
        if len(set(claim)) != n_grid:
            raise ValueError(
                "the key's colours do not pair one-to-one with the colours read off the chart: "
                + ", ".join(
                    f"{g} -> {entries[k]['code']} {entries[k]['hex']}"
                    for g, k in zip(grid_hexes, claim, strict=True)
                )
            )
        remap = np.array(claim, dtype=np.uint8)
        far = [g for g, k in zip(grid_hexes, claim, strict=True) if d[grid_hexes.index(g), k] > 25]
        if far:
            warnings.append(f"chart colours {far} are far from every key colour; check the key")
    elif n_prose == n_grid:
        warnings.append(
            "the key gives no colours; its entries were paired with the chart's colours in order of use"
        )
        remap = np.arange(n_grid, dtype=np.uint8)
    else:
        raise ValueError(
            f"the key has {n_prose} colours but the chart reads {n_grid}; add hex values to the key or fix the count"
        )
    result.grid = remap[result.grid]
    for k, e in enumerate(entries):
        if not e["hex"]:
            e["hex"] = result.palette[
                claim.index(k) if n_prose == n_grid and all(x["hex"] for x in entries) else k
            ]["hex"]
    result.palette = entries
    return warnings


def _covered(chart: dict, result: ImportResult, width: int, height: int) -> dict | None:
    """Which of the chart's rows and columns the picture shows, as display-order slices for row 1 at each
    corner, or None when nothing says. A partial picture (a strip of rows 1-10) is described by
    chart.pages[].rows/cols, which count from row 1's corner."""
    if (result.width, result.height) == (width, height):
        return dict.fromkeys(ev.CORNERS, (slice(0, height), slice(0, width)))
    for page in chart.get("pages") or []:
        rows, cols = page.get("rows"), page.get("cols")
        if not rows or not cols:
            continue
        r0, r1 = sorted(rows)
        c0, c1 = sorted(cols)
        if (c1 - c0 + 1, r1 - r0 + 1) != (result.width, result.height) or r1 > height or c1 > width:
            continue
        return {
            corner: (
                slice(height - r1, height - r0 + 1) if corner.startswith("bottom") else slice(r0 - 1, r1),
                slice(width - c1, width - c0 + 1) if corner.endswith("right") else slice(c0 - 1, c1),
            )
            for corner in ev.CORNERS
        }
    return None


def _match_by_rows(result: ImportResult, entries: list[dict], pairing: dict[int, int], known, ground) -> None:
    """Rewrite the picture's colour clusters onto the key, as `evidence.compare` paired them; hexes come
    from the chart. `known` pairs are the key's own (their hexes agree). A colour with no place in the key
    stays one of its own: a second colour the rows give the same code, or a shaped piece's ground."""
    palette = [dict(e) for e in entries]
    remap = np.zeros(len(result.palette), dtype=np.uint8)
    shares = np.bincount(result.grid.ravel(), minlength=len(result.palette))
    placed: dict[int, int] = {}  # the key's colour -> the picture's
    for g in sorted(pairing, key=lambda g: (g not in known, -shares[g])):
        placed.setdefault(pairing[g], g)
    for g, own in enumerate(result.palette):
        if g in placed.values() or not shares[g]:
            continue
        near = [
            k
            for k, e in enumerate(palette)
            if k not in placed and e.get("hex") and _near(e["hex"], own["hex"])
        ]
        if near:  # in the key, though no row uses it
            placed[near[0]] = g
            continue
        remap[g] = len(palette)
        use = "no stitch" if g == ground else own["use"]
        palette.append({**own, "code": _spare_code([p["code"] for p in palette]), "use": use})
    for k, g in placed.items():
        remap[g] = k
        shown = result.palette[g]["hex"]
        if not palette[k].get("hex"):
            palette[k]["hex"] = shown
        elif palette[k]["hex"].lower() != shown.lower():
            result.warnings.append(
                f"key colour {palette[k]['code']} is {palette[k]['hex']}, the chart shows {shown}"
            )
    result.grid = remap[result.grid]
    result.palette = palette
    _fill_hexes(result)


def _fill_hexes(result: ImportResult) -> None:
    for e in result.palette:
        if not e.get("hex"):  # a colour the picture does not show (a strip of the chart): placeholder
            e["hex"] = _placeholder_hex([x["hex"] for x in result.palette if x.get("hex")])
            result.warnings.append(
                f"key colour {e['code']} ({e['name']}) is on no row the picture shows and has no hex; "
                f"placeholder {e['hex']} written, fill it in"
            )


def _spare_code(taken: Iterable[str]) -> str:
    used = {c.lower() for c in taken}
    return next(c for c in (_code(i) for i in range(26 * 27)) if c.lower() not in used)


PLACEHOLDERS = ("#ff00ff", "#00ffff", "#ffff00", "#ff8000", "#8000ff", "#00ff80", "#ff0080", "#0080ff")


def _lab(hexes: list[str]) -> np.ndarray:
    return rc._to_lab(np.array([[int(h[i : i + 2], 16) for i in (1, 3, 5)] for h in hexes]))


NEAR = 20  # in Lab: two readings of one yarn's colour, on a screen and on paper


def _near(a: str, b: str) -> bool:
    return bool(np.linalg.norm(_lab([a]) - _lab([b])) <= NEAR)


def _by_hex(shown: list[str], entries: list[dict]) -> dict[int, int]:
    """The picture's colours that the key's own hexes name, where only one of them can be meant."""
    keyed = [k for k, e in enumerate(entries) if e.get("hex")]
    if not keyed:
        return {}
    far = np.linalg.norm(_lab(shown)[:, None] - _lab([entries[k]["hex"] for k in keyed])[None], axis=2)
    out = {}
    for g, row in enumerate(far):
        order = row.argsort()
        clear = len(row) == 1 or row[order[1]] >= row[order[0]] + 15
        if row[order[0]] <= NEAR and clear and far[:, order[0]].argmin() == g:
            out[g] = keyed[int(order[0])]
    return out


def _placeholder_hex(taken: list[str]) -> str:
    """A loud colour no other palette entry is near, so a placeholder is never mistaken for real."""
    have = (
        np.array([[int(h[i : i + 2], 16) for i in (1, 3, 5)] for h in taken]) if taken else np.zeros((0, 3))
    )
    for cand in PLACEHOLDERS:
        c = np.array([[int(cand[i : i + 2], 16) for i in (1, 3, 5)]])
        if not len(have) or np.linalg.norm(rc._to_lab(have) - rc._to_lab(c), axis=1).min() > 20:
            return cand
    return PLACEHOLDERS[-1]


def _ground(result: ImportResult, no_stitch: str | None) -> int | None:
    """The picture's colour that may be a shaped piece's ground: the one the prose names, or the one in at
    least three of the four corners when it leaves every row one unbroken run (as the phone decides it)."""
    g = result.grid
    if no_stitch:
        far = np.linalg.norm(_lab(result.hexes) - _lab([no_stitch]), axis=1)
        if far.min() <= NEAR:
            return int(far.argmin())
    corners = [int(g[y, x]) for y in (0, -1) for x in (0, -1)]
    ground = next((c for c in corners if corners.count(c) >= 3), None)
    if ground is None:
        return None
    for row in g:
        stitched = np.flatnonzero(row != ground)
        if not len(stitched) or stitched[-1] - stitched[0] + 1 != len(stitched):
            return None
    return ground


def apply_prose(result: ImportResult, doc: dict, rows_source: str = "auto") -> None:
    """Fold the prose into the result: metadata, the palette paired with the key, and the written rows as
    a second reading of the chart. The picture stands where they disagree, unless `written` says
    otherwise."""
    result.meta.update(pr.meta_from_prose(doc))
    entries = pr.palette_entries(doc)
    chart = doc.get("chart") or {}
    row1 = chart.get("row1", "bottom-right")
    result.meta["row1"] = row1
    # A row its reader gave up on is left out and counted, as on the phone.
    rows = [r for r in doc.get("written_rows") or [] if not r.get("error")]
    lost = [r.get("row") for r in doc.get("written_rows") or [] if r.get("error")]
    result.meta["rows_unread"] = len(lost)
    result.meta["unread_rows"] = frozenset(n for n in lost if type(n) is int and n > 0)
    if unread := result.meta["rows_unread"]:
        many = "1 written row" if unread == 1 else f"{unread} written rows"
        result.warnings.append(f"{many} couldn't be read and took no part")
    if result.grid is None:
        if rows_source == "grid":
            return  # the caller asked for the grid and there is none: leave the no-grid result as it is
        _rows_alone(result, entries, chart, rows, row1)
        result.record = _record(result, rows, ["rows"], None, rows_source)
        return
    if rows:
        _apply_rows(result, chart, rows, entries, rows_source)
    else:
        if entries and not result.coded:
            result.warnings += _match_palette(result, entries)
        elif entries:
            _names_by_code(result, entries)
        result.record = _record(result, rows, ["picture"], None, rows_source)
    if chart.get("no_stitch"):
        for p in result.palette:
            if p["hex"] and p["hex"].lower() == chart["no_stitch"].lower():
                p["use"] = p["use"] or "no stitch"


def _apply_rows(
    result: ImportResult, chart: dict, rows: list[dict], entries: list[dict], rows_source
) -> None:
    row1 = result.meta["row1"]
    width, height = chart.get("width") or result.width, chart.get("height") or result.height
    shown = _covered(chart, result, width, height)
    size = (height, width) if shown else (result.height, result.width)
    if shown is None:
        result.warnings.append(
            f"the pattern gives {width} x {height} cells and the picture has {result.width} x {result.height}; "
            "if it shows only part of the chart, say which in chart.pages"
        )
    used = dict.fromkeys(code for r in rows for code, _ in r["runs"])
    if not entries:
        # No key to go by: the rows' own codes are the names, and the picture gives each its colour.
        entries = [{"code": c, "name": c, "hex": None, "yarn": {}, "use": ""} for c in used]
    # The rows speak in the picture's codes only when those came with the picture and hold them all.
    same = result.coded and set(used) <= set(result.codes)
    codes = result.codes if same else [e["code"] for e in entries]
    known = {g: g for g in range(len(codes))} if same else _by_hex(result.hexes, entries)
    compared = ev.compare(
        result.grid,
        rows,
        codes,
        row1,
        colours=[f"{p['code']} ({p['hex']})" for p in result.palette] if result.coded else result.hexes,
        ground=_ground(result, chart.get("no_stitch")),
        size=size,
        shown=shown,
        unread=result.meta["rows_unread"],
        unread_rows=result.meta["unread_rows"],
        expected=known,
        hexed=frozenset(range(len(codes)) if same else (k for k, e in enumerate(entries) if e.get("hex"))),
    )
    result.findings += compared.findings
    result.record = _record(result, rows, ["picture", "rows"], compared, rows_source)
    result.meta["checked_against_grid"] = True
    result.meta["cross_check"] = _cross_check_line(result.record)
    if shown and size != (result.height, result.width):
        ys, _ = shown[row1]
        result.meta["cross_check"] += f" (the picture shows {ys.stop - ys.start} of the {height} rows)"

    # The rows' code -> the index it has in the palette the chart ends up with.
    if result.coded:
        _names_by_code(result, entries)
        # With one set of codes every colour has its own, the ones this picture does not show too.
        index = {codes[k]: g for g, k in (known if same else compared.pairing).items()}
    elif compared.pairing or rows_source == "written":
        _match_by_rows(result, entries, compared.pairing, known, compared.ground)
        index = {code: k for k, code in enumerate(codes)}
    else:  # nothing says which colour is which, so the picture keeps its own names
        result.warnings.append(
            "the key's colours couldn't be matched to the picture's; name them in pattern.toml"
        )
        index = {}
    _choose(result, rows, index, (height, width), shown, row1, rows_source)


def _choose(
    result: ImportResult, rows, index: dict[str, int], size, shown, row1: str, rows_source: str
) -> None:
    """Which reading the chart is made of: the picture, the written rows, or, when the picture shows only
    part of the chart, the picture where it shows it and the rows elsewhere."""
    height, width = size
    strip = shown is not None and (height, width) != (result.height, result.width)
    result.meta["stands"] = "picture"
    if rows_source == "grid" or (rows_source == "auto" and not strip):
        return
    whole = next((f for f in result.findings if f.severity == "ask" and "row" not in f.where), None)
    if whole and (rows_source == "auto" or whole.code in ("src.corner", "src.direction")):
        how = {
            "src.corner": "set chart.row1 to that corner in prose.json and run it again, or pass --rows grid",
            "src.direction": "the picture has every row the right way round, so pass --rows grid",
        }.get(whole.code, "the picture shows only part of the chart, so pass --rows written or --rows grid")
        raise ValueError(f"{whole.message} To go on, {how}")
    codes = list(index)
    if not codes:
        raise ValueError("written rows: none of them could be matched to the picture's colours")
    if rows_source == "auto":
        ys, xs = shown[row1]
        inside = {n for n in range(1, height + 1) if ys.start <= pr.grid_row(n, height, row1) < ys.stop}
        if (xs.start, xs.stop) == (0, width):
            # The picture has these rows whole, so what is written for them does not matter here.
            rows = [r for r in rows if r["row"] not in inside]
            rows += [{"row": n, "runs": [[codes[0], width]]} for n in sorted(inside)]
        elif asked := sorted(inside & set(result.record["rows_disagree"])):
            names = ", ".join(map(str, asked))
            raise ValueError(
                f"the picture shows only part of each row, and the written rows differ from it in row {names}: "
                "pass --rows written or --rows grid, or correct prose.json"
            )
    written, problems = pr.written_to_grid(rows, codes, width, height, row1)
    if problems:
        raise ValueError("written rows: " + "; ".join(problems))
    written = np.array([index[c] for c in codes], dtype=np.uint8)[written]
    if rows_source == "auto":
        written[shown[row1]] = result.grid
    result.meta["stands"] = "both" if rows_source == "auto" else "rows"
    result.grid = written
    result.kind += "+rows"
    if not result.coded:  # a colour only the picture had
        keep = [i for i in range(len(result.palette)) if i < len(codes) or (written == i).any()]
        result.palette = [result.palette[i] for i in keep]
        remap = np.zeros(max(keep) + 1, dtype=np.uint8)
        remap[keep] = np.arange(len(keep))
        result.grid = remap[written]


def _cross_check_line(record: dict) -> str:
    if record.get("problem"):
        return f"{record['rows_total']} written rows, not compared with the chart: {record['problem']}"
    unread = f", {record['rows_unread']} couldn't be read" if record["rows_unread"] else ""
    return (
        f"{record['rows_total']} written rows, {len(record['rows_disagree'])} disagree with the chart{unread}"
    )


def _record(result: ImportResult, rows: list[dict], readings, compared, rows_source: str) -> dict:
    """`ext.graphghan.import`: the phone's `ImportRecord` keys, what was read, and what a person settled."""
    unread = result.meta.get("rows_unread", 0)
    asked = sorted({f.where["row"] for f in compared.findings if "row" in f.where}) if compared else []
    whole = " ".join(f.message for f in compared.findings if "row" not in f.where) if compared else ""
    # As on the phone, how far the check got from row 1. A row that was asked about without being compared
    # does not stop it, and nor do as many gaps as there are rows nobody could read.
    lost = result.meta.get("unread_rows", frozenset())
    reached, gaps, numbers = 0, unread - len(lost), {r["row"] for r in rows}
    if compared and compared.compared and not whole:
        height = max(result.height, *compared.compared)
        known = {n for n in (*compared.compared, *asked, *lost) if n <= height}
        for n in range(1, max(known) + 1):
            if n not in known:
                if n in numbers or not gaps:
                    break
                gaps -= 1
            reached = n
    total = len(rows) + unread
    done = whole or (reached and not [n for n in numbers if n > reached and n not in asked])
    if any(r.get("total") is not None for r in rows):
        readings = [*readings, "totals"]
    if result.meta.get("size_in"):
        readings = [*readings, "size"]
    record = {
        "source": Path(result.source).suffix.lstrip(".").lower(),
        "grid": "picture" in readings,
        "check": ("finished" if done else "stopped") if compared or unread else "none",
        "rows_checked": min(reached, total),
        "rows_total": total,
        "rows_disagree": asked,
        "rows_unread": unread,
        "gauge_printed": "gauge" in result.meta,
        "readings": readings,
        "rows_answered": asked if rows_source != "auto" else [],
    }
    if whole:
        record["problem"] = whole
    return record


def _rows_alone(result: ImportResult, entries: list[dict], chart: dict, rows: list[dict], row1: str) -> None:
    """No picture of the chart anywhere: the written rows are the chart, checked by nothing but
    their own totals, and every colour must come from the key."""
    if not rows:
        raise ValueError(
            "no grid was found on any page and the prose has no written rows: nothing to build a chart from"
        )
    width, height = chart.get("width"), chart.get("height")
    if not width or not height:
        raise ValueError(
            "no grid was found on any page: chart.width and chart.height must be given with the written rows"
        )
    missing = [e["code"] for e in entries if not e.get("hex")]
    if not entries or missing:
        raise ValueError(
            f"no picture to take colours from: give every key colour a hex ({', '.join(missing) or 'no key at all'})"
        )
    written, problems = pr.written_to_grid(rows, [e["code"] for e in entries], width, height, row1)
    if problems:
        raise ValueError("written rows: " + "; ".join(problems))
    result.grid = written
    result.palette = entries
    result.kind = "rows"
    result.warnings = [w for w in result.warnings if not w.startswith("no grid found")]
    result.meta["cross_check"] = f"{len(rows)} written rows; no picture of the chart to check them against"
    result.meta["checked_against_grid"] = False


def _names_by_code(result: ImportResult, entries: list[dict]) -> None:
    """Codes came with the file (OXS, CSV, --palette, our own PDF): add names and yarn by code."""
    by_code = {e["code"]: e for e in entries}
    for p in result.palette:
        e = by_code.get(p["code"])
        if e:
            p["name"] = e["name"] or p["name"]
            p["yarn"] = e["yarn"] or p["yarn"]
            p["use"] = e["use"] or p["use"]


def stage_dir(repo_root: Path, source: Path) -> Path:
    return repo_root / "build" / "import" / source.stem


def stage_request(source: Path, result: ImportResult, into: Path, repo_root: Path) -> Path:
    """First run on a foreign file: rendered pages, their text, what the grid read, and what the
    skill must write into prose.json. Returns the staging folder."""
    folder = stage_dir(repo_root, source)
    (folder / "pages").mkdir(parents=True, exist_ok=True)
    texts: list[str] = []
    hints: list[str] = []
    boxes: dict[str, list[dict]] = {}

    def note_boxes(page_no: int, img: Image.Image) -> None:
        """Rows drawn as coloured boxes: their colours in order, at the saved image's half scale."""
        bands = rc.box_rows(img)
        if sum(1 for b in bands if b["label"]) >= 2:
            boxes[str(page_no)] = [
                {
                    "y": b["y"] // 2,
                    "h": b["h"] // 2,
                    "label": b["label"],
                    "boxes": [{"x": x["x"] // 2, "w": x["w"] // 2, "hex": x["hex"]} for x in b["boxes"]],
                }
                for b in bands
            ]
            hints.append(
                f"- page {page_no}: rows drawn as coloured boxes ({sum(1 for b in bands if b['label'])} rows)"
            )

    if source.suffix.lower() == ".pdf":
        texts = page_texts(source)
        for i, img in iter_pages(source):
            img.resize((img.width // 2, img.height // 2)).save(folder / "pages" / f"p{i:02d}.png")
            (folder / "pages" / f"p{i:02d}.txt").write_text(texts[i - 1], encoding="utf-8")
            low = texts[i - 1].lower()
            found = [
                w for w in ("key", "gauge", "hook", "row 1", "materials", "finished", "measure") if w in low
            ]
            if found:
                hints.append(f"- page {i}: mentions {', '.join(found)}")
            note_boxes(i, img)
    else:
        img = Image.open(source).convert("RGB")
        img.save(folder / "pages" / "p01.png")
        note_boxes(1, img.resize((img.width * 2, img.height * 2)))
    if boxes:
        (folder / "boxes.json").write_text(json.dumps(boxes, indent=1), encoding="utf-8")
    (folder / "grid.json").write_text(
        json.dumps(
            {
                "source": str(source),
                "width": result.width or None,
                "height": result.height or None,
                "palette": result.palette,
                "rows": result.rows or None,
                "regions": result.regions,
                "warnings": result.warnings,
            },
            indent=1,
        ),
        encoding="utf-8",
    )
    schema = Path(__file__).resolve().parents[2] / "schema" / "import-prose.schema.json"
    grid_line = (
        f"The grid reader found a {result.width} x {result.height} chart with {len(result.palette)} colours "
        "(see grid.json)."
        if result.grid is not None
        else "The grid reader found no chart on any page, so the written rows will be the chart: give"
        " `chart.width` and `chart.height` and a hex for every key colour."
    )
    request = (
        [
            f"# Import request: {source.name}",
            "",
            f"{grid_line} What it cannot read is the prose. Write `{folder / 'prose.json'}` in the",
            "`graphghan-import/1` shape (the contract is `.claude/skills/graphghan/references/import.md`;",
            f"the schema is `{schema}`), then run the same `graphghan import ... --into {into.name}` again.",
            "",
            "Read from the pages:",
            "",
            "- the colour key: every colour as the pattern names it, with its hex if printed or shown;",
            "- gauge (stitches and rows over a length), hook, yarn weight, finished size, title, designer;",
            "- the written rows, if the pattern has them: every row, runs in working order exactly as printed, and",
            "  the corner the chart's row 1 starts in (`chart.row1`), read off the chart's own numbering;",
            "- setup notes and colour notes worth keeping.",
            "",
            "Do not fix a row whose numbers do not add up: transcribe it as printed and let the import report it.",
            "",
            "Pages:",
            "",
        ]
        + (hints or ["- (no page mentions a key, gauge, or row 1 by word; look at the images)"])
        + (
            [
                "",
                "Rows drawn as coloured boxes: `boxes.json` lists, per page, every band of boxes with each box's",
                "colour in order (positions in the saved page images' pixels). A band with `label` true starts a",
                "row; one without continues the row above. Read the count printed in each box and pair it with",
                "that box's colour, in order, to make the row's runs; the colours are the key's hexes.",
            ]
            if boxes
            else []
        )
        + [
            "",
            f"Page images: `{folder / 'pages'}` (p01.png ...), text beside each as pNN.txt.",
        ]
    )
    (folder / "request.md").write_text("\n".join(request) + "\n", encoding="utf-8")
    return folder


# ---------- the pattern folder ----------


def document(result: ImportResult, slug: str, title: str) -> dict:
    """A minimal chart document for validation before anything is written."""
    rows = result.rows
    return {
        "schema": 2,
        "pattern": {"id": slug, "title": title, "version": "0.1.0"},
        "chart": {
            "id": chart_id(result.codes, rows, dict(TECHNIQUE_ROWS)),
            "width": result.width,
            "height": result.height,
        },
        "palette": result.palette,
        "rows": rows,
        "gauge": {"stitches": 14, "rows": 16, "over": {"value": 4, "unit": "in"}},
        "technique": dict(TECHNIQUE_ROWS),
    }


def problems(result: ImportResult, slug: str = "import", title: str = "Import") -> list[str]:
    out = validate_document(document(result, slug, title))
    used = set(int(v) for v in np.unique(result.grid))
    if not used <= set(range(len(result.palette))):
        out.append(
            f"grid uses palette indexes {sorted(used)} beyond the {len(result.palette)}-colour palette"
        )
    return out


def _toml_str(s: str) -> str:
    return json.dumps(s)


def pattern_toml(result: ImportResult, slug: str, title: str, source: str) -> str:
    meta = result.meta
    bottom = result.grid[-1]
    first = result.codes[int(np.bincount(bottom).argmax())]
    w, h = result.width, result.height
    stitch = meta.get("stitch", "sc")
    gauge = meta.get("gauge") or (3.5, 4.0)
    placeholder = "gauge" not in meta
    size = meta.get("size_in") or (round(w / gauge[0], 1), round(h / gauge[1], 1))
    lines = [
        "[pattern]",
        f"slug = {_toml_str(slug)}",
        f"title = {_toml_str(title)}",
        f"dedication = {_toml_str(meta.get('dedication', ''))}",
        f"quote = {_toml_str(meta.get('quote', ''))}",
        f"version = {_toml_str(meta.get('version', '0.1.0'))}",
        f"stitch = {_toml_str(stitch)}",
        f"size_in = [{size[0]}, {size[1]}]"
        + ("  # IMPORTED: at the placeholder gauge below" if placeholder and "size_in" not in meta else ""),
        f"hook = {_toml_str(meta.get('hook', ''))}" + ("" if meta.get("hook") else "  # IMPORTED: fill me"),
        f"yarn_weight = {_toml_str(meta.get('yarn_weight', ''))}"
        + ("" if meta.get("yarn_weight") else "  # IMPORTED: fill me"),
        f"first_row_color = {_toml_str(first)}",
        f"author = {_toml_str(meta.get('author', ''))}"
        + ("" if meta.get("author") else "  # IMPORTED: the source pattern's designer"),
        f"license = {_toml_str(meta.get('license', ''))}",
    ]
    for key in ("craft", "terms", "language"):
        if meta.get(key):
            lines.append(f"{key} = {_toml_str(meta[key])}")
    lines += [
        "",
        f"# Imported from {source}. The chart lives in chart.png (one pixel per cell).",
    ]
    if placeholder:
        lines.append("# The gauge below is a placeholder until the source's own gauge is written in.")
    lines += ["[gauge]", f"{stitch} = [{gauge[0]}, {gauge[1]}]", ""]
    if meta.get("boundary") or meta.get("stitch_name") or meta.get("unit"):
        lines.append(f"[stitch.{stitch}]")
        if meta.get("stitch_name"):
            lines.append(f"name = {_toml_str(meta['stitch_name'])}")
        b = meta.get("boundary") or {}
        if b:
            lines.append(f"boundary = {_toml_str(b['kind'])}")
            lines.append(f"chain = {int(b['chain'])}")
            if "counts_as_stitch" in b:
                lines.append(f"counts_as_stitch = {'true' if b['counts_as_stitch'] else 'false'}")
            if b.get("color"):
                lines.append(f"chain_color = {_toml_str(b['color'])}")
        if meta.get("unit"):
            lines.append(f"unit = {_toml_str(meta['unit'])}")
        lines.append("")
    for p in result.palette:
        yarn = p.get("yarn") or {}
        lines += [
            "[[colors]]",
            f"code = {_toml_str(p['code'])}",
            f"name = {_toml_str(p['name'])}",
            f"hex = {_toml_str(p['hex'])}",
        ]
        if len(yarn) == 1 and "note" in yarn:
            lines.append(f"yarn = {_toml_str(yarn['note'])}")
        elif yarn:
            lines.append("yarn = { " + ", ".join(f"{k} = {_toml_str(v)}" for k, v in yarn.items()) + " }")
        else:
            lines.append('yarn = ""')
        lines += [f"use = {_toml_str(p.get('use', ''))}", ""]
    notes = meta.get("notes") or {}
    lines += ["[notes]"]
    for key in ("setup", "colors"):
        items = notes.get(key) or []
        lines.append(f"{key} = [" + ", ".join(_toml_str(x) for x in items) + "]")
    lines += ["", "[publish]", f'charts = [["final", {_toml_str(stitch)}]]', ""]
    for sec in meta.get("instructions") or []:
        lines += [
            "[[instructions]]",
            f"title = {_toml_str(sec['title'])}",
            f"text = {_toml_str(sec['text'])}",
            "",
        ]
    return "\n".join(lines)


def _answers(questions: list[Finding]) -> str:
    codes = {f.code for f in questions}
    if "src.corner" in codes:
        return "Look where row 1 starts. If the corner is wrong, set `chart.row1` in `prose.json` and run it again."
    if "src.direction" in codes:
        return "If the pattern is worked without turning, the picture is right and there is nothing to do."
    return (
        "Look at the source for each. `--rows written` takes the written rows for all of them, and\n"
        "`--rows grid` the picture."
    )


def report_md(result: ImportResult, folder: Path, title: str) -> str:
    lines = [
        f"# Import report: {title}",
        "",
        f"Source: `{result.source}` ({result.kind}). If this is someone else's pattern, this folder is",
        "for your own use and must not be committed or published.",
        "",
        f"Chart: {result.width} columns x {result.height} rows, {len(result.palette)} colours.",
        "",
        "## Palette",
        "",
    ]
    counts = np.bincount(result.grid.ravel(), minlength=len(result.palette))
    for i, p in enumerate(result.palette):
        lines.append(f"- `{p['code']}` {p['name']} {p['hex']}: {int(counts[i]):,} cells")
    stands = result.meta.get("stands")
    if result.meta.get("cross_check"):
        how = {
            None: "the written rows are the chart; there was no picture to check them against",
            "picture": "the picture is the chart; the written rows were the check",
            "rows": "the written rows are the chart; the picture was the check",
            "both": "the picture is the chart where it shows it, and the written rows elsewhere",
        }[stands]
        lines += ["", "## Written rows", "", f"- {result.meta['cross_check']} ({how})"]
    questions = [f for f in result.findings if f.severity == "ask"]
    if questions:
        lines += ["", "## Questions", ""] + [f"- {f.message}" for f in questions] + ["", _answers(questions)]
        as_is = {
            "rows": "as written",
            "both": "as drawn where the picture shows it, and as written elsewhere",
        }
        lines.append(f"The chart in this folder is {as_is.get(stands, 'as drawn')}.")
    if result.meta.get("uncertain"):
        lines += ["", "## The reader was unsure of", ""] + [f"- {u}" for u in result.meta["uncertain"]]
    if result.regions:
        lines += ["", "## Grids found", ""] + [f"- {r}" for r in result.regions]
    notes = result.warnings + [f.message for f in result.findings if f.severity != "ask"]
    lines += ["", "## Warnings", ""] + ([f"- {w}" for w in notes] or ["- none"])
    lines += [
        "",
        "## Next",
        "",
        f"- `uv run graphghan render {folder.name}` then `uv run graphghan check {folder.name}`",
    ]
    return "\n".join(lines) + "\n"


def write_pattern(
    result: ImportResult, into: str | Path, title: str | None = None, force: bool = False
) -> Path:
    """Validate and write the pattern folder. Returns the folder."""
    folder = Path(into)
    slug = folder.name
    title = title or result.meta.get("title") or slug.replace("-", " ").title()
    bad = problems(result, slug, title)
    if bad:
        raise ValueError("import failed validation: " + "; ".join(bad))
    if folder.exists() and not force:
        raise FileExistsError(f"{folder} exists; pass --force to overwrite its files")
    (folder / "tests").mkdir(parents=True, exist_ok=True)
    (folder / "pattern.toml").write_text(pattern_toml(result, slug, title, Path(result.source).name))
    rgb = [tuple(int(p["hex"][i : i + 2], 16) for i in (1, 3, 5)) for p in result.palette]
    chart_png(result.grid, rgb, folder / "chart.png")
    subs = {"title": title, "sha": rows_sha256(result.rows)}
    (folder / "design.py").write_text((TEMPLATES / "import-design.py.tmpl").read_text().format(**subs))
    (folder / "tests" / "test_design.py").write_text(
        (TEMPLATES / "import-test_design.py.tmpl").read_text().format(**subs)
    )
    if result.record is not None:
        kept = {"rows_sha256": subs["sha"], "record": result.record}
        (folder / IMPORT_FILE).write_text(json.dumps(kept, indent=1) + "\n", encoding="utf-8")
    (folder / "import-report.md").write_text(report_md(result, folder, title))
    (folder / "CHANGELOG.md").write_text(f"# {slug}\n\n## 0.1.0\nImported from {Path(result.source).name}.\n")
    return folder


def check_folder(folder: Path, repo_root: Path) -> tuple[bool, str]:
    """Render the folder's dist and run its tests; (ok, output)."""
    from .cli import main  # local import: cli imports this module

    ok = main(["render", str(folder)]) == 0
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", str(folder / "tests")],
        cwd=repo_root,
        capture_output=True,
        text=True,
    )
    ok = ok and r.returncode == 0
    return ok, r.stdout + r.stderr


def remove_folder(folder: Path) -> None:
    shutil.rmtree(folder, ignore_errors=True)
