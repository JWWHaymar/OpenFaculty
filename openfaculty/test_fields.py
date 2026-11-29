#!/usr/bin/env python3
"""
test_fields.py - the field-pack loader: both shipped packs, and a refusal.

G1 (2026-11-29) moved every field's vocabulary (query stems, the bench
labelling question, `concepts.py`'s Concept list) out of Python literals and
into `openfaculty/fields/<name>.json`. This is the test that the move did
not change anything a user could observe:

  * both shipped packs load and validate
  * a malformed pack is refused with a message naming what is missing
  * the phage pack's concepts, run through `Concept.read`, give IDENTICAL
    readings to the behaviour before the move, on five fixture abstracts
    chosen to exercise a disqualifier, an organism match, and an absence
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from openfaculty import fields


def test_phage_pack_loads():
    pack = fields.load("phage")
    assert pack.name == "phage"
    assert pack.question.strip()
    assert "nih" in pack.stems and "nsf" in pack.stems
    assert "ukri" in pack.stems and "cordis" in pack.stems
    assert len(pack.concepts) == 9
    assert {c.key for c in pack.concepts} >= {
        "phage_biology", "antiphage_defense", "bacterial_genetics",
    }


def test_civil_engineering_pack_loads():
    pack = fields.load("civil-engineering")
    assert pack.name == "civil-engineering"
    assert pack.question.strip()
    assert "nsf" in pack.stems and "ukri" in pack.stems
    # Measured and documented: NIH cannot fund civil engineering, and CORDIS
    # stems for it were never measured. Absent, not an empty list.
    assert "nih" not in pack.stems
    assert "cordis" not in pack.stems
    # G3 c2: one concept per distinct nsf/ukri stem, via the G2 init-field rule.
    assert len(pack.concepts) >= 7
    assert {c.label for c in pack.concepts} >= set(pack.stems["nsf"])
    assert all(c.why == "pack stem" for c in pack.concepts)


def test_unknown_shipped_name_is_refused_with_a_clear_message():
    with pytest.raises(SystemExit) as exc:
        fields.load("sociology")
    msg = str(exc.value)
    assert "sociology" in msg
    assert "phage" in msg and "civil-engineering" in msg


def test_malformed_pack_file_names_the_missing_key():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "broken.json"
        p.write_text(json.dumps({"name": "broken", "stems": {}, "concepts": []}))
        with pytest.raises(ValueError) as exc:
            fields.load(str(p))
        assert "question" in str(exc.value)


def test_malformed_pack_bad_concept_entry():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "broken2.json"
        p.write_text(json.dumps({
            "name": "broken2", "question": "q?", "stems": {},
            "concepts": [{"key": "x"}],   # missing label/pattern/why
        }))
        with pytest.raises(ValueError) as exc:
            fields.load(str(p))
        assert "concepts[0]" in str(exc.value)


def test_not_a_shipped_name_and_not_a_file_is_refused():
    with pytest.raises(SystemExit):
        fields.load("/no/such/path/pack.json")


def test_stems_for_missing_source_is_refused():
    pack = fields.load("civil-engineering")
    with pytest.raises(SystemExit) as exc:
        pack.stems_for("nih")
    assert "civil-engineering" in str(exc.value)
    assert "nih" in str(exc.value)


# ── FIXTURE ABSTRACTS: SAME READINGS AS BEFORE THE MOVE ────────────────────
# Five abstracts chosen to exercise a disqualifier override, a clean subject
# match, an organism match, a wrong-sense call, and a clean absence -- the
# same shapes the module docstring's own measured history describes.
_FIXTURES = [
    # 1. Subject match: bench phage biology, in a documented organism.
    (
        "Characterizing a novel lytic Pseudomonas aeruginosa phage for "
        "therapeutic use: plaque assay, host range, and efficiency of "
        "plating across clinical isolates.",
        {"phage_biology": "ok"},
    ),
    # 2. Disqualifier WINS (subject does not outnumber it 3:1): phage display,
    # an antibody-discovery method, not phage biology.
    (
        "A phage display antibody library screen against a panel of "
        "biopanning targets for nanobody discovery.",
        {"phage_biology": "wrong-sense"},
    ),
    # 3. Disqualifier OVERRIDDEN: the override ratio recovers a real lab whose
    # abstract benchmarks against a tool phrase in one clause but is about
    # jumbophage biology throughout -- repeated phage_biology mentions
    # outnumber the single T7 RNA polymerase comparator 3:1.
    (
        "Function and application of contractile injection systems and "
        "jumbophage RNA polymerases in phage biology and phage host range. "
        "Jumbophage genome architecture, phage capsid structure, and "
        "phage-host interaction are studied using cryo-EM, benchmarked "
        "against the current gold-standard T7 RNA polymerase for context.",
        {"phage_biology": "ok"},
    ),
    # 4. Antiphage defense: CRISPR phrased as "prokaryotic adaptive immune
    # system", the case this concept was extended to catch.
    (
        "A prokaryotic adaptive immune system protects bacteria against "
        "invading phages via spacer acquisition and primed adaptation.",
        {"antiphage_defense": "ok"},
    ),
    # 5. Absence: no phage vocabulary at all.
    (
        "A randomized controlled trial of a new antihypertensive agent in "
        "adults with stage 2 hypertension, measuring systolic blood "
        "pressure reduction at 12 weeks.",
        {},
    ),
]


def test_phage_concepts_give_identical_readings_on_fixture_abstracts():
    """The exact regression G1 must not cause: same text in, same reading out.

    Builds `Concept` objects straight from the loaded pack (as
    `concepts.py` now does for its default) and checks each fixture's
    expected concept/sense pairs, nothing more and nothing less for the
    concepts this test names.
    """
    from openfaculty.concepts import Concept

    pack = fields.load("phage")
    built = [
        Concept(key=c.key, label=c.label, pattern=c.pattern, why=c.why,
                disqualifiers=c.disqualifiers)
        for c in pack.concepts
    ]
    by_key = {c.key: c for c in built}

    for text, expected in _FIXTURES:
        got = {}
        for concept in built:
            reading = concept.read(text)
            if reading:
                got[concept.key] = reading.sense
        for key, sense in expected.items():
            assert key in got, f"{key!r} not found in {text[:50]!r}..."
            assert got[key] == sense, (
                f"{key!r} on {text[:50]!r}...: got {got[key]!r}, "
                f"want {sense!r}")
        # Keys this fixture did not name must also not appear as a FALSE
        # positive on the wrong side for the one concept most at risk of
        # confusion (phage_biology missing entirely is itself informative
        # for fixture 5).
        if not expected:
            assert "phage_biology" not in got
            assert "antiphage_defense" not in got


def test_concepts_module_default_matches_the_pack():
    """`concepts.CONCEPTS` (the module-level default) must equal the phage
    pack's concepts exactly -- same keys, same patterns, same disqualifiers.
    This is the guarantee that `understand()`'s default behaviour (and the
    phage bench numbers) did not move when the literal tuple moved into
    JSON.
    """
    from openfaculty import concepts as _concepts

    pack = fields.load("phage")
    assert len(_concepts.CONCEPTS) == len(pack.concepts)
    for built, spec in zip(_concepts.CONCEPTS, pack.concepts):
        assert built.key == spec.key
        assert built.pattern == spec.pattern
        assert built.why == spec.why
        assert built.disqualifiers == spec.disqualifiers
