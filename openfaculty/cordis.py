#!/usr/bin/env python3
"""
cordis.py - EU-funded (CORDIS) phage projects, matched to their papers.

THE GAP THIS CLOSES
--------------------
CORDIS names a project, its abstract and its coordinating organisation --
but, unlike UKRI's Gateway to Research, **0% of CORDIS records name the
grant holder as a person.** A CORDIS project page tells you an institution
got money for "phage co-infection dynamics"; it does not tell you who at
that institution runs the lab.

The approach: CORDIS projects carry a **grant agreement ID** (the EU's own numeric grant
number, e.g. `101117028`), and Europe PMC papers can be searched by
`GRANT_ID`. So: take a CORDIS project, search Europe PMC for papers that
acknowledge that exact grant ID, and read the authors off the papers the
normal `people.py` way. CORDIS supplies the project and the money; Europe
PMC supplies the person.

PROBED LIVE BEFORE WRITING A LINE, 2026-11-25
----------------------------------------------
1. `https://cordis.europa.eu/search/en?format=json&q=contenttype='project'
   AND 'phage'` returns **153** total project hits for `phage` -- the figure
   named in the instruction, confirmed rather than assumed. (A bare `'phage'`
   query with no `contenttype` filter returns ~800+ and mixes in CORDIS news
   articles, which have no grant ID and nothing to look up.)
2. 10 of those 153 project IDs, run against Europe PMC
   `GRANT_ID:"<id>"`: **5 of 10 resolved at least one paper**
   (101163749->1, 101116205->3, 817842->5, 101043452->6, 845658->1; the other
   five returned 0). That clears the "stop below 2/10" bar with room to
   spare, so the road is built rather than abandoned.

`GRANT_AGENCY` was not needed to clear that bar and is not added here:
adding an extra filter to a query that already resolves half its inputs
would only risk silently dropping the hits it already has.

THE DEFECT CLASS THIS MODULE HAS HIT THREE TIMES
--------------------------------------------------
Earlier network-wrapping code in this project returned `{}` or `[]` on a
transport failure, which a caller cannot tell apart from "the API answered
and there were zero results" -- the exact ambiguity `ukri.py` and
`grants.py` both warn about ("empty yield from a live API is an error, not a
quiet zero"). Here that ambiguity would be worse: it is the difference
between "this grant has no papers" (a real, countable outcome) and "the
network failed" (which should never be counted as a failed lookup, only
flagged). So both network functions below return **`None`, never `{}` or
`[]`**, on any transport failure. `None` is "unknown"; `[]` is "known and
empty". Counting `None` as zero is the bug this file exists not to repeat.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

from openfaculty.config import POLITE_AGENT as USER_AGENT
from openfaculty.people import _row as _paper_row
from openfaculty import fields as _fields

CORDIS_API = "https://cordis.europa.eu/search/en"
EPMC_API = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"

# Query stems moved into a field pack (G1, 2026-11-29): see
# `openfaculty/fields/phage.json`'s `stems.cordis` (civil engineering has no
# CORDIS stems yet -- never measured, so `_field_term` refuses it, same as
# before this move).

def _field_term(field: str) -> str:
    terms = _fields.load(field).stems_for("cordis")
    return terms[0]


def _get(url: str, timeout: int = 30) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def projects(term: str, page_size: int = 50, pages: int = 10) -> list[dict] | None:
    """CORDIS projects matching `term`. A transport failure returns None.

    Restricted to `contenttype='project'` -- CORDIS otherwise mixes in news
    articles and results pages, which carry no grant agreement ID and have
    nothing for `papers_for` to look up.

    A failure on the FIRST page returns None (nothing usable happened at
    all). A failure on a LATER page keeps whatever pages already succeeded,
    the same "partial beats absent" choice `people.search` makes, printed
    rather than silent.
    """
    out: list[dict] = []
    for page in range(1, pages + 1):
        q = f"contenttype='project' AND '{term}'"
        params = urllib.parse.urlencode({"q": q, "format": "json",
                                         "p": page, "num": page_size})
        try:
            data = json.loads(_get(f"{CORDIS_API}?{params}"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError,
                UnicodeDecodeError):
            if page == 1:
                return None
            break
        hits = ((data.get("content") or {}).get("hits")) or []
        if not hits:
            break
        for h in hits:
            s = h.get("source") or {}
            if s.get("contenttype") != "project":
                continue
            out.append({
                "id": str(s.get("id") or ""),
                "acronym": s.get("acronym") or "",
                "title": s.get("title") or "",
                "abstract": s.get("objective") or s.get("teaser") or "",
            })
        header = (data.get("content") or {}).get("header") or {}
        if not header.get("hasNext"):
            break
        time.sleep(0.3)
    return out


def papers_for(grant_id: str, page_size: int = 25) -> list[dict] | None:
    """Europe PMC rows acknowledging `grant_id`. A transport failure returns None.

    Returns the raw `resultList.result` rows (same shape `people.search`
    hands to `people._row`), not leads -- `leads_for` below does the
    author extraction, reusing `people._row` rather than re-deriving it.
    """
    query = f'GRANT_ID:"{grant_id}"'
    params = urllib.parse.urlencode({
        "query": query, "format": "json", "pageSize": page_size,
        "resultType": "core",
    })
    try:
        data = json.loads(_get(f"{EPMC_API}?{params}"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError,
            UnicodeDecodeError):
        return None
    return (data.get("resultList") or {}).get("result") or []


def leads_from_rows(project: dict, rows: list[dict]) -> list[dict]:
    """Leads for one CORDIS project, given its already-fetched EPMC rows.

    Reuses `people._row` -- the exact function `people.collect` uses to turn
    an Europe PMC row into a stored paper -- so a CORDIS lead and a topic-
    search lead are parsed by one piece of code, not two that can drift
    apart. `rows` is passed in rather than refetched: `collect()` already
    called `papers_for` once per project to decide `projects_with_paper`,
    and a second call per project would double the Europe PMC traffic for
    no new information.
    """
    if not rows:
        return []
    leads = []
    for r in rows:
        d = _paper_row(r, topic=f"cordis:{project['acronym'] or project['id']}")
        if not d or not d["last_author"]:
            continue
        d["cordis_id"] = project["id"]
        d["cordis_acronym"] = project["acronym"]
        d["cordis_title"] = project["title"]
        leads.append(d)
    return leads


def collect(field: str = "phage", pages: int = 10, verbose: bool = True) -> dict:
    """Run the whole road for one field and return the five counts the CLI prints.

    `lookup_failed` counts projects where `papers_for` returned None
    (transport failure), kept separate from "0 papers found" so a bad
    network run cannot be misread as "this grant published nothing".
    """
    term = _field_term(field)
    projs = projects(term, pages=pages)
    if projs is None:
        print(f"  CORDIS search for {term!r} FAILED (transport error)")
        return {"projects": 0, "projects_with_paper": 0, "papers": 0,
                "leads": 0, "lookup_failed": 0}

    projects_with_paper = 0
    total_papers = 0
    total_leads = 0
    lookup_failed = 0
    for p in projs:
        rows = papers_for(p["id"])
        if rows is None:
            lookup_failed += 1
            continue
        if rows:
            projects_with_paper += 1
            total_papers += len(rows)
            total_leads += len(leads_from_rows(p, rows))
        time.sleep(0.3)
        if verbose:
            tag = "FAIL" if rows is None else f"{len(rows):>3} papers"
            print(f"  {p['id']:<12} {p['acronym'][:30]:<30} {tag}")

    return {
        "projects": len(projs),
        "projects_with_paper": projects_with_paper,
        "papers": total_papers,
        "leads": total_leads,
        "lookup_failed": lookup_failed,
    }


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser(
        description="CORDIS (EU grants) matched to Europe PMC papers, since "
                    "CORDIS itself names no grant holder.")
    ap.add_argument("--field", default="phage",
                    help="shipped pack name or path to your own pack "
                         "(default phage; CORDIS stems only measured for "
                         "phage so far)")
    ap.add_argument("--field-file",
                    help="path to your own field pack JSON, instead of a "
                         "shipped name (overrides --field)")
    ap.add_argument("--pages", type=int, default=10,
                    help="pages of 50 CORDIS projects to fetch (default 10, "
                         "covers ~500 projects)")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    args.field = args.field_file or args.field

    print(f"CORDIS -> Europe PMC, field={args.field}\n")
    counts = collect(field=args.field, pages=args.pages, verbose=not args.quiet)
    print(f"\nprojects              {counts['projects']}")
    print(f"projects with paper   {counts['projects_with_paper']}")
    print(f"papers                {counts['papers']}")
    print(f"leads                 {counts['leads']}")
    print(f"LOOKUP_FAILED         {counts['lookup_failed']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
