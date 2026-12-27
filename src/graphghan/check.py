"""One report for whatever `graphghan check` is pointed at (#266): a pattern folder as it would be
published, a folder with a `pattern.json`, a `.graphghan` file, or one chart or written-rows document.

Nothing here writes, and nothing here calls a model. The loop that does is in the graphghan skill.
"""

from __future__ import annotations

import contextlib
import json
import sys
import zipfile
from pathlib import Path

from .bundle import BUNDLE_UPDATED, MANIFEST_NAME
from .manifest import manifest
from .pattern import load_design, load_pattern
from .publish import built_docs
from .verify import PatternReport, Report, verify_chart, verify_pattern, verify_rows

# Past this a document is no pattern, and a zip may claim any size.
MOST_BYTES = 64 * 1024 * 1024


class CannotCheck(Exception):
    """There is nothing to look at, and why."""


def _json(data: bytes, name: str):
    try:
        return json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError) as e:
        raise CannotCheck(f"{name} is not JSON: {e}") from None


def _named(doc) -> list[str]:
    """Every document path a manifest names, as far as it can be read."""
    out = []
    for key, of in (("path", "charts"), ("rows", "pieces")):
        entries = doc.get(of) if isinstance(doc, dict) else None
        for entry in entries if isinstance(entries, list) else []:
            path = entry.get(key) if isinstance(entry, dict) else None
            if isinstance(path, str):
                out.append(path)
    return out


def _bundle(path: Path) -> PatternReport:
    try:
        with zipfile.ZipFile(path) as z:
            sizes = {i.filename: i.file_size for i in z.infolist()}

            def read(name: str):
                if sizes[name] > MOST_BYTES:
                    raise CannotCheck(f"{name} is too big to be part of a pattern")
                return _json(z.read(name), name)

            if MANIFEST_NAME not in sizes:
                raise CannotCheck(f"{path.name} has no {MANIFEST_NAME}")
            doc = read(MANIFEST_NAME)
            return verify_pattern(doc, {name: read(name) for name in _named(doc) if name in sizes})
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError) as e:
        raise CannotCheck(f"{path.name} can't be opened: {e}") from None


def _folder(path: Path) -> PatternReport:
    doc = _json((path / MANIFEST_NAME).read_bytes(), MANIFEST_NAME)
    root = path.resolve()
    documents = {}
    for name in _named(doc):
        file = (root / name).resolve()
        if file.is_relative_to(root) and file.is_file():
            documents[name] = _json(file.read_bytes(), name)
    return verify_pattern(doc, documents)


def _design(path: Path) -> PatternReport:
    """The pattern as `render` would publish it, built in memory."""
    try:
        with contextlib.redirect_stdout(sys.stderr):  # what a design prints is not part of the report
            docs = built_docs(load_pattern(path), load_design(path))
    except (Exception, SystemExit) as e:  # a design is someone's own code: it can raise anything
        raise CannotCheck(f"{path.name} can't be built: {type(e).__name__}: {e}") from e
    return verify_pattern(manifest(docs, BUNDLE_UPDATED), dict(docs))


def report_for(target: Path) -> Report | PatternReport:
    if target.is_dir():
        if (target / "pattern.toml").exists():
            return _design(target)
        if (target / MANIFEST_NAME).exists():
            return _folder(target)
        raise CannotCheck(f"{target} has neither a pattern.toml nor a {MANIFEST_NAME}")
    if not target.exists():
        raise CannotCheck(f"no such pattern or file: {target}")
    if target.suffix == ".graphghan":
        return _bundle(target)
    if target.name == MANIFEST_NAME:
        return _folder(target.parent)
    doc = _json(target.read_bytes(), target.name)
    if isinstance(doc, dict) and "piece" in doc and "chart" not in doc:
        return verify_rows(doc)
    return verify_chart(doc)
