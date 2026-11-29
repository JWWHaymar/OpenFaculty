#!/usr/bin/env python3
"""
config.py - the three facts every other module needs, and nothing else.

OpenFaculty was extracted from a larger private job-search harness, whose
`config.py` was ~1,000 lines of CV vocabulary, document paths and scraper
settings. None of that belongs in a tool other people run, so this file is a
rewrite rather than a copy: it holds **where data goes** and **who we say we
are**, which is the whole of what the released modules actually read.

WHERE THINGS GO
---------------
Everything is under one directory, and you choose it:

    OPENFACULTY_HOME   default ~/.openfaculty

Inside it:

    openfaculty.db     SQLite. Your leads, your papers, your dismissals.
    cache/             HTTP cache for faculty pages. Delete it any time.
    notes/             Markdown written by `--write`.

Nothing is uploaded, and there is no account. If you delete that directory the
tool starts over.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# ── IDENTITY ────────────────────────────────────────────────────────────────
GITHUB_USER = "JWWHaymar"
OPENFACULTY_REPO = "OpenFaculty"
REPO_URL = f"https://github.com/{GITHUB_USER}/{OPENFACULTY_REPO}"

# THE POLITE AGENT. Every outbound request carries this, and the `+url`
# convention exists so that a university sysadmin reading an access log can
# find a page that EXPLAINS the traffic rather than guessing.
#
# Two mistakes were made here before it was right, and both are worth stating
# because a fork will be tempted by each. It first pointed at the agent
# harness's repository -- real, ours, and a stranger's project, so a complaint
# would have gone to the wrong people. It then pointed at the author's GitHub
# PROFILE, which answers "who" and not "what". The repo is the only URL that
# answers the question the convention is asking.
#
# IF YOU FORK THIS, CHANGE IT. Set OPENFACULTY_AGENT_URL to your own fork or
# contact page. Leaving it pointed here means your traffic is attributed to
# somebody who cannot answer for it.
_AGENT_URL = os.environ.get("OPENFACULTY_AGENT_URL", REPO_URL)
_AGENT_WHO = os.environ.get(
    "OPENFACULTY_AGENT_WHO", "one researcher looking up faculty contact pages")

POLITE_AGENT = (f"OpenFaculty/1.0 ({_AGENT_WHO}; "
                f"respects robots.txt; +{_AGENT_URL})")

# There is deliberately NO browser user-agent string in this file. The private
# harness had one, for job boards that block non-browsers, and three modules
# here imported it by habit. Spoofing a browser at NIH RePORTER, NSF, ORCID or
# Europe PMC buys nothing -- they are public APIs that want to know who is
# calling -- and it would make the politeness claim in the README false.

# ── WHERE DATA GOES ─────────────────────────────────────────────────────────
HOME = Path(os.environ.get("OPENFACULTY_HOME", str(Path.home() / ".openfaculty")))
DB_PATH = Path(os.environ.get("OPENFACULTY_DB", str(HOME / "openfaculty.db")))
CACHE_DIR = Path(os.environ.get("OPENFACULTY_CACHE", str(HOME / "cache")))
NOTES_DIR = Path(os.environ.get("OPENFACULTY_NOTES", str(HOME / "notes")))

for _d in (HOME, CACHE_DIR, NOTES_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ── USER PROFILE ─────────────────────────────────────────────────────────────
# Which organisms you have documented work in, and how each science concept
# relates to YOUR work (evidenced | adjacent | context | blocked). This is
# personal to whoever runs the tool, so it lives OUTSIDE the repo, not in
# `concepts.py`. See `profile.example.json` for the shape.
#
# No backward-compat fallback to baked-in defaults: if no profile file is
# present, every concept reads as `context` and no organism is evidenced, and
# that is announced once on stderr rather than silently assumed.
PROFILE_PATH = Path(os.environ.get(
    "OPENFACULTY_PROFILE", str(HOME / "profile.json")))

_EXAMPLE = Path(__file__).resolve().parent.parent / "profile.example.json"


def load_profile() -> dict:
    """{"evidenced_organisms": [...], "relations": {concept_key: relation}}.

    Missing file -> neutral default (nothing evidenced, everything `context`)
    plus a one-time stderr note pointing at the example, not a guess at who is
    running the tool.
    """
    if PROFILE_PATH.is_file():
        try:
            data = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            print(f"OPENFACULTY: could not read profile at {PROFILE_PATH}: {e}",
                  file=sys.stderr)
            data = {}
        return {
            "evidenced_organisms": set(data.get("evidenced_organisms", [])),
            "relations": dict(data.get("relations", {})),
        }
    print(
        f"OPENFACULTY: no profile at {PROFILE_PATH} (set OPENFACULTY_PROFILE "
        f"to point elsewhere). Running with no evidenced organisms and every "
        f"concept set to 'context'. See {_EXAMPLE.name} for the shape of a "
        f"real profile.",
        file=sys.stderr,
    )
    return {"evidenced_organisms": set(), "relations": {}}


PROFILE = load_profile()
EVIDENCED_ORGANISMS: set[str] = PROFILE["evidenced_organisms"]
CONCEPT_RELATIONS: dict[str, str] = PROFILE["relations"]


if __name__ == "__main__":
    print(f"agent : {POLITE_AGENT}")
    print(f"home  : {HOME}")
    print(f"db    : {DB_PATH}")
    print(f"cache : {CACHE_DIR}")
    print(f"notes : {NOTES_DIR}")
