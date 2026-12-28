# Import As Evidence (Phone) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When a PDF's picture and its written rows disagree, the phone asks about each row before the chart is added, showing it as drawn and as written, and the maker picks one or skips (#264, second of two plans).

**Architecture:** `Evidence.swift` in GraphghanCore ports `evidence.py` and replaces `RowsChart.crossCheck`. Both are held to one fixture, `fixtures/verify/evidence.json`. `PDFImporter.check` returns the comparison with the record, the import sheet shows the questions under "Chart found", and the answers change the draft's rows before it is saved, so a chart id never changes after a project has started.

**Tech Stack:** Swift 6, Swift Testing, SwiftUI; Python 3.12+ for the fixture.

**Spec:** [`docs/superpowers/specs/2026-12-26-verification-design.md`](../specs/2026-12-26-verification-design.md) §6 and §13. Stands on [`2026-12-27-import-evidence-python.md`](2026-12-27-import-evidence-python.md).

## Global Constraints

- "On the phone, each `ask` shows the row as drawn and as written, and the maker picks one or skips."
- "A skipped question stays in the record and on the pattern's page."
- "When an import's readings disagree, the picture stands until someone answers."
- Nothing blocks "Add to library": every question can be skipped, one by one or by adding.
- The record's keys are those in `docs/chart-format.md` §What an import records. A record without `readings` or `rows_answered` (every import so far) reads as it does today.
- Every string follows the app's voice: sentence case, no codes such as `src.row`, a row by its number.
- Colours are shown as swatches with the names the chart uses, never by a hex.
- No new dependency. No change to a pattern already in the library.

## Decisions this plan makes

1. **The questions are asked in the import sheet, before the chart is saved.** After that a changed row would be another chart with another id, and a project's progress belongs to the old one.
2. **"As written" is offered only for a row the chart can hold:** its stitches fill the row (or a shaped row's drawn stitches). For any other row the sheet says why, and the choice is "Keep as drawn" or skip.
3. **A question about the whole chart is one card with nothing to pick.** The picture stands; the card says what it means ("The rows match if row 1 starts at the bottom left"). A corner or a direction needs no answer, because the chart is already right.
4. **Rows are matched by the code the comparison paired with each colour.** A written code the chart has no colour for cannot be chosen.
5. **At most 12 row questions are listed;** past that the card says how many there are and offers "Keep all as drawn", because more than that is a bad reading and not a set of choices.

## Review Focus

1. The reader stopped half way (Skip, or a busy model): only rows read are asked about, and none of the unread ones.
2. A shaped piece: "as written" puts the row's colours on its stitches and leaves the ground alone.
3. The maker answers, then changes a chart piece's title or removes the piece in the review list: answers belong to the chart, not to a place in the list.
4. VoiceOver reads each choice as words ("As drawn: 2 cream, 5 green"), and the two readings are told apart without colour.
5. An answer chosen and then changed back leaves the draft byte-identical to the one that was read.

---

### Task 1: One fixture for both readers

**Files:** Create `fixtures/verify/evidence.json`; Modify `fixtures/verify/README.md`; Test `tests/test_evidence.py`.

**Interfaces:** Produces `{"cases": [{"name", "picture": [[Int]], "rows": [{"row", "runs", "total"?}], "codes", "row1", "ground"?, "unread"?, "findings": [{"code", "where"}], "compared": [Int], "pairing": {String: Int}}]}`. `where` holds only `row`, `corner` and `every_row`.

- [ ] **Step 1: Failing test** `test_the_shared_cases_come_out_as_written`: every case through `compare` gives its findings, `compared` and `pairing`.
- [ ] **Step 2:** FAIL (no file). **Step 3:** Write the cases, one per behaviour of `tests/test_evidence.py`: agreeing rows from each corner; one and two misread rows; each wrong corner; one direction at 7 and 8 rows; longer rows; missing edge rows; an unrelated chart; a wrong total; a row number read wrong, printed twice, missing, unread; an unknown code; a shaped piece with a good and a long row; a bordered chart with one short row; a colour only on a misread row; two colours under one code; a tie. **Step 4:** PASS. **Step 5:** Commit `verify: the comparison's cases, for both readers (#264)`

### Task 2: The comparison in Swift

**Files:** Create `ios/Packages/GraphghanCore/Sources/GraphghanCore/Evidence.swift`; Modify `RowsChart.swift` (drop `crossCheck`, `CheckOutcome`, `writtenGrid`, `mismatchLimit`), `Package.swift` if fixtures are listed there; Test `Tests/GraphghanCoreTests/EvidenceTests.swift`, `RowsChartTests.swift`, `PhonePiecedFixtureTests.swift`.

**Interfaces:**
- Consumes: `RowsChart.Row`, `RowsChart.noStitch`, `Finding`
- Produces: `struct Comparison: Sendable, Equatable { findings: [Finding]; compared: [Int]; pairing: [Int: Int]; ground: UInt8? }` and `Evidence.compare(grid: [UInt8], width: Int, height: Int, rows: [RowsChart.Row], codes: [String], colours: [String], row1: String, unread: Int) -> Comparison`

- [ ] **Step 1: Failing test** `everySharedCaseComesOutAsWritten` over `evidence.json`; the old `crossCheck` tests reworded to findings. **Steps 2 to 4:** FAIL, port `_usable`, `_height`, `_width`, `_fit`, `_pair`, `_whole_asks`, `_shared`, PASS. Strips and hex pairing stay out: the phone reads whole charts and its key has no hex. **Step 5:** Commit `ios: the rows and the picture are compared as in Python (#264)`

### Task 3: The record

**Files:** Modify `GridChart.swift` (`ImportRecord`), `ios/Graphghan/Services/PDFImporter.swift` (`check`); Test `GridChartTests.swift`, `ios/Tests/PDFImportTests.swift`.

**Interfaces:** Produces `ImportRecord.readings: [String]`, `.rowsAnswered: [Int]`, `var openRows: [Int]` (disagree minus answered); `struct CheckedChart { record: ImportRecord; comparison: Comparison?; rows: [RowsChart.Row] }`, which `check` returns.

- [ ] **Step 1: Failing tests.** The two keys round-trip through `json()`; a record without them reads with `readings == []`; the sentence names only `openRows`; a finished record whose rows are all answered says "You settled every row that differed."; `rowsChecked` stops at the first row nobody compared, as in Python. **Steps 2 to 5:** FAIL, implement, PASS, commit `ios: the import's record says what was settled (#264)`

### Task 4: Answering changes the draft

**Files:** Create `ios/Packages/GraphghanCore/Sources/GraphghanCore/RowAnswers.swift`; Test `RowAnswersTests.swift`.

**Interfaces:** Produces `struct RowQuestion: Identifiable, Sendable, Equatable { row: Int; drawn: [(code, count)]; written: [(code, count)]; canUseWritten: Bool; why: String? }`, `RowQuestions.make(checked:draft:) -> (rows: [RowQuestion], whole: [String])`, `enum RowAnswer { drawn, written }`, `RowQuestions.apply(_ answers: [Int: RowAnswer], to: ChartDraft, checked:) -> (ChartDraft, ImportRecord)`.

- [ ] **Step 1: Failing tests.** `written` on row 5 changes only that grid row, in display order, from the right and from the left; a shaped row keeps its ground; an over-long row has `canUseWritten == false` and says "It is written as 40 stitches, and the chart has 9 there."; `drawn` changes no row and marks the row answered; no answers gives the same bytes from `ChartWriter.encode`; Review Focus 1, 2 and 5. **Steps 2 to 5:** FAIL, implement, PASS, commit `ios: a row settled either way goes into the chart (#264)`

### Task 5: The question cards

**Files:** Create `ios/Graphghan/Patterns/RowQuestionsSection.swift`; Modify `PDFImportSheet.swift` (`PDFImportState.answers: [Int: [Int: RowAnswer]]` by chart index, the one chart as 0), `AppModel.swift` (`addImportedPDF`), `PDFImporter.swift` (`save`, `savePieced` take answers), `PatternDetailContent.swift`; Test `PDFImportSheetTests.swift`, snapshots.

- [ ] **Step 1: Failing tests.** The state lists the questions once a check is done; an answer is kept when a piece is renamed or removed and added again; adding with one answer saves a chart with that row and `rows_answered` holding it; adding with none saves the picture's chart; a pattern with open rows says so on its page and one with none doesn't; 13 rows show the "13 rows differ" card. Snapshots: one question, one that cannot be taken as written, a whole-chart card, light and dark, and at the largest text size.
- [ ] **Step 2 to 4:** FAIL, implement, PASS. Each card: "Row 12", two buttons with the row drawn as a strip of coloured runs over its words, "As drawn" chosen until the maker picks, and "Skip". **Step 5:** Commit `ios: the import asks which reading of a row is right (#264)`

### Task 6: Docs, review and the pull request

- [ ] `ios/README.md` (the import's questions), `docs/chart-format.md` if a key changed, `fixtures/verify/README.md`. A fresh review of the branch. The pull request says `Closes #264` and carries the rendered cards from CI.
