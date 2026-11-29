#!/usr/bin/env python3
"""
stipend.py - can this award actually pay somebody to stand at a bench?

WHY THIS EXISTS
---------------
`grants.py` ranks a lead by SUBJECT: tier 4 means phage work in a documented
organism. Subject is half the question. The other half is whether the money
can employ a person, and until this module existed the report answered it by
accident -- by sorting on dollar amount, which is a proxy that fails in the
exact cases a student cares about.

MEASURED, live NIH RePORTER, FY2025-2026, topic `phage` (968 awards):

    R01  354 awards, median $553k   <- can pay a graduate student
    R21  109          median $241k
    R35   98          median $435k
    F31   41          median  $43k   <- IS a graduate student
    K08   27          median $193k   <- salary for ONE early-career person
    K99   11          median $125k

Those six tiers ranked IDENTICALLY before this module. A `--min-rel 4` report
would happily put an F31 next to an R01, and the F31 is not a lead at all: the
award pays one named predoctoral fellow's own stipend, there is no second seat,
and emailing them to ask about openings is a category error.

THE DEFECT THIS EXPOSED, which is worse than the ranking
--------------------------------------------------------
On a fellowship, RePORTER's `contact_pi_name` is **the trainee, not the lab
head**. Live FY2026 examples, read rather than assumed:

    5F31AI191722-02  PINSKI, AMANDA NICOLE   $36,622
        "High throughput identification of bacteriophages and their hosts"
    5F31CA290735-02  TYDINGS, CLAIBORNE WILSON  $34,330

So the pipeline was storing *students* in a column called `pi_name` and
offering them as labs that might hire. That is not a worse ordering, it is a
wrong fact, and no amount of embedding work would have found it.

HOW IT DECIDES
--------------
NIH's activity code -- the `R01` in `5R01GM149834-04` -- already states the
mechanism, so this needs no new API field and no new request. The code is
grouped by what the mechanism is permitted to pay for, which is published
policy rather than a guess:

    2 HIRING     research project support. Personnel are a budget line.
    1 LIMITED    the money is real but earmarked: one person's salary, a
                 company's R&D, a conference, an instrument.
    0 NOT A SEAT the awardee IS the trainee, or there is no personnel budget.

A code this module does not recognise is reported as UNKNOWN and ranked with
the HIRING group rather than demoted, because an unseen code is far more
likely to be an ordinary research mechanism than a fellowship, and silently
hiding a real lab is the costlier mistake. It is still printed as unknown so
the gap is visible instead of absorbed.
"""

from __future__ import annotations

import re

# ── THE ACTIVITY CODE ───────────────────────────────────────────────────────
# `grants.core_num` had its own narrower pattern -- `[A-Z]\d{2}[A-Z]{2}\d+` --
# which cannot match NIH's New Innovator (`DP2`), multi-project (`UM1`),
# high-priority (`UG3`), VA (`IK6`) or intramural (`ZIA`) awards. Measured on
# the same 968 awards: 34 project numbers (3.5%) failed to parse, among them
# every DP1/DP2 -- the New Innovator is a $1.5M direct-cost award to a brand
# new lab, which is the single best hiring signal NIH issues, and it was the
# one being dropped.
_CODE_RE = re.compile(r"^\d*([A-Z]{1,3}\d{0,2})[A-Z]{2}\d{4,}", re.I)


def activity_code(project_num: str) -> str:
    """`5R01GM149834-04` -> `R01`. `1ZIABC010017-30` -> `ZIA`. `""` if unparsable."""
    m = _CODE_RE.match((project_num or "").strip())
    return m.group(1).upper() if m else ""


# ── WHAT EACH MECHANISM MAY PAY FOR ─────────────────────────────────────────
# Keyed on the activity code, valued (tier, one-line reason the report prints).
# The reason is part of the data on purpose: a ranking a reader cannot
# interrogate is the "confident wrong ordering" this project already decided is
# worse than no ordering at all.

HIRING = 2
LIMITED = 1
NOT_A_SEAT = 0

_MECHANISM: dict[str, tuple[int, str]] = {
    # ── Research project grants. Personnel are an ordinary budget line. ─────
    "R01": (HIRING, "R01 research project — the standard mechanism that pays students and postdocs"),
    "R37": (HIRING, "R37 MERIT-extended R01 — long-horizon funding, a stable lab"),
    "R35": (HIRING, "R35 outstanding-investigator — whole-programme support, usually 5-8 years"),
    "R56": (HIRING, "R56 high-priority bridge award — research support, short horizon"),
    "R21": (HIRING, "R21 exploratory — real personnel budget, but 2 years and no renewal"),
    "R33": (HIRING, "R33 phase-II exploratory development — research support"),
    "R03": (LIMITED, "R03 small grant — ~$50-100k/yr direct, rarely enough for a full seat"),
    "R15": (HIRING, "R15 AREA — explicitly exists to pay UNDERGRADUATE and MS researchers"),
    "R16": (HIRING, "R16 SCORE — research support at an institution building capacity"),
    "R24": (LIMITED, "R24 resource grant — funds a shared resource, not usually a bench seat"),
    "R61": (HIRING, "R61 phase-I milestone award — research support"),
    "DP1": (HIRING, "DP1 NIH Director's Pioneer — a large, flexible award to one investigator"),
    "DP2": (HIRING, "DP2 New Innovator — ~$1.5M direct to an EARLY-CAREER lab that is still staffing up"),
    "DP5": (LIMITED, "DP5 Early Independence — supports one person skipping the postdoc"),
    # Multi-project and cooperative agreements: large, and personnel-bearing,
    # though the contact PI may be an administrative lead rather than the
    # bench supervisor.
    "P01": (HIRING, "P01 programme project — multiple funded labs under one umbrella"),
    "P20": (HIRING, "P20 exploratory centre — includes pilot project funds"),
    "P30": (LIMITED, "P30 core centre — funds shared cores and staff, not usually a new student"),
    "P41": (LIMITED, "P41 biotechnology resource centre — supports a facility"),
    "P50": (HIRING, "P50 specialised centre — research projects inside a centre"),
    "P40": (LIMITED, "P40 animal/biological resource — maintains a resource collection"),
    "U01": (HIRING, "U01 cooperative research project — an R01-scale project with NIH staff involvement"),
    "U19": (HIRING, "U19 research programme cooperative agreement — multi-project"),
    "U24": (LIMITED, "U24 resource-related cooperative agreement — supports infrastructure"),
    "U54": (HIRING, "U54 specialised centre cooperative agreement — multi-project"),
    "UM1": (HIRING, "UM1 multi-component research award — large, personnel-bearing"),
    "UG3": (HIRING, "UG3 phase-I exploratory cooperative agreement — research support"),
    "UH2": (HIRING, "UH2 exploratory cooperative agreement — research support"),
    "UH3": (HIRING, "UH3 phase-II cooperative agreement — research support"),
    "UC2": (HIRING, "UC2 high-impact research cooperative agreement — research support"),
    # ── Intramural. A real lab with real benches, inside NIH itself. ────────
    # These are NOT extramural grants and the PI is an NIH tenure-track or
    # tenured investigator. 31 of the 968 phage awards are ZIA, and all of
    # them failed to parse before this module -- so the NIH intramural phage
    # programme was invisible to the tool entirely.
    "ZIA": (HIRING, "ZIA NIH INTRAMURAL project — an NIH-internal lab; apply through NIH, not a university"),
    "ZIC": (HIRING, "ZIC NIH intramural core/collaboration project"),
    "ZIB": (HIRING, "ZIB NIH intramural project"),
    "I01": (HIRING, "I01 VA Merit Review — a VA-funded lab, usually with a university affiliation"),
    "IK6": (LIMITED, "IK6 VA Research Career Scientist — salary support for ONE established investigator"),
    # ── Small-business. Real jobs, but a company, not a graduate seat. ──────
    "R41": (LIMITED, "R41 STTR phase I — a COMPANY with an academic partner, not a PhD position"),
    "R42": (LIMITED, "R42 STTR phase II — a COMPANY with an academic partner"),
    "R43": (LIMITED, "R43 SBIR phase I — a COMPANY; this is an industry job, not a lab rotation"),
    "R44": (LIMITED, "R44 SBIR phase II — a COMPANY; industry R&D hiring, median ~$950k"),
    # ── Career development (K). Buys protected time for ONE named person. ──
    # A K-awardee is often a superb future supervisor and may hold other
    # money, but the K itself pays their salary and cannot staff a bench.
    "K99": (NOT_A_SEAT, "K99 pathway-to-independence — pays the POSTDOC themself; no seat to offer yet"),
    "K00": (NOT_A_SEAT, "K00 the R00/K00 trainee phase — one named individual"),
    "K01": (NOT_A_SEAT, "K01 mentored research scientist — salary for one person, mentored"),
    "K08": (NOT_A_SEAT, "K08 mentored clinical scientist — salary for ONE clinician-scientist in training"),
    "K23": (NOT_A_SEAT, "K23 mentored patient-oriented research — salary for one person"),
    "K24": (LIMITED, "K24 midcareer mentoring award — an ESTABLISHED PI paid to mentor; likely holds other grants"),
    "K25": (NOT_A_SEAT, "K25 mentored quantitative research — salary for one person"),
    "K43": (NOT_A_SEAT, "K43 emerging global leader — salary for one person"),
    "KL2": (NOT_A_SEAT, "KL2 institutional career development — supports named scholars"),
    # R00 is the independent half of a K99/R00 and IS a startup lab package.
    "R00": (HIRING, "R00 the independent phase of K99/R00 — a NEW lab actively hiring its first people"),
    # ── Fellowships. The awardee IS the trainee. NOT a lead. ───────────────
    # And on these, RePORTER's contact_pi_name is the STUDENT, so the stored
    # `pi_name` is not a lab head at all.
    "F30": (NOT_A_SEAT, "F30 MD/PhD fellowship — the named person IS the student; pi_name is NOT the lab head"),
    "F31": (NOT_A_SEAT, "F31 predoctoral fellowship — the named person IS the PhD student; pi_name is NOT the lab head"),
    "F32": (NOT_A_SEAT, "F32 postdoctoral fellowship — the named person IS the postdoc; pi_name is NOT the lab head"),
    "F33": (NOT_A_SEAT, "F33 senior fellowship — supports one named individual"),
    "F99": (NOT_A_SEAT, "F99 predoc-to-postdoc fellowship — the named person IS the trainee"),
    # ── Training, education, conferences, equipment. No bench seat. ────────
    # T32 DOES pay student stipends, which is why it is LIMITED and not 0:
    # an institution with a phage T32 is a place to APPLY TO, but the named
    # PI is a programme director, not the lab you would join.
    "T32": (LIMITED, "T32 institutional training grant — funds student slots; the PI is a PROGRAMME DIRECTOR, pick a lab separately"),
    "T15": (LIMITED, "T15 continuing-education training grant — programme, not a lab"),
    "T35": (LIMITED, "T35 short-term training — summer slots, not a PhD seat"),
    "TL1": (LIMITED, "TL1 training core — programme-level, not a lab"),
    "R25": (NOT_A_SEAT, "R25 education project — curriculum development, not research personnel"),
    "R13": (NOT_A_SEAT, "R13 conference grant — pays for a MEETING; there is no position here"),
    "S10": (NOT_A_SEAT, "S10 instrumentation — buys a MACHINE; no personnel budget at all"),
    "S21": (NOT_A_SEAT, "S21 research infrastructure — institutional, not a lab seat"),
    "G20": (NOT_A_SEAT, "G20 facility construction — a BUILDING"),
    "C06": (NOT_A_SEAT, "C06 construction — a BUILDING"),
}

# Codes whose contact PI is the TRAINEE rather than the lab head. This is a
# fact about the data, kept separate from the tier because it changes what the
# row MEANS, not merely where it sorts.
_PI_IS_THE_TRAINEE = {"F30", "F31", "F32", "F33", "F99", "K00"}

_LABEL = {HIRING: "HIRING", LIMITED: "LIMITED", NOT_A_SEAT: "NOT-A-SEAT"}


def stipend_rank(project_num: str) -> int:
    """2 = can pay a bench seat, 1 = earmarked money, 0 = no seat exists."""
    return classify(project_num)[0]


def pi_is_the_trainee(project_num: str) -> bool:
    """True when `pi_name` on this award is the FELLOW, not the lab head.

    The caller must not present such a row as a lab that might hire, and must
    not treat the name as a PI for contact purposes.
    """
    return activity_code(project_num) in _PI_IS_THE_TRAINEE


def classify(project_num: str) -> tuple[int, str, str]:
    """(tier, activity_code, reason) for one NIH project number.

    An unrecognised code is ranked with HIRING and SAID to be unknown. Guessing
    downward would hide real labs behind a gap in this table; guessing upward
    only costs the reader one line they can see the reason for.
    """
    code = activity_code(project_num)
    if not code:
        return (HIRING, "",
                f"activity code could not be read from {project_num!r} — "
                f"UNKNOWN mechanism, not demoted")
    known = _MECHANISM.get(code)
    if known is None:
        return (HIRING, code,
                f"{code} is not in this module's table — UNKNOWN mechanism, "
                f"ranked as hiring rather than hidden")
    return (known[0], code, known[1])


def label(tier: int) -> str:
    return _LABEL.get(tier, "?")


def explain(project_num: str) -> str:
    """One printable line: `R01  HIRING  — reason`."""
    tier, code, reason = classify(project_num)
    return f"{code or '???':<4} {label(tier):<10} — {reason}"
