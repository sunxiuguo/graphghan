# Importing a pattern someone else wrote

`graphghan import` splits the work by what each side is good at (spec: `docs/superpowers/specs/2026-09-19-pattern-pdf-import-export-design.md` §5–6). Code reads the grid: it finds the chart on the page, samples every cell, clusters the colours. You read the prose: the colour key, the gauge and sizes, the title, and the written rows, and hand them back as one JSON document. The picture and the written rows are two readings of one chart: where they differ the picture stands and the import asks.

## The two runs

    uv run graphghan import <file.pdf|png|jpg> --into <slug>

1. **First run.** The grid is read and the prose is not. The command writes `build/import/<stem>/`:
   `pages/pNN.png` (every page as an image), `pages/pNN.txt` (its text), `grid.json` (what the
   grid reader found: size, colours, run strings, every grid on every page), and `request.md`
   (what to read, and which pages mention a key, gauge or row 1). It stops with
   `waiting for build/import/<stem>/prose.json`.
2. **You write `prose.json`** (below). Look at the page images `request.md` names; the text files
   are there for copying numbers, not for trusting layout.
3. **Second run.** The same command, unchanged. It picks up the staged `prose.json`, compares
   every written row with the picture, and writes the pattern folder with the picture's rows. Read
   `patterns/<slug>/import-report.md`, its Questions first, before saying anything is done.

`--grid-only` skips the prose (placeholders in `pattern.toml`); `--rows written` and
`--rows grid` answer every question at once, for the written rows or for the picture; `--prose <path>` names a document somewhere else. A chart that is an
image on a web page goes in as the image, with `--prose` written from the page's text.

## `prose.json`

Schema `graphghan-import/1` (`schema/import-prose.schema.json`). Every field but `schema` is
optional; leave out what the pattern does not say. Never invent a hex, a gauge or a row.

```json
{
  "schema": "graphghan-import/1",
  "pattern": {"title": "Orca Bag", "author": "Jin", "terms": "US", "craft": "crochet"},
  "gauge": {"stitches": 20, "rows": 20, "over": {"value": 10, "unit": "cm"},
            "stitch": "sc", "stitch_name": "single crochet", "hook": "3 mm",
            "yarn_weight": "aran", "boundary": {"kind": "turn", "chain": 1}},
  "finished_size": {"width": 40, "height": 16, "unit": "cm"},
  "palette": [
    {"code": "A", "name": "Black", "hex": "#201b18", "key_label": "Black",
     "yarn": {"brand": "Wolle Rödel", "line": "Cotton Universal"}},
    {"code": "B", "name": "White", "hex": "#ffffff", "key_label": "White"}
  ],
  "chart": {"width": 29, "height": 77, "row1": "bottom-right",
            "pages": [{"page": 9, "region": 1}], "no_stitch": "#a4dade"},
  "written_rows": [
    {"row": 1, "side": "RS", "page": 17, "text": "R 1 [←]: (Black) ch 10, from the second stitch from the hook, 9 sc [9]",
     "runs": [["A", 9]], "total": 9},
    {"row": 2, "side": "WS", "page": 17, "text": "R 2 [→]: (Black) ch 1, turn, 1 inc, 7 sc, (White) 1 inc [11]",
     "runs": [["A", 9], ["B", 2]], "total": 11}
  ],
  "notes": {"setup": ["Start from the bottom; odd rows are RS and read right to left."]},
  "uncertain": ["row 30 wraps onto a second line; count read as 15"]
}
```

### The key → `palette`

- `code` is the letter the pattern uses; when it uses names ("agave", "Main Color") give `A`,
  `B`, `C`… in key order and put the name in `key_label`. Codes are 1–3 letters.
- `hex` only when the key prints one or shows a swatch you can read. Without hexes the import
  pairs the key's entries with the chart's colours in order of use and says so.
- A colour on the chart that is background rather than a stitch (the cyan around a shaped
  piece) goes in `chart.no_stitch`, not in the palette.

### Gauge, sizes, title

As printed, in the pattern's own units: `over` may be `4 in` or `10 cm`. `stitch` is the gauge
key (`sc`, `hdc`, `dc`); `stitch_name` the words. `boundary` is the turning chain when the
pattern states one. `finished_size` likewise in the pattern's units.

### The written rows

- One entry per row, `row` as numbered, `runs` in **working order exactly as printed**, `text`
  the line verbatim, `page` where it is, `total` the count the pattern prints for that row if any.
- "(agave) x 85, (terra) x 19" → `[["A", 85], ["B", 19]]`. "8sc in c1, 1sc in c2, 8sc in c1" →
  `[["A", 8], ["B", 1], ["A", 8]]`. "Rows 9–10: 3 c1, 11 c2, 3 c1" → two entries. "sc across in
  color 1" → one run of the row's width. An `inc` is one extra stitch in that colour; a `dec`
  is one fewer; a row whose stitches do not add up to the chart width **stays as printed**: the
  import asks about it by number, and that is the point.
- `chart.row1` is where **written row 1** sits on the printed chart, not how the picture labels
  its rows. Row-worked crochet builds up from the foundation, so written row 1 is almost always
  the bottom row of the picture even when the image numbers its rows 1 at the top (Treasurie's
  heart does exactly that). `bottom-right` (row 1 at the bottom, odd rows read right to left) is
  the default and the right answer unless the pattern says otherwise. If you guess wrong the
  report asks one question, which names the corner that fits better. Fix `row1` and run it again.

### Rows drawn as boxes, and patterns with no chart

Some patterns (Threadly Attraction's tapestries) print each row as a line of coloured boxes with
the count inside, and some have no chart grid at all. The first run handles both: when a page
holds rows of boxes, `boxes.json` lists every band of boxes with each box's colour, in order,
and `request.md` says so. A band with `label` true starts a row (the "Row N" text sits to its
left); a band without one continues the row above (a wrapped row). You read the count printed
in each box; pairing count with colour in order gives the row's runs, and the colours are the
key's hexes. When no grid was found anywhere, give `chart.width` and `chart.height` and a hex
for every key colour: the written rows become the chart, checked by their totals alone, and the
report says there was no picture to check them against. A per-colour "Total" row at the end,
if the pattern prints one, is worth checking against the import report's palette counts.

### What the report will say

`import-report.md` lists every grid found, the palette with cell counts, how many written rows agree
("98 written rows, 0 disagree with the chart"), questions and warnings.

**Questions** are places where two readings differ, so one of them is wrong and the import cannot say
which: a row as drawn and as written, a printed total that is not its row's, one corner that fits
better than `row1`, rows that are all read the same way, a different size, a colour the rows name
otherwise than the key, or two charts that have nothing in common. A cause is asked about once: when the corner or the size is off, the rows are not listed one by
one. Look at the page for each. If your reading was wrong, fix `prose.json` and run it again; if the
printed row is wrong, leave it as printed. Then:

- the picture is right: nothing to do, or `--rows grid --force` to say so for every row
- the written rows are right: `--rows written --force`, which needs rows that fill the chart, and stops
  with every row that does not
- a corner: set `chart.row1`; `--rows written` refuses until then, because the chart would be mirrored

Never change a number to make a question go away. When the picture shows only part of the chart
(`chart.pages`), the rows outside it are the only reading there is, so they must all be readable, and a
question about the whole chart stops the import. So does a row that differs when the picture shows only
some of its columns: the chart would be half of each reading.

**Warnings** are likely mistakes with nothing to compare against: a chart that runs to the edge of the
picture, a colour on a handful of cells, a printed size the cells and the gauge do not make.

`import.json` in the folder is the record of all this. `graphghan render` puts it in the chart
(`ext.graphghan.import`, `docs/chart-format.md`) for as long as the design is still the imported chart.

## Do not

- Commit the folder, the staged pages, or `prose.json` for a pattern that is not ours. They are
  someone else's work; `build/` and `fixtures/import/real/` are gitignored for that reason.
- Read the chart's cells yourself. The grid reader did; if it read wrong, say so in `uncertain`
  and use `--region`, `--page`, `--box` or `--cells` to point it at the right grid.
