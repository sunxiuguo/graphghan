"""One report for whatever `graphghan check` is pointed at (#266): a pattern folder as it would be
published, a folder with a `pattern.json`, a `.graphghan` file, or one chart or written-rows document.

Nothing here writes, and nothing here calls a model. The loop that does is in the graphghan skill.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import zipfile
import zlib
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


def _read(path: Path, name: str) -> bytes:
    """A plain file's bytes, up to the most a document may have. A pipe would never end."""
    try:
        if not path.is_file():
            raise CannotCheck(f"{name} is not a file")
        with path.open("rb") as f:
            data = f.read(MOST_BYTES + 1)
    except (OSError, ValueError) as e:  # ValueError: a name no file can have
        raise CannotCheck(f"{name} can't be read: {e}") from None
    if len(data) > MOST_BYTES:
        raise CannotCheck(f"{name} is too big to be part of a pattern")
    return data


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
    if not path.is_file():
        raise CannotCheck(f"{path.name} is not a file")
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
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError, OSError) as e:
        raise CannotCheck(f"{path.name} can't be opened: {e}") from None


def _folder(path: Path) -> PatternReport:
    doc = _json(_read(path / MANIFEST_NAME, MANIFEST_NAME), MANIFEST_NAME)
    root = path.resolve()
    documents = {}
    for name in _named(doc):
        try:
            file = (root / name).resolve()
            inside = file.is_relative_to(root) and file.is_file()
        except (OSError, ValueError, RuntimeError):
            # A name no file can have, or a link to itself (RuntimeError until 3.13): a file that isn't there.
            continue
        if inside:
            documents[name] = _json(_read(file, name), name)
    return verify_pattern(doc, documents)


@contextlib.contextmanager
def _quiet():
    """What a design prints, or a program it runs, is not part of the report."""
    sys.stdout.flush()
    kept = os.dup(1)
    try:
        os.dup2(2, 1)
        with contextlib.redirect_stdout(sys.stderr):
            yield
    finally:
        for stream in {sys.stdout, sys.__stdout__} - {None}:  # what was written past `print` is still in here
            stream.flush()
        os.dup2(kept, 1)
        os.close(kept)


def _design(path: Path) -> PatternReport:
    """The pattern as `render` would publish it, built in memory."""
    try:
        with _quiet():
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
    doc = _json(_read(target, target.name), target.name)
    if isinstance(doc, dict) and "piece" in doc and "chart" not in doc:
        return verify_rows(doc)
    return verify_chart(doc)
