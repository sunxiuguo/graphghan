# Row Arithmetic Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A written piece whose row uses more or fewer stitches than the row below has is pointed out (#266, second of two plans).

**Architecture:** `src/graphghan/arithmetic.py` reads one line of row text into the stitches it uses and makes, or says it can't. `verify_rows` compares each row with the one below. Python only: it warns, and the app shows no warnings about a document.

**Tech Stack:** Python 3.12+.

**Spec:** [`docs/superpowers/specs/2026-12-26-verification-design.md`](../specs/2026-12-26-verification-design.md) §9.3.

## Global Constraints

- "Over a closed table (sc, hdc, dc, tr, inc, dec, ch, sk, sl st): the stitches a row uses match the row below (`self.uses`, warn, likely). Any other word makes the row `not_checked`."
- "It warns because 39 of the 109 patterns surveyed define stitches of their own."
- A row is read whole or not at all. Nothing is guessed from half a line.

## Decisions this plan makes

1. **What a row can be written as:** `6 sc`, `sc 6`, `sc`, `(sc 2, inc) x 6`, `*sc, inc* 6 times`, separated by commas, semicolons, full stops or "and"; `turn`; the row's own label; a colour of the key in brackets; "from the second chain from the hook"; a closing total. `sc 2 inc` could be read two ways, so it isn't read.
2. **A bracket with no number of times is not read:** it can mean all of it in one stitch.
3. **The row below has its stated `count`, or else what its words make.** A chain or a slip stitch in the middle of a row makes something the next row may or may not work into, so such a row makes nobody knows how many.
4. **A turning chain of two or more may stand for a stitch** (claim 2: 16 patterns say yes, 10 no), so either count will do.
5. **An entry for several rows is held to its own `count`** from its second row on, unless the rows grow.
6. **`self.makes` comes with it:** the words of a row make another number than its `count`. The reading is the same, and a wrong count is the slip a model makes most.

## Review Focus

1. A line that means something else than the table: "2 sc in next st", "sc2tog", "sc in each st", "FPdc", "dc3tog". None is read.
2. A pattern of rounds, a pattern in UK terms: the arithmetic is the same.
3. An open-ended last entry, and row 1, which uses a chain and not a row.
4. A line of ten thousand brackets.
5. Every rows document in the fixtures stays free of warnings.

---

### Task 1: Read a row

**Files:** Create `src/graphghan/arithmetic.py`; Test `tests/test_arithmetic.py`.

**Interfaces:** `read_row(text: str, colours: Collection[str]) -> Row | None`; `Row(uses: int, makes: int | None, starts: int, ends: int)`, the last two the chains before the first stitch and after the last.

### Task 2: Compare the rows

**Files:** Modify `src/graphghan/arithmetic.py`, `src/graphghan/verify.py`, `docs/chart-format.md`, `.claude/skills/graphghan/SKILL.md`; Test `tests/test_arithmetic.py`, `tests/test_verify.py`.

**Interfaces:** `rows_warnings(doc: dict) -> tuple[list[Finding], int]`: the findings, and how many entries nobody could read.

---

## What the build changed

A reviewer ran about fifty real ways of writing rows through the first version, and it warned about a dozen sound ones. Each ruling leans to silence, and costs a slip that goes unsaid.

- **A slip stitch is read only at the end of a line,** where it closes a round or is the last stitch, so either number will do. Anywhere else it may be a picot.
- **Two stitch words that run on are not read:** `sc dec` is one decrease. Nor is a line with no number in it, or one whose `count` is a multiple of what its words make: `sc 2, inc (24)` goes on along the row.
- **Chains from the hook count only in the row worked into the foundation,** and a foundation listed as a row of its own has no stitches to use.
- **More than four chains at an edge are new stitches,** so nothing is compared across them.
- **A `count` on a row with chains in the middle is not what the next row works into.**
- **One text for several rows that grow is not held to a `count`,** which may be the last row's.
- **Known to warn wrongly:** `sk 2, 5 dc, sk 2, sc` where the five are a shell in one stitch and the line doesn't say so, and a short row that doesn't say it leaves stitches unworked.
