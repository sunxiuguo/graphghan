# Import As Evidence (Python) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When a PDF's picture and its written rows disagree, the Python importer keeps the picture, says exactly what disagrees, and records what was and wasn't compared, the way the phone does (#264, first of two plans).

**Architecture:** A new `evidence.py` compares a grid with written rows and returns findings, with no file or palette handling in it. `importers.apply_prose` calls it instead of raising, `import-report.md` lists the questions, and an `import.json` beside `pattern.toml` carries the record into the rendered chart's `ext.graphghan.import`.

**Tech Stack:** Python 3.12+, numpy, pytest.

**Spec:** [`docs/superpowers/specs/2026-12-26-verification-design.md`](../specs/2026-12-26-verification-design.md) §4 (decision 5), §6, §13

## Global Constraints

- "When an import's readings disagree, the picture stands until someone answers, in Python too."
- "Agreement counts only between readings made separately. A grid drawn from the rows … adds nothing."
- "The corner is blamed only when another corner agrees better."
- "A row misread on import is asked about … and never blamed on the corner unless another corner fits better."
- The record has the keys the phone's `ImportRecord` has today, plus `readings` (of `picture`, `rows`, `totals`, `size`) and `rows_answered`.
- `src.*` asks are `proved`: two readings differ. `src.edge`, `src.small-colour` and `self.size` are `warn`, `likely`.
- "`--rows written|grid` still settles them all at once."
- Our own PDFs import exactly as today: same grid, no questions (`tests/test_import_roundtrip.py`).
- No migration: a pattern folder without `import.json` renders byte-identically (`graphghan render --check`).

## Decisions this plan makes

1. **"Agrees better" is the number of rows that match exactly,** and another corner is named only when it has strictly more of them and at least half the rows. A symmetric chart ties, so the stated corner stands.
2. **A row is like its picture when nine cells in ten match.** `src.unrelated` fires when fewer than half the rows are like their picture from every corner. Single misread cells in many rows stay `src.row`.
3. **One answer per cause.** When `src.corner`, `src.dimensions` or `src.unrelated` fires, the rows are not asked about one by one, and the record says none were compared.
4. **Colours are paired with the key from the corner that agrees best,** so a wrong corner cannot stop the import at "the picture and the rows do not line up".
5. **A size is off when either side differs by more than 10% and by more than an inch.** Spec §12 question 2 is open, so it is one constant, `SIZE_TOLERANCE`, and only a `warn`.
6. **A colour covers "a handful" at 6 cells or fewer** when the chart has at least 400.

## What the build changed

A fresh review of the branch found cases these decisions got wrong, so the code differs in this:

- Decision 1: another corner is named only when it explains more than half of the rows the stated one
  leaves over. Rows that are all read one way match half of any corner; they get a code of their own,
  `src.direction`.
- Decision 3: `src.colours` is new. It asks when the picture has two colours where the rows give one
  code, or when the rows name a colour otherwise than the key's hex does.
- Decision 4: colours pair by code or by hex first, and by the rows only where neither says.
- Task 1: a shaped piece's ground is one only when the rows fit better that way.
- Task 2: `--rows written` refuses while the corner is in question, because the chart would be mirrored,
  and a strip that shows only some columns of a row that differs stops the import.
- Task 3: `import.json` holds a hash of the rows, and the record leaves the chart once the design changes.
- Task 4: a picture cut through a cell warns too, unless what is left past the last line is blank.

## Review Focus

1. A tapestry chart symmetric left to right with one misread row: `src.row` for that row, no corner. (Task 1)
2. A chart worked in one direction only, so every other row reads backwards: `src.unrelated` or rows, never a wrong corner. (Task 1)
3. A shaped panel whose written rows are narrower than the picture: compared off the background, not `src.dimensions`. (Task 1)
4. A PDF whose picture is a strip of the chart (`chart.pages`): the rows outside the strip are the only reading of themselves, and the report says so. (Task 2)
5. A folder imported before this change: renders and checks as it did. (Task 3)

---

### Task 1: Compare a picture with written rows

**Files:** Create `src/graphghan/evidence.py`; Test `tests/test_evidence.py`; Modify `docs/chart-format.md` §Verification (codes).

**Interfaces:**
- Consumes: `prose.reads_right_to_left`, `prose.grid_row`, `findings.Finding`
- Produces:
  - `CORNERS = ("bottom-right", "bottom-left", "top-right", "top-left")`
  - `@dataclass Comparison: findings: list[Finding]; corner: str; compared: list[int]; pairing: dict[int, int]` (picture index → key index)
  - `compare(picture: np.ndarray, rows: list[dict], codes: list[str], row1: str, background: int | None = None) -> Comparison`

- [ ] **Step 1: Failing tests.** On a 12 × 8 chart with no symmetry, rows written from it: no findings from each of the four corners; one misread row that keeps its total → `["src.row"]` naming the row, how many cells, and both readings; two misread rows on 8 → two `src.row`; rows written for another corner → `["src.corner"]` naming it; every row two longer → `["src.dimensions"]` "2 stitches longer"; two rows missing at the top → `["src.dimensions"]`; a different chart → `["src.unrelated"]`; a printed total that is not its row's sum → `["src.total"]`, and that row is not in `compared`; the Review Focus cases 1 to 3.
- [ ] **Step 2: Run** `pytest -q tests/test_evidence.py`, expected FAIL (no module).
- [ ] **Step 3: Implement.** For each corner, lay the rows on the grid, pair colours by majority over the covered cells, count exact and alike rows; pick per decision 1. A row narrower than the picture goes on its row's cells off `background`.
- [ ] **Step 4: Run**, PASS. **Step 5: Commit** `import: compare the picture with the rows as evidence (#264)`

### Task 2: The picture stands, and the report asks

**Files:** Modify `src/graphghan/importers.py`, `src/graphghan/prose.py` (drop `cross_check`, `MISMATCH_LIMIT`), `src/graphghan/cli.py`; Test `tests/test_importers.py`, `tests/test_prose.py`.

**Interfaces:**
- Consumes: `evidence.compare`
- Produces: `ImportResult.findings: list[Finding]`, `ImportResult.record: dict | None`; `report_md` has a `## Questions` section.

- [ ] **Step 1: Failing tests.** With one misread row, `auto` gives the picture's rows and one question; `--rows written` gives the written rows and the same finding; `--rows grid` the picture's; a size mismatch no longer raises under `auto`, and does under `written`; the report lists each question with both readings; the CLI prints `question:` lines and returns 0; the two existing "0 disagree" tests keep passing; a strip leaves the rows outside it written, as today.
- [ ] **Step 2: Run**, FAIL. **Step 3: Implement.** `written` still needs rows that fill the grid, and raises with every problem when they do not. `meta["cross_check"]` is a sentence made from the record.
- [ ] **Step 4: Run** the whole suite, PASS. **Step 5: Commit** `import: the picture stands and the report asks (#264)`

### Task 3: One record, in the chart

**Files:** Modify `src/graphghan/importers.py` (`write_pattern`), `src/graphghan/pattern.py` (`load_pattern`), `src/graphghan/export.py` (`chart_json`), `src/graphghan/verify.py`, `docs/chart-format.md`; Test `tests/test_importers.py`, `tests/test_export.py`, `tests/test_verify.py`.

**Interfaces:**
- Consumes: `ImportResult.record`
- Produces: `<folder>/import.json`; `PatternMeta.import_record: dict | None`; `ext.graphghan.import` in the rendered chart with `source`, `grid`, `check`, `rows_checked`, `rows_total`, `rows_disagree`, `rows_unread`, `gauge_printed`, `problem` when there is one, `readings`, `rows_answered`.

- [ ] **Step 1: Failing tests.** An imported folder's rendered chart carries the record; `verify_chart` lists `src.compare` as not checked with its reason for one reading, and not at all when two were compared; a folder without `import.json` renders as before; `render --check` on craigh-na-dun shows no drift.
- [ ] **Step 2–5:** FAIL, implement, whole suite, commit `import: the record goes with the chart (#264)`

### Task 4: Likely mistakes in the picture and the size

**Files:** Modify `src/graphghan/evidence.py`, `src/graphghan/importers.py`; Test `tests/test_evidence.py`.

**Interfaces:** Produces `picture_warnings(region_bbox, image_size, picture, palette) -> list[Finding]`, `size_warning(width, height, per_inch, stated) -> Finding | None`.

- [ ] **Step 1: Failing tests.** A 12 × 8 chart at 14 st, 16 rows over 4 in with a printed 40 × 50 in warns, and 3.5 × 2 does not; a grid whose box is at the page's edge warns; a fifth colour on 6 cells of 1,015 warns, and 6 cells of a 96-cell chart do not.
- [ ] **Step 2–5:** FAIL, implement, whole suite, commit `import: warn about a cropped picture, a stray colour and a size that doesn't fit (#264)`

### Task 5: The Mac reader keeps codes apart

**Files:** Modify `src/graphghan/applereader.py` (`_clean_runs`); Test `tests/test_applereader.py`.

- [ ] **Step 1: Failing test.** With no key, `c1` and `c2` give two codes, and so do `White` and `Whisper`; the same word gives the same code in every row; two runs of one word still join.
- [ ] **Step 2–5:** FAIL, implement with one code table for the document (as the phone's `cleanRuns` keeps `spellings`), PASS, commit `import: two colours that start alike stay two colours (#264)`

### Task 6: Docs and the pull request

- [ ] `.claude/skills/graphghan/references/import.md`: the picture stands, how to answer (`--rows`), what the record holds. `chart-format.md`: every new code. Fresh review of the branch, then the pull request: `Refs #264`, `Closes #202`.
