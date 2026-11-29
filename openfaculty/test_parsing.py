#!/usr/bin/env python3
"""
test_parsing.py - the judgement calls, tested on the inputs that broke them.

Every case here is a REAL input that produced a wrong answer at some point. A
test written from imagination passes on the misconception you held while writing
it; these were all written after reading output and finding it wrong.

Run it:  python test_parsing.py
"""

from __future__ import annotations

import sys

from openfaculty import (concepts, faculty, fields, grants, nsf, outreach,
                         stipend, store, ukri)

PASS, FAIL = [], []


def check(label: str, got, want) -> None:
    (PASS if got == want else FAIL).append((label, got, want))


# ── NSF's JSON is not consistently typed ────────────────────────────────────
# `fundProgramName` is a string for most awards and a LIST for co-funded ones.
# A co-funded BIO/OCE grant is exactly the marine-ecology case `nsf.py` exists
# to reach, so this crashed on the records that matter most, and it took the
# whole collect run with it.
check("nsf._text: plain string", nsf._text("BIO/OCE"), "BIO/OCE")
check("nsf._text: None is empty", nsf._text(None), "")
check("nsf._text: a LIST of programs is joined, not dropped",
      nsf._text(["01002425RB NSF R&RA", "01002526RB NSF R&RA"]),
      "01002425RB NSF R&RA; 01002526RB NSF R&RA")
check("nsf._text: empties inside a list do not leave stray separators",
      nsf._text(["BIO", None]), "BIO")
check("nsf._text: a number survives", nsf._text(1234567), "1234567")
# A real award row, reduced to the fields that crashed.
_row = nsf._row({"id": 2144663, "piFirstName": "Nahid", "piLastName": "Bhadelia",
                 "fundProgramName": ["01002425RB NSF R&RA", "01002526RB NSF R&RA"],
                 "title": "EAGER: Biothreats", "awardeeName": "Boston University",
                 "awardeeStateCode": "MA"}, topic="phage")
check("nsf._row survives a co-funded award", _row["pi_name"], "NAHID BHADELIA")
check("nsf._row keeps both programs", "; " in _row["program"], True)


# ── A surname is not a person ───────────────────────────────────────────────
# Keying a dismissal on the surname alone suppressed 12 grant keys to remove
# the 1 person meant, silencing nine unrelated scientists.
check("pi_key: NIH's shouting form", store.pi_key("WANG, TINA"), "wang,t")
check("pi_key: Europe PMC's form", store.pi_key("Wang T"), "wang,t")
check("pi_key: the two sources agree",
      store.pi_key("VAN OKONKWO, NOOR"), store.pi_key("Van Okonkwo D"))
check("pi_key: a particle surname loses its space", store.pi_key("Van Okonkwo D"),
      "vantyne,d")
# REFUSAL IS THE POINT. A surname with no initial must return "" rather than a
# key that would match every scientist who shares it.
check("pi_key: surname alone REFUSES", store.pi_key("Wang"), "")
check("pi_key: empty refuses", store.pi_key(""), "")
check("pi_key: whitespace refuses", store.pi_key("   "), "")


# ── The institution check is the whole defence against surname collisions ──
# Measured: surname+initial alone yielded 463 "matches", many of them two
# scientists glued together.
check("corroborate: a distinctive shared token is enough",
      bool(outreach.corroborate(
          [("CASTELLAN, LUCIANO", "ROCKEFELLER UNIVERSITY", "NY", "New York",
            2024, "grant", 1, "phage", "abstract", "")],
          [("Castellan L", "Rockefeller University, New York, NY", "a@b.edu",
            2024, "paper", "Cell")])),
      True)
# The first version of this check passed Caltech ~ Tianjin on the word
# "technology", and Salk ~ Nankai on "studies". Generic words name nothing.
check("corroborate: 'technology' is NOT identification",
      outreach.corroborate(
          [("LEE, S", "CALIFORNIA INSTITUTE OF TECHNOLOGY", "CA", "Pasadena",
            2024, "g", 1, "phage", "a", "")],
          [("Lee S", "Tianjin University of Technology, Tianjin, China",
            "a@b.cn", 2024, "p", "J")]),
      None)
check("tokens: generic institution words are stripped",
      outreach.tokens("University of Medical Sciences"), set())
check("tokens: a real name survives",
      "rockefeller" in outreach.tokens("Rockefeller University"), True)

# A US federal grant does not come with a Chinese address. Second, independent
# check, because it catches what a shared generic word lets through.
check("plausibly_us: a .edu address", outreach.plausibly_us("a@yale.edu"), True)
check("plausibly_us: a .cn address", outreach.plausibly_us("a@nankai.edu.cn"),
      False)


# ── An accent is not a missing letter ───────────────────────────────────────
# NIH prints names in ASCII and Europe PMC prints them as published, so one
# side of the join carries diacritics and the other never does. Deleting the
# accented character deletes the LETTER, which is a different surname: one
# real PI's grant and her paper were keyed a letter apart and never met
# (found her by hand, 2026-10-23). Three PIs were lost this way.
check("fold: accent folds to its base letter, both sides agree",
      outreach.paper_key("Nu\u00f1ez-Soto W"),
      outreach.grant_key("NUNEZ SOTO, WILMARA"))
check("fold: the folded key keeps the letter",
      outreach.paper_key("Nu\u00f1ez-Soto W"), ("nunezsoto", "w"))
check("fold: a plain compound surname is unchanged",
      outreach.paper_key("Van Okonkwo D") == outreach.grant_key(
          "VAN OKONKWO, NOOR N"), True)
check("fold: n-tilde is an n, not nothing",
      outreach._surname("Mu\u00f1oz"), "munoz")
check("fold: an umlaut is the base vowel",
      outreach._surname("M\u00fcller"), "muller")


# ── A macrophage is not a bacteriophage ────────────────────────────────────
# `-phage` is Greek for "eater" and names two unrelated things. A PDF wrapping
# "macro- phage" across a line creates a real word boundary, and one such
# abstract put a radiation-immunology grant into the top tier of phage labs.
def about_phage(text: str) -> bool:
    """Does this text read as PHAGE BIOLOGY -- the bench subject?

    Keyed on `phage_biology` specifically, not on any concept whose key happens
    to contain "phage". That distinction is the point of the module: `phage
    display` is correctly recognised as its own concept
    (`phage_display_method`) rather than being made invisible, and a text can
    be ABOUT phage display while not being about phage biology at all. A looser
    helper here reported phage display as phage work and was the test being
    wrong, not the code.
    """
    u = concepts.understand(text)
    return any(r.ok and r.concept.key == "phage_biology" for r in u.readings)


check("phage: bench phage work reads as phage",
      about_phage("We characterise bacteriophage T4 host range in E. coli."),
      True)
check("phage: a bare 'phage' counts",
      about_phage("Phage therapy against Pseudomonas aeruginosa infection."),
      True)
check("macrophage does NOT read as phage",
      about_phage("Macrophage polarisation in tumour immunity."), False)
check("a LINE-WRAPPED macrophage still does not read as phage",
      about_phage("We studied macro- phage recruitment after irradiation."),
      False)
# Phage display is not SUPPRESSED, it is correctly RE-LABELLED. The text is
# about a real thing; it is just not about phage biology.
_display = concepts.understand("Phage display selection of scFv antibody libraries.")
check("phage DISPLAY does not read as phage biology",
      about_phage("Phage display selection of scFv antibody libraries."),
      False)
check("phage biology is specifically marked wrong-sense, not merely absent",
      [r.sense for r in _display.readings if r.concept.key == "phage_biology"],
      ["wrong-sense"])
check("phage display is still recognised as its own concept",
      any(r.ok and r.concept.key == "phage_display_method"
          for r in _display.readings), True)
check("cyanophage counts: ecology is phage biology",
      about_phage("Cyanophage infection of Prochlorococcus in the Sargasso."),
      True)

# ── PHAGE AS A TOOL ─────────────────────────────────────────────────────────
# MEASURED, 2026-10-20: 133 grant abstracts were labelled by a model that saw
# neither scorer (bench/labels.jsonl), and the scorer's 23 genuine false
# positives were almost all phage used as INSTRUMENTATION. Every string below
# is copied from one of those real abstracts, which is why they are worth
# testing: each one scored tier 3 and put a non-phage lab in the shortlist.
check("phage-assisted continuous evolution is a TOOL, not phage biology",
      about_phage("We propose a new platform for cyclic peptide selection "
                  "based upon phage-assisted continuous evolution."), False)
check("PANCS, the non-continuous variant, is also a tool",
      about_phage("our technology, Phage-Assisted Non-Continuous Selection of "
                  "Binders, is fully reprogrammable."), False)
check("near-continuous selection is caught too",
      about_phage("an ultra-high-throughput platform called phage- and "
                  "robotics-assisted near continuous selection."), False)
check("a T4 capsid used as a gene-therapy nanoparticle is a carrier",
      about_phage("continuous production of high-quality bacteriophage T4 "
                  "capsid (head) nanoparticles, which serve as the core "
                  "platform for in vivo gene delivery."), False)
check("a phage enzyme used as a REAGENT is not phage biology",
      about_phage("Ligand-dependent structural dynamics were assayed using "
                  "E. coli DNA ligase and bacteriophage T7 DNA ligase."),
      False)
check("MS2 as a reference aerosol in a SARS-CoV-2 study is not phage work",
      about_phage("Aerosol viability was compared with reference aerosols and "
                  "bacteriophage MS2."), False)
check("phage Mu used for crosslinking-free 3D genome measurement is a tool",
      about_phage("a method based on the transposable phage Mu for "
                  "crosslinking-free measurement of the 3D structure of the "
                  "bacterial chromosome."), False)
check("Phage Antibody Bead Sorting is antibody discovery",
      about_phage("high-throughput Phage Antibody Bead Sorting (PhAB Sorting) "
                  "for deep mining of recombinant antibody diversity."), False)
check("phage resistance used as a SELECTION for other mutants is a tool",
      about_phage("We have discovered that MELO mutants are resistant to the "
                  "phage Bxz1, providing a unique selection for lipid export "
                  "defects."), False)
check("a phage replisome used as a MODEL SYSTEM is replication biology",
      about_phage("We will employ replisome from bacteriophage T7 as a model "
                  "system to investigate the structural basis of replisome "
                  "function."), False)

# THE OTHER HALF OF THE SAME CHANGE, and the reason the patterns name an ACT
# rather than a phage: `T7`, `Mu`, `MS2` and `capsid` all appear constantly in
# real phage biology, and a disqualifier keyed on the organism would delete the
# field it is meant to find. These are the leads that MUST survive, and each is
# a real phage lab in the same labelled set.
check("T7 as a SUBJECT still reads as phage biology",
      about_phage("We determine the host range and adsorption kinetics of "
                  "bacteriophage T7 on E. coli K-12."), True)
check("phage therapy in cystic fibrosis survives the new disqualifiers",
      about_phage("While phage therapy in CF can be successful, results are "
                  "inconsistent; we will establish dosing principles for "
                  "phage cocktails."), True)
check("an engineered therapeutic phage is still phage biology",
      about_phage("we have combined synthetic biology with phage engineering "
                  "to develop non-replicating self-recirculating phages as a "
                  "therapeutic platform."), True)
check("a mycobacteriophage endolysin therapeutic survives",
      about_phage("natural and engineered mycobacteriophages have shown "
                  "promise, and we demonstrated therapeutic activity of the "
                  "mycobacteriophage endolysin LysB."), True)
check("capsid STRUCTURE of a phage is phage biology, not a nanoparticle",
      about_phage("We solve the capsid structure of jumbophage phiKZ and map "
                  "its genome ejection pathway."), True)
check("prophage induction survives",
      about_phage("We measure prophage induction and lysogeny in clinical "
                  "Staphylococcus aureus isolates."), True)

# Antiphage defence is a SEPARATE concept and must not be collateral damage:
# the new disqualifiers hang off `phage_biology` only, and a CRISPR-against-
# phage grant is reached through `antiphage_defense`. The labelled set contained
# two such grants and the labeller got BOTH wrong, so this is the case where
# the code is right and the model was not.
_crispr = concepts.understand(
    "CRISPR systems are prokaryotic adaptive immune systems; we study spacer "
    "acquisition during the type III-A CRISPR-Cas response to phage infection.")
check("CRISPR immunity against phage is still read as antiphage defence",
      any(r.ok and r.concept.key == "antiphage_defense" for r in _crispr.readings),
      True)
check("grants.relevance still reaches tier 3+ on antiphage defence alone",
      grants.relevance(
          "Spacer acquisition during the type III-A CRISPR-Cas immune response",
          "", "CRISPR-Cas systems provide bacteria with adaptive immunity "
              "against their viruses; we study spacer acquisition from phage.")
      >= 3, True)

# The tool families must be VISIBLE in the source, because a future tidy-up
# that unified them with _PHAGE_DISPLAY would lose the distinction the
# measurement paid for: display/VLP is antibody and vaccine work, and these are
# instrumentation. Two different conversations with a reader.
import inspect as _inspect_mod
_c_src = _inspect_mod.getsource(concepts)
check("the tool-use disqualifier family exists by name",
      "_PHAGE_AS_TOOL" in _c_src, True)
check("selection/model is kept SEPARATE so it can be argued with alone",
      "_PHAGE_AS_SELECTION_OR_MODEL" in _c_src, True)
check("both new families are actually wired into phage_biology",
      _c_src.count("_PHAGE_AS_TOOL") >= 2
      and _c_src.count("_PHAGE_AS_SELECTION_OR_MODEL") >= 2, True)
check("the measurement that justifies them is cited in the source",
      "bench/labels.jsonl" in _c_src, True)

# ── A DISQUALIFIER IS A VOTE, NOT A VETO ────────────────────────────────────
# MEASURED, 2026-10-20: the first-match rule cost two real phage labs, because
# a long NIH abstract mentions a tool in passing. Both strings below are from
# those grants, shortened but keeping the shape that mattered: the subject is
# invoked repeatedly and the tool phrase appears once.
check("a jumbophage structural grant survives a T7 polymerase COMPARATOR",
      about_phage(
          "Function and application of contractile injection systems and "
          "jumbophage RNA polymerases. Jumbophages encode their own "
          "multisubunit RNA polymerases. We will determine the jumbophage "
          "polymerase structure, map jumbophage promoter specificity, and "
          "compare jumbophage transcription with the current gold-standard "
          "T7 RNA polymerase."), True)
check("a phage-recombinase grant survives the word recombineering",
      about_phage(
          "Harnessing broad-specificity phage recombinases for universal "
          "bacterial editing. Phage recombinases from diverse phages vary in "
          "host range. We will screen phage recombinase families and define "
          "phage recombinase specificity; editing bacteria with phage "
          "recombinases, a process termed recombineering, has been limited."),
      True)
# And the override must NOT be a free pass: one phage word plus a tool phrase
# is still the tool. This is the direction the project prefers to be wrong in.
check("a single phage mention does NOT override a disqualifier",
      about_phage("We will use phage display to isolate scFv antibodies "
                  "against a tumour antigen."), False)
check("two phage mentions still do not clear the 3:1 bar",
      about_phage("Phage display libraries were built; a second phage library "
                  "will be screened for nanobodies."), False)
_ratio_src = _c_src
check("the override ratio is a NAMED constant, not a magic number",
      "_OVERRIDE_RATIO" in _ratio_src, True)
check("the ratio is the measured 3, not the 1:1 rule that scored worst",
      concepts._OVERRIDE_RATIO, 3)
check("the sweep that chose the ratio is recorded in the source",
      "0.532" in _ratio_src and "0.704" in _ratio_src, True)
check("read() counts DISTINCT sites rather than raw matches",
      "finditer" in _ratio_src and "// 40" in _ratio_src, True)


# ── An acronym is not its members ──────────────────────────────────────────
# A term list held the literal string "eskape", which appears zero times in 831
# real texts. What appears is the organisms it stands for.
def organisms(text: str) -> set[str]:
    return set(concepts.understand(text).organisms)


check("ESKAPE is recognised through a MEMBER, not the acronym",
      "Klebsiella pneumoniae" in organisms(
          "Carbapenem-resistant Klebsiella pneumoniae isolates."), True)
check("E. coli is found as the abbreviated binomial",
      "Escherichia coli" in organisms("Uropathogenic E. coli cystitis model."),
      True)
check("MRSA resolves to S. aureus",
      "Staphylococcus aureus" in organisms("MRSA bacteraemia outcomes."), True)

# --- FIELDS OF STUDY (2026-10-16) -------------------------------------------
#
# `nsf.py` served exactly one field while the tool is named OpenFaculty. The
# second one was chosen ("just pick what makes most sense"); civil engineering
# was taken because it is the only one of four candidate fields that NIH cannot fund AND
# where authorship is often alphabetical, so it tests both assumptions.
#
# The point of these checks is the REFUSAL. A field with no measured query
# stems must fail loudly: silently falling back to phage topics would make
# `--field sociology` return phage labs and look like it worked, which is the
# confident-wrong-answer failure the release standard named as worse than no answer.
check("the default field is still phage, byte for byte",
      nsf.topics_for("phage") == fields.load("phage").stems_for("nsf"), True)
check("civil engineering has its own measured stems",
      len(nsf.topics_for("civil-engineering")) > 0, True)
check("and they are NOT the phage stems",
      nsf.topics_for("civil-engineering") != nsf.topics_for("phage"), True)
check("the multi-word phrases measured as useless are absent",
      any(t in nsf.topics_for("civil-engineering")
          for t in ("infrastructure", "hydrology", "civil infrastructure",
                    "structural engineering")), False)
try:
    nsf.topics_for("sociology")
    _refused = False
except SystemExit:
    _refused = True
check("an unmeasured field is REFUSED, not silently given phage topics",
      _refused, True)

# THE OUTPUT A USER ACTUALLY SEES (2026-10-16).
#
# Found by installing the package into a clean venv and running the PUBLIC
# CLI, not the module: a `--field civil-engineering` run ended by telling the
# reader "the bench operations transfer directly: plaque assays, host range,
# EOP, phage genomics". Every per-step check had passed; none had looked at
# stdout. A tool that collects 427 civil engineering awards and then explains
# EOP assays has announced that it does not know what was asked of it.
#
# Asserted on the SOURCE of report(), because the closing paragraph is printed
# from there and a full run costs a live API sweep.
import inspect as _inspect
_report_src = _inspect.getsource(nsf.report)
check("the phage closing paragraph is CONDITIONAL on the field",
      'if field == "phage":' in _report_src, True)
check("report() takes the field, so it can be conditional at all",
      "field" in _inspect.signature(nsf.report).parameters, True)
check("and the non-phage branch states the KNOWN scorer limitation",
      "out of its depth" in _report_src, True)


# ── UKRI Gateway to Research ────────────────────────────────────────────────
# Added 2026-10-18 with `ukri.py`. Every case below is a REAL behaviour of the
# live API that would have produced a wrong answer silently.

# THE ENDPOINT, which is the defect that would have been invisible.
# `/api/projects?q=TERM` returns HTTP 200 and 25 well-formed projects and
# IGNORES `q`: three different queries returned the identical 25 records, the
# first about drug-addiction interoception. A collector built on it would have
# stored hundreds of leads and searched nothing. Only the faceted endpoint
# honours `term`.
check("ukri uses the FACETED endpoint, which honours the query",
      ukri.API.endswith("/search/project"), True)
check("ukri does NOT use /api/projects, which ignores its own q parameter",
      ukri.API.rstrip("/").endswith("/api/projects"), False)

# Dates are epoch MILLISECONDS, not seconds. Reading them as seconds puts a
# 2007 grant in 1970, which would make every UK lead look ancient and sort to
# the bottom of a currency-ranked list.
check("ukri._epoch_day: milliseconds, not seconds",
      ukri._epoch_day(1172534400000), "2007-02-27")
check("ukri._epoch_day: a missing date is empty, never a fabricated one",
      ukri._epoch_day(None), "")
check("ukri._epoch_day: garbage refuses rather than guessing",
      ukri._epoch_day("soon"), "")

# Same null-safety GtR needs as NSF: `status`, `abstractText` and
# `department` are all null on real records where they are strings elsewhere.
check("ukri._text: None is empty", ukri._text(None), "")
check("ukri._text: a number survives", ukri._text(190245), "190245")

# STUDENTSHIPS ARE NOT LAB FUNDING, and they are ~50% of raw results. A
# studentship names a supervisor but cannot answer "does this lab hold money",
# so keeping them would roughly double the lead count with records that do not
# mean what the column header says.
check("a Studentship is not stored as a research lead",
      "Studentship" in ukri.RESEARCH_CATEGORIES, False)
check("a Research Grant is", "Research Grant" in ukri.RESEARCH_CATEGORIES, True)
check("a Fellowship is", "Fellowship" in ukri.RESEARCH_CATEGORIES, True)
# Innovate UK industry instruments: the "PI" is usually a company employee,
# not a faculty member who can take a graduate student.
check("Innovate UK industry instruments are excluded",
      any(c in ukri.RESEARCH_CATEGORIES
          for c in ("Collaborative R&D", "Knowledge Transfer Partnership",
                    "Vouchers", "Grant for R&D",
                    "Small Business Research Initiative")), False)

# THE PI IS STATED BY THE FUNDER, not inferred from author order. This is the
# reason the module exists: the release standard records last-author-is-the-PI as an
# unchecked life-sciences convention that fails where authorship is
# alphabetical. A real `projectComposition`, reduced to the fields that matter.
_ukri_comp = {
    "project": {
        "id": "2791D303-71C5-4CEE-8E34-08EA448BAEAA",
        "grantReference": "EP/E03991X/1",
        "title": "UK-China GeoNet: Research Network on Geotechnical Engineering",
        "grantCategory": "Research Grant",
        "abstractText": None,
        "resourceUrl": "",
        "fund": {"valuePounds": 190245, "start": 1172534400000,
                 "end": 1238025600000, "funder": {"name": "EPSRC"}},
    },
    "leadResearchOrganisation": {"name": "UNIVERSITY OF NOTTINGHAM",
                                 "department": None},
    "principalInvestigators": [{"firstName": "Hai-Sui", "surname": "Yu",
                                "fullName": "Hai-Sui Yu", "email": None,
                                "orcidId": None}],
}
_u = ukri._row(_ukri_comp, topic="geotechnical", with_abstract=False)
check("ukri._row takes the PI the FUNDER names", _u["pi_name"], "HAI-SUI YU")
check("ukri._row keeps the council, so a lead names its funder",
      _u["funder"], "EPSRC")
check("ukri._row converts the epoch start date", _u["start_date"], "2007-02-27")
check("ukri._row survives a null department", _u["org_dept"], "")
check("ukri._row survives a null abstract", _u["abstract"], "")
check("ukri._row keeps the grant reference, which is how a human verifies it",
      _u["grant_ref"], "EP/E03991X/1")

# A RECORD THAT NAMES NOBODY. Real: `UKRI331`, MRC, Glasgow, "Phage Journeys"
# -- the search result and the detail record BOTH return every person list
# empty. 1 of 36 on a phage sweep. It must not silently fall back to a
# co-investigator or the organisation, which would attribute a grant to the
# wrong person, and it must not print a blank that reads as a display bug.
_anon = ukri._row({**_ukri_comp, "principalInvestigators": [],
                   "coInvestigators": [{"fullName": "Someone Else"}]},
                  topic="prophage", with_abstract=False)
# Uppercased because `_row` upper-cases every PI name, so the two sources can
# be keyed against each other; the label rides along and that is fine.
check("an unnamed PI is LABELLED, not left blank",
      _anon["pi_name"], "(PI NOT NAMED BY UKRI)")
check("and a co-investigator is NEVER promoted into the PI slot",
      "SOMEONE ELSE" in _anon["pi_name"], False)

# NO ADDRESS IS INVENTED. UKRI published none in 224 measured records, and
# `firstname.surname@univ.ac.uk` is the obvious temptation. There must be no
# email column at all, so no later code can quietly fill one with a guess.
check("ukri stores no email field, because UKRI publishes none",
      "email" in ukri.SCHEMA.lower(), False)
check("and `_row` produces no address key either",
      any("email" in k for k in _u), False)

# NSF'S VETTED STEMS DO NOT TRANSFER, which is the measurement most likely to
# be thrown away by a later tidy-up. `infrastructure` scored 0/20 on NSF and
# was dropped there; it scored 24/24 here and is the best UK term. If someone
# "unifies" the two lists, this fails.
check("'infrastructure' is KEPT for UKRI civil engineering (24/24 measured)",
      "infrastructure" in ukri.topics_for("civil-engineering"), True)
check("...and is still ABSENT from NSF's, where it measured 0/20",
      "infrastructure" in nsf.topics_for("civil-engineering"), False)
# GtR splits a phrase and ORs it, so `structural engineering` matches most of
# EPSRC (20,917 results). Phrases are banned here for a DIFFERENT reason than
# at NSF, with the same conclusion.
check("the phrases that OR-blow-out are absent",
      any(t in ukri.topics_for("civil-engineering")
          for t in ("structural engineering", "bridge engineering")), False)
try:
    ukri.topics_for("sociology")
    _ukri_refused = False
except SystemExit:
    _ukri_refused = True
check("an unmeasured field is REFUSED here too", _ukri_refused, True)

# `lysogeny` RETURNS NOTHING AT UKRI -- 2 projects total, both studentships.
# It printed "NO RESULTS - check the query" on a live run and was replaced
# with measured alternatives. Re-adding it would make a sweep look broken.
check("the empty 'lysogeny' stem is gone",
      "lysogeny" in ukri.topics_for("phage"), False)
check("...replaced by stems that actually return research grants",
      {"phage therapy", "capsid"} <= set(ukri.topics_for("phage")), True)
# `phage display` has the BEST raw yield of any phage stem here (10 research
# grants of 25) and is protein engineering, not phage biology. `concepts.py`
# carries a disqualifier regex for exactly this confusion, so collecting it
# would spend the sweep on leads the scorer exists to discard.
check("'phage display' is NOT collected despite its high raw yield",
      "phage display" in ukri.topics_for("phage"), False)

# A SILENT ZERO IS AN ERROR. The first version stored 69 leads and 0
# abstracts while printing a healthy per-topic summary; the parse was reading
# `projectsBean` on a response shaped `projectOverview.projectComposition`.
# `collect()` now counts abstracts and shouts on a total miss, and the guard
# was sabotaged and watched to fire before this was committed.
_collect_src = _inspect.getsource(ukri.collect)
check("collect() counts abstracts rather than assuming they arrived",
      "with_abstract" in _collect_src, True)
check("...and shouts when not one came back",
      "WARNING" in _collect_src, True)
check("fetch_abstract reads projectOverview, the shape the API actually sends",
      "projectOverview" in _inspect.getsource(ukri.fetch_abstract), True)

# The same stdout defect `nsf.report` shipped once: a closing paragraph
# written for phage and printed for every field.
_ukri_src = _inspect.getsource(ukri._scorer_caveat)
check("ukri's closing paragraph is CONDITIONAL on the field",
      'if field == "phage":' in _ukri_src, True)
check("and its non-phage branch states the KNOWN scorer limitation",
      "out of its depth" in _ukri_src, True)
check("ukri.report takes the field, so it can be conditional at all",
      "field" in _inspect.signature(ukri.report).parameters, True)

# A tier must mean ONE thing across three funders, or a combined reading is
# nonsense.
check("ukri.read_lead uses the same four tiers as NSF and NIH",
      _inspect.getsource(ukri.read_lead).count("return"), 4)


# ── CAN THIS AWARD PAY SOMEBODY? (stipend.py) ───────────────────────────────
# Every case below was read off a LIVE FY2025-2026 RePORTER response, not
# imagined. The project numbers are real awards.

# The activity code is already inside the project number, so this needs no new
# API field. It must survive every shape NIH actually issues.
check("stipend: an ordinary R01", stipend.activity_code("5R01GM149834-04"), "R01")
check("stipend: a new award's leading 1", stipend.activity_code("1R01AI123456-01"), "R01")
check("stipend: a fellowship", stipend.activity_code("5F31AI191722-02"), "F31")
# THE FOUR SHAPES `grants.core_num` COULD NOT PARSE. 34 of 968 live awards.
check("stipend: New Innovator DP2 (was UNPARSED)",
      stipend.activity_code("5DP2AI177955-04"), "DP2")
check("stipend: multi-component UM1 (was UNPARSED)",
      stipend.activity_code("5UM1AI191272-02"), "UM1")
check("stipend: high-priority UG3 (was UNPARSED)",
      stipend.activity_code("1UG3DA061658-01A1"), "UG3")
check("stipend: NIH INTRAMURAL ZIA (was UNPARSED, 31 live awards)",
      stipend.activity_code("1ZIABC010017-30"), "ZIA")
check("stipend: VA career IK6 (was UNPARSED)",
      stipend.activity_code("5IK6BX006810-02"), "IK6")
# A supplement carries an S-suffix and is still the same mechanism.
check("stipend: a supplement is still its mechanism",
      stipend.activity_code("3DP2AI176896-02S1"), "DP2")
# REFUSAL. Garbage must return "" rather than a code that would be ranked.
check("stipend: a non-award string REFUSES", stipend.activity_code("not-a-grant"), "")
check("stipend: empty REFUSES", stipend.activity_code(""), "")
check("stipend: None REFUSES", stipend.activity_code(None), "")

# The regex fix must hold inside grants.core_num too, where a miss silently
# breaks de-duplication: two fiscal years of ONE DP2 were kept as two awards.
check("core_num: DP2 across two years is ONE award",
      grants.core_num("5DP2AI177955-04"), grants.core_num("4DP2AI177955-03"))
check("core_num: ZIA de-duplicates", grants.core_num("1ZIABC010017-30"), "ZIABC010017")
check("core_num: the R01 behaviour it always had is unchanged",
      grants.core_num("5R01GM149834-04"), "R01GM149834")

# THE RANKING. These six ranked IDENTICALLY before stipend.py existed.
check("R01 can pay a bench seat", stipend.stipend_rank("5R01GM149834-04"), stipend.HIRING)
check("R35 whole-programme support can hire", stipend.stipend_rank("5R35GM100000-03"), stipend.HIRING)
check("DP2 New Innovator is a lab STAFFING UP", stipend.stipend_rank("5DP2AI177955-04"), stipend.HIRING)
check("R00 is the independent phase and IS hiring", stipend.stipend_rank("5R00GM140000-02"), stipend.HIRING)
check("ZIA intramural is a real lab", stipend.stipend_rank("1ZIABC010017-30"), stipend.HIRING)
# K pays ONE person's salary. The canonical example: "an R01 can pay a student
# and a K-award cannot, and right now they rank identically."
check("K08 pays ONE clinician's salary, not a student",
      stipend.stipend_rank("5K08AI187778-02"), stipend.NOT_A_SEAT)
check("K99 pays the postdoc THEMSELF", stipend.stipend_rank("1K99GM160780-01A1"), stipend.NOT_A_SEAT)
check("an R01 OUTRANKS a K08", 
      stipend.stipend_rank("5R01GM149834-04") > stipend.stipend_rank("5K08AI187778-02"), True)
# F = the awardee IS the trainee. Not a lead at all.
check("F31 is not a seat", stipend.stipend_rank("5F31AI191722-02"), stipend.NOT_A_SEAT)
check("F32 is not a seat", stipend.stipend_rank("5F32AI100000-01"), stipend.NOT_A_SEAT)
# Earmarked money is real but is not a graduate bench seat.
check("R44 SBIR phase II is a COMPANY, not a lab",
      stipend.stipend_rank("5R44AI100000-02"), stipend.LIMITED)
check("a $950k SBIR does NOT outrank an R01 despite being bigger",
      stipend.stipend_rank("5R44AI100000-02") < stipend.stipend_rank("5R01GM149834-04"), True)
check("S10 buys a MACHINE", stipend.stipend_rank("1S10OD000000-01"), stipend.NOT_A_SEAT)
check("R13 buys a MEETING", stipend.stipend_rank("1R13AI000000-01"), stipend.NOT_A_SEAT)
check("T32 funds student slots but the PI is a programme director",
      stipend.stipend_rank("5T32GM000000-10"), stipend.LIMITED)

# THE FACT, not the ranking: on a fellowship RePORTER's `contact_pi_name` is
# the STUDENT. 5F31AI191722-02 stored "PINSKI, AMANDA NICOLE" in a column
# called pi_name and offered her as a lab that might hire.
check("F31's named person is the FELLOW", stipend.pi_is_the_trainee("5F31AI191722-02"), True)
check("F30 MD/PhD likewise", stipend.pi_is_the_trainee("5F30CA000000-01"), True)
check("F32 likewise", stipend.pi_is_the_trainee("5F32AI100000-01"), True)
check("an R01's named person IS the lab head",
      stipend.pi_is_the_trainee("5R01GM149834-04"), False)
# A K08 awardee is an early-career scientist, NOT someone else's trainee in
# the fellowship sense -- they hold their own salary award and are contactable
# as a person. The distinction must not be collapsed.
check("a K08 awardee is not a fellow whose PI is somebody else",
      stipend.pi_is_the_trainee("5K08AI187778-02"), False)

# AN UNKNOWN CODE IS RANKED AS HIRING AND SAID TO BE UNKNOWN. Guessing
# downward would hide a real lab behind a gap in the table.
_tier, _code, _reason = stipend.classify("5R99XX123456-01")
check("an unrecognised code is NOT demoted", _tier, stipend.HIRING)
check("an unrecognised code is still PARSED", _code, "R99")
check("and the report SAYS it is unknown", "UNKNOWN" in _reason, True)
_t2, _c2, _r2 = stipend.classify("rubbish")
check("an unparsable number is not demoted either", _t2, stipend.HIRING)
check("and says so", "UNKNOWN" in _r2, True)

# Every reason is printable and non-empty, or the report prints a blank
# explanation and the reader cannot interrogate the ranking.
_empty = [c for c in stipend._MECHANISM if not stipend._MECHANISM[c][1].strip()]
check("every mechanism carries a REASON the report can print", _empty, [])
check("every tier is one of the three defined values",
      sorted({v[0] for v in stipend._MECHANISM.values()}), [0, 1, 2])
check("explain() produces one printable line",
      stipend.explain("5F31AI191722-02").startswith("F31"), True)

# The report must actually APPLY it, not merely import it. A filter wired to
# nothing passed every unit test above.
_g_src = _inspect.getsource(grants.report)
check("grants.report accepts a stipend floor",
      "min_stipend" in _inspect.signature(grants.report).parameters, True)
check("grants.report SORTS on the stipend tier, not just prints it",
      "-x[3]" in _g_src, True)
check("grants.report warns that pi_name may be the fellow",
      "pi_is_the_trainee" in _g_src, True)
check("hidden leads are COUNTED, not silently dropped",
      "dropped_stipend" in _g_src, True)
check("--min-stipend reaches the CLI",
      "--min-stipend" in _inspect.getsource(grants.main), True)


# ── A filter that hides PEOPLE must say whom ────────────────────────────────
# `require_email` dropped 83 corroborating funded PIs on the live corpus with a
# bare `continue`: not in the shortlist, not in `rejected`, not in any count.
# One real funded PI publishing on gut-microbiome phage was one of them.
# Asserted end to end on a throwaway database rather than by reading the
# source, because the previous defect of this exact shape was a filter wired to
# nothing that passed every source-level test.
def _email_gate_is_accounted() -> bool:
    import sqlite3 as _sq
    import tempfile as _tf
    from pathlib import Path as _P

    with _tf.TemporaryDirectory() as d:
        db = str(_P(d) / "t.db")
        c = _sq.connect(db)
        c.executescript("""
          CREATE TABLE grant_leads (project_num TEXT PRIMARY KEY, pi_name TEXT,
            org_name TEXT, org_city TEXT, org_state TEXT, dept_type TEXT,
            title TEXT, amount REAL, start_date TEXT, fiscal_year INTEGER,
            topic TEXT, first_seen TEXT NOT NULL, status TEXT, abstract TEXT,
            terms TEXT, award_type TEXT);
          CREATE TABLE people_papers (pmid TEXT PRIMARY KEY, doi TEXT,
            title TEXT, journal TEXT, pub_year INTEGER, last_author TEXT,
            last_orcid TEXT, affiliation TEXT, authors TEXT, topic TEXT,
            is_oa INTEGER, source TEXT, pmcid TEXT, email TEXT,
            first_seen TEXT NOT NULL, email_source TEXT);
          CREATE TABLE decisions (decision_id INTEGER PRIMARY KEY AUTOINCREMENT,
            scope TEXT NOT NULL, target TEXT NOT NULL, verdict TEXT NOT NULL,
            reason TEXT, decided_at TEXT NOT NULL);
        """)
        c.execute(
            "INSERT INTO grant_leads (project_num, pi_name, org_name, "
            "org_state, title, fiscal_year, topic, first_seen, abstract) "
            "VALUES ('5R35GM000000-01', 'TESTCASE, ANDREW', "
            "'UNIVERSITY OF WISCONSIN-MADISON', 'WI', "
            "'Bacteriophage predation in the gut microbiome of Escherichia "
            "coli', 2026, 'phage', '2026-10-23', "
            "'We study bacteriophage infection of Escherichia coli.')")
        c.execute(
            "INSERT INTO people_papers (pmid, last_author, affiliation, "
            "pub_year, title, journal, email, first_seen) VALUES "
            "('1', 'Testcase AJ', 'Department of Medicine, University of "
            "Wisconsin School of Medicine, Madison, Wisconsin, USA.', 2026, "
            "'A phage paper', 'J Test', NULL, '2026-10-23')")
        # The stale case: funded at Wisconsin TODAY, one 2019 paper printing a
        # former Iowa affiliation. Both her reasons are true -- no address AND
        # out of window -- and the audit must give the one that actually fired.
        c.execute(
            "INSERT INTO grant_leads (project_num, pi_name, org_name, "
            "org_state, title, fiscal_year, topic, first_seen, abstract) "
            "VALUES ('5R01AI000000-02', 'STALECASE, WILMARA', "
            "'UNIVERSITY OF WISCONSIN-MADISON', 'WI', "
            "'Prophage control of Staphylococcus aureus toxin production', "
            "2026, 'phage', '2026-10-23', "
            "'A prophage acts as a switch for bacteriophage-encoded toxin.')")
        c.execute(
            "INSERT INTO people_papers (pmid, last_author, affiliation, "
            "pub_year, title, journal, email, first_seen) VALUES "
            "('2', 'Stalecase W', 'Department of Microbiology, University of "
            "Iowa, Iowa City, Iowa, USA.', 2019, 'An older phage paper', "
            "'J Test', NULL, '2026-10-23')")
        c.commit()
        c.close()

        key = outreach.paper_key("Testcase AJ")
        # `load` and `dismissed_pis` bind `DB` as a DEFAULT ARGUMENT at import,
        # so rebinding `outreach.DB` alone changes nothing -- the first version
        # of this test passed against the real database and proved nothing.
        _load, _dis = outreach.load, outreach.dismissed_pis
        try:
            outreach.load = lambda _db=db: _load(_db)
            outreach.dismissed_pis = lambda _db=db: _dis(_db)
            hits, rejected, _ = outreach.build()
            with_mail = {h["key"] for h in hits}
            reasons = {k: why for k, _org, why in rejected}
            no_mail, _, _ = outreach.build(require_email=False)
        finally:
            outreach.load, outreach.dismissed_pis = _load, _dis

        # The fixture is a corroborating funded PI with no address: absent from
        # the shortlist, PRESENT once the gate is lifted, and named as hidden.
        stale = outreach.paper_key("Stalecase W")
        return (key not in with_mail
                and key in {h["key"] for h in no_mail}
                and reasons.get(key) == "NO EMAIL ON ANY PAPER"
                # Her newest paper is 2019, so THAT is the reason, stated with
                # the year, rather than the email gate she never reached.
                and stale not in with_mail
                and reasons.get(stale) == "NEWEST PAPER 2019 PREDATES 2020")


check("the email gate NAMES the funded PI it hides",
      _email_gate_is_accounted(), True)
check("faculty.py can sweep funded PIs at any paper count",
      "funded_unresolved" in _inspect.getsource(faculty), True)
check("--funded reaches the CLI",
      "--funded" in _inspect.getsource(faculty.main), True)
check("the funded sweep does NOT gate on min_papers=3",
      "min_papers=1" in _inspect.getsource(faculty.funded_unresolved), True)

# The THIRD silent drop: a PI whose newest paper predates the window. It hid
# a real PI whose only corpus paper was several years old and printed her
# former affiliation, different from her current grant institution.
check("a stale-paper drop is NAMED, with the year",
      "NEWEST PAPER" in _inspect.getsource(outreach.build), True)
check("the stale-paper drop happens BEFORE the email gate, "
      "so the reason is the true one",
      0 <= _inspect.getsource(outreach.build).find("NEWEST PAPER")
      < _inspect.getsource(outreach.build).find("NO EMAIL ON ANY PAPER"),
      True)
check("the funded sweep picks up BOTH address-shaped drops",
      "NEWEST PAPER" in _inspect.getsource(faculty.funded_unresolved)
      and "NO EMAIL ON ANY PAPER" in _inspect.getsource(
          faculty.funded_unresolved), True)

# An address-drop filed under "two different scientists sharing a surname" is a
# true count attached to a false sentence, which is how these stayed invisible
# inside the one view built to show cuts.
_audit_src = _inspect.getsource(outreach.main)
check("--audit separates address-drops from surname collisions",
      "CUT FOR WANT OF A USABLE" in _audit_src, True)
check("--audit points at the sweep that fixes them",
      "faculty --funded" in _audit_src, True)
check("the WRITTEN note discloses them too, not only --audit",
      "_unreachable" in _inspect.getsource(outreach.write_note), True)


def main() -> int:
    for label, got, want in FAIL:
        print(f"FAIL  {label}\n      got  {got!r}\n      want {want!r}")
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed.")
    if not PASS:
        print("A test file that asserted nothing is a broken test, not a pass.")
        return 1
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
