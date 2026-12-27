# Verification: what a machine can say about a pattern

Date: 2026-12-26
Status: draft for review. Direction from Tyler in conversation 2026-12-26: verification before more
importing or generating, the first piece built (#267), and joining added. The rest of §4 is proposed
here and marked so.
Builds on: `docs/chart-format.md` §Verification (the report and codes #267 added),
`2026-09-25-pieces-and-shaped-rows-design.md` (pieces, written rows, `assembly`),
`2026-09-19-pattern-pdf-import-export-design.md` §6 and `2026-09-20-phone-pdf-import-design.md`
(the two importers), `2026-09-14-cell-cardinality-design.md` (withhold rather than lie).
Extends: #50, whose rule this keeps: refuse what is provably unworkable, allow what is unusual.
Covers: #263 (built), #264, #265, #271 (joining) and #266.

## 1. Purpose

Import and generation both end with a file that looks like a pattern. Something has to say whether a
maker can trust it, and a machine can only say part of that:

| Question | Can a machine tell? |
|---|---|
| Is the file sound? | Yes. |
| Can it be worked as written? | Only that something is missing, impossible or contradictory. Crochet lets almost any stitch count follow any other. |
| Does it match its source? | Only whether two separate readings of the source agree. |
| Do its pieces fit together? | Only whether the counts and lengths it states agree. Fabric stretches, and makers ease it. |
| Will it come out as promised? | The picture, yes. The size, only as arithmetic: cells ÷ gauge. |

So a check has three answers: **wrong** (proved), **probably wrong** (likely) and **not checked**.
Silence must never read as approval. This spec fixes which checks exist, which answer each may give,
and the order they are built in.

## 2. What exists today

- **One report for a chart (#267).** `verify.verify_chart` returns findings (`code`, `severity`,
  `certainty`, `where`, `message`), the codes it `checked` and what it did `not_checked`. Only a
  proved finding may refuse; `Finding` raises otherwise. `ChartError.code` and `SequenceError.code`
  use the same codes in Swift, and `fixtures/verify/expected.json` holds both readers to them.
- **The schema's rules run in shipped code.** Eleven faults only the JSON Schema knew about, such as
  a zero gauge and a start edge of `"Bottom"`, are now refused by both readers.
- **The report covers one chart and nothing wider.** Written-rows documents and manifests are
  validated (`rowsdoc.py`, `manifestdoc.py`, `RowsDocument`, `PatternBundle`) but give plain
  sentences or uncoded errors, and no report covers a whole pattern.
- **A chart can contradict itself.** Explicit `passes` may skip or repeat stitches, `written` rows
  may be blank or carry another row's number, and `stats` and the manifest may state numbers the
  grid does not give (#265 lists the cases).
- **The two importers disagree.** When a written row and the picture differ, Python keeps the row
  (`importers.py`, `--rows auto`) and the phone keeps the picture (`GridChart.swift`).
- **Joining is prose.** `assembly[]` is a `title` with optional `text` and `pages`. Nothing says which
  edge meets which, so nothing can be checked, and nothing says that it was not. A written-rows
  document has no gauge, so its length is unknown.

## 3. Five pieces, in order

| # | Piece | Issue | Section | Waits on |
|---|---|---|---|---|
| 1 | One report, and the schema's rules in both readers | #263 | §2 | built (#267) |
| 2 | Import as evidence | #264 | §6 | 1 |
| 3 | The pattern agrees with itself | #265 | §7 | 1 |
| 4 | Joining: the pieces fit together | #271 | §8 | 3 |
| 5 | The repair loop and likely-wrong warnings | #266 | §9 | 3, and 4 for anything in pieces |

Pieces 2 and 3 do not need each other. Piece 4 comes after 3 because it needs the pattern-level report
(§7.1), and before 5 because a model that writes a bag will get its joins wrong before anything else
can say so.

## 4. Decisions

From Tyler, in conversation:

1. **Verification comes before more import or generation work,** built as pieces, not at once.
2. **Joining is a piece of its own,** with the Orca bag as its test case.
3. **Rounds and full 3D shape are out** until the format holds rounds (§5).

Proposed here, for review:

4. **A new severity, `ask`: proved wrong, but not which side.** The chart has 5 stitches in a row whose
   text ends `[9]`; one of them is a mistake and the file cannot say which. Refusing to open it would
   lock a maker out of a pattern they can still work. Our writers do not write a document with an
   `ask`, importers put the question to the maker, and readers open it and show the finding.
5. **When an import's readings disagree, the picture stands until someone answers,** in Python too.
   This changes what `--rows auto` does. A misread picture is usually wrong as a whole, which §6.2
   catches separately, while rows go wrong one at a time: the on-device reader got 815 of 903 exactly
   (import/export spec §9.2). Nobody has measured the skill's reading, which is what Python uses.
6. **A seam that does not match never stops a maker.** Unequal lengths warn; unequal counts, where the
   pattern says stitch for stitch, ask. Only a join to a place that does not exist is refused.
7. **Joins are data on the assembly step** (§8.2), added to manifest schema 2 with no new version. A
   reader that does not know them ignores them and loses only the checks; nothing is miscounted, so
   the version bump that shaped rows needed does not apply.
8. **Until a pattern states its joins, the report says "not checked" and points at the pages.** No
   check guesses joins from prose.
9. **A model may read or propose, never judge.** Its output is one reading, and it has to pass a check
   it did not write.

## 5. Out of scope

- **Rounds:** #43, #63, #69. A round piece keeps today's checks and says its joins are not checked.
- **3D shape and yarn geometry:** #51, #52. Whether the bag sits flat or a fin points the right way
  is for a person.
- **The maker's own gauge, drape and yarn amounts.** Always a `not_checked` line.
- **Linings, zippers, D-rings and stuffing.** They stay prose in `assembly[].text`.
- **A border worked around the finished piece:** #38.
- **A full stitch grammar for written rows:** #215. §9.3 covers a small closed table and no more.
- **Finding joins in a PDF.** The phone's code cannot read photographs with captions; that is a
  reader's job behind `PieceReading` (#200).
- **Checking the work itself from a photo:** #110.

## 6. Import as evidence (#264)

A reading of the source is a witness: the picture, the written rows, each row's printed total, the
printed size. Agreement counts only between readings made separately. A grid drawn from the rows, or a
model asked whether its own rows look right, adds nothing.

### 6.1 One record

Both importers write `ext.graphghan.import` with the keys the phone's `ImportRecord` has today, and
two more: `readings`, the list of what was read (`picture`, `rows`, `totals`, `size`), and
`rows_answered`, the rows a person settled. Python's `meta["cross_check"]` becomes a view of it.
#202 is absorbed: Python compares a shaped piece on the cells off its background, as the phone does.

### 6.2 The checks

| Code | Answer | Fires when |
|---|---|---|
| `src.row` | ask, once per row | a written row differs from the picture, and none of the three faults below explains it |
| `src.corner` | ask | the readings agree better from another corner; the question names it |
| `src.dimensions` | ask | every row is longer or shorter than the picture by the same amount, or whole rows are missing at an edge |
| `src.unrelated` | ask | no corner makes most rows agree: probably two different charts |
| `src.total` | ask | a printed total differs from its own row |
| `src.edge` | warn, likely | the grid touches the edge of the page image |
| `src.small-colour` | warn, likely | a colour covers only a handful of cells |
| `self.size` | warn, likely | the printed size differs from cells ÷ gauge by more than the tolerance (§12, question 2); a border can explain it |

The corner is blamed only when another corner agrees better. That replaces the 10% limit as the test,
so two misread rows on an 8-row chart stay two misread rows.

`src.compare` stays in `not_checked` when there was one reading, with the reason. `_clean_runs` in
`applereader.py` stops merging `c1` with `c2` and `White` with `Whisper`.

### 6.3 Asking

On the phone, each `ask` shows the row as drawn and as written, and the maker picks one or skips. In
Python the import finishes with the picture's rows, lists the questions in `import-report.md`, and
`--rows written|grid` still settles them all at once. A skipped question stays in the record and on
the pattern's page. The phone's screen is a plan of its own.

## 7. The pattern agrees with itself (#265)

### 7.1 A report for a whole pattern

`verify_pattern(manifest, documents)` returns a report whose subject is the pattern: findings on the
manifest, then one report per chart and per written-rows document. The existing manifest and rows
problems keep their sentences and gain codes, and `BundleError` and `RowsError` gain `code` in Swift,
as `ChartError` did. An `ask` or a `warn` does not stop a bundle opening.

### 7.2 The checks

| Code | Answer | Fires when |
|---|---|---|
| `work.cover` | refuse | explicit `passes` do not work every stitched cell exactly `technique.passes_per_row` times |
| `self.text` | ask | a `written` entry, or a rows entry's `text`, is blank |
| `self.row-number` | ask | a row's text carries another row's number |
| `self.count` | ask | a row's bracketed total differs from its pass, or from the entry's `count` |
| `self.stats` | ask | `stats`, or the manifest's chart entry, differs from what the grid gives |

- **More than one pass per row.** `technique.passes_per_row` is a whole number of at least 1, default
  1, allowed only with explicit `passes`. Tunisian work states 2. `technique` is in the chart id, so a
  chart that states it gets its own id and every other id is unchanged.
- **A run without `x0` is placed, not refused.** Runs are listed in reading order, so an absent
  position follows from the runs before it and the pass's `direction`. This is softer than #265's
  wording, which asked for a position on every run.
- **A pass that cannot be placed is not guessed at.** When any pass has no `grid_row`, or needs a
  position and has no `direction`, `work.cover` moves to `not_checked`: two passes over identical rows
  could be both rows or one row twice, so nothing is proved.
- **The foundation rule applies only when a cell is a stitch.** A corner-to-corner chart that starts
  `ch 6` is no longer refused.
- **On a shaped chart `stats.cells` counts stitched cells** (pieces spec §5.1), and `self.stats`
  compares it that way.
- **Both readers allow at most 255 colours.** Python gains the limit Swift has.
- **A total that counts the turning chain is not a mistake.** `self.count` allows the chain's stitch
  when `gauge.boundary.counts_as_stitch` is true (§12, question 7).

## 8. Joining (#271)

### 8.1 What can and cannot be known

The Orca bag shows the problem. Its side panel is 104 rows long, and the two long sides of one 77-row
panel are 154 row ends before the slopes, the top and the bottom are added. A check that compared the
side panel with the whole outline would call a real bag wrong: the pattern has to say which stretch
is sewn, because the rest is the opening.

Counts alone do not settle a seam either. A row end is not as long as a stitch: at 20 stitches and 24
rows to the same length, 5 stitches meet 6 rows
([Kelbourne Woolens](https://wholesale.kelbournewoolens.com/blogs/blog/perpendicular-seaming), on
knitting), and an edge of dc rows takes 2 sc a row where sc rows take 1
([Crochet Spot](https://www.crochetspot.com/?p=16263)). And patterns stretch fabric on purpose:
[Bernat's Around We Go bag](https://cdn.shopify.com/s/files/1/0711/5132/1403/files/BRC0103-030652M.pdf)
measures its gusset "when slightly stretched", works 130 sc along each edge, and only then joins it
to a 130-stitch side. The 130 against 130 is exact. The gusset's length in inches is not.

| Can be proved | Can only be likely | Cannot be told |
|---|---|---|
| a join names a piece, copy, row or stitch that does not exist | two edges differ in length at their gauges | whether an easy or stretched seam looks right |
| two edges joined stitch for stitch have different counts | a piece is left unattached | which way round, and in what order, pieces go on |

### 8.2 The format

An assembly step may carry `joins`. Each join is two sides, and each side is a list of stretches in
the order they are sewn. This one runs down a panel's left side, along its foundation and up its right
side, and leaves the top open:

```json
{ "title": "Sew the side panel to the front", "pages": [13],
  "joins": [
    { "a": [ { "piece": "side", "edge": "left" } ],
      "b": [ { "piece": "front", "edge": "left", "from": 1, "to": 52 },
             { "piece": "front", "edge": "first" },
             { "piece": "front", "edge": "right", "from": 1, "to": 52 } ],
      "match": "length" } ] }
```

The numbers above are made up. Orca's pages 13 to 16 have since been read (§12), and three things in this
list came from them: `fit: "adjusted"`, a slanted `face`, and `hardware`.

- `edge`: `first` (the foundation edge, counted as row 1's stitches), `last` (the top of the last row), `left`, `right`, or `face`
  for a piece sewn onto the surface, as Orca's fins are. Left and right are as the right side faces
  the maker. A written piece does not say which side that is, so there they mean only its two long
  sides.
- `from` and `to`: 1-based and inclusive. Rows on `left`, `right` and `face`; stitches on `first` and
  `last`, counted from the left. Absent means the whole edge.
- `from_stitch` and `to_stitch`: on a `face` only, the stitch the line starts at in row `from` and ends at
  in row `to`, counted from the left. Orca's side fins sit at a slant, so rows alone do not place them.
- `copy`: which copy of a `make` > 1 piece. Absent means every copy is joined this way.
- `match`: `stitch` (each stitch or row end meets exactly one) or `length` (spread evenly). Absent
  means the pattern does not say.
- `fit`: `eased` when the pattern says to stretch or gather one side to fit, `adjusted` when it says to
  add or undo rows until it does. Orca's side panel is adjusted: the pattern joins it to the next stitch of
  each layer and tells the maker to change its row count, so no number in it can be wrong.
- `hardware`: `true` when a ring, a buckle, a clip or a zipper holds the two sides and nobody sews one to
  the other. It says that the pieces are attached, and nothing about it is compared.
- `joins: []` states that the step joins no crochet, such as fitting a zipper. An absent `joins` means
  nobody recorded it.

A written-rows document may carry `gauge`, the chart document's object under the same rules. It is not
in the rows id. `docs/chart-format.md`, `manifest.schema.json` and `rows.schema.json` change with it.

### 8.3 The checks

| Code | Answer | Fires when |
|---|---|---|
| `join.place` | refuse | a join is malformed, or names a piece, copy, row or stitch the pattern does not have |
| `join.count` | ask | `match` is `stitch`, the join is not `adjusted`, and the two sides have different counts |
| `join.length` | warn, likely | `match` is `length`, there is no `fit`, and the lengths differ by more than 15% |
| `join.apart` | warn, likely | every step states its joins, and they leave the pieces in more than one group, unless the groups are alike (a pair of slippers); the sentence names the ones left over |
| `join.none` | info | the pattern makes more than one piece and has no assembly |

- **Length** is stitches or rows ÷ that piece's gauge. A shaped side is measured along its slope, from
  row end to row end, so it is longer than its row count.
- **15% is a starting point**, borrowed from the stretch at which
  [CrochetPARADE](https://www.crochetparade.org/Manual.html) highlights a stitch. §12 asks a crocheter.
- **`join.apart` warns and does not refuse** because a strap can clip on.

`not_checked` always has a line for a pattern in pieces:

| Code | Says | When |
|---|---|---|
| `join.seams` | "How the pieces go together wasn't checked. The pattern shows it on pages 13 to 16." The pages are named only when a step gives them. | a step has no `joins`, or a pattern of more than one piece has no assembly |
| `join.length` | "The lengths weren't compared, because Side panel has no gauge for its stitches." | a gauge or an edge's stitch count is missing, the join has a `fit`, a side is a `face`, `match` is absent, or a piece is open-ended or not worked in rows of stitches |
| `join.count` | "The stitches weren't counted, because the edge of Front moves by more than one stitch in a row." | `match` is `stitch` on an `adjusted` join, on a `face`, on an open-ended piece, on a side that steps by more than one stitch in a row, or on a written piece's edge whose rows state no `count` |
| `join.place` | "The strap has no last row, so row 90 wasn't looked for." | a join names a row or stitch of an open-ended piece, of one with no stitch count there, or of one not worked in rows of stitches |
| `join.fit` | "Nothing here can tell how the pieces sit once they're sewn." | always |

### 8.4 What works before anyone writes joins

`join.none`, `join.seams` and `join.fit` need no new data, and they are all an Orca import gets at
first. That is worth having: the import looks complete today and says nothing about its seams. The
other three need `joins`, which come from a committed fixture first, then from whatever reads the
assembly pages (#200) or generates a pieced pattern (§9). The review list does not gain a joins
editor.

### 8.5 The app

The project screen's assembly section shows the `join.*` findings and the `join.seams` line. A step
with joins keeps its text and pages as they are; the app does not draw seams.

## 9. The repair loop and likely-wrong warnings (#266)

### 9.1 The loop

`graphghan check <slug> --json` prints the pattern report and exits non-zero on a `refuse` or an
`ask`. The loop is in the graphghan skill, not the package, which calls no model: propose, check,
revise, at most three times, then stop with a clean report or say what is still wrong. Only proved
findings go back to the model. Likely ones go to the person, because a loop that chases warnings
learns to hide them. The model proposes the grid, the pieces and the joins; code derives the
foundation, `stats`, the written rows and the ids.

A clean report does not mean the pattern is the one that was asked for, and the skill says so.

### 9.2 Warnings

All `warn`, all likely, in a chart's report. `odd.shape` leaves `not_checked` as they arrive.

- **Need no threshold, so first:** two colours with the same hex, a colour no cell uses, a row that
  shares no column with the row below, a technique type that differs from a known one only by case.
- **Need a number from a crocheter or from real patterns:** a row far wider than the last, far more
  foundation chains than row 1 needs, a long turning chain, an implausible gauge, many colours in one
  row.

### 9.3 Row arithmetic

For a written piece, over a closed table (sc, hdc, dc, tr, inc, dec, ch, sk, sl st): the stitches a
row uses match the row below (`self.uses`, warn, likely). Any other word makes the row `not_checked`.
It warns because 39 of the 109 patterns surveyed define stitches of their own
(`docs/research/claims.md` claim 5).

## 10. Delivery

One plan and one pull request each, in §3's order, except where noted.

1. Built: #267.
2. **Import (#264).** Two plans: the record, the checks and Python; then the phone's question screen.
3. **Agreement (#265).** One plan. `verify_pattern` first, then the checks in both readers.
4. **Joining (#271).** One plan, in this order inside it: the three lines that need no data (§8.4); the
   format, schemas and fixtures; the checks in both readers; the project screen.
5. **The loop (#266).** Two plans: `check --json`, the skill's loop and the threshold-free warnings;
   then row arithmetic. The threshold warnings wait for §12's answers.

Every one that changes the app ships a TestFlight build when it merges.

## 11. Tests and fixtures

A format change starts with a fixture (`chart-format.md` §Conformance), and both readers run every one.

- `fixtures/verify/` gains the broken documents each new code needs, each with its expected codes, as
  #267 did. Every good fixture and published pattern must give no `refuse` or `ask`, and a `warn` on
  one is looked at before it lands.
- `fixtures/chart-format/pieces-joined/`: a small bag in Orca's shape, made up because Orca cannot be
  committed: two shaped panels, a side panel with a gauge, a `make: 2` fin sewn to a face, an opening
  left unsewn. Beside it, one broken copy per `join.*` code.
- A seam that is `eased`, one with no gauge and one with no `match` must land in `not_checked`, never
  in a finding.
- Real: `PDFImportRealTests` pins that Orca's import reports `join.seams` naming pages 13 to 16. When
  the pages have been read, a local, gitignored file of Orca's joins checks that the real bag passes.

## 12. Still to learn

**From Orca's pages 13 to 16:** read on 26 December, once, from the pictures. No seam gives a length, a
stitch count or a ratio. The side panel meets both body panels stitch by stitch and its rows
are changed until it fits. The fins and the tail are sewn to the finished body, two of the fins at a slant.
The strap is held by rings. The dorsal fin has 14 stitches on one edge and 14 rows on another, and is
placed on 13 rows; the page does not say which edge is sewn. The gauge is stated once, for the whole bag.
So for Orca, given its joins, `join.place` and `join.apart` have something to check, and `join.count` and
`join.length` do not. §8.2 has what they needed.

**From a crocheter:**

1. If the picture and the words disagree on one row, which do you trust, or would you want to be
   asked? (§4 decision 5)
2. How far off the stated size makes you call a blanket pattern wrong? (`self.size`)
3. Sewing a side panel to a curved edge, how much longer can one side be before you would undo it?
   (`join.length`)
4. When two edges are meant to match stitch for stitch and one has a stitch or two more, do you fudge
   it or go back? (`join.count`)
5. Do patterns tell you when to ease or stretch a seam, or do you just know? (`fit`)
6. What is the most stitches you have added at one edge in one row, and the most colours you would
   expect in one? (§9.2)
7. When a row ends "(24 sts)" and the turning chain counts as a stitch, is the chain one of the 24?
   (`self.count`)
8. How often do you see "repeat until it measures X, then work a last row"? Both readers refuse a
   written piece in that shape today.

## 13. Success criteria

- No finding refuses unless it is proved, and every report says what it did not check.
- Every existing chart, bundle and fixture opens unchanged, with the same id.
- The same broken file gets the same code from Python and from the app.
- A row misread on import is asked about, on the phone and in Python, and never blamed on the corner
  unless another corner fits better.
- Orca's import says that its seams were not checked and names the pages. Given its joins, it passes;
  with a fin moved to row 120 of a 77-row panel, it is refused.
