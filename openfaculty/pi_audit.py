"""
pi_audit.py - does the LAST AUTHOR of a paper name the grant's PI?

THE ASSUMPTION BEING AUDITED
----------------------------
`people.py:_row` takes `authors[-1]` and calls it the PI, with the comment
"The LAST author is conventionally the PI whose lab produced the work." Every
lead this tool has ever produced from the paper route rests on that line, and
until now it rested on a convention rather than on a measurement.

`ukri.py` is what makes the measurement possible. UKRI's Gateway to Research
states who the PI is -- an explicit `principalInvestigators` list, named in
98.2% of research grants -- and GtR projects carry their PUBLICATION OUTCOMES.
So for one paper there are two independent claims about the same lab:

    UKRI says:      this grant's PI is Mark Northcote
    people.py says: the PI is whoever is last on the author list

Agreement is measurable. Disagreement is a wrong name on a contact list.

WHAT IS NOT MEASURED HERE, SAID PLAINLY
---------------------------------------
This audits the heuristic on papers a UKRI grant holder reported as an outcome.
It is NOT a random sample of the corpus `people.py` actually collects, which is
NIH-heavy and worldwide. A convention can hold in one funder's reporting and
fail in another's.

THE THREE OUTCOMES, AND WHY A THIRD IS NEEDED
---------------------------------------------
LAST       the UKRI PI is the last author -- the heuristic is right
PRESENT    the UKRI PI is an author, but not last -- the heuristic picks a
           REAL researcher who is not the grant holder. This is the expensive
           case: the name looks plausible, so nothing downstream flags it
ABSENT     the UKRI PI is not among the authors at all -- a co-investigator's
           paper, or a name GtR and Europe PMC spell differently

A fourth outcome, UNRESOLVED, is counted and reported rather than dropped: the
paper's title did not resolve in Europe PMC, so this audit knows nothing about
it. Rule #2 -- the denominator is reported, always. An unresolved paper is not
evidence for the heuristic.

    python -m openfaculty.pi_audit --field phage
    python -m openfaculty.pi_audit --field civil-engineering --pages 2
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from . import ukri

UA = "openfaculty-pi-audit (one person auditing an authorship heuristic)"
EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"

# Honorifics and post-nominals GtR puts in a fullName. "Professor Mark
# Northcote" must key the same as Europe PMC's "Northcote MS".
_TITLES = re.compile(
    r"^(prof(essor)?|dr|mr|mrs|ms|miss|sir|dame|lord|rev)\.?\s+", re.I)
_POST = re.compile(r"\b(obe|cbe|mbe|frs|facs|phd|md|dphil|msc|bsc)\b\.?", re.I)
# Surname particles that belong to the surname. The same bug matching.py was
# written for: "van Okonkwo D" is not a person called Okonkwo.
_PARTICLES = {"van", "von", "de", "del", "della", "der", "den", "di", "da",
              "dos", "du", "la", "le", "mac", "mc", "st", "ter", "ten"}


def _get(url: str, tries: int = 3) -> dict | None:
    """Parsed JSON, or None if the request never succeeded.

    NONE IS NOT {}. An empty dict is a server that answered and had nothing;
    None is a request that failed. Collapsing them is the defect this module
    warns about elsewhere -- and the first version of this function DID
    collapse them, which showed up as the audit's denominator drifting by one
    paper between two runs minutes apart (127 then 128 resolved). The LAST
    numerator was identical at 47 both times, so the instrument was stable and
    only the denominator moved: one title's lookup had failed in transport and
    been counted as "Europe PMC does not have this paper".
    """
    for attempt in range(tries):
        try:
            req = urllib.request.Request(
                url, headers={"Accept": "application/json", "User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as fh:
                return json.load(fh)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError,
                OSError):
            if attempt == tries - 1:
                return None
            time.sleep(1.5 * (attempt + 1))
    return None


def name_key(name: str) -> tuple[str, str]:
    """A comparable (surname, initial) for a name in EITHER source's format.

    GtR gives "Professor Mark Northcote"; Europe PMC gives "Northcote MS".
    Both must key to ("northcote", "M") or the audit measures its own
    formatting rather than authorship.

    Refuses -- returns ("", "") -- when there is no initial to take, because a
    surname alone is not a person. matching.py learned that at the cost of 23
    silently vanished PIs; this module does not relearn it.
    """
    raw = _POST.sub(" ", _TITLES.sub("", (name or "").strip()))
    raw = re.sub(r"[.,]", " ", raw)
    parts = [p for p in raw.split() if p]
    if len(parts) < 2:
        return "", ""

    # Europe PMC shape: "Northcote MS" / "van Okonkwo D" -- surname(s) first,
    # then a single all-caps initials token.
    if parts[-1].isupper() and len(parts[-1]) <= 3:
        surname = " ".join(parts[:-1])
        initial = parts[-1][0]
    else:
        # GtR shape: "Mark Northcote" / "Noor Van Okonkwo" -- given name first,
        # and the surname is the tail, INCLUDING any particle before it.
        initial = parts[0][0]
        tail = [parts[-1]]
        i = len(parts) - 2
        while i >= 1 and parts[i].lower().strip(".") in _PARTICLES:
            tail.insert(0, parts[i])
            i -= 1
        surname = " ".join(tail)

    surname = surname.lower().replace("-", " ").strip()
    surname = " ".join(surname.split())
    if not surname or not initial.isalpha():
        return "", ""
    return surname, initial.upper()


def classify(pi_name: str, authors: list[str]) -> str:
    """LAST / PRESENT / ABSENT for one paper. See the module docstring.

    Matching is on (surname, first initial). Middle initials are ignored
    because the two sources disagree about them constantly -- "Northcote MS"
    against "Mark Northcote" -- and requiring them would manufacture
    disagreement that is a spelling artefact, not an authorship fact.
    """
    key = name_key(pi_name)
    if not key[0]:
        return "ABSENT"
    keys = [name_key(a) for a in authors]
    keys = [k for k in keys if k[0]]
    if not keys:
        return "ABSENT"
    if keys[-1] == key:
        return "LAST"
    return "PRESENT" if key in keys else "ABSENT"


def position_from_end(pi_name: str, authors: list[str]) -> int:
    """0 if the PI is last, 1 if second-to-last, -1 if not an author at all.

    THE REASON THIS IS NOT JUST COSMETIC: a PRESENT verdict alone cannot tell
    "the PI is second-from-last behind a consortium byline" from "the PI is
    author 2 of 17 on somebody else's collaboration". Those call for different
    fixes -- the first is a tie-break, the second means the paper does not
    identify this lab at all -- so the distribution is reported, not just the
    rate.
    """
    key = name_key(pi_name)
    if not key[0]:
        return -1
    keys = [k for k in (name_key(a) for a in authors) if k[0]]
    if key not in keys:
        return -1
    return len(keys) - 1 - keys.index(key)


def is_first(pi_name: str, authors: list[str]) -> bool:
    """THE DUMBEST POSSIBLE BASELINE: take the FIRST author instead (RULES #29).

    An accuracy figure means nothing without something to beat. If first-author
    scored the same as last-author, the honest reading would be that author
    order carries no PI signal in this corpus at all, and no tie-break would
    rescue it. Measured rather than assumed.
    """
    key = name_key(pi_name)
    if not key[0]:
        return False
    keys = [k for k in (name_key(a) for a in authors) if k[0]]
    return bool(keys) and keys[0] == key


def authors_for_title(title: str) -> list[str] | None:
    """Europe PMC's author list for a paper title.

    [] means Europe PMC answered and has no such paper. **None means the
    lookup FAILED** and nothing is known -- the caller must not treat it as
    either evidence or an absence.

    Returns [] rather than a best guess. A wrong paper's author list would be
    counted as evidence about a lab it has nothing to do with, which is worse
    than a smaller denominator.
    """
    clean = re.sub(r"\s+", " ", (title or "")).strip().rstrip(".")
    # Quotes and colons break the EPMC query parser rather than returning 0.
    clean = clean.replace('"', " ").replace(":", " ")
    clean = " ".join(clean.split())
    if len(clean) < 20:
        # A short title is ambiguous by construction. "Introduction" resolves
        # to hundreds of unrelated papers.
        return []
    q = urllib.parse.quote(f'TITLE:"{clean}"')
    d = _get(f"{EPMC}?query={q}&format=json&resultType=core&pageSize=5")
    if d is None:
        # THE REQUEST FAILED. Returning [] here would count a flaky network as
        # "Europe PMC does not have this paper", which is exactly how the
        # denominator drifted 127 -> 128 between two runs minutes apart.
        return None
    results = ((d.get("resultList") or {}).get("result") or [])
    if not results:
        return []
    # Require the title to actually match. EPMC falls back to a loose match and
    # will happily return a DIFFERENT paper for a title it cannot find.
    want = re.sub(r"[^a-z0-9]", "", clean.lower())
    for r in results:
        got = re.sub(r"[^a-z0-9]", "", (r.get("title") or "").lower())
        if not got or not want:
            continue
        if got.startswith(want[:60]) or want.startswith(got[:60]):
            names = [(a.get("fullName") or "").strip()
                     for a in ((r.get("authorList") or {}).get("author") or [])]
            return [n for n in names if n]
    return []


def project_publications(resource_url: str) -> list[dict] | None:
    """GtR's reported publication outcomes for one project.

    None means the project record could not be read, which is different from a
    project that reported no papers.
    """
    if not resource_url:
        return []
    det = _get(resource_url)
    if det is None:
        return None
    proj = (((det.get("projectOverview") or {}).get("projectComposition")
             or {}).get("project") or {})
    return proj.get("publications") or []


def names_a_pi_somewhere(author: str) -> str:
    """Is this person a PRINCIPAL INVESTIGATOR on ANY UKRI grant?

    THE CONFOUND THIS EXISTS TO MEASURE, and without it the headline number is
    misleading. A grant's reported outcomes include COLLABORATIONS, so when the
    last author is not this grant's PI there are two very different reasons,
    and they call for opposite responses:

      (a) the last author is ANOTHER LAB'S PI -- the collaborating senior
          author. `people.py` has then named a real, fundable, hiring lab head.
          It attributed them to the wrong GRANT, which stage (1) does not claim
          to do anyway: it produces PEOPLE, and the funding join happens later
          against their own name.
      (b) the last author is not a PI anywhere -- a postdoc, a student, a staff
          scientist, a consortium byline. That is a genuinely wrong contact, and
          the expensive kind, because the name looks plausible.

    Collapsing (a) and (b) into one "wrong" bucket would overstate the defect
    by whatever (a)'s share turns out to be.

    TWO MEASURED FACTS ABOUT THE ENDPOINT, both found by probing rather than
    by reading docs, and both would have produced a wrong answer silently:
      1. `/api/search/person` IGNORES `f=per.fn` -- a search for "Lowe"
         returned a person called Falworth as its first hit. So every candidate
         is re-checked against the requested key and non-matches are skipped;
         the search RANKING is not trusted at all.
      2. The search result carries NO role fields. The roles live only on
         `/api/person/{id}`, whose `projectSearchResult` lists that person's
         projects, each with its own `principalInvestigators`. So the question
         "is this person a PI" is answered by looking for their own name in
         the PI list of one of their own projects.

    THE THIRD RETURN VALUE IS NOT OPTIONAL. Measured: the surname "Hall" has
    711 person records and NOT ONE of the 25 on page 1 is actually surnamed
    Hall, so a plain False for "Hall JPJ" would mean "I could not see far
    enough", reported as "not a PI". That is the same defect class as B.28's
    integrase_found=False-because-untested: a criterion that cannot tell FALSE
    from NOT TESTED is not a criterion. So:

        "PI"       UKRI records this person as a PI on one of their grants
        "NOT_PI"   the person was FOUND and is on no grant as PI
        "UNKNOWN"  no matching person record was reachable -- says nothing

    UNKNOWN also covers every non-UK researcher, who is absent from GtR by
    construction. The report keeps UNKNOWN out of the numerator AND the
    denominator rather than reading it as a negative.
    """
    want = name_key(author)
    if not want[0]:
        return "UNKNOWN"
    q = urllib.parse.quote(want[0])
    d = _get(f"https://gtr.ukri.org/api/search/person?term={q}&p=1&s=25")
    if d is None:
        return "UNKNOWN"
    results = ((d.get("facetedSearchResultBean") or {}).get("results") or [])
    checked = 0
    for r in results:
        person = r.get("person") or {}
        if name_key((person.get("fullName") or "").strip()) != want:
            continue
        url = person.get("resourceUrl") or ""
        if not url:
            continue
        checked += 1
        if checked > 4:
            # Several real people can share a surname and initial. Four
            # candidate records is enough to answer "is ANY of them a PI"
            # without turning one audit row into a crawl.
            break
        det = _get(url)
        if det is None:
            # Could not read this candidate's record, so "no PI role found"
            # would be ignorance dressed as a negative.
            return "UNKNOWN"
        over = det.get("personOverview") or {}
        projects = ((over.get("projectSearchResult") or {}).get("results")
                    or [])
        for proj in projects:
            comp = proj.get("projectComposition") or {}
            for pi in (comp.get("principalInvestigators") or []):
                if name_key((pi.get("fullName") or "").strip()) == want:
                    return "PI"
        time.sleep(0.2)
    # Found nobody who keys to this name: the search could not see them, so
    # this is ignorance and must not be counted as a negative.
    return "NOT_PI" if checked else "UNKNOWN"


def audit(field: str = "phage", pages: int = 2, max_papers_per_project: int = 5,
          verbose: bool = True, check_collaborators: bool = True) -> dict:
    """Run the audit live and return the counts.

    Every number this returns is a count of PAPERS, not of projects: a project
    with 40 outcomes would otherwise outvote forty projects with one each. The
    per-project cap is what keeps one prolific grant from being the finding.
    """
    rows: list[dict] = []
    # LOOKUP_FAILED is its own bucket. It is NOT "unresolved" (Europe PMC
    # answered and had no such paper) and NOT a verdict. Mixing it into either
    # is what made the denominator drift between two runs.
    stats = {"LAST": 0, "PRESENT": 0, "ABSENT": 0, "UNRESOLVED": 0,
             "LOOKUP_FAILED": 0, "PROJECT_UNREADABLE": 0}
    projects = pis_named = pubs_total = 0
    seen_projects: set[str] = set()
    # Cache: the same senior collaborator is last author on several papers,
    # and each lookup is up to five HTTP requests.
    pi_cache: dict[str, str] = {}

    for topic in ukri.topics_for(field):
        comps = ukri.fetch_topic(topic, pages=pages)
        if not comps:
            # Empty yield from a live public API is an error, not a zero.
            print(f"  {topic:<30} NO RESULTS - check the query",
                  file=sys.stderr)
            continue
        for comp in comps:
            proj = comp.get("project") or {}
            pid = ukri._text(proj.get("id"))
            if pid in seen_projects:
                # Topics overlap. Counting a project twice would double-count
                # its papers and inflate whichever verdict it happened to give.
                continue
            seen_projects.add(pid)
            projects += 1
            pis = comp.get("principalInvestigators") or []
            if not pis:
                continue
            pi_name = (ukri._text(pis[0].get("fullName")) or " ".join(
                x for x in (ukri._text(pis[0].get("firstName")),
                            ukri._text(pis[0].get("surname"))) if x))
            if not pi_name:
                continue
            pis_named += 1
            pubs = project_publications(ukri._text(proj.get("resourceUrl")))
            if pubs is None:
                stats["PROJECT_UNREADABLE"] += 1
                continue
            for pub in pubs[:max_papers_per_project]:
                title = ukri._text(pub.get("title"))
                if not title:
                    continue
                pubs_total += 1
                authors = authors_for_title(title)
                if authors is None:
                    # The lookup failed. This paper is not evidence of
                    # anything, including of its own absence.
                    stats["LOOKUP_FAILED"] += 1
                    continue
                if not authors:
                    stats["UNRESOLVED"] += 1
                    continue
                verdict = classify(pi_name, authors)
                stats[verdict] += 1
                last_author = authors[-1]
                if check_collaborators and verdict != "LAST":
                    if last_author not in pi_cache:
                        pi_cache[last_author] = names_a_pi_somewhere(
                            last_author)
                    last_is_pi = pi_cache[last_author]
                else:
                    last_is_pi = "PI" if verdict == "LAST" else "UNKNOWN"
                rows.append({
                    "verdict": verdict,
                    "pi": pi_name,
                    "grant": ukri._text(proj.get("grantReference")),
                    "last_author": last_author,
                    "last_author_is_pi": last_is_pi,
                    "n_authors": len(authors),
                    "pos_from_end": position_from_end(pi_name, authors),
                    "pi_is_first": is_first(pi_name, authors),
                    "title": title[:90],
                })
                time.sleep(0.2)
            time.sleep(0.2)
        if verbose:
            # STDERR, not stdout. --json must emit ONLY json: a progress line
            # on stdout made `--json` unparseable, which is a flag that looks
            # like it works and does not.
            print(f"  {topic:<30} {len(comps):>4} awards · "
                  f"{stats['LAST']}L/{stats['PRESENT']}P/{stats['ABSENT']}A "
                  f"({stats['UNRESOLVED']} unresolved)", file=sys.stderr)

    return {"field": field, "projects": projects, "pis_named": pis_named,
            "papers_seen": pubs_total, "stats": stats, "rows": rows}


def report(result: dict) -> int:
    s = result["stats"]
    resolved = s["LAST"] + s["PRESENT"] + s["ABSENT"]
    print()
    print("=" * 74)
    print(f"  DOES THE LAST AUTHOR NAME THE PI?  field={result['field']}")
    print("=" * 74)
    print(f"  UKRI projects examined        {result['projects']}")
    print(f"  with a PI named by UKRI       {result['pis_named']}")
    print(f"  reported papers read          {result['papers_seen']}")
    print(f"  resolved in Europe PMC        {resolved}"
          f"   ({s['UNRESOLVED']} answered-and-absent, NOT evidence)")
    if s.get("LOOKUP_FAILED") or s.get("PROJECT_UNREADABLE"):
        print(f"  lookups that FAILED           {s.get('LOOKUP_FAILED', 0)}"
              f"   (network, not an answer -- excluded from everything)")
        if s.get("PROJECT_UNREADABLE"):
            print(f"  project records unreadable    "
                  f"{s['PROJECT_UNREADABLE']}")
    if not resolved:
        print("\n  NOTHING RESOLVED. This is a broken run, not a finding.")
        return 1
    print()
    for k, blurb in (("LAST", "PI IS the last author  -- heuristic correct"),
                     ("PRESENT", "PI is an author, NOT last -- WRONG PERSON, "
                                 "and a plausible one"),
                     ("ABSENT", "PI not among the authors at all")):
        pct = 100.0 * s[k] / resolved
        print(f"  {k:<9} {s[k]:>4} / {resolved}  ({pct:5.1f}%)   {blurb}")
    acc = 100.0 * s["LAST"] / resolved
    print()
    print(f"  THE HEURISTIC IS RIGHT {acc:.1f}% OF THE TIME on this sample.")

    # RULES #29: run the cheap baseline before believing the method. An
    # accuracy figure with nothing to beat is not a measurement.
    rows = result["rows"]
    if rows:
        first = sum(1 for r in rows if r.get("pi_is_first"))
        print(f"\n  BASELINE, first author instead: {first} / {len(rows)} "
              f"({100.0 * first / len(rows):.1f}%)")
        if first >= s["LAST"]:
            print("  The baseline is NOT beaten. Author order carries no PI "
                  "signal here, and\n  no tie-break would rescue it.")
        print("\n  WHERE THE PI ACTUALLY SITS, counting back from the end:")
        from collections import Counter
        dist = Counter(r.get("pos_from_end", -1) for r in rows)
        for pos in sorted(k for k in dist if k >= 0)[:6]:
            label = ("last" if pos == 0 else
                     f"{pos} from last")
            print(f"    {label:<16} {dist[pos]:>4} "
                  f"({100.0 * dist[pos] / len(rows):5.1f}%)")
        if dist.get(-1):
            print(f"    {'not an author':<16} {dist[-1]:>4} "
                  f"({100.0 * dist[-1] / len(rows):5.1f}%)")
        near = dist.get(0, 0) + dist.get(1, 0)
        print(f"\n  LAST OR SECOND-TO-LAST: {near} / {len(rows)} "
              f"({100.0 * near / len(rows):.1f}%) -- the ceiling any "
              "tie-break\n  on author order could reach.")

        # THE QUESTION THAT DECIDES WHAT TO FIX. A wrong-grant attribution and
        # a wrong-kind-of-person are not the same defect.
        miss = [r for r in rows if r["verdict"] != "LAST"]
        if miss:
            known = [r for r in miss
                     if r.get("last_author_is_pi") in ("PI", "NOT_PI")]
            unknown = len(miss) - len(known)
            print("\n  WHEN THE LAST AUTHOR IS NOT THIS GRANT'S PI, "
                  "WHO ARE THEY?")
            if known:
                is_pi = sum(1 for r in known
                            if r["last_author_is_pi"] == "PI")
                print(f"    a PI on some OTHER UKRI grant  {is_pi:>4} / "
                      f"{len(known)}  ({100.0 * is_pi / len(known):.1f}%)"
                      "  -- a REAL lab head, wrong grant")
                print(f"    not a PI on any UKRI grant     "
                      f"{len(known) - is_pi:>4} / {len(known)}  "
                      f"({100.0 * (len(known) - is_pi) / len(known):.1f}%)"
                      "  -- the expensive error")
            print(f"    UNKNOWN, kept out of both        {unknown:>4}"
                  "  -- not reachable in GtR; most non-UK authors land here,")
            print("                                           so this is "
                  "ignorance, not a negative")
    wrong = [r for r in result["rows"] if r["verdict"] == "PRESENT"]
    if wrong:
        print(f"\n  The {len(wrong)} most expensive cases -- a real researcher "
              "named instead of the grant holder:")
        for r in wrong[:12]:
            print(f"    {r['grant'] or '-':<16} UKRI PI {r['pi']}")
            print(f"    {'':<16} last author {r['last_author']} "
                  f"(of {r['n_authors']})")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="audit last-author-is-the-PI")
    ap.add_argument("--field", default="phage",
                    help="a field ukri.py has measured stems for")
    ap.add_argument("--field-file",
                    help="path to your own field pack JSON, instead of a "
                         "shipped name (overrides --field)")
    ap.add_argument("--pages", type=int, default=2)
    ap.add_argument("--per-project", type=int, default=5,
                    help="cap papers read per project, so one prolific grant "
                         "cannot carry the result")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    a.field = a.field_file or a.field
    result = audit(a.field, pages=a.pages,
                   max_papers_per_project=a.per_project)
    if a.json:
        print(json.dumps(result, indent=1))
        return 0
    return report(result)


if __name__ == "__main__":
    sys.exit(main())
