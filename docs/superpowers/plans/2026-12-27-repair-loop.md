# Repair Loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A pattern a model writes is checked by code, and what is proved wrong goes back to the model at most three times before a person sees it (#266, first of two plans; row arithmetic is the second).

**Architecture:** `src/graphghan/check.py` turns a slug, a folder, a bundle or one document into a report from `verify.py`. The command line prints it. Warnings for likely mistakes are new findings in `chartdoc.chart_findings`. The loop itself is a section of the graphghan skill, because the package calls no model.

**Tech Stack:** Python 3.12+.

**Spec:** [`docs/superpowers/specs/2026-12-26-verification-design.md`](../specs/2026-12-26-verification-design.md) §9.1, §9.2.

## Global Constraints

- "`graphghan check <slug> --json` prints the pattern report and exits non-zero on a `refuse` or an `ask`."
- "The loop is in the graphghan skill, not the package, which calls no model: propose, check, revise, at most three times, then stop with a clean report or say what is still wrong."
- "Only proved findings go back to the model. Likely ones go to the person."
- "A clean report does not mean the pattern is the one that was asked for, and the skill says so."
- All new warnings are `warn`, likely. None needs a threshold. Every good fixture and the published pattern stay free of them.

## Decisions this plan makes

1. **A slug is checked as it would be published,** built in memory from `design.py`, so the loop needs no `render`.
2. **`check` also takes a folder with a `pattern.json`, a `.graphghan` file, or one chart or rows document,** because the package cannot author pieces yet and joins need something to be checked with.
3. **`--json` prints the report and nothing else.** The shape checks of `[checks]` and the pattern's own tests stay in plain `check`, which now prints the report's findings too.
4. **Exit codes:** 0 clean, 1 something proved is wrong, 2 nothing could be checked.
5. **An unused colour is only said when no chart of the pattern uses it,** because the pieces of a pattern often share one key.
6. **Codes:** `odd.colour-twice`, `odd.colour-unused`, `odd.row-apart`, `odd.technique`. Python only; the app does not show warnings about a chart.

## Review Focus

1. A design that raises: `check --json` says so on stderr and prints no half report.
2. A `.graphghan` file that is no zip, or whose `pattern.json` is no JSON.
3. A shaped piece's ground with the same hex as a yarn: the ground is no colour, so nothing is said.
4. A one-row chart, and a chart refused for another reason: no warning on top.
5. The report for a gauge the last build left active: `size` must be each chart's own.

---

### Task 1: The warnings

**Files:** Modify `src/graphghan/chartdoc.py`, `src/graphghan/verify.py`, `docs/chart-format.md`; Test `tests/test_odd.py`.

- [ ] One test for each code, one for each Review Focus line that is about them, and `test_good_charts_have_no_warnings` over every good fixture and published chart.
- [ ] Implement, run, commit.

### Task 2: `check --json`

**Files:** Create `src/graphghan/check.py`; Modify `src/graphghan/cli.py`, `src/graphghan/publish.py`; Test `tests/test_check.py`.

**Interfaces:** `check.report_for(target: Path) -> Report | PatternReport`, raising `CannotCheck`; `publish.built_docs(meta, design) -> list[tuple[str, dict]]`; `Report.clean`, `PatternReport.clean`.

- [ ] The published pattern is clean and exits 0; a chart with a wrong total exits 1 and names its code; a missing file, a bad zip and a broken `design.py` exit 2 with nothing on stdout.
- [ ] Implement, run, commit.

### Task 3: The loop in the skill

**Files:** Modify `.claude/skills/graphghan/SKILL.md`, `references/workflow.md`.

- [ ] A section that says who proposes what, what goes back, when to stop, and what a clean report does not mean.
