#!/usr/bin/env python3
"""
fields.py - load a FIELD PACK: the data that makes OpenFaculty generic.

WHAT A PACK IS
--------------
Everything that used to be a phage-specific constant scattered across
`grants.py`, `nsf.py`, `ukri.py`, `cordis.py` and `concepts.py` -- the NIH/
NSF/UKRI/CORDIS query stems, the bench labelling question, and the
`concepts.py` Concept list -- now lives in one JSON file per field, shipped
under `openfaculty/fields/`. Those modules no longer hold a field's
vocabulary; they take a loaded pack and read it.

A pack is:
    {
      "name": "phage",
      "question": "<the bench labelling question for this field>",
      "stems": {"nih": [...], "nsf": [...], "ukri": [...], "cordis": [...]},
      "concepts": [
        {"key": ..., "label": ..., "pattern": ..., "why": ...,
         "disqualifiers": [...]},
        ...
      ]
    }

`stems` keys are source names; a field need not have stems for every
source (NIH cannot fund civil engineering, so the shipped
`civil-engineering.json` has no `"nih"` key -- a missing key means
"not collected from this source", not an error). `concepts` may be `[]`
for a field with no measured concept layer yet (civil engineering today):
callers get an empty tuple and every abstract reads as "no concept found",
which is the refusal this project's own rubric asks for rather than a
guessed scorer.

WHY A LOADER, NOT A DICT IMPORT
-------------------------------
A user's own field is a PATH, not a name shipped in the package, and the
two need one validated entry point with one clear error message -- not a
different KeyError from each of five call sites the way the old per-module
`FIELDS_OF_STUDY[field]` lookups produced.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field as _dc_field
from pathlib import Path

PACKS_DIR = Path(__file__).resolve().parent / "fields"

REQUIRED_KEYS = ("name", "question", "stems", "concepts")


@dataclass(frozen=True)
class ConceptSpec:
    """One concept as loaded from a pack, before `concepts.Concept` wraps it."""
    key: str
    label: str
    pattern: str
    why: str
    disqualifiers: tuple[str, ...] = ()


@dataclass(frozen=True)
class FieldPack:
    name: str
    question: str
    stems: dict[str, list[str]] = _dc_field(default_factory=dict)
    concepts: tuple[ConceptSpec, ...] = ()
    source_path: str = ""

    def stems_for(self, source: str) -> list[str]:
        """Query stems for one source (nih/nsf/ukri/cordis).

        Missing is an error, not a silent empty list -- RULES #1 again: a
        field that was never measured against a source should refuse that
        source rather than return nothing and look like a working search
        with zero results.
        """
        try:
            return self.stems[source]
        except KeyError:
            raise SystemExit(
                f"field {self.name!r} has no measured stems for source "
                f"{source!r}.\n"
                f"  sources it does have: {', '.join(sorted(self.stems)) or 'none'}\n"
                f"  A field/source pair needs its own measured query stems "
                f"before it can be collected -- see any shipped pack's "
                f"README section on how civil-engineering's were measured. "
                f"Guessing them produces a confident wrong ordering."
            ) from None


def _validate(data: dict, where: str) -> None:
    missing = [k for k in REQUIRED_KEYS if k not in data]
    if missing:
        raise ValueError(
            f"malformed field pack at {where}: missing key(s) "
            f"{', '.join(missing)}. A pack needs all of "
            f"{', '.join(REQUIRED_KEYS)}.")
    if not isinstance(data["name"], str) or not data["name"]:
        raise ValueError(f"malformed field pack at {where}: 'name' must be "
                          f"a non-empty string")
    if not isinstance(data["question"], str) or not data["question"].strip():
        raise ValueError(f"malformed field pack at {where}: 'question' must "
                          f"be a non-empty string")
    if not isinstance(data["stems"], dict):
        raise ValueError(f"malformed field pack at {where}: 'stems' must be "
                          f"an object mapping source name to a list of terms")
    for src, terms in data["stems"].items():
        if not isinstance(terms, list) or not all(isinstance(t, str) for t in terms):
            raise ValueError(
                f"malformed field pack at {where}: stems[{src!r}] must be a "
                f"list of strings")
    if not isinstance(data["concepts"], list):
        raise ValueError(f"malformed field pack at {where}: 'concepts' must "
                          f"be a list (may be empty)")
    for i, c in enumerate(data["concepts"]):
        if not isinstance(c, dict):
            raise ValueError(
                f"malformed field pack at {where}: concepts[{i}] must be an "
                f"object")
        cmissing = [k for k in ("key", "label", "pattern", "why") if k not in c]
        if cmissing:
            raise ValueError(
                f"malformed field pack at {where}: concepts[{i}] missing "
                f"key(s) {', '.join(cmissing)}")


def shipped_packs() -> list[str]:
    """Names of the field packs shipped with the package."""
    if not PACKS_DIR.is_dir():
        return []
    return sorted(p.stem for p in PACKS_DIR.glob("*.json"))


def load(name_or_path: str) -> FieldPack:
    """Load a field pack by shipped name or by a path to the user's own JSON.

    A shipped name (e.g. `"phage"`) is tried first; anything that is not a
    known shipped name is tried as a filesystem path. Either way the result
    is validated against `REQUIRED_KEYS`, and a malformed pack raises with a
    message a user can act on -- naming the missing keys and, for an unknown
    shipped name, every pack that IS available.
    """
    shipped = PACKS_DIR / f"{name_or_path}.json"
    if shipped.is_file():
        where = str(shipped)
        data = json.loads(shipped.read_text(encoding="utf-8"))
    else:
        p = Path(name_or_path)
        if not p.is_file():
            known = shipped_packs()
            raise SystemExit(
                f"no such field pack: {name_or_path!r}\n"
                f"  shipped packs: {', '.join(known) or 'none'}\n"
                f"  Not a shipped name and not a file on disk. Pass a "
                f"shipped pack name (above) or a path to your own JSON pack "
                f"-- see openfaculty/fields/phage.json for the shape.")
        where = str(p)
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise ValueError(f"malformed field pack at {where}: not valid "
                              f"JSON ({e})") from None

    _validate(data, where)

    concepts = tuple(
        ConceptSpec(
            key=c["key"], label=c["label"], pattern=c["pattern"],
            why=c["why"], disqualifiers=tuple(c.get("disqualifiers") or ()),
        )
        for c in data["concepts"]
    )
    return FieldPack(
        name=data["name"], question=data["question"],
        stems={k: list(v) for k, v in data["stems"].items()},
        concepts=concepts, source_path=where,
    )
