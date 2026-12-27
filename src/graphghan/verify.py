"""The verification report for one chart document (#263, docs/chart-format.md §Verification).

`chartdoc.validate_document` answers "may this be written or opened?" with a list of sentences.
The report carries the same refusals with stable codes, adds what is worth saying but is no reason
to refuse, and lists what nobody looked at, so that silence never reads as approval.
"""

from __future__ import annotations

from dataclasses import dataclass

from .agreement import chart_asks, unread_totals
from .chartdoc import chart_findings, passes_are_placed
from .findings import Finding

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
    "odd.palette",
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


@dataclass(frozen=True)
class NotChecked:
    code: str
    message: str


@dataclass(frozen=True)
class Report:
    chart_id: str | None
    findings: tuple[Finding, ...]
    checked: tuple[str, ...]
    not_checked: tuple[NotChecked, ...]

    @property
    def refused(self) -> bool:
        return any(f.severity == "refuse" for f in self.findings)

    def to_dict(self) -> dict:
        return {
            "verifier": VERIFIER,
            "subject": {"kind": "chart", "id": self.chart_id},
            "findings": [
                {
                    "code": f.code,
                    "severity": f.severity,
                    "certainty": f.certainty,
                    "where": dict(f.where),
                    "message": f.message,
                }
                for f in self.findings
            ],
            "checked": list(self.checked),
            "not_checked": [{"code": n.code, "message": n.message} for n in self.not_checked],
        }


def _not_checked(doc: dict, findings: tuple[Finding, ...]) -> list[NotChecked]:
    out = [
        NotChecked("src.compare", "This looked at the chart alone, not at the pattern it came from."),
        NotChecked("out.gauge", "A file can't show the maker's own gauge, the drape or the yarn needed."),
        NotChecked("odd.shape", "Nothing looked for likely mistakes in the shape, the gauge or the chains."),
    ]
    if doc.get("passes") is not None:
        stopped = any(f.severity == "refuse" and f.code != "work.cover" for f in findings)
        if stopped or not passes_are_placed(doc):
            why = "another problem comes first" if stopped else "a pass doesn't say where it is"
            out.append(NotChecked("work.cover", f"Nothing checked that every stitch is worked: {why}."))
    refused = any(f.severity == "refuse" for f in findings)
    written = doc.get("written")
    if written:
        out.append(NotChecked("self.written", "The words of the written rows weren't read."))
        silent = len(written) if refused else unread_totals(written)
        if silent:
            out.append(
                NotChecked("self.count", f"{silent} of {len(written)} written rows had no total compared.")
            )
    if doc.get("stats") and refused:
        out.append(
            NotChecked("self.stats", "The listed counts and size weren't compared: a problem comes first.")
        )
    return out


def verify_chart(doc: dict) -> Report:
    findings = tuple(chart_findings(doc))
    if not any(f.severity == "refuse" for f in findings):
        findings += tuple(chart_asks(doc))
    if not isinstance(doc, dict):
        doc = {}
    chart = doc.get("chart")
    cid = chart.get("id") if isinstance(chart, dict) else None
    return Report(
        chart_id=cid if isinstance(cid, str) else None,
        findings=findings,
        checked=CHART_CODES,
        not_checked=tuple(_not_checked(doc, findings)),
    )
