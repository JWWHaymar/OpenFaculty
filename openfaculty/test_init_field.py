#!/usr/bin/env python3
"""
test_init_field.py - a no-model field pack ranks on-topic above off-topic.

G2 (2026-11-29) added `fields.init_field()`: a plain term list, no model
call, written to `$OPENFACULTY_HOME/fields/<name>.json` with
`measured: false`. This is the test that the pack it writes is actually
USABLE: loaded back, read with `concepts.generic_relevance`, the two
on-topic fixture abstracts must outrank the one off-topic abstract.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest


ON_TOPIC_1 = (
    "Soil microbiome dynamics in the rhizosphere: a multi-year survey of "
    "soil microbial community structure under drought stress."
)
ON_TOPIC_2 = (
    "We characterize rhizosphere colonization and soil microbiome shifts "
    "following nitrogen amendment in a long-term agricultural field trial."
)
OFF_TOPIC = (
    "A new catalytic method for asymmetric synthesis of chiral amines using "
    "palladium nanoparticles supported on mesoporous silica."
)


@pytest.fixture
def temp_home(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        monkeypatch.setenv("OPENFACULTY_HOME", d)
        yield Path(d)


def test_init_field_ranks_on_topic_above_off_topic(temp_home):
    from openfaculty import fields
    from openfaculty.concepts import generic_relevance, understand

    out = fields.init_field(
        "soil-microbiome",
        ["soil microbiome", "rhizosphere", "soil microbial"],
        home=temp_home / "fields",
    )
    assert out.is_file()

    # `fields.config.HOME` is computed once at import time from the env var
    # that was set when the module first loaded, which in a shared test
    # session may predate this fixture's env var -- so load by PATH here,
    # not by name. `test_init_field_also_discoverable_via_home_packs_dir`
    # below covers the by-name lookup through `home_packs_dir()` directly.
    pack = fields.load(str(out))
    assert pack.measured is False
    assert "soil microbiome" in pack.stems_for("nsf")

    on1 = generic_relevance(understand(ON_TOPIC_1, pack=pack))
    on2 = generic_relevance(understand(ON_TOPIC_2, pack=pack))
    off = generic_relevance(understand(OFF_TOPIC, pack=pack))

    assert on1 > off
    assert on2 > off


def test_init_field_also_discoverable_via_home_packs_dir(temp_home):
    """A pack written under `home_packs_dir()` is found by name alone --
    that is the whole point of the directory. Call `home_packs_dir()`
    directly (rather than relying on `config.HOME`, which is fixed at
    import time) so the test does not depend on import order."""
    from openfaculty import fields

    home_dir = fields.home_packs_dir()
    home_dir.mkdir(parents=True, exist_ok=True)
    fields.init_field("soil-microbiome",
                       ["soil microbiome", "rhizosphere"], home=home_dir)
    assert "soil-microbiome" in fields.home_packs()
    pack = fields.load(str(home_dir / "soil-microbiome.json"))
    assert pack.name == "soil-microbiome"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
