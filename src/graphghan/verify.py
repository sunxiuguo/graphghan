"""Verification reports: one chart, one written-rows document, or a whole pattern (#263, #265,
docs/chart-format.md §Verification).

`chartdoc.validate_document` answers "may this be written or opened?" with a list of sentences.
The report carries the same refusals with stable codes, adds what is worth saying but is no reason
to refuse, and lists what nobody looked at, so that silence never reads as approval.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace

from . import joins, manifestdoc
from .agreement import chart_asks, manifest_asks, rows_asks, uncompared_rows, uncompared_written
from .arithmetic import rows_warnings
from .chartdoc import chart_findings, no_stitch_code, parse_runs, passes_are_placed
from .findings import Finding
from .manifestdoc import manifest_findings
from .rowsdoc import rows_findings

VERIFIER = "graphghan-verify/1"

# Every code a chart report can carry. The Swift reader's `ChartError.code` and
# `SequenceError.code` use the same values; docs/chart-format.md §Verification lists them all.
CHART_CODES = (
    "form.boundary",
    "form.cell-kind",
    "form.foundation",
    "form.gauge",
    "form.id",
    "form.layers",
    "form.limits",
    "form.no-stitch",
    "form.palette",
    "form.passes",
    "form.rows",
    "form.schema",
    "form.size",
    "form.stats",
    "form.technique",
    "form.unreadable",
    "form.written",
    "odd.colour-twice",
    "odd.colour-unused",
    "odd.palette",
    "odd.row-apart",
    "odd.technique",
    "self.count",
    "self.row-number",
    "self.stats",
    "self.text",
    "work.cover",
    "work.foundation",
    "work.order",
    "work.passes",
    "work.row-empty",
    "work.row-gap",
)

# And a written-rows document's, and a manifest's together with the files it names.
ROWS_CODES = (
    "form.boundary",
    "form.entries",
    "form.gauge",
    "form.id",
    "form.schema",
    "form.unreadable",
    "self.count",
    "self.makes",
    "self.row-number",
    "self.text",
    "self.uses",
)
PATTERN_CODES = (
    "form.file",
    "form.id",
    "form.manifest",
    "form.pieces",
    "form.schema",
    "form.unreadable",
    *joins.JOIN_CODES,
    "self.stats",
)


@dataclass(frozen=True)
class NotChecked:
    code: str
    message: str


def _refuses(findings: tuple[Finding, ...]) -> bool:
    return any(f.severity == "refuse" for f in findings)


def _clean(findings) -> bool:
    """Nothing in it is proved wrong. What is only likely is for a person to look at."""
    return not any(f.severity in ("refuse", "ask") for f in findings)


def _body(findings, checked, not_checked) -> dict:
    return {
        "findings": [
            {
                "code": f.code,
                "severity": f.severity,
                "certainty": f.certainty,
                "where": dict(f.where),
                "message": f.message,
            }
            for f in findings
        ],
        "checked": list(checked),
        "not_checked": [{"code": n.code, "message": n.message} for n in not_checked],
    }


@dataclass(frozen=True)
class Report:
    """What was found in one document, `chart` or `rows`."""

    kind: str
    id: str | None
    findings: tuple[Finding, ...]
    checked: tuple[str, ...]
    not_checked: tuple[NotChecked, ...]

    @property
    def refused(self) -> bool:
        return _refuses(self.findings)

    @property
    def clean(self) -> bool:
        return _clean(self.findings)

    def every_finding(self) -> Iterator[Finding]:
        yield from self.findings

    def to_dict(self) -> dict:
        subject = {"kind": self.kind, "id": self.id}
        return {
            "verifier": VERIFIER,
            "subject": subject,
            **_body(self.findings, self.checked, self.not_checked),
        }


@dataclass(frozen=True)
class PatternReport:
    """What was found in a manifest, and one report for each document it names, in its order."""

    id: str | None
    findings: tuple[Finding, ...]
    documents: tuple[tuple[str, Report], ...]
    checked: tuple[str, ...]
    not_checked: tuple[NotChecked, ...]

    @property
    def refused(self) -> bool:
        return _refuses(self.findings) or any(r.refused for _, r in self.documents)

    @property
    def clean(self) -> bool:
        return _clean(self.every_finding())

    def every_finding(self) -> Iterator[Finding]:
        yield from self.findings
        for _, report in self.documents:
            yield from report.findings

    def to_dict(self) -> dict:
        documents = []
        for path, report in self.documents:
            d = report.to_dict()
            del d["verifier"]
            documents.append({"path": path, **d})
        return {
            "verifier": VERIFIER,
            "subject": {"kind": "pattern", "id": self.id},
            **_body(self.findings, self.checked, self.not_checked),
            "documents": documents,
        }


SOURCE_NOT_COMPARED = "This looked at the document alone, not at the pattern it came from."


def _not_compared(doc: dict) -> list[NotChecked]:
    """What `ext.graphghan.import` says about the source: which readings were compared, and which rows
    are still an open question. Nothing here when two readings agreed or a person settled them."""
    ours = doc.get("ext")
    for key in ("graphghan", "import"):
        ours = ours.get(key) if isinstance(ours, dict) else None
    if not isinstance(ours, dict):
        return [NotChecked("src.compare", SOURCE_NOT_COMPARED)]

    def whole(key):
        v = ours.get(key)
        return v if isinstance(v, int) and not isinstance(v, bool) else 0

    # A row written twice counts twice in the total, so the chart's last row is the end of the comparison.
    chart = doc.get("chart")
    height = chart.get("height") if isinstance(chart, dict) else None
    height = height if isinstance(height, int) else whole("rows_total")

    def numbers(key):
        v = ours.get(key)
        return [n for n in v if isinstance(n, int)] if isinstance(v, list) else []

    total, reached, unread = whole("rows_total"), whole("rows_checked"), whole("rows_unread")
    problem = ours.get("problem")
    if not ours.get("grid"):
        return [NotChecked("src.compare", "The chart was made from the written rows alone.")]
    if not total:
        return [NotChecked("src.compare", "The chart had no written rows to be compared with.")]
    why = []
    if problem or ours.get("check") not in ("finished", "stopped") or not reached:
        because = f": {problem}" if isinstance(problem, str) and problem else "."
        why.append(f"The picture and the written rows weren't matched when this was imported{because}")
    elif ours.get("check") == "stopped" or reached < min(total, height):
        why.append(f"The picture was compared with the written rows only up to row {reached}.")
    if unread:
        why.append(f"{unread} of {total} written rows couldn't be read.")
    if open_rows := sorted(set(numbers("rows_disagree")) - set(numbers("rows_answered"))):
        names = ", ".join(map(str, open_rows))
        why.append(
            f"The picture and the written rows disagree, and nobody has said which is right: row {names}."
        )
    return [NotChecked("src.compare", " ".join(why))] if why else []


def _not_checked(doc: dict, findings: tuple[Finding, ...]) -> list[NotChecked]:
    out = [
        *_not_compared(doc),
        NotChecked("out.gauge", "A file can't show the maker's own gauge, the drape or the yarn needed."),
        NotChecked(
            "odd.shape", "Nothing looked for a likely mistake in a row's width, the gauge or the chains."
        ),
    ]
    if doc.get("passes") is not None:
        stopped = any(f.severity == "refuse" and f.code != "work.cover" for f in findings)
        if stopped or not passes_are_placed(doc):
            why = "another problem comes first" if stopped else "a pass doesn't say where it is"
            out.append(NotChecked("work.cover", f"Nothing checked that every stitch is worked: {why}."))
    refused = _refuses(findings)
    written = doc.get("written")
    if isinstance(written, list) and written:
        out += _unread(len(written), len(written) if refused else uncompared_written(doc))
    if doc.get("stats") and refused:
        out.append(
            NotChecked("self.stats", "The listed counts and size weren't compared: a problem comes first.")
        )
    return out


def _unread(rows: int, silent: int) -> list[NotChecked]:
    """The written words nobody compared: what the stitches in them say, and `silent` rows' totals."""
    out = [NotChecked("self.written", "The words of the written rows weren't read.")]
    if silent:
        out.append(NotChecked("self.count", f"{silent} of {rows} written rows had no total compared."))
    return out


def _string(v) -> str | None:
    return v if isinstance(v, str) else None


def verify_chart(doc: dict) -> Report:
    findings = tuple(chart_findings(doc))
    if not _refuses(findings):
        findings += tuple(chart_asks(doc))
    if not isinstance(doc, dict):
        doc = {}
    chart = doc.get("chart")
    return Report(
        kind="chart",
        id=_string(chart.get("id")) if isinstance(chart, dict) else None,
        findings=findings,
        checked=CHART_CODES,
        not_checked=tuple(_not_checked(doc, findings)),
    )


def verify_rows(doc: dict) -> Report:
    findings = tuple(rows_findings(doc))
    refused, unread = _refuses(findings), 0
    if not refused:
        warnings, unread = rows_warnings(doc)
        findings += (*rows_asks(doc), *warnings)
    if not isinstance(doc, dict):
        doc = {}
    entries = doc.get("rows") if isinstance(doc.get("rows"), list) else []
    not_checked = [NotChecked("src.compare", SOURCE_NOT_COMPARED)]
    if entries:
        not_checked += _unread(len(entries), len(entries) if refused else uncompared_rows(doc))
        if not refused:
            not_checked = [n for n in not_checked if n.code != "self.written"]
        if unread:
            message = f"The stitches of {unread} of {len(entries)} written rows weren't worked out."
            not_checked.append(NotChecked("self.uses", message))
    return Report("rows", _string(doc.get("id")), findings, ROWS_CODES, tuple(not_checked))


def _bodies(manifest: dict, documents: Mapping[str, object], reports) -> dict[str, joins.Body]:
    """Each piece as a join sees it. One whose file is missing or refused has nothing to measure."""
    good = {path: report.id for path, report in reports if not report.refused}
    charts = {entry["id"]: entry["path"] for entry in manifest["charts"]}
    if default := manifestdoc.default_chart(manifest):  # one id can be two charts that differ in gauge
        charts[default["id"]] = default["path"]
    out = {}
    for piece in manifestdoc.pieces(manifest):
        path = piece.get("rows") or charts.get(piece.get("chart"))
        stated = piece.get("rows_id") if piece.get("rows") else piece.get("chart")
        if path not in good or good[path] != stated:  # another file's rows are not this piece's
            out[piece["id"]] = joins.unread_body(piece)
        elif piece.get("rows"):
            out[piece["id"]] = joins.written_body(piece, documents[path])
        else:
            out[piece["id"]] = joins.chart_body(piece, documents[path])
    return out


def _says(words: str, name: str) -> bool:
    """Whether a colour's name stands in the words by itself: `desired` does not say red."""
    return re.search(rf"(?<!\w){re.escape(name)}(?!\w)", words) is not None


def _shared_key(reports: list[tuple[str, Report]], documents) -> list[tuple[str, Report]]:
    """The pieces of a pattern often share one key, so a colour is unused only when no piece uses it."""
    used = set()
    for path, report in reports:
        if report.kind == "chart" and not report.refused:
            doc = documents[path]
            mine = {code for text in doc["rows"] for code, n in parse_runs(text) if n} - {no_stitch_code(doc)}
            used |= {(p["code"], p["hex"].lower()) for p in doc["palette"] if p["code"] in mine}
        elif report.kind == "rows" and not report.refused:
            doc = documents[path]
            words = " ".join(e["text"].lower() for e in doc["rows"])
            mine = {e.get("code") for e in doc["rows"]}
            used |= {
                (p["code"], p["hex"].lower())
                for p in doc.get("palette") or []
                if p["code"] in mine or _says(words, p["name"].lower())
            }

    def kept(path: str, f: Finding) -> bool:
        if f.code != "odd.colour-unused":
            return True
        key = {p["code"]: p["hex"].lower() for p in documents[path]["palette"]}
        return not any((code, key[code]) in used for code in f.where["codes"])

    return [(p, replace(r, findings=tuple(f for f in r.findings if kept(p, f)))) for p, r in reports]


def verify_pattern(manifest: dict, documents: Mapping[str, object]) -> PatternReport:
    """A whole pattern: its manifest, and every chart and written piece the manifest names.
    `documents` is each file's parsed JSON, keyed by the path the manifest gives it."""
    findings = manifest_findings(manifest)
    reports: list[tuple[str, Report]] = []
    if [f.code for f in findings] == ["form.unreadable"]:
        return PatternReport(None, tuple(findings), (), PATTERN_CODES, ())
    holds = not findings

    def look(path, verify, stated_id) -> Report | None:
        if path not in documents:
            message = f"the pattern names the file {path}, which is not there"
            findings.append(Finding("form.file", message, where={"path": path}))
            return None
        report = verify(documents[path])
        reports.append((path, report))
        if not report.refused and report.id != stated_id:
            message = f"the pattern lists {path} as {stated_id}, but the file is {report.id}"
            findings.append(Finding("form.id", message, where={"path": path}))
        return report

    for entry in manifest["charts"]:
        report = look(entry["path"], verify_chart, entry["id"])
        # Another chart's numbers differ for a reason already given.
        if report is not None and not report.refused and report.id == entry["id"]:
            findings.extend(manifest_asks(entry, documents[entry["path"]]))
    pieces = manifest.get("pieces") or []
    for piece in pieces:
        if piece.get("rows") is not None and piece.get("chart") is None:
            look(piece["rows"], verify_rows, piece.get("rows_id"))

    not_checked = [NotChecked("form.file", "Nothing looked for the preview pictures the pattern names.")]
    if holds:
        joined, unjoined = joins.check(manifest.get("assembly") or [], _bodies(manifest, documents, reports))
        findings += joined
        not_checked += [NotChecked(n.code, n.message) for n in unjoined]
    elif manifest.get("assembly") or manifest.get("pieces"):
        message = "How the pieces go together wasn't checked: another problem comes first."
        not_checked.append(NotChecked("join.seams", message))
    reports = _shared_key(reports, documents)
    return PatternReport(
        _string(manifest.get("id")), tuple(findings), tuple(reports), PATTERN_CODES, tuple(not_checked)
    )
