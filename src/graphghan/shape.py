"""Whether a file's JSON has the types its kind of document needs, before any rule looks at it.

The Swift reader decodes a whole file into typed values and opens nothing when one is missing or
wrong. This is the same question asked in Python, so that a file the phone cannot read is not one a
report here calls fine (#265).

A shape is a type name ("text", "whole", "number", "true or false"), a list of one shape, a mapping of
keys to shapes, or `Maybe` of any of them: a key that may be left out or null. `Each` is an object whose
keys are the author's own. Keys a shape does not name are ignored, as the format says.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Maybe:
    shape: object


@dataclass(frozen=True)
class Each:
    shape: object


def _is(value, name: str) -> bool:
    if name == "true or false":
        return isinstance(value, bool)
    if isinstance(value, bool):
        return False
    if name == "text":
        return isinstance(value, str)
    if isinstance(value, int):
        return name == "number" or abs(value) < 2**63
    # 7.0 is a whole number to JSON Schema and to Swift.
    return isinstance(value, float) and (name == "number" or (value.is_integer() and abs(value) < 2**63))


def misfit(value, shape, at: str = "") -> str | None:
    """The first place `value` is not of `shape`, as a sentence; None when it fits."""
    here = at or "the document"
    if isinstance(shape, Maybe):
        return None if value is None else misfit(value, shape.shape, at)
    if isinstance(shape, str):
        return None if _is(value, shape) else f"{here} is {_named(value)}, not {shape}"
    if isinstance(shape, list):
        if not isinstance(value, list):
            return f"{here} is {_named(value)}, not a list"
        inside = ((item, shape[0], f"{at}[{i}]") for i, item in enumerate(value))
    elif not isinstance(value, dict):
        return f"{here} is {_named(value)}, not an object"
    elif isinstance(shape, Each):
        inside = ((item, shape.shape, f"{at}.{key}") for key, item in value.items())
    else:
        inside = ((value.get(key), s, f"{at}.{key}" if at else key) for key, s in shape.items())
    return next(filter(None, (misfit(*part) for part in inside)), None)


def _named(value) -> str:
    if value is None:
        return "missing"
    kinds = {bool: "true or false", str: "text", dict: "an object", list: "a list"}
    return kinds.get(type(value), "a number")
