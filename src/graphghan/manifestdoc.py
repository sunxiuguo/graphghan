"""Pattern manifests, schemas 1 and 2 (spec 2026-09-25 §5.3). Schema 2 adds `pieces` and
`assembly`; a manifest without `pieces` is one piece, its default chart."""

from __future__ import annotations

import re

from .findings import Finding

SLUG_RE = re.compile(r"^[a-z0-9-]+$")


def _default_chart(doc: dict) -> dict | None:
    charts = doc.get("charts") or []
    return next((c for c in charts if c.get("default")), charts[0] if charts else None)


def pieces(doc: dict) -> list[dict]:
    """The pieces in the pattern's order, `make` defaulted; one implicit piece for schema 1."""
    if "pieces" not in doc:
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
        q = {"id": p["id"], "title": p["title"], "make": p.get("make", 1), "pages": p.get("pages", [])}
        if "chart" in p:
            q["chart"] = p["chart"]
        if "rows" in p:
            q["rows"] = p["rows"]
            q["rows_id"] = p.get("rows_id")
        out.append(q)
    return out


def _unreadable(doc) -> str | None:
    """Why this JSON is no manifest at all: a part of it has the wrong type."""
    if not isinstance(doc, dict):
        return f"the manifest is {type(doc).__name__}, not an object"
    for key in ("charts", "pieces", "assembly"):
        listed = doc.get(key, [])
        if not isinstance(listed, list) and not (listed is None and key != "pieces"):
            return f"{key} is {type(listed).__name__}, not a list"
        for i, item in enumerate(listed or []):
            if not isinstance(item, dict):
                return f"{key}[{i}] is not an object"
            if not isinstance(item.get("pages") or [], list):
                return f"{key}[{i}].pages is not a list"
    return None


def validate_manifest(doc: dict) -> list[str]:
    """Why this manifest must not be written or opened, as sentences; empty when it may be."""
    return [f.message for f in manifest_findings(doc)]


def manifest_findings(doc: dict) -> list[Finding]:
    """The rules a manifest keeps on its own, before any file it names is read."""
    out: list[Finding] = []

    def refuse(code: str, message: str, **where) -> None:
        out.append(Finding(code, message, where=where))

    unreadable = _unreadable(doc)
    if unreadable is not None:
        refuse("form.unreadable", unreadable)
        return out
    schema = doc.get("schema")
    charts = doc.get("charts") or []
    chart_ids = [c.get("id") for c in charts]
    defaults = [c for c in charts if c.get("default")]
    if not isinstance(doc.get("id"), str) or not SLUG_RE.fullmatch(doc["id"]):
        refuse("form.manifest", f"id {doc.get('id')!r} is not a slug")
    if charts and len(defaults) != 1:
        refuse(
            "form.manifest", f"charts has {len(defaults)} default entries; exactly one must be the default"
        )
    paths = [c.get("path") for c in charts]
    for path in sorted({str(p) for p in paths if paths.count(p) > 1}):
        refuse("form.manifest", f"charts lists the file {path} twice", path=path)
    if "pieces" not in doc:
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
        pid = p.get("id")
        if not isinstance(pid, str) or not SLUG_RE.match(pid):
            refuse("form.pieces", f"pieces[{i}].id {pid!r} is not a slug", index=i)
        elif pid in seen:
            refuse("form.pieces", f"pieces[{i}].id {pid!r} is a duplicate", index=i)
        seen.add(pid if isinstance(pid, str) else "")
        make = p.get("make", 1)
        if not isinstance(make, int) or isinstance(make, bool) or make < 1:
            refuse("form.pieces", f"pieces[{i}].make {make!r} is not an integer >= 1", index=i)
        has_chart, has_rows = "chart" in p, "rows" in p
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
        elif not isinstance(p.get("rows_id"), str):
            refuse("form.pieces", f"pieces[{i}] has `rows` but no `rows_id`", index=i)
    for c in chart_ids:
        if c not in named:
            refuse("form.pieces", f"charts lists {c!r}, which no piece names")
    if any(named.count(c) > 1 for c in named):
        refuse("form.pieces", "two pieces name the same chart; a pieced manifest lists each chart once")
    if defaults and named and defaults[0].get("id") != named[0]:
        refuse("form.pieces", "the default chart must be the first chart piece's chart")
    for i, step in enumerate(doc.get("assembly") or []):
        if not isinstance(step.get("title"), str):
            refuse("form.pieces", f"assembly[{i}] has no title", index=i)
    return out
