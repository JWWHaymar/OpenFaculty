#!/usr/bin/env python3
"""
test_no_personal.py - the author's personal information must not be in this
repo, tracked or re-introduced.

Four guards, each catching a different way personal data creeps back in:

  1. `profile.json` (and any `profile.*.json`) must stay git-ignored, and the
     fictional example must stay tracked. A `.gitignore` edit that stops
     ignoring the real file would publish the author's organism/skill profile.
  2. No tracked file may define the evidenced-organism set as a baked-in
     default. That data moved to `profile.json`, outside the repo.
  3. EVERY tracked file (this one excepted, since it has to name the
     forbidden strings to check for them) must contain none of a short list
     of strings that have, in the past, named the author or a real grant/
     centre/person from the author's own job search.
  4. EVERY tracked file PATH (not just content) must not contain the
     author's name either -- a vault cross-reference path can leak it even
     when the file's prose does not (caught 2026-11-29: a README cross-link
     to a path under a folder named after the author).

The forbidden strings are assembled at runtime from fragments so this file's
own source does not contain them verbatim either.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SELF = Path(__file__).resolve()

# Fragments, joined at runtime, so grepping THIS file's source for the full
# strings below returns nothing -- the check has to hold for every file,
# including the one that defines the check.
_FRAGS = {
    "name": ("Wy", "att"),
    "grant1": ("R01AI", "182111"),
    "grant2": ("R35GM", "150996"),
    "pi1": ("Hryck", "owian"),
    # Added 2026-11-29, the history-rewrite sweep (c1 of
    # 20261129-1330-openfaculty-private-names-rewrite): every other real
    # person's name found and removed from the tracked tree. Split the same
    # way as the rest, for the same reason.
    "pi2": ("Hat", "full"),
    "pi3": ("Marraff", "ini"),
    "pi4": ("Bondy-", "Denomy"),
    "pi5": ("Van ", "Tyne"),
    "pi6": ("Roh", "wer"),
    "pi7": ("Dillin", "gham"),
    "pi8": ("Schoo", "ley"),
    "pi9": ("Sut", "tle"),
    "pi10": ("Hatoum-", "Aslan"),
    "pi11": ("Koske", "lla"),
    "pi12": ("Kranzu", "sch"),
    "pi13": ("Lei", "man"),
    "pi14": ("Var", "ble"),
    "pi15": ("Salgado-", "Pabon"),
    "pi16": ("Paul ", "Turner"),
    "pi17": ("van Sin", "deren"),
}
FORBIDDEN = ["".join(v) for v in _FRAGS.values()]


def tracked_files():
    out = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    return [ROOT / p for p in out]


def check_gitignore():
    out = subprocess.run(
        ["git", "check-ignore", "-q", "profile.json"], cwd=ROOT)
    assert out.returncode == 0, "profile.json is not git-ignored"

    tracked = {str(p.relative_to(ROOT)) for p in tracked_files()}
    assert "profile.json" not in tracked, "profile.json is tracked by git"
    assert "profile.example.json" in tracked, (
        "profile.example.json must stay tracked (it is the neutral example)")
    print("ok: profile.json ignored, untracked; profile.example.json tracked")


def check_no_default_organisms():
    import re
    for path in (ROOT / "openfaculty").glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"EVIDENCED_ORGANISMS\s*=\s*\{", text), (
            f"{path} defines EVIDENCED_ORGANISMS as a literal default set; "
            "it must come from config.EVIDENCED_ORGANISMS (profile.json) only")
    print("ok: no tracked file defines EVIDENCED_ORGANISMS as a default set")


def check_no_personal_strings():
    """Every tracked file, scanned for every forbidden string, case-insensitive.

    This file is excluded from its own scan: it has to hold the fragments
    that assemble into the forbidden strings in order to check for them, and
    no other tracked file may contain the assembled form.
    """
    hits = []
    for path in tracked_files():
        if path.resolve() == SELF:
            continue
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except (UnicodeDecodeError, OSError):
            continue
        lowered = text.lower()
        for s in FORBIDDEN:
            if s.lower() in lowered:
                hits.append((path.relative_to(ROOT), s))
    assert not hits, f"forbidden personal strings found: {hits}"
    print(f"ok: no tracked file (besides this one) contains any of "
          f"{len(FORBIDDEN)} forbidden personal strings")


def check_no_personal_paths():
    """The author's name must not appear in a tracked PATH either.

    Found 2026-11-29: a README cross-reference embedded a vault path whose
    folder was named after the author, which the
    content scan above does not see -- it reads file CONTENTS, not the
    strings a file's prose quotes as a path. This checks the git-tracked
    path strings themselves, and separately grep-sources every tracked
    file's content for the fragment-assembled author name specifically
    (narrower than check_no_personal_strings's full FORBIDDEN list, so a
    failure here names the exact guard that caught it).
    """
    name = "".join(_FRAGS["name"])
    path_hits = [p for p in tracked_files() if name.lower() in str(p).lower()]
    assert not path_hits, f"author's name found in a tracked path: {path_hits}"

    content_hits = []
    for path in tracked_files():
        if path.resolve() == SELF or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if name.lower() in text.lower():
            content_hits.append(path.relative_to(ROOT))
    assert not content_hits, (
        f"author's name found in tracked file content (incl. quoted paths): "
        f"{content_hits}")
    print("ok: author's name not found in any tracked path or file content")


def main() -> int:
    check_gitignore()
    check_no_default_organisms()
    check_no_personal_strings()
    check_no_personal_paths()
    print("\nALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
