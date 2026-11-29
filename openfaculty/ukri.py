#!/usr/bin/env python3
"""
ukri.py - UK Research and Innovation awards, via Gateway to Research.

WHY A THIRD FUNDER, AND WHY THIS ONE
------------------------------------
`grants.py` reads NIH and `nsf.py` reads NSF, so OpenFaculty can see US federal
money in two agencies and nothing outside the United States. A student willing
to do a PhD in Britain -- which, for a US applicant, is often the *cheaper*
route, because UK doctorates are three years and frequently stipended -- was
invisible to this tool, and the gap was structural rather than a bad query.

UKRI's Gateway to Research covers **all seven research councils at once**:
EPSRC (engineering and physical sciences), BBSRC (biosciences), NERC
(environment), MRC (medical), AHRC (arts and humanities), ESRC (social
sciences) and STFC. That span is the point. It is the only single source in
this tool that reaches both civil engineering AND the humanities, so it serves
fields NIH and NSF between them cannot: NIH is biomedical by construction, and
NSF has no humanities directorate at all.

THE ONE THING THIS SOURCE DOES BETTER THAN BOTH US FUNDERS
----------------------------------------------------------
**It names the principal investigator explicitly**, in a
`PRINCIPAL_INVESTIGATOR` role on the award record. Measured live 2026-10-18
over eleven query stems: **PI named in 220 of 224 research grants and
fellowships (98.2%)**.

That matters beyond this module. The `openfaculty-generalise` release note records
one unchecked assumption in the released tool -- that the LAST AUTHOR of a
paper is the PI -- and notes it is a life-sciences convention that fails where
authorship is alphabetical, which includes much of engineering and
mathematics. GtR is **ground truth for that question**: a funded project here
states who the PI is, so the last-author heuristic can be *measured against a
funder's own record* rather than argued about. That audit is not done here;
this module is what makes it possible.

WHAT IT COSTS, HONESTLY
-----------------------
Two things, both measured rather than assumed:

1. **The search endpoint returns no abstract.** `abstractText` is null in
   every search hit (0 of 18 on a `geotechnical` query). The abstract exists,
   but only on the per-project detail record, so collecting usable text costs
   **one extra HTTP request per project**. `concepts.understand` scores title
   plus abstract, so skipping it would mean ranking on titles alone. The
   request is made, politely and rate-limited.

2. **Studentships dominate and are dropped.** Raw results are about half
   `Studentship` records -- individual PhD projects, which name a supervisor
   but are not a lab's funding. Of 50 raw `geotechnical` hits, 18 were
   research grants or fellowships. Keeping studentships would roughly double
   the lead count with records that cannot answer "does this lab have money".

NO EMAIL ADDRESS, AND IT WILL NOT BE GUESSED
--------------------------------------------
`piEmail` has no equivalent here: the `email` field exists in the schema and
is **null in every record measured (0 of 224)**. UKRI does not publish
addresses. ORCID is present on roughly 10%, which is a real identifier and is
kept. For an address, this module hands the PI to `faculty.py`, which reads
the university's own page and refuses rather than guessing -- the same path a
US PI with no `piEmail` already takes. Inventing `firstname.surname@univ.ac.uk`
would be fabrication dressed as a feature.

WHAT THIS IS NOT
----------------
Same law as `grants.py` and `nsf.py`: a funded lab is a LEAD, not a job, and
nothing here contacts anyone. No mail, no forms, no submission.

The API is public, unauthenticated and documented at
https://gtr.ukri.org/resources/api.html
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

from openfaculty import store
from openfaculty.config import POLITE_AGENT as USER_AGENT

# The FACETED SEARCH endpoint, not `/api/projects`. This is not a style
# preference and it is the single most important line in the file.
#
# FOUND BY RUNNING IT (2026-10-18). `/api/projects?q=TERM` returns HTTP 200
# and a well-formed page of 25 projects -- and **ignores `q` entirely**.
# Three different queries (`geotechnical`, `liquefaction`, `bacteriophage`)
# returned the IDENTICAL 25 projects, the first of which was about drug
# addiction interoception. A collector built on that endpoint would have
# looked like it worked, stored hundreds of awards, and been searching
# nothing. The faceted endpoint honours `term` and reports `totalResults`.
API = "https://gtr.ukri.org/api/search/project"

# GRANT CATEGORIES WORTH STORING.
#
# `Studentship` is excluded on purpose: it is one funded PhD project, not a
# lab with money, and it is ~50% of raw results. `Collaborative R&D`,
# `Knowledge Transfer Partnership`, `Vouchers`, `Small Business Research
# Initiative` and `Grant for R&D` are Innovate UK industry instruments whose
# "PI" is usually a company employee, not a faculty member who can take a
# graduate student. `EU-Funded` and `Study` are rare and heterogeneous.
#
# What is left is the three categories that mean "an academic holds research
# money": a standard research grant, a personal fellowship, and core
# institute funding.
RESEARCH_CATEGORIES = frozenset({
    "Research Grant",
    "Fellowship",
    "Institute Project",
})

# QUERY STEMS PER FIELD, MEASURED AGAINST THE LIVE API BEFORE BEING WRITTEN.
# ---------------------------------------------------------------------------
# `nsf.py` learned the hard way that a keyword list is exactly the kind of
# thing that gets invented instead of checked, so the same discipline applies
# here, and GtR turned out to behave DIFFERENTLY from NSF in a way that
# changes which terms are safe.
#
# **GtR splits a multi-word term and ORs it.** `structural engineering`
# reports 20,917 total results and `bridge engineering` 17,363 -- because
# `engineering` alone matches most of EPSRC. NSF's failure mode was that
# phrases returned scholarship programmes; GtR's is that a phrase returns a
# whole council. Either way the lesson is identical and now confirmed in a
# THIRD funder: **use single productive stems and let `concepts` judge.**
#
# Measured 2026-10-18, research grants and fellowships only, abstracts
# fetched from the detail endpoint, relevance = a civil-engineering term
# appears in title or abstract:
#
#     infrastructure         24/24 relevant   total  8,000   <- kept; NSF DROPPED this
#     soil mechanics         22/30            total  5,968
#     structural engineering 20/26            total 20,917   <- dropped, OR-blowout
#     seismic                18/28            total    758
#     bridge engineering     14/28            total 17,363   <- dropped, OR-blowout
#     geotechnical           12/18            total    174
#     pavement               12/22            total     82
#     liquefaction           10/18            total     56
#
# THE RESULT WORTH FLAGGING, because it refutes a transfer I would otherwise
# have made for free: **`infrastructure` scored 0/20 on NSF and was dropped
# there, and scores 24/24 here.** Copying NSF's vetted stem list across to a
# second funder would have thrown away the single best-performing UK term.
# Query vocabulary does not travel between funders, even for the same field
# in the same language. Each funder's stems are measured separately or they
# are guesses.
#
# Phage stems measured the same day, same method: `phage therapy` 12/12,
# `bacteriophage` 6/8, `prophage` 10/14.
#
# `lysogeny` IS NOT HERE, and the reason is worth keeping because it is the
# opposite of a bad query. It was in the first version, printed
# "NO RESULTS - check the query" on a live run, and the check found that UKRI
# holds **2 `lysogeny` projects in total, both studentships** -- so there
# genuinely are zero research grants to return. `lysogen` (1 research grant)
# and `lysogenic` (1 of 4) are barely better. The British vocabulary for this
# work is `prophage`, which returns 7. Replaced with `capsid` (11 research
# grants of 25) and `phage therapy` (6 of 25), both measured.
#
# `phage display` is DELIBERATELY EXCLUDED despite returning 10 research
# grants of 25 -- the best raw yield of any phage stem here. It is a protein
# engineering technique that has nothing to do with phage biology, and
# `concepts.py` already carries a `_PHAGE_DISPLAY` disqualifier regex whose
# entire job is telling the two apart. Adding it as a collection stem would
# spend the sweep budget on leads the scorer exists to throw away.
FIELDS_OF_STUDY = {
    "phage": [
        "bacteriophage",
        "phage",
        "prophage",
        "phage therapy",
        "capsid",
        "virome",
        "microbial ecology",
    ],
    "civil-engineering": [
        "infrastructure",
        "soil mechanics",
        "seismic",
        "geotechnical",
        "pavement",
        "liquefaction",
    ],
}


def topics_for(field: str) -> list[str]:
    """The query stems for a field. Unknown field is an error, not a default.

    Identical refusal to `nsf.topics_for`, for the identical reason: silently
    falling back to phage stems would make `--field sociology` return phage
    labs and look like a working search. A confident wrong ordering is worse
    than no ordering, because the reader cannot see that it is wrong.
    """
    try:
        return FIELDS_OF_STUDY[field]
    except KeyError:
        raise SystemExit(
            f"no such field: {field!r}\n"
            f"  known: {', '.join(sorted(FIELDS_OF_STUDY))}\n"
            f"  A field needs its own measured query stems, and the ones\n"
            f"  measured for NSF do NOT transfer -- 'infrastructure' scored\n"
            f"  0/20 there and 24/24 here. See the comment above\n"
            f"  FIELDS_OF_STUDY. Guessing them produces a confident wrong\n"
            f"  ordering."
        ) from None


SCHEMA = """
CREATE TABLE IF NOT EXISTS ukri_leads (
  project_id    TEXT PRIMARY KEY,
  grant_ref     TEXT,
  pi_name       TEXT,
  pi_orcid      TEXT,
  org_name      TEXT,
  org_dept      TEXT,
  funder        TEXT,
  category      TEXT,
  title         TEXT,
  abstract      TEXT,
  amount_gbp    REAL,
  start_date    TEXT,
  end_date      TEXT,
  topic         TEXT,
  first_seen    TEXT NOT NULL,
  status        TEXT DEFAULT 'new'
);
CREATE INDEX IF NOT EXISTS idx_ukri_funder ON ukri_leads(funder);
CREATE INDEX IF NOT EXISTS idx_ukri_pi ON ukri_leads(pi_name);
"""


def _get(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                               "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read())


def _text(v) -> str:
    """Coerce before stripping.

    The same defence `nsf._text` needed, for the same reason: GtR's JSON has
    nulls in fields that are strings elsewhere (`status`, `abstractText`,
    `department`), and a single null killed a whole collect run in the NSF
    module before that existed.
    """
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return "; ".join(_text(x) for x in v if x is not None).strip()
    if isinstance(v, (int, float)):
        return str(v)
    return str(v).strip()


def _epoch_day(ms) -> str:
    """GtR dates are epoch MILLISECONDS. Store them as ISO days.

    Returns "" rather than a wrong date for anything unparseable, because a
    fabricated start date would silently change how recent a grant looks, and
    grant currency is the whole hiring signal.
    """
    try:
        import datetime
        return datetime.datetime.fromtimestamp(
            int(ms) / 1000, datetime.timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def fetch_abstract(resource_url: str) -> str:
    """The abstract, which the search endpoint does not return.

    MEASURED, not assumed: `abstractText` was null in 18 of 18 search hits on
    a `geotechnical` query, and 2,135-2,974 characters on the SAME projects
    fetched by their `resourceUrl`. `concepts.understand` reads title plus
    abstract, so without this the ranking would see titles only.

    A failure here returns "" and the lead is still stored. A project with a
    title and no abstract is a worse lead, not a lost one.

    THE SHAPE IS NOT THE SEARCH RESULT'S SHAPE, and getting that wrong is how
    this shipped broken for twenty minutes. The detail response is
    `{"headerData": ..., "projectOverview": {"projectComposition": {"project":
    {...}}}}` -- NOT the `projectsBean.projects[]` list that other GtR
    endpoints return. Reading the wrong key raised nothing, returned "", and
    stored **0 abstracts out of 69 leads** while every per-topic line printed
    a healthy count. Caught only by querying the database afterwards and
    asking how many abstracts were actually there, which is why `collect()`
    now counts them and says so.
    """
    if not resource_url:
        return ""
    # The API hands back `http://` URLs for its own resources; upgrade them.
    if resource_url.startswith("http://"):
        resource_url = "https://" + resource_url[len("http://"):]
    try:
        d = _get(resource_url)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return ""
    overview = d.get("projectOverview") or {}
    project = (overview.get("projectComposition") or {}).get("project") or {}
    abstract = _text(project.get("abstractText"))
    if abstract:
        return abstract
    # `abstractSnippet` is a genuine shorter fallback the same response
    # carries, not a second guess at the same field.
    return _text(overview.get("abstractSnippet"))


def fetch_topic(topic: str, pages: int = 2, rpp: int = 25) -> list[dict]:
    """Research grants and fellowships matching a term. Paginated.

    `s` is the page size and `p` is 1-based. Studentships and Innovate UK
    instruments are filtered here rather than at report time, so the stored
    lead count means what it says.
    """
    out, seen = [], set()
    for page in range(1, pages + 1):
        params = {"term": topic, "s": rpp, "p": page}
        try:
            data = _get(f"{API}?{urllib.parse.urlencode(params)}")
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            break
        bean = data.get("facetedSearchResultBean") or {}
        results = bean.get("results") or []
        if not results:
            break
        for r in results:
            comp = r.get("projectComposition") or {}
            proj = comp.get("project") or {}
            if _text(proj.get("grantCategory")) not in RESEARCH_CATEGORIES:
                continue
            pid = _text(proj.get("id"))
            if pid and pid not in seen:
                seen.add(pid)
                out.append(comp)
        time.sleep(0.4)
    return out


def _row(comp: dict, topic: str, with_abstract: bool = True) -> dict:
    proj = comp.get("project") or {}

    # THE PI, STATED BY THE FUNDER rather than inferred from author order.
    # This is the field that makes this module worth having: `personRoles`
    # carries an explicit `principalInvestigator` boolean, so there is no
    # last-author heuristic anywhere in this file.
    pis = comp.get("principalInvestigators") or []
    pi = pis[0] if pis else {}
    pi_name = _text(pi.get("fullName")) or " ".join(
        x for x in (_text(pi.get("firstName")), _text(pi.get("surname"))) if x)

    # ~2% OF RECORDS NAME NOBODY, and that is UKRI's gap rather than a parse
    # bug. Checked on `UKRI331` ("Phage Journeys", MRC, Glasgow): the search
    # result AND the per-project detail record both return every person list
    # empty -- principalInvestigators, coInvestigators, fellows, personRoles.
    # Measured 1 of 36 on a phage sweep and 0 of 69 on civil engineering.
    #
    # It is stored with the gap NAMED rather than left blank, because an empty
    # PI column reads as a display bug and invites someone to "fix" it by
    # falling back to a co-investigator or the organisation -- which would
    # quietly attribute a grant to the wrong person. A lead whose PI is
    # unknown is still a real funded project worth reading; it is just not
    # yet a person to contact.
    if not pi_name:
        pi_name = "(PI not named by UKRI)"

    org = comp.get("leadResearchOrganisation") or {}

    fund = proj.get("fund") or {}
    funder = (fund.get("funder") or {}).get("name")
    try:
        amount = float(fund.get("valuePounds") or 0)
    except (TypeError, ValueError):
        amount = 0.0

    return {
        "project_id": _text(proj.get("id")),
        "grant_ref": _text(proj.get("grantReference")),
        "pi_name": pi_name.strip().upper(),
        "pi_orcid": _text(pi.get("orcidId")),
        "org_name": _text(org.get("name")).title(),
        "org_dept": _text(org.get("department")),
        "funder": _text(funder),
        "category": _text(proj.get("grantCategory")),
        "title": _text(proj.get("title")),
        "abstract": (fetch_abstract(_text(proj.get("resourceUrl")))
                     if with_abstract else ""),
        "amount_gbp": amount,
        "start_date": _epoch_day(fund.get("start")),
        "end_date": _epoch_day(fund.get("end")),
        "topic": topic,
    }


def collect(verbose: bool = True, pages: int = 2,
            field: str = "phage") -> tuple[int, int]:
    seen = new = 0
    # ABSTRACTS ARE COUNTED, because the first version of this module stored
    # 69 leads and 0 abstracts while printing a perfectly healthy per-topic
    # summary. The abstract is not a nicety: `concepts.understand` reads
    # title + abstract, so losing it silently downgrades every ranking in the
    # tool to a title match and nothing on screen says so.
    with_abstract = 0
    topics = topics_for(field)
    with store.connect() as c:
        c.executescript(SCHEMA)
        for topic in topics:
            comps = fetch_topic(topic, pages=pages)
            if not comps:
                # Empty yield from a live public API is an error, not a quiet
                # zero -- the rule this project keeps relearning. Shout.
                print(f"  {topic:<30} NO RESULTS - check the query")
                continue
            hit = 0
            for comp in comps:
                pid = _text((comp.get("project") or {}).get("id"))
                if not pid:
                    continue
                seen += 1
                if c.execute("SELECT 1 FROM ukri_leads WHERE project_id=?",
                             (pid,)).fetchone():
                    # Already stored. Skip BEFORE `_row`, which would
                    # otherwise spend an HTTP request fetching an abstract we
                    # already have. On a re-run that is the whole cost of the
                    # sweep.
                    continue
                d = _row(comp, topic)
                if d["abstract"]:
                    with_abstract += 1
                c.execute("""INSERT INTO ukri_leads
                    (project_id,grant_ref,pi_name,pi_orcid,org_name,org_dept,
                     funder,category,title,abstract,amount_gbp,start_date,
                     end_date,topic,first_seen)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (d["project_id"], d["grant_ref"], d["pi_name"],
                     d["pi_orcid"], d["org_name"], d["org_dept"], d["funder"],
                     d["category"], d["title"], d["abstract"], d["amount_gbp"],
                     d["start_date"], d["end_date"], d["topic"], store.now()))
                new += 1
                hit += 1
                time.sleep(0.3)
            if verbose:
                print(f"  {topic:<30} {len(comps):>4} research awards, {hit:>3} new")
    if new:
        pct = 100.0 * with_abstract / new
        print(f"\n  abstracts fetched for {with_abstract}/{new} new leads "
              f"({pct:.0f}%)")
        if with_abstract == 0:
            # A live public API returning no abstract for ANY project is a
            # broken parse, not a quiet zero. Same rule as an empty topic.
            print("  WARNING: not one abstract came back. The ranking is "
                  "running on titles\n  alone, which it is not calibrated "
                  "for. Check fetch_abstract's response shape.")
    return seen, new


def read_lead(row) -> tuple[int, object]:
    """Relevance and reading for a UKRI award.

    Deliberately the same tiers as `grants.relevance` and `nsf.read_lead`, so
    three funders can be read side by side and a tier means one thing across
    all of them.
    """
    from openfaculty.concepts import understand

    u = understand(f"{row['title']}\n{row['abstract'] or ''}")
    keys = {r.concept.key for r in u.readings if r.ok}
    phage = "phage_biology" in keys or "antiphage_defense" in keys
    if phage and u.evidenced_organisms:
        return 4, u
    if phage:
        return 3, u
    if keys & {"bacterial_genetics", "microbiology_bench", "amr"}:
        return 2, u
    return 1, u


def report(limit: int = 30, min_rel: int = 3, why: bool = False,
           field: str = "phage", funder: str | None = None) -> None:
    with store.connect() as c:
        c.executescript(SCHEMA)
        q = "SELECT * FROM ukri_leads WHERE status!='dismissed'"
        args: list = []
        if funder:
            q += " AND funder=?"
            args.append(funder)
        rows = c.execute(q + " ORDER BY amount_gbp DESC", args).fetchall()
        total = c.execute("SELECT COUNT(*) FROM ukri_leads").fetchone()[0]

    if total == 0:
        print("No UKRI leads stored. Run: openfaculty ukri --collect")
        return

    read = [(r, *read_lead(r)) for r in rows]
    read = [(r, rel, u) for r, rel, u in read if rel >= min_rel]
    read.sort(key=lambda x: (-x[1], -(x[0]["amount_gbp"] or 0)))

    if not read:
        print(f"{total} UKRI leads stored, none at relevance >= {min_rel}.")
        _scorer_caveat(field, total)
        return

    if why:
        from openfaculty.concepts import fit_reasons
        for r, rel, u in read[:limit]:
            print("=" * 100)
            print(f"[{rel}] {r['pi_name']} - {r['org_name']}  "
                  f"£{(r['amount_gbp'] or 0)/1000:,.0f}k")
            print(f"     {r['title']}")
            print(f"     {r['funder'] or 'funder not stated'} "
                  f"{r['grant_ref']}  {r['category']}  "
                  f"{r['start_date']} to {r['end_date']}")
            if r["pi_orcid"]:
                print(f"     ORCID {r['pi_orcid']}")
            # No address, and said plainly rather than left blank. UKRI
            # publishes none; `faculty.py` is the honest next step.
            print("     no address published by UKRI - resolve with "
                  "`openfaculty faculty`")
            for line in fit_reasons(u):
                print(f"       - {line}")
            print()
    else:
        print(f"{'REL':<5}{'PI':<22}{'INSTITUTION':<30}{'FUNDER':<9}"
              f"{'GBP':>8}  PROJECT")
        print("-" * 116)
        for r, rel, u in read[:limit]:
            tag = {4: "****", 3: " ***", 2: "  **", 1: "   *"}[rel]
            print(f"{tag:<5}{r['pi_name'][:20]:<22}{r['org_name'][:28]:<30}"
                  f"{(r['funder'] or '')[:7]:<9}"
                  f"{(r['amount_gbp'] or 0)/1000:>7,.0f}k  {r['title'][:38]}")

    tiers: dict[int, int] = {}
    for _r, rel, _u in read:
        tiers[rel] = tiers.get(rel, 0) + 1
    print(f"\n{len(read)} relevant of {total} stored  "
          + "  ".join(f"[{k}]x{v}" for k, v in sorted(tiers.items(), reverse=True)))
    _scorer_caveat(field, total)
    print("\nA lead is NOT a job. YOU contact people; this tool never will.")


def _scorer_caveat(field: str, total: int) -> None:
    """What this source adds, and what it still cannot do.

    `nsf.py` learned this the hard way: a `--field civil-engineering` run used
    to end by explaining plaque assays, because the closing paragraph was
    written for one field and printed for all of them. So the non-phage branch
    states the KNOWN limitation instead of an upsell.
    """
    if field == "phage":
        print("\nUKRI covers all seven UK research councils, so a phage lab funded "
              "by BBSRC or\nMRC appears here and in neither US funder. UK doctorates "
              "are typically three\nyears and often stipended, which changes the "
              "arithmetic of applying abroad.")
    else:
        print(f"\nField: {field}. UKRI reaches EPSRC, AHRC and ESRC, which NIH "
              f"cannot fund and NSF\nhas no equivalent of -- but the relevance "
              f"ranking is still calibrated on phage\nvocabulary, so a low "
              f"'relevant' count here means the SCORER is out of its depth,\n"
              f"not that the field is unfunded. Read the stored leads "
              f"directly, or pass\n--min-rel 1, until that is fixed.")
    print("\nUKRI names the PI explicitly, so these leads do not rely on the "
          "last-author\nheuristic the rest of this tool uses.")


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser(
        description="UKRI Gateway to Research awards as a hiring leading "
                    "indicator. All seven UK research councils.")
    ap.add_argument("--collect", action="store_true")
    ap.add_argument("--pages", type=int, default=2,
                    help="pages of 25 per topic (default 2)")
    ap.add_argument("--field", default="phage",
                    choices=sorted(FIELDS_OF_STUDY),
                    help="which field's measured query stems to sweep")
    ap.add_argument("--funder", help="filter the report to one council, "
                                     "e.g. EPSRC, BBSRC, AHRC")
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--min-rel", type=int, default=3, choices=[1, 2, 3, 4])
    ap.add_argument("--why", action="store_true")
    args = ap.parse_args()

    if args.collect:
        print("UKRI Gateway to Research\n")
        seen, new = collect(pages=args.pages, field=args.field)
        print(f"\n{seen} research awards examined, {new} new leads stored.\n")
    report(limit=args.limit, min_rel=args.min_rel, why=args.why,
           field=args.field, funder=args.funder)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
