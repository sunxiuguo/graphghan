"""Pattern manifests, schemas 1 and 2 (spec 2026-09-25 §5.3). Schema 2 adds `pieces` and
`assembly`; a manifest without `pieces` is one piece, its default chart."""

from __future__ import annotations

import re

from .findings import Finding
from .joins import step_findings
from .shape import Maybe, misfit

SLUG_RE = re.compile(r"^[a-z0-9-]+$")


def _default_chart(doc: dict) -> dict | None:
    charts = doc.get("charts") or []
    return next((c for c in charts if c.get("default")), charts[0] if charts else None)


def pieces(doc: dict) -> list[dict]:
    """The pieces in the pattern's order, `make` defaulted; one implicit piece for schema 1."""
    if doc.get("pieces") is None:
        chart = _default_chart(doc)
        return [
            {
                "id": "chart",
                "title": doc.get("title", ""),
                "make": 1,
                "chart": chart["id"] if chart else None,
                "pages": [],
            }
        ]
    out = []
    for p in doc["pieces"]:
        # A null key reads as an absent one, as the Swift reader reads it.
        make = 1 if p.get("make") is None else int(p["make"])
        q = {"id": p["id"], "title": p["title"], "make": make, "pages": p.get("pages") or []}
        if p.get("chart") is not None:
            q["chart"] = p["chart"]
        if p.get("rows") is not None:
            q["rows"] = p["rows"]
            q["rows_id"] = p.get("rows_id")
        out.append(q)
    return out


STRETCH_SHAPE = {
    "piece": "text",
    "edge": "text",
    **dict.fromkeys(("from", "to", "from_stitch", "to_stitch", "copy"), Maybe("whole")),
}
MANIFEST_SHAPE = {
    "schema": "whole",
    "id": "text",
    "title": "text",
    "version": "text",
    **dict.fromkeys(("dedication", "quote", "author", "license", "preview", "updated"), Maybe("text")),
    "palette": Maybe([{"code": "text", "name": "text", "hex": "text"}]),
    "charts": [
        {
            **dict.fromkeys(("id", "variant", "gauge_key", "path", "preview", "stitch"), "text"),
            **dict.fromkeys(("width", "height", "colors", "stitches", "yards_est"), "whole"),
            "default": "true or false",
            "size": Maybe({"width": "number", "height": "number", "unit": "text"}),
            "changes_per_row": {"mean": "number", "max": "number"},
        }
    ],
    "pieces": Maybe(
        [
            {
                "id": "text",
                "title": "text",
                "make": Maybe("whole"),
                **dict.fromkeys(("chart", "rows", "rows_id"), Maybe("text")),
                "pages": Maybe(["whole"]),
            }
        ]
    ),
    "assembly": Maybe(
        [
            {
                "title": "text",
                "text": Maybe("text"),
                "pages": Maybe(["whole"]),
                "joins": Maybe(
                    [
                        {
                            "a": [STRETCH_SHAPE],
                            "b": [STRETCH_SHAPE],
                            **dict.fromkeys(("match", "fit"), Maybe("text")),
                            "hardware": Maybe("true or false"),
                        }
                    ]
                ),
            }
        ]
    ),
}
MOST_COPIES = 1_000_000


def _unusable_paths(doc: dict) -> list[str]:
    """The paths that cannot be files in one folder: an empty or `.` part, or a file inside a file."""
    paths = ["pattern.json", *([doc["preview"]] if doc.get("preview") else [])]
    paths += [c[key] for c in doc["charts"] for key in ("path", "preview")]
    paths += [p["rows"] for p in doc.get("pieces") or [] if p.get("rows") is not None]
    out = [p for p in paths if any(part in ("", ".", "..") for part in p.split("/"))]
    return out + [p for p in paths if any(p.startswith(other + "/") for other in paths)]


def validate_manifest(doc: dict) -> list[str]:
    """Why this manifest must not be written or opened, as sentences; empty when it may be."""
    return [f.message for f in manifest_findings(doc)]


def manifest_findings(doc: dict) -> list[Finding]:
    """The rules a manifest keeps on its own, before any file it names is read."""
    out = _own_findings(doc)
    if not out:  # a join can only be looked for among pieces that hold together
        out += step_findings(doc.get("assembly") or [], pieces(doc))
    return out


def _own_findings(doc: dict) -> list[Finding]:
    out: list[Finding] = []

    def refuse(code: str, message: str, **where) -> None:
        out.append(Finding(code, message, where=where))

    unreadable = misfit(doc, MANIFEST_SHAPE)
    if unreadable is not None:
        refuse("form.unreadable", unreadable)
        return out
    schema = doc.get("schema")
    charts = doc["charts"]
    chart_ids = [c["id"] for c in charts]
    defaults = [c for c in charts if c["default"]]
    if not SLUG_RE.fullmatch(doc["id"]):
        refuse("form.manifest", f"id {doc.get('id')!r} is not a slug")
    if charts and len(defaults) != 1:
        refuse(
            "form.manifest", f"charts has {len(defaults)} default entries; exactly one must be the default"
        )
    paths = [c["path"] for c in charts]
    for path in sorted({p for p in paths if paths.count(p) > 1}):
        refuse("form.manifest", f"charts lists the file {path} twice", path=path)
    for path in dict.fromkeys(_unusable_paths(doc)):
        refuse("form.manifest", f"{path!r} is not a file inside the pattern", path=path)
    if doc.get("pieces") is None:
        if schema not in (1, 2):
            refuse("form.schema", f"schema {schema!r} is not 1 or 2")
        if not charts:
            refuse("form.manifest", "charts is empty, and there are no pieces")
        return out
    if schema != 2:
        refuse("form.schema", f"pieces needs schema 2, not {schema!r}")
    ps = doc["pieces"]
    if not ps:
        refuse("form.pieces", "pieces is empty")
        return out
    seen: set[str] = set()
    named: list[str] = []
    for i, p in enumerate(ps):
        pid = p["id"]
        if not SLUG_RE.fullmatch(pid):
            refuse("form.pieces", f"pieces[{i}].id {pid!r} is not a slug", index=i)
        elif pid in seen:
            refuse("form.pieces", f"pieces[{i}].id {pid!r} is a duplicate", index=i)
        seen.add(pid)
        make = p.get("make")
        if make is not None and not 1 <= make <= MOST_COPIES:
            refuse("form.pieces", f"pieces[{i}].make {make!r} is not an integer >= 1", index=i)
        has_chart, has_rows = p.get("chart") is not None, p.get("rows") is not None
        if has_chart == has_rows:
            refuse("form.pieces", f"pieces[{i}] must name exactly one of `chart` and `rows`", index=i)
        elif has_chart:
            if p["chart"] not in chart_ids:
                refuse(
                    "form.pieces",
                    f"pieces[{i}] names a chart {p['chart']!r} that is not in `charts`",
                    index=i,
                )
            named.append(p["chart"])
        elif p.get("rows_id") is None:
            refuse("form.pieces", f"pieces[{i}] has `rows` but no `rows_id`", index=i)
    for c in chart_ids:
        if c not in named:
            refuse("form.pieces", f"charts lists {c!r}, which no piece names")
    if any(named.count(c) > 1 for c in named):
        refuse("form.pieces", "two pieces name the same chart; a pieced manifest lists each chart once")
    if defaults and named and defaults[0]["id"] != named[0]:
        refuse("form.pieces", "the default chart must be the first chart piece's chart")
    return out
