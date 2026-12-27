# A Pattern Agrees With Itself Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Both readers notice when a pattern contradicts itself: passes that miss stitches, row text that disagrees with the chart, and stated numbers the grid does not give (#265).

**Architecture:** `chartdoc.chart_findings` keeps every rule that refuses, and gains the pass rules. A new `agreement.py` holds the checks that `ask`, and `verify.verify_pattern` runs both over a manifest and its documents. Swift mirrors the split: `Chart` and `WorkSequence` throw, a new `Agreement` returns findings, and the pattern screen lists them.

**Tech Stack:** Python 3.12+, pytest, jsonschema; Swift 6, Swift Testing, SwiftUI.

**Spec:** [`docs/superpowers/specs/2026-12-26-verification-design.md`](../specs/2026-12-26-verification-design.md) §4 (decision 4), §7, §11, §13

## Global Constraints

- "Every existing chart, bundle and fixture opens unchanged, with the same id."
- "The same broken file gets the same code from Python and from the app."
- "No finding refuses unless it is proved, and every report says what it did not check."
- `ask` is "proved wrong, but not which side". Our writers do not write a document with an `ask`; readers open it and show the finding.
- `technique.passes_per_row` "is a whole number of at least 1, default 1, allowed only with explicit `passes`".
- "Both readers allow at most 255 colours."
- "The foundation rule applies only when a cell is a stitch."
- "On a shaped chart `stats.cells` counts stitched cells."
- "`self.count` allows the chain's stitch when `gauge.boundary.counts_as_stitch` is true."
- A format change starts with a fixture, and both readers run every one. Expected codes are written by hand.
- Sentences are for a maker: plain words, no field names in the ones the app shows.
- Commits: `HK_STASH=none git commit`. `uv run pytest -q` and `uv run ruff check . && uv run ruff format --check .` pass at every Python commit. Without a Swift toolchain, CI's `ios` job is the Swift run.

## Decisions this plan makes

The spec leaves these open.

1. **Where a run without `x0` sits.** It starts where the run before it ended. The first run starts at the edge of the row's stitches that the pass's `direction` begins from. A pass that begins anywhere else states `x0`. `chart-format.md` says so, which makes a mismatch provable.
2. **A row number is read only from a label with a colon** ("Row 3 (RS):", "R 2 - R 26:"). "Rows 5, 7 and 9:" and "Row 3 8 white" are not read. The expected number is the one in the pass's own `label`, so Tunisian's "Row 1 forward" and "Row 1 return" both carry 1.
3. **A steady offset is the pattern's own numbering.** When every label is off by the same amount, nothing is reported. Otherwise the rows that differ from the commonest offset are, and a tie goes to no offset.
4. **Which bracket is a total.** Only one at the end of the text: `(24)`, `[24]`, or with sts, stitches, boxes, squares, blocks or tiles. Stitch words and bare numbers are compared only when a cell is a stitch.
5. **The chain allowance goes both ways.** With `counts_as_stitch`, a total one more or one less than the pass is accepted, because spec §12 question 7 is not answered.
6. **Sizes and means may differ by 0.15.** Python and Swift round a half differently (1.25 is 1.2 and 1.3), and both are in committed fixtures. Yarn estimates are not compared: no grid gives them.
7. **Python also checks the schema number and an empty grid**, which only Swift did, so one broken file cannot pass one reader.
8. **A bundle whose explicit passes cannot be worked is refused at opening**, not at the first stitch. None of our writers emits `passes`.
9. **The app shows findings on the pattern's screen** in a card headed "Worth checking", five at most and then a count.

What building and reviewing it changed:

- **Ranges and sections** (decision 3). A range ("Rows 59-61:") is right for every row it covers, and
  rows that count up again from 1 are a section with its own numbering.
- **Python refuses what the phone cannot decode** (`shape.py`), so a clean report means a file that opens.
  Swift refuses a pattern with no single default chart and a piece id that is no slug, as Python did.
- **Limits both readers share:** a side of 10,000, and a million rows, stitches in a row or copies of a
  piece. Past those Swift would trap on the arithmetic or run out of memory.

Left out: `cell` in the manifest (#61 stays open for the two labels), a printed-text reader for the project screen, and questions during import (#264).

## Review Focus

1. A maker's PDF numbers its panel's rows from 58: no finding, since the offset is steady. (Task 3)
2. A chart whose passes work a row in two halves, the second without `x0`: refused with the sentence naming the pass, never a crash. (Task 2)
3. A row that says "(3)" for repeats in its middle, or has no text the check can read: silence. (Task 3)
4. A pattern with 184 mismatched rows: the card stays short. (Task 7)
5. A document that is JSON but not a chart (a list, a chart whose `rows` is a string): `form.unreadable`, never a traceback. (Task 1)

---

### Task 1: The refusals both readers share, in Python

**Files:**
- Modify: `src/graphghan/findings.py`, `src/graphghan/chartdoc.py`, `src/graphghan/verify.py`, `schema/chart.schema.json`, `docs/chart-format.md`
- Modify: `fixtures/verify/generate.py`, `fixtures/verify/README.md`; regenerate
- Test: `tests/test_verify.py`

**Interfaces:**
- Produces: `findings.SEVERITIES == ("refuse", "ask", "warn", "info")`; `chartdoc.passes_per_row(doc: dict) -> int`; new codes `form.schema`, `form.size`, `form.limits`, `form.unreadable`; `expected.json` gains `"opens": {name: [codes]}` for documents that open.

- [ ] **Step 1: Fixtures and failing tests**

In `BROKEN`: `passes-per-row-zero` and `passes-per-row-without-passes` → `form.technique`; `palette-256-colours` → `form.limits`; `schema-unknown` (99) → `form.schema`. A new `OPENS` map of name → (change, codes): `foundation-on-a-tile-chart` (`chart.cell.kind: "tile"`, `gauge.unit: "tiles"`, `foundation: {"chain": 6, "first_stitch_in": 4}`) → `[]`. `broken_charts` passes `cell` to `chart_id`.

`test_broken_chart_is_refused_without_the_schema` compares schema validity with a named set `SCHEMA_CANNOT_SAY = {"passes-grid-row-outside", "passes-per-row-without-passes"}`. Add:

```python
@pytest.mark.parametrize("name", sorted(EXPECTED["opens"]))
def test_documents_that_open(name):
    report = verify_chart(read(FIX / f"{name}.chart.json"))
    assert not report.refused
    assert [f.code for f in report.findings] == EXPECTED["opens"][name]

@pytest.mark.parametrize("doc", [[], "x", None, {}, {"chart": []}, {**minimal(), "rows": "2A"}, {**minimal(), "palette": {}}])
def test_json_that_is_no_chart_is_unreadable(doc):
    assert refusals(doc) == {"form.unreadable"}
```

- [ ] **Step 2: Run** `uv run pytest -q tests/test_verify.py`. Expected: the new names fail.
- [ ] **Step 3: Implement.** `form.unreadable` returns at once from `chart_findings` when the document, `chart`, `palette`, `rows` has the wrong JSON type. `passes_per_row` is a JSON integer (`2.0` hashes differently from `2`), and stating it needs a `passes` list. The foundation check runs only when `cell_kind(doc) == "stitch"`. Schema: `passes_per_row: {"type": "integer", "minimum": 1}`, palette `maxItems: 255`.
- [ ] **Step 4: Run** the whole suite. Expected: PASS.
- [ ] **Step 5: Commit** `verify: ask, passes_per_row and the limits both readers share (#265)`

### Task 2: Every stitch is worked (`work.cover`) in Python

**Files:**
- Modify: `src/graphghan/chartdoc.py`, `src/graphghan/verify.py`, `docs/chart-format.md`
- Modify: `fixtures/verify/generate.py`, `fixtures/chart-format/generate.py`; regenerate
- Test: `tests/test_verify.py`, `tests/test_conformance.py`

**Interfaces:**
- Consumes: `passes_per_row`
- Produces: `chartdoc.placed_runs(p: dict, row: str, ns: str | None) -> list[tuple[int, dict]] | None`, each run with its leftmost column, `None` when the pass cannot be placed; `chartdoc.unplaced_passes(doc: dict) -> bool`

- [ ] **Step 1: Fixtures and failing tests**

Refused, on the minimal chart with its derived sequence written out as `passes`: `passes-one-missing`, `passes-empty`, `passes-part-of-a-row`, `passes-a-row-twice` → `work.cover`; `passes-wrong-colour-unplaced` (no `x0`), `passes-second-half-unplaced` → `work.passes`. Opening with no findings: `passes-without-x0` (both directions), `passes-without-grid-row`, `passes-without-direction`. A good conformance chart `tunisian-passes` (4 × 2, shaped like `docs/research/genres/tunisian.md`: "Row 1 forward" `rtl`, "Row 1 return" `ltr`, `passes_per_row: 2`) with its sequence.

```python
@pytest.mark.parametrize(("name", "unchecked"), [("passes-without-x0", False), ("passes-without-grid-row", True), ("passes-without-direction", True)])
def test_a_pass_that_cannot_be_placed_is_not_guessed_at(name, unchecked):
    codes = {n.code for n in verify_chart(read(FIX / f"{name}.chart.json")).not_checked}
    assert ("work.cover" in codes) == unchecked
```

`test_the_report_says_what_was_not_checked` now expects no `work.cover` for `explicit-passes`.

- [ ] **Step 2: Run**, expected FAIL.
- [ ] **Step 3: Implement.** Place runs as decision 1 says. A placed run off the grid or over other colours is `work.passes`. `work.cover` runs only when nothing before it was refused and every pass is placed; one finding per grid row that is off, naming the row and how often it is worked.
- [ ] **Step 4: Run** the whole suite. Expected: PASS.
- [ ] **Step 5: Commit** `verify: explicit passes work every stitch (#265)`

### Task 3: The checks that ask, in Python

**Files:**
- Create: `src/graphghan/agreement.py`
- Modify: `src/graphghan/verify.py`, `src/graphghan/export.py` (`write_dist`), `src/graphghan/manifest.py`, `docs/chart-format.md`
- Modify: `fixtures/verify/generate.py`; regenerate
- Test: `tests/test_agreement.py`, `tests/test_verify.py`, `tests/test_export.py`

**Interfaces:**
- Produces: `agreement.row_number(text: str) -> tuple[int, int] | None`; `agreement.printed_total(text: str) -> tuple[int, str] | None` (the word lower-cased, `""` for none); `agreement.chart_asks(doc: dict) -> list[Finding]`; `agreement.rows_asks(doc: dict) -> list[Finding]`; `agreement.manifest_asks(entry: dict, doc: dict) -> list[Finding]`. All findings are `ask`, `proved`.

- [ ] **Step 1: Fixtures and failing tests**

`OPENS`, from `shaped-basic` (it has `written` and `stats`): `written-blank` → `["self.text"]`; `written-reversed` → four `self.row-number` and the `self.count`s its totals give, listed by hand; `written-total` (`[9]` on the 5-stitch row) → `["self.count"]`; `written-total-with-the-chain` (`counts_as_stitch: true`, total one more) → `[]`; `written-from-row-58` → `[]`; `stats-stitches` (1), `stats-counts`, `stats-size` → `["self.stats"]`.

`tests/test_agreement.py` pins the two text readers:

```python
@pytest.mark.parametrize(("text", "number", "total"), [
    ("Row 1 (RS): 189 Y (189 sts)", (1, 1), (189, "sts")),
    ("R 57 [←]: 9 sc, (White) 15 sc, 1 dec [25]", (57, 57), (25, "")),
    ("R 2 - R 26: ch 1, turn, 6 sc [6].", (2, 26), (6, "")),
    ("Row 6 [WS]: (White) x 4 (52 squares)", (6, 6), (52, "squares")),
    ("Rows 5, 7 and 9: 3 sc", None, None),
    ("Row 3 8 white, (2 sc, inc) x 3", None, None),
    ("ch 1, turn, 6 sc [6]. Check the alignment.", None, None),
])
```

and that `write_dist` raises on a document with an `ask`, and that every good chart gives none.

- [ ] **Step 2: Run**, expected FAIL.
- [ ] **Step 3: Implement.** One finding per wrong entry; `self.stats` gives one per wrong key. `stats` keys compared when present: `cells`, `stitches`, `counts`, `single_stitch_runs`, `color_changes_per_row`, `size_in` (inches). Manifest keys: `width`, `height`, `colors`, `stitches` (stitch charts only), `changes_per_row`, `size`. `manifest.manifest` takes `colors` and `stitches` from the stitched cells, as `chart-format.md` §Shaped rows already says. `verify_chart` appends `chart_asks` when nothing was refused, and drops `self.written` and `self.stats` from `not_checked`, adding `self.count` when the text has entries it could not read a total from.
- [ ] **Step 4: Run** the whole suite, and `uv run graphghan render --check`. Expected: PASS, no drift.
- [ ] **Step 5: Commit** `verify: ask when the words, the numbers and the grid disagree (#265)`

### Task 4: A report for a whole pattern, in Python

**Files:**
- Modify: `src/graphghan/manifestdoc.py`, `src/graphghan/rowsdoc.py`, `src/graphghan/verify.py`, `docs/chart-format.md`
- Modify: `fixtures/verify/generate.py`; regenerate
- Test: `tests/test_verify.py`

**Interfaces:**
- Produces: `manifestdoc.manifest_findings(doc) -> list[Finding]`, `rowsdoc.rows_findings(doc) -> list[Finding]`, with `validate_manifest` and `validate_rows_document` their sentences, unchanged; `verify.verify_rows(doc) -> Report`; `verify.verify_pattern(manifest: dict, documents: Mapping[str, object]) -> PatternReport`, documents keyed by manifest path. `Report` gains `kind: str` (`chart` or `rows`) and `chart_id` becomes `id`. `PatternReport` has `id`, `findings`, `documents: tuple[tuple[str, Report], ...]`, `checked`, `not_checked`, `refused`, `to_dict()`.
- `expected.json` gains `"rows"` and `"manifests"`, name → codes. A manifest fixture names the files of `../chart-format/pieces-basic/`.

Codes:

| Code | Python | Swift |
|---|---|---|
| `form.unreadable` | a wrong JSON type | `badManifest`, `RowsError.malformed`, an undecodable chart |
| `form.file` | a named document was not given | `noManifest`, `missingFile` |
| `form.archive` | | `badArchive` |
| `form.schema` | an unknown schema, or `pieces` outside 2 | `unsupportedManifestSchema`, `piecedNeedsSchema2`, `RowsError.unsupportedSchema` |
| `form.manifest` | the id, no charts, a path twice, the default | `badPatternID`, `noCharts`, `duplicateChartPath`, `unusablePath` |
| `form.pieces` | every `pieces` rule | the eight piece cases |
| `form.entries` | every entry rule | `empty`, `gap`, `openNotLast`, `noEnd`, `badRange`, `badCount`, `unknownCode` |
| `form.id` | the id does not match | `chartIDMismatch`, `rowsIDMismatch`, `RowsError.idMismatch` |

- [ ] **Step 1: Fixtures and failing tests**

Rows: `rows-text-blank` → `["self.text"]`, `rows-wrong-number` → `["self.row-number"]`, `rows-total` → `["self.count"]`. Manifests: `manifest-stitches` (2,400 for the 24-stitch panel) → `["self.stats"]`, `manifest-chart-id` → `["form.pieces", "form.id"]`. The refused rows and manifests in `../chart-format/refused/` join `expected.json`'s `refused` under their own suffixes.

```python
def test_a_good_pattern_has_a_quiet_report():
    for directory in (CHARTS / "pieces-basic", CHARTS / "phone-pieced"):
        report = verify_pattern(*load_pattern(directory))
        assert not report.refused and not [f for f in report.every_finding() if f.severity == "ask"]
        assert {n.code for n in report.not_checked} >= {"join.seams"}

def test_a_missing_document_is_named():
    manifest, documents = load_pattern(CHARTS / "pieces-basic")
    del documents["pieces/strip.rows.json"]
    assert [(f.code, f.where["path"]) for f in verify_pattern(manifest, documents).findings] == [("form.file", "pieces/strip.rows.json")]
```

- [ ] **Step 2: Run**, expected FAIL.
- [ ] **Step 3: Implement.** `join.seams` goes to `not_checked` when the manifest has `assembly` or more than one piece (spec §4 decision 8); its sentence names the assembly's pages when it has them. A document already refused is not compared with its manifest entry.
- [ ] **Step 4: Run** the whole suite. Expected: PASS.
- [ ] **Step 5: Commit** `verify: one report for a whole pattern (#265)`

### Task 5: The refusals in Swift

**Files:**
- Modify: `ios/Packages/GraphghanCore/Sources/GraphghanCore/{Chart,WorkSequence,PatternBundle,RowsDocument}.swift`
- Test: `VerifyFixturesTests.swift`, `PatternBundleTests.swift`, `RefusalFixturesTests.swift`

**Interfaces:**
- Produces: `BundleError.code: String`, `RowsError.code: String`; `BundleError.invalidChart(path:reason:code:)` and `.invalidRows(path:reason:code:)`; `ChartError.invalidTechnique(field: "passes_per_row")`; `SequenceError.passesDoNotCover(String)` with code `work.cover`; `Chart.passesPerRow: Int`.

- [ ] **Step 1: Failing tests.** `everyBrokenChartIsRefusedWithItsCode` compares the files with `charts` and `opens` together; `everyChartThatOpensOpens` gives `nil` from `Self.code` for each `opens` name; the refused rows and manifests get their codes; every `BundleError` case in `PatternBundleTests`' list has a non-empty code; a bundle whose chart is `passes-one-missing` throws `.invalidChart` with code `work.cover`.
- [ ] **Step 2: Implement.** `WorkSequence.explicitPasses` places runs as Task 2 does and throws `malformedPasses` for a run over other colours. `Run.x0` stays as written, so the sequence hashes do not change. `PatternBundle.read` builds the sequence of a chart that has `passes`.
- [ ] **Step 3: Commit** `ios: codes for bundles and written rows, and passes that miss a stitch (#265)`, push, and read the `ios` job.

### Task 6: The checks that ask, in Swift

**Files:**
- Create: `ios/Packages/GraphghanCore/Sources/GraphghanCore/Agreement.swift`
- Modify: `ChartDocument.swift` (`stats: JSONValue?`)
- Test: `ios/Packages/GraphghanCore/Tests/GraphghanCoreTests/AgreementTests.swift`, `VerifyFixturesTests.swift`

**Interfaces:**
- Produces: `public struct Finding: Equatable, Sendable { code: String; message: String }`; `public enum Agreement` with `static func findings(chart: Chart) -> [Finding]`, `findings(rows: RowsDocument) -> [Finding]`, `findings(entry: ManifestChart, chart: Chart) -> [Finding]`, `rowNumber(_ text: String) -> ClosedRange<Int>?`, `printedTotal(_ text: String) -> (count: Int, word: String)?`, and `sentences(manifest: PatternManifest, charts: [String: Chart], rows: [String: RowsDocument]) -> [String]`, keyed by id, each prefixed with its piece's title when the pattern has pieces.

- [ ] **Step 1: Failing tests.** Every `opens`, `rows` and `manifests` name gives its codes in order; every good fixture gives none; the Task 3 text table, verbatim; `sentences` for `pieces-basic` with `manifest-stitches` is one sentence that starts "Panel: ".
- [ ] **Step 2: Implement** with the same rules and the same order as `agreement.py`.
- [ ] **Step 3: Commit** `ios: ask when the words, the numbers and the grid disagree (#265)`, push, and read the `ios` job.

### Task 7: The app shows what is worth checking

**Files:**
- Modify: `ios/Graphghan/Patterns/PatternDetailContent.swift`, `PatternDetailView.swift`, `ios/Graphghan/AppModel.swift`
- Test: `ios/Tests/PatternDetailTests.swift`, `ios/Tests/BundleImportTests.swift`

**Interfaces:**
- Consumes: `Agreement.sentences`
- Produces: `AppModel.worthChecking(_ manifest: PatternManifest) async -> [String]`, from the charts and rows already on the phone (it downloads nothing); `PatternDetailContent(…, worthChecking: [String] = [])`; `PatternDetailContent.worthCheckingLines(_ all: [String]) -> (shown: [String], more: String?)`

- [ ] **Step 1: Failing tests.** `worthCheckingLines` of 0, 5 and 184 sentences gives `([], nil)`, all five and `nil`, and the first five with "And 179 more like these."; importing a bundle with a wrong stated total opens it and `worthChecking` returns one sentence; `pattern-detail` unchanged with an empty list.
- [ ] **Step 2: Implement.** A `Card` after `specs`, headed "Worth checking", with the line "This pattern disagrees with itself here. You can still work it." and the sentences. Nothing shows when the list is empty.
- [ ] **Step 3: Commit** `ios: the pattern screen says what is worth checking (#265)`, push, and read the `ios` job.

### Task 8: The table, the README and the pull request

- [ ] **Step 1:** `chart-format.md` §Verification has every code with its severity; `test_every_code_a_check_uses_is_listed` covers the new modules. §Technique has `passes_per_row` and where an unplaced run sits. `ios/README.md` names the card.
- [ ] **Step 2:** Run every check once more, then have one fresh reviewer read the whole branch.
- [ ] **Step 3:** Open the pull request: `Closes #265`, `Refs #61`, and the decisions above.
