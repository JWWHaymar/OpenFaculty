#!/usr/bin/env python3
"""
cli.py - one front door, so the tool can be USED rather than read.

WHY THIS EXISTS
---------------
Each module below has its own `--help` and can be run directly, which is right:
the pipeline has four stages and you should be able to stop and look at any one
of them. But a person who has just installed this does not know that, and
"read six files to find out which one to run first" is how a working tool goes
unused.

So this is a router, not a layer. `openfaculty people --collect` runs exactly
what `python people.py --collect` runs, with the same flags and the same output.
Nothing is reimplemented here, because two spellings of one command is how they
drift apart.

    openfaculty setup                 # where will my data go?
    openfaculty quickstart            # the whole pipeline, in order, explained
    openfaculty people --collect      # ① who publishes on this
    openfaculty grants --collect      # ② who has NIH money
    openfaculty nsf --collect         # ② who has NSF money
    openfaculty faculty --dry-run     # ③ resolve the rest to a faculty page
    openfaculty outreach --write      # ④ the shortlist
    openfaculty pi-audit --field phage  # ⑤ is stage ① naming the right person?
    openfaculty test                  # prove the install works
"""

from __future__ import annotations

import sys

from openfaculty import config

STAGES = {
    "people":   ("① find the people publishing on a topic (Europe PMC, ORCID)",
                 "people"),
    "grants":   ("② who holds active NIH money (RePORTER)", "grants"),
    "nsf":      ("② who holds active NSF money (ecology, marine, evolution)",
                 "nsf"),
    "ukri":     ("② who holds active UK money (all seven research councils)",
                 "ukri"),
    "cordis":   ("② who holds EU money, read off the paper Europe PMC files "
                 "under the grant ID", "cordis"),
    "faculty":  ("③ resolve a PI to their current faculty page and address",
                 "faculty"),
    "outreach": ("④ FUNDED ∧ PUBLISHING ∧ CONTACTABLE -- the shortlist",
                 "outreach"),
    "pi-audit": ("⑤ how often is the last author really the PI? (measures "
                 "stage ① against UKRI's own PI field)", "pi_audit"),
}

QUICKSTART = """
THE PIPELINE, IN ORDER
======================
Each step writes to the same local database, so you can stop after any of them
and look. Nothing is uploaded, and nothing is ever sent to anyone.

NOT studying phage biology? Most commands below default to the built-in
`phage` pack. Pick a different shipped pack (`--field civil-engineering`) or
write your own with `openfaculty init-field NAME --terms "..."` -- no model
call, no API key. See the README's Quickstart and docs/field-packs.md. A
pack with no measured concept layer prints an UNMEASURED warning: the leads
are real, the ranking is a plain concept count until it is benched.

  1. openfaculty people --collect
         Reads Europe PMC for papers on the built-in topics (or your own, with
         --topic), takes the LAST author as the PI, and groups by person.
         Add --topic "chromatin remodeling" to search your own field.
         ~2-5 minutes.

  2. openfaculty people --backfill-emails
         Pulls the corresponding address out of open-access full text. This is
         the step that makes the shortlist contactable; without it, stage 4
         correctly returns nobody. Resolves about 70%.

  3. openfaculty grants --collect
         NIH RePORTER: who has active federal money (phage pack only --
         life sciences). ~1 minute.

     openfaculty nsf --collect --field civil-engineering
         NSF: pass --field for a non-phage pack (civil-engineering ships;
         or your own via init-field / --field-file). Defaults to phage.
         ~1 minute.

     openfaculty ukri --collect --field civil-engineering
         UKRI Gateway to Research: all seven UK research councils, including
         AHRC (humanities) and ESRC (social sciences). It also NAMES the PI
         rather than inferring them from author order. Same --field flag.
         ~2-3 minutes, because the abstract costs one request per project.

  4. openfaculty faculty
         For the ~30% with no address in any paper, reads their university
         faculty page. Respects robots.txt, rate-limits per host, and REFUSES
         rather than guessing when a page lists several people.
         Try --dry-run first to see what it would do.

  5. openfaculty outreach --write
         The join: people who are funded AND publishing AND reachable, ranked,
         written to a Markdown file you can actually read. Reads NIH's
         grant_leads table today, so it is wired for the phage pack.

THEN READ IT YOURSELF.
The shortlist ranks; it does not decide. You know your own field, and you will
know within ten names whether the ordering is sane.
"""


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)

    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__.strip())
        print("\nSTAGES")
        for name, (blurb, _) in STAGES.items():
            print(f"  {name:<10} {blurb}")
        print("\n  setup      show where data is stored and who we identify as")
        print("  quickstart the pipeline in order, with timings")
        print("  test       run the test suite")
        print("\nAny stage passes its remaining arguments straight through, so "
              "`openfaculty people --help`\nis `python people.py --help`.")
        return 0

    cmd, rest = argv[0], argv[1:]

    if cmd == "quickstart":
        print(QUICKSTART.strip())
        return 0

    if cmd == "init-field":
        import argparse
        from openfaculty import fields as _fields
        ap = argparse.ArgumentParser(prog="openfaculty init-field",
            description="Write a new field pack from a plain term list, no "
                         "model call.")
        ap.add_argument("name", help="lowercase-and-hyphens pack name")
        ap.add_argument("--terms", required=True,
                        help="comma-separated terms, e.g. "
                             "\"soil microbiome,rhizosphere\"")
        ap.add_argument("--question",
                        help="override the auto-generated subject question")
        args = ap.parse_args(rest)
        out = _fields.init_field(args.name, args.terms.split(","),
                                  question=args.question)
        print(f"wrote {out}")
        print(f"ranking for {args.name} is UNMEASURED: bench it with bench/ "
              f"(see README).")
        return 0

    if cmd == "shortlist":
        from openfaculty import nsf as _nsf
        sys.argv = ["shortlist"] + rest
        return _nsf.main() or 0

    if cmd == "setup":
        print("OpenFaculty stores everything locally. Nothing is uploaded.\n")
        print(f"  home   {config.HOME}")
        print(f"  db     {config.DB_PATH}")
        print(f"  cache  {config.CACHE_DIR}   (derived; delete any time)")
        print(f"  notes  {config.NOTES_DIR}")
        print(f"\n  agent  {config.POLITE_AGENT}")
        print("\nOverride any of them with OPENFACULTY_HOME, OPENFACULTY_DB, "
              "OPENFACULTY_CACHE,\nOPENFACULTY_NOTES. **If you fork this, set "
              "OPENFACULTY_AGENT_URL to your own repo**\nso your traffic is "
              "attributed to you and not to somebody who cannot answer for it.")
        return 0

    if cmd == "test":
        from openfaculty import test_cannot_send, test_parsing
        rc = test_cannot_send.main() or 0
        rc |= test_parsing.main() or 0
        # pi_audit's tests are pytest-shaped (they assert rather than collect),
        # so they are run as functions here rather than reimplemented. A test
        # file this command does not run is a test file nobody runs.
        from openfaculty import test_pi_audit
        failed = []
        for name in sorted(n for n in dir(test_pi_audit)
                           if n.startswith("test_")):
            try:
                getattr(test_pi_audit, name)()
            except AssertionError:
                failed.append(name)
        for name in failed:
            print(f"FAIL  pi_audit::{name}")
        print(f"\npi_audit: {len(failed)} failed of "
              f"{len([n for n in dir(test_pi_audit) if n.startswith('test_')])}")
        rc |= 1 if failed else 0

        # cordis's tests use pytest's monkeypatch fixture (to stub `_get`
        # offline), so they cannot be called as bare functions the way
        # pi_audit's are; pytest itself runs them, in-process, same binary.
        import pathlib
        import pytest as _pytest
        cordis_test_path = pathlib.Path(__file__).parent / "test_cordis.py"
        cordis_rc = _pytest.main(["-q", str(cordis_test_path)])
        rc |= 1 if cordis_rc else 0
        return rc

    if cmd not in STAGES:
        print(f"unknown command {cmd!r}. `openfaculty --help` lists them.")
        return 2

    # Hand the real module its own argv and let it parse. The stage modules own
    # their flags; duplicating them here is how a wrapper starts lying about
    # what the tool accepts.
    module = __import__(f"openfaculty.{STAGES[cmd][1]}", fromlist=["main"])
    sys.argv = [f"{cmd}.py"] + rest
    return module.main() or 0


if __name__ == "__main__":
    sys.exit(main())
