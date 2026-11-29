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
import re
from dataclasses import dataclass, field as _dc_field
from pathlib import Path

PACKS_DIR = Path(__file__).resolve().parent / "fields"

REQUIRED_KEYS = ("name", "question", "stems", "concepts")

# The sources a hand-written, no-model `init-field` pack gets a stem for.
# `europepmc_*` (phage's three Europe PMC tracks) are a phage-specific
# refinement, not a general source, so they are not generated here.
INIT_FIELD_SOURCES = ("nih", "nsf", "ukri", "cordis")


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
    # True only for a pack with a MEASURED bench (shipped with the package
    # and benched in `bench/`). A pack written by `init-field` -- or any
    # user pack that does not opt in -- is unmeasured: its ranking is a
    # generic concept count, not a calibrated scorer, and every caller that
    # ranks with it must say so. See `concepts.generic_relevance`.
    measured: bool = False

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


def home_packs_dir() -> Path:
    """`$OPENFACULTY_HOME/fields/` -- where `init-field` writes, and the
    second place `load()` looks for a shipped name. Reads `config.HOME`
    lazily (not at import time) so tests can set `OPENFACULTY_HOME` first."""
    from openfaculty.config import HOME
    return HOME / "fields"


def home_packs() -> list[str]:
    """Names of the field packs a user has written with `init-field`."""
    d = home_packs_dir()
    if not d.is_dir():
        return []
    return sorted(p.stem for p in d.glob("*.json"))


def load(name_or_path: str) -> FieldPack:
    """Load a field pack by shipped name or by a path to the user's own JSON.

    Resolution order: a name shipped with the package, then a name under
    `$OPENFACULTY_HOME/fields/` (where `init_field()` writes -- that folder
    is never in the repo, already covered by the data/home `.gitignore`),
    then a filesystem path. Either way the result is validated against
    `REQUIRED_KEYS`, and a malformed pack raises with a message a user can
    act on -- naming the missing keys and, for an unknown name, every pack
    that IS available from either location.
    """
    shipped = PACKS_DIR / f"{name_or_path}.json"
    home_pack = home_packs_dir() / f"{name_or_path}.json"
    if shipped.is_file():
        where = str(shipped)
        data = json.loads(shipped.read_text(encoding="utf-8"))
    elif home_pack.is_file():
        where = str(home_pack)
        data = json.loads(home_pack.read_text(encoding="utf-8"))
    else:
        p = Path(name_or_path)
        if not p.is_file():
            known = shipped_packs()
            known_home = home_packs()
            raise SystemExit(
                f"no such field pack: {name_or_path!r}\n"
                f"  shipped packs: {', '.join(known) or 'none'}\n"
                f"  your own packs ({home_packs_dir()}): "
                f"{', '.join(known_home) or 'none'}\n"
                f"  Not a shipped name and not a file on disk. Pass a "
                f"shipped pack name (above) or a path to your own JSON pack "
                f"-- see openfaculty/fields/phage.json for the shape, or "
                f"run `openfaculty init-field NAME --terms \"...\"` to "
                f"write one with no model call.")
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
        measured=bool(data.get("measured", False)),
    )


def _escape_term(term: str) -> str:
    """A term as a word-boundary regex, so `init-field` makes no model call
    and still produces a usable `Concept.pattern`: `re.escape` handles any
    punctuation in the term, and `\\b` on each side keeps a short term from
    matching inside an unrelated longer word."""
    return r"\b" + re.escape(term.strip()) + r"\b"


def terms_to_concepts(terms: list[str], why: str) -> list[dict]:
    """The G2 `init-field` rule for turning a plain term list into concept
    dicts, shared by `init_field` and any pack that wants its concept layer
    built from its own stems (e.g. `civil-engineering`): each term becomes a
    word-bounded escaped pattern, with the term itself as the key/label and
    `why` as the given reason."""
    seen: dict[str, None] = {}
    for t in terms:
        seen.setdefault(t, None)
    return [
        {
            "key": re.sub(r"[^a-z0-9]+", "_", t.lower()).strip("_") or f"term_{i}",
            "label": t,
            "pattern": _escape_term(t),
            "why": why,
            "disqualifiers": [],
        }
        for i, t in enumerate(seen)
    ]


def init_field(name: str, terms: list[str], question: str | None = None,
               home: Path | None = None) -> Path:
    """Write `$OPENFACULTY_HOME/fields/<name>.json` from a plain term list.

    No model call. Each term becomes:
      * a stem for every source `init-field` can write for (`nih`, `nsf`,
        `ukri`, `cordis` -- see `INIT_FIELD_SOURCES`)
      * one concept: `pattern` is the term, escaped and word-bounded;
        `label` is the term as given; `why` is the fixed sentence
        "you listed this term" -- true of every concept this function
        writes, and the honest alternative to inventing a measured-sounding
        reason for a list nothing has measured.

    The pack is written with `measured: false` (the default), so
    `generic_relevance` ranks it and every caller prints the UNMEASURED
    line. That is not a defect to fix here -- MEASURING it (labelling,
    scoring, a bench/ row) is the whole reason `bench/` exists, and
    writing a pack is not the same action as benching one.
    """
    terms = [t.strip() for t in terms if t.strip()]
    if not terms:
        raise SystemExit("init-field: --terms produced no usable terms "
                          "after stripping -- pass at least one")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
        raise SystemExit(
            f"init-field: {name!r} is not a usable field name -- use "
            f"lowercase letters, digits and hyphens only (like the shipped "
            f"packs: phage, civil-engineering)")

    stems = {src: list(terms) for src in INIT_FIELD_SOURCES}
    concepts = terms_to_concepts(terms, why="you listed this term")
    pack = {
        "name": name,
        "question": question or (
            f"Is {name.replace('-', ' ')} research the SUBJECT of this "
            f"text -- does it study one of your listed terms directly, "
            f"rather than mentioning one in passing?"),
        "stems": stems,
        "concepts": concepts,
        "measured": False,
    }

    out_dir = (home or home_packs_dir())
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{name}.json"
    out_path.write_text(json.dumps(pack, indent=2) + "\n", encoding="utf-8")
    return out_path
