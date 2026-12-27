"""Written-rows documents, schema 1: a piece that is not a grid (spec 2026-09-25 §5.2).

Each entry is one printed line: rows `from`..`to` share its text; the last may be open-ended
("repeat until desired length"). Plain dicts in, plain dicts out, like chartdoc.
"""

from __future__ import annotations

import hashlib
import json

from .chartdoc import CODE_RE
from .findings import Finding

ROWS_SCHEMA = 1
_ID_KEYS = ("from", "to", "text", "count", "code", "repeat")


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def rows_id(entries: list[dict]) -> str:
    """The document's id: its rows, not its titles. An absent key stays absent, never null."""
    rows = [{k: e[k] for k in _ID_KEYS if k in e} for e in entries]
    return "sha256:" + hashlib.sha256(_canonical({"rows": rows})).hexdigest()


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _unreadable(doc) -> str | None:
    """Why this JSON is no written-rows document at all: a part of it has the wrong type."""
    if not isinstance(doc, dict):
        return f"the document is {type(doc).__name__}, not an object"
    if not isinstance(doc.get("palette") or [], list):
        return f"palette is {type(doc['palette']).__name__}, not a list"
    if not isinstance(doc.get("rows"), list):
        return f"rows is {type(doc.get('rows')).__name__}, not a list"
    for i, e in enumerate(doc["rows"]):
        if not isinstance(e, dict):
            return f"rows[{i}] is not an object"
        for key in ("from", "to", "count"):
            if (key in e or key == "from") and not _is_int(e.get(key)):
                return f"rows[{i}].{key} {e.get(key)!r} is not a whole number"
        for key in ("label", "text", "code", "repeat"):
            if key in e and not isinstance(e[key], str):
                return f"rows[{i}].{key} {e[key]!r} is not text"
        if "text" not in e:
            return f"rows[{i}] has no text"
    return None


def validate_rows_document(doc: dict) -> list[str]:
    """Why this document must not be written or opened, as sentences; empty when it may be."""
    return [f.message for f in rows_findings(doc)]


def rows_findings(doc: dict) -> list[Finding]:
    """What the JSON Schema cannot say: the rows tile 1..N, only the last is open, codes exist, the id."""
    out: list[Finding] = []

    def refuse(code: str, message: str, **where) -> None:
        out.append(Finding(code, message, where=where))

    unreadable = _unreadable(doc)
    if unreadable is not None:
        refuse("form.unreadable", unreadable)
        return out
    if doc.get("schema") != ROWS_SCHEMA:
        refuse("form.schema", f"schema {doc.get('schema')!r} is not {ROWS_SCHEMA}")
    entries = doc["rows"]
    if not entries:
        refuse("form.entries", "rows is empty")
        return out
    codes = [p.get("code") for p in doc.get("palette") or [] if isinstance(p, dict)]
    expected = 1
    for i, e in enumerate(entries):
        start, end = e["from"], e.get("to")
        if start != expected:
            message = f"rows[{i}] starts at {start!r}; row {expected} is missing or printed twice"
            refuse("form.entries", message, index=i)
            return out
        if end is None:
            if "repeat" not in e:
                refuse("form.entries", f"rows[{i}] has no `to` and no `repeat`", index=i)
            elif i != len(entries) - 1:
                refuse("form.entries", f"rows[{i}] is open-ended; only the last entry may be", index=i)
            expected = None
        elif end < start:
            refuse("form.entries", f"rows[{i}].to {end!r} is before its `from` {start}", index=i)
            return out
        else:
            expected = end + 1
        if "count" in e and e["count"] < 1:
            refuse("form.entries", f"rows[{i}].count {e['count']!r} is not a positive integer", index=i)
        if "code" in e and (not CODE_RE.match(e["code"]) or e["code"] not in codes):
            refuse("form.entries", f"rows[{i}] uses code {e['code']!r}, which is not in the palette", index=i)
        if expected is None:
            break
    if doc.get("id") != rows_id(entries):
        refuse("form.id", f"id {doc.get('id')!r} does not match the rows ({rows_id(entries)})")
    return out


def total_rows(doc: dict) -> int | None:
    last = doc["rows"][-1]
    return last.get("to")


def _all_counted(doc: dict) -> bool:
    return all("count" in e for e in doc["rows"])


def total_stitches(doc: dict) -> int | None:
    if total_rows(doc) is None or not _all_counted(doc):
        return None
    return sum(e["count"] * (e["to"] - e["from"] + 1) for e in doc["rows"])


def stitches_before(doc: dict, row: int) -> int | None:
    """Stitches in rows 1 .. row-1, when every entry states its count."""
    if not _all_counted(doc):
        return None
    total = 0
    for e in doc["rows"]:
        last = e.get("to", row - 1)
        n = max(0, min(last, row - 1) - e["from"] + 1)
        total += n * e["count"]
    return total


def pass_at(doc: dict, row: int) -> dict | None:
    """Row `row` as the Work screen shows it: the entry's text, labelled with its place in a range."""
    if row < 1:
        return None
    for i, e in enumerate(doc["rows"]):
        end = e.get("to")
        if row < e["from"] or (end is not None and row > end):
            continue
        k = row - e["from"] + 1
        if end is None:
            label = f"{e['label']} ({k})"
        elif end == e["from"]:
            label = e["label"]
        else:
            label = f"{e['label']} ({k} of {end - e['from'] + 1})"
        return {"label": label, "text": e["text"], "count": e.get("count"), "code": e.get("code"), "entry": i}
    return None
