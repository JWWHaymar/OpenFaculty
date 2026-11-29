#!/usr/bin/env python3
"""
concepts.py - What the words MEAN, so matching can stop being spelling.

THE PROBLEM WITH A KEYWORD LIST
-------------------------------
A term list of the kind this replaced contained the literal string "eskape".
Measured across 831 stored texts and 129 grant leads: the word "ESKAPE" appears
**zero**
times. What appears is *Klebsiella pneumoniae*, *Acinetobacter baumannii*,
*Pseudomonas aeruginosa* - the organisms the acronym stands for. A list that
holds the acronym and not its members is spelling, not understanding.

The same failure runs deeper than acronyms:

  * "phage display" and "PhIP-Seq" contain the word phage and are **antibody**
    methods. A phage biologist is not especially qualified for either.
  * A "phage VLP vaccine" project is protein engineering; the phage is a
    scaffold, not a subject.
  * "Restriction-modification" never says the word antiphage, and it IS
    antiphage defense.

So this module encodes three things a term list cannot:

  1. **Composition** - ESKAPE is six genera; Enterobacteriaceae is a family
     containing several of them. Naming a member counts as naming the group.
  2. **Sense** - the same word means different work in different contexts, and
     the disqualifying context is named explicitly rather than hoped away.
  3. **Relation to YOUR evidenced work** - each concept says how it relates to
     work you can actually document, and every claim of relevance must cite the
     phrase that triggered it. `EVIDENCED_ORGANISMS` below is the one place that
     is configured per person, and it is deliberately short.

WHAT THIS IS NOT
----------------
Not a model, and not a score. It produces a **reading**: which concepts a text
actually invokes, with the matched phrase attached, plus which of those you
have documented work in. Judgment that reaches a human quotes its source line.
A number with no quote behind it is what matched "rag" inside "b-rag-nd new lab
space" and reported a retrieval-augmented-generation lab.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from openfaculty.config import EVIDENCED_ORGANISMS, CONCEPT_RELATIONS
from openfaculty import fields as _fields

# How far the SUBJECT has to outnumber a DISQUALIFIER before the disqualifier is
# overridden. Swept against 133 independently labelled abstracts; the sweep and
# the numbers are in `Concept.read`, which is the only place this is used.
# 3 is the lowest value that reaches the plateau of that curve.
_OVERRIDE_RATIO = 3

# ── ORGANISMS ────────────────────────────────────────────────────────────────
# ESKAPE is an acronym, and every member is also written in ways a scraper sees:
# genus alone, genus + species, the abbreviated binomial, and the common
# shorthand. `Staphylococcus aureus` is additionally `S. aureus`, `MRSA`, `MSSA`.
ESKAPE = {
    "Enterococcus faecium": r"enterococc\w*|\be\.?\s?faecium\b|\bvre\b",
    "Staphylococcus aureus": r"staphylococc\w*|\bs\.?\s?aureus\b|\bmrsa\b|\bmssa\b",
    "Klebsiella pneumoniae": r"klebsiell\w*|\bk\.?\s?pneumoniae\b|\bcre\b|\bkpc\b",
    "Acinetobacter baumannii": r"acinetobacter|\ba\.?\s?baumannii\b|\bcrab\b",
    "Pseudomonas aeruginosa": r"pseudomonas|\bp\.?\s?aeruginosa\b",
    "Enterobacter species": r"enterobacter\b|enterobacter\s+\w+",
}

# Enterobacteriaceae is a FAMILY, not an ESKAPE member, and it contains E. coli
# and Klebsiella. If your organism is uropathogenic E. coli, a text naming the
# family is naming your organism without using your words.
ENTEROBACTERIACEAE = {
    "Escherichia coli": r"escherichia|\be\.?\s?coli\b|\bupec\b|uropathogenic",
    "Klebsiella pneumoniae": ESKAPE["Klebsiella pneumoniae"],
    "Enterobacter species": ESKAPE["Enterobacter species"],
    "Salmonella": r"salmonell\w*",
    "Enterobacteriaceae": r"enterobacteriace\w*",
}

ORGANISM_GROUPS: dict[str, dict[str, str]] = {
    "ESKAPE pathogens": ESKAPE,
    "Enterobacteriaceae": ENTEROBACTERIACEAE,
}

# ── YOUR PROFILE LIVES OUTSIDE THIS FILE ────────────────────────────────────
# `EVIDENCED_ORGANISMS` (organisms you have DOCUMENTED work in) and each
# concept's `relation` below used to be edited here. They are now read from
# `config.EVIDENCED_ORGANISMS` / `config.CONCEPT_RELATIONS`, loaded from
# `$OPENFACULTY_HOME/profile.json` at runtime -- see `profile.example.json`.
# This file only states what a text IS about (`pattern`); what that means FOR
# YOU is per-person data, not code.


# ── CONCEPTS ─────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Concept:
    """One idea, its wordings, and what it means for you.

    `disqualifiers` is the field that makes this more than a synonym list. A
    concept can be *named* by a text that is not *about* it, and for phage the
    collision is severe: phage display, PhIP-Seq and phage VLP vaccines all
    contain "phage" and are antibody or vaccine work.
    """
    key: str
    label: str
    pattern: str
    why: str                       # the sentence a human reads
    disqualifiers: tuple[str, ...] = ()

    # ── `relation` IS YOUR PROFILE, NOT A FACT ABOUT THE SCIENCE ────────────
    # `pattern` says what a text IS about; `relation` says what that means FOR
    # YOU, and it comes from `config.CONCEPT_RELATIONS` (your `profile.json`),
    # keyed by `self.key` -- not a literal on this class. A concept with no
    # entry in your profile reads as `context`: real, named by the text, and
    # not (yet) claimed as your work.
    #
    #   evidenced  work you can document having done
    #   adjacent   same organisms and hands, different question
    #   context    real, named by the text, and not what you do
    #   blocked    you have never done this, so a lab doing it is a wrong lead
    @property
    def relation(self) -> str:
        return CONCEPT_RELATIONS.get(self.key, "context")

    def read(self, text: str) -> "Reading | None":
        """Does this text invoke the concept, and in the right sense?

        A DISQUALIFIER IS A VOTE, NOT A VETO, and that correction is measured.

        The first version of this method disqualified on the FIRST match of any
        disqualifier anywhere in the text. On a 300-word abstract that is a
        reasonable rule. On a full NIH abstract it is not, and 2026-10-20 it
        cost two real phage labs:

          * Brandt's "Function and application of contractile injection systems
            and jumbophage RNA polymerases" -- a structural phage grant,
            disqualified because it benchmarks against "the current
            gold-standard T7 RNA polymerase". The tool phrase is a COMPARATOR
            in one clause; the subject is jumbophage biology throughout.
          * Kessler's "Harnessing Broad-Specificity Phage Recombinases" --
            disqualified on the word "recombineering", which the abstract uses
            to NAME the field it is advancing.

        So the rule now weighs evidence instead of taking the first hit: count
        how many DISTINCT places the concept is invoked, and how many distinct
        places a disqualifier fires. A disqualifier is overridden only when the
        subject OUTNUMBERS it by `_OVERRIDE_RATIO` to one.

        THE RATIO IS MEASURED, NOT CHOSEN. Swept against the 133 independent
        labels (bench/labels.jsonl), precision/recall/F1 came out:

            1:1   0.532 / 1.000 / 0.694     <- "not outnumbered", the obvious rule
            1.5:1 0.658 / 1.000 / 0.794
            2:1   0.667 / 1.000 / 0.800
            3:1   0.704 / 1.000 / 0.826     <- chosen
            6:1   0.704 / 1.000 / 0.826
            veto  0.700 / 0.980 / 0.817     <- the old first-match rule

        1:1 was the first thing written here and it is the WORST of the options
        -- it hands the decision to any abstract that mentions phage twice. 3:1
        is where the curve flattens: it recovers the two real labs the veto
        lost (recall 0.980 -> 1.000) without taking precision below the veto's.
        Going further buys nothing, so the lowest ratio that reaches the plateau
        is used rather than the largest that ties on this sample.

        Short of that bar the DISQUALIFIER WINS, which keeps the project's
        standing bias: a missed lead is visible when you read the list, and a
        wrong lead in the top tier wastes a letter.
        """
        hits = [m for m in re.finditer(self.pattern, text, re.I)]
        if not hits:
            return None
        quote = _around(text, hits[0].start(), hits[0].end())

        # Distinct invocations, not raw matches: a pattern with alternations can
        # match the same phrase twice and would otherwise inflate its own side.
        subject_votes = len({(m.start() // 40) for m in hits})

        worst = None
        bad_votes = 0
        for bad in self.disqualifiers:
            ms = [m for m in re.finditer(bad, text, re.I)]
            if ms:
                bad_votes += len({(m.start() // 40) for m in ms})
                if worst is None:
                    worst = ms[0]
        if worst is not None and subject_votes < _OVERRIDE_RATIO * bad_votes:
            return Reading(self, quote=quote, sense="wrong-sense",
                           note=_around(text, worst.start(), worst.end()))
        return Reading(self, quote=quote, sense="ok")


@dataclass
class Reading:
    """A concept found in a text, with the phrase that triggered it.

    The quote is not decoration. Every wrong call this project has produced was
    invisible until someone looked at the matched substring: "rag" inside
    "b-rag-nd", "gene editing" inside "Geneva".
    """
    concept: Concept
    quote: str
    sense: str = "ok"              # ok | wrong-sense
    note: str = ""

    @property
    def ok(self) -> bool:
        return self.sense == "ok"


# The phage work that is NOT phage biology. Each of these is a real, common
# research programme that a "phage" keyword cannot distinguish from bench phage
# work, and which a phage biologist is not especially qualified for.
_PHAGE_DISPLAY = r"phage\s+display|phip-?seq|antibody\s+librar|scfv|nanobod|" \
                 r"biopanning|single[- ]domain\s+antibod"
_PHAGE_VLP = r"virus-?like\s+particle|\bvlp\b|spytag|spycatcher|" \
             r"antigen\s+display|vaccine\s+platform"

# PHAGE AS A LABORATORY TOOL, which is a THIRD family and not the first two.
#
# MEASURED, 2026-10-20, on 133 grant abstracts labelled by a model that saw
# neither scorer (bench/labels.jsonl): the incumbent produced 31 false
# positives, 23 of them genuine after adjudication, and nearly every one was
# phage used as INSTRUMENTATION rather than as a subject. The two existing
# disqualifiers cover antibody discovery and vaccine scaffolds; they do not
# cover these, and each one below is a title in that measured set:
#
#   * phage-assisted continuous/non-continuous evolution (PACE/PANCS) -- a
#     directed-evolution platform. Three separate grants: cyclic peptides,
#     histone readers, protein binders.
#   * a phage capsid as a gene-therapy or drug-delivery NANOPARTICLE: "T4
#     capsid (head) nanoparticles, which serve as the core platform".
#   * a phage protein as a REAGENT: "E. coli DNA ligase and bacteriophage T7
#     DNA ligase", phage polymerase, phage lysate as a buffer component.
#   * a phage as a REFERENCE or TRACER: "reference aerosols and bacteriophage
#     MS2" in a SARS-CoV-2 aerosol study.
#   * phage Mu / lambda-red / transposon machinery used for CLONING or
#     crosslinking in a project about bacterial gene regulation.
#
# These are written as tool-USE phrases, not as bare organism names, because
# `T7` and `Mu` alone appear in real phage biology constantly. The disqualifier
# has to fire on the USE, which is why every alternative below names an act
# (assisted evolution, display platform, as a reagent) rather than a phage.
_PHAGE_AS_TOOL = (
    # "phage-assisted continuous evolution", but ALSO the real wording
    # "phage- and robotics-assisted near continuous selection", where the
    # authors conjoin two modifiers. MEASURED: the first version of this
    # pattern required `phage-assisted` to be adjacent and missed that grant,
    # which a test caught. So up to ~40 characters of conjunction are allowed
    # between `phage` and `assisted`, bounded so it cannot leap sentences.
    r"phage[-\s](?:[\w\s-]{0,40}?)?assisted\s+(?:continuous\s+|non-?continuous\s+"
    r"|near[-\s]continuous\s+)?(?:evolution|selection)|"
    r"\bpace\b\s*\(|\bpancs\b|"
    # "bacteriophage T4 capsid (head) nanoparticles" -- the parenthetical
    # gloss sits between the two words, so the gap must be allowed.
    r"(?:capsid|head)[\s\w()]{0,20}?nanoparticl|"
    r"phage[\s\w-]{0,20}?nanoparticl\w*\s+(?:which|that)\s+serve|"
    r"bacteriophage\s+t7\s+(?:dna\s+)?(?:ligase|polymerase|rna\s+polymerase)|"
    r"t7\s+rna\s+polymerase|sp6\s+rna\s+polymerase|"
    r"reference\s+aerosol|surrogate\s+virus|\bms2\b\s+(?:as\s+a\s+)?"
    r"(?:surrogate|tracer|reference|control)|"
    r"lambda[- ]red|recombineer\w*|phage\s+mu\s+(?:for|to|based)|"
    r"crosslinking-?free\s+measurement|"
    r"phage\s+(?:antibody\s+)?bead\s+sorting|phab\s+sorting|"
    r"phage\s+sequencing\s+assay|phage[- ]based\s+(?:antibody|serolog)"
)

# Phage as a SELECTION MARKER or MODEL SYSTEM. Separated from the list above
# because these two are the ones where a phage biologist's skills partially DO
# transfer, and the project's standing bias is that a missed lead is cheaper
# than a wrong one -- so they are still disqualifiers, but kept visibly apart
# so a later session can argue about these without reopening the rest.
#
#   * "MELO mutants are resistant to the phage Bxz1, providing a unique
#     selection" -- the phage is a tool for finding lipid-export mutants.
#   * "We will employ replisome from bacteriophage T7 as a model system" and
#     the T4 clamp loader: structural biology of replication, not of phage.
_PHAGE_AS_SELECTION_OR_MODEL = (
    r"resistant\s+to\s+(?:the\s+)?phage\s+\w+,?\s+(?:providing|as)\s+"
    r"(?:a\s+)?(?:unique\s+)?selection|"
    r"phage\s+resistance\s+as\s+a\s+selection|"
    r"(?:from|of)\s+bacteriophage\s+t[0-9]\s+as\s+a\s+model\s+system|"
    r"bacteriophage\s+t[0-9]\s+(?:replisome|clamp\s+loader)|"
    r"(?:replisome|clamp\s+loader)\s+from\s+bacteriophage"
)

# A MACROPHAGE IS NOT A BACTERIOPHAGE.
#
# `-phage` is Greek for "eater" and names two unrelated things: viruses that
# infect bacteria, and human cells that eat them. Every immunology abstract in
# the corpus is full of the second. `\bphage\b` looks safe until a PDF wraps the
# word across a line -- *macrophage* arrives as "macro- phage", which contains a
# genuine word boundary. 54 stored abstracts have that shape, and one put a
# radiation-immunology grant into the top tier of phage labs.
#
# A blocklist of cell prefixes (macro, lympho, melano...) fails on the next one
# nobody listed. So this is an ALLOWLIST: `phage` counts only when it stands
# alone or carries a known virological prefix. Anything else glued to `-phage`
# is assumed to be a cell, which is the safe direction to be wrong in -- a
# missed phage lead is visible when you read the list, and a macrophage grant
# ranked top is the error that wastes your time.
_PHAGE_PREFIX = r"(?:bacterio|jumbo|myco|cyano|coli|entero|halo|sipho|myo|podo|staphylo|strepto)"
_PHAGE_WORD = (
    # a prefixed phage word: bacteriophage, jumbophage, mycobacteriophage
    r"(?:\b\w*" + _PHAGE_PREFIX + r"phages?\b"
    # or bare `phage`/`phages`, with nothing word-like or hyphen-joined before it
    r"|(?<![A-Za-z])(?<![A-Za-z]-)(?<![A-Za-z]- )\bphages?\b)"
)

# The lookbehinds above are the second line of defence, not the first. The real
# fix is to undo the wrapping before any pattern runs: the corpus contains
# "macro-\nphage" with a NEWLINE, and a lookbehind written against "macro- "
# passed its test and still failed on real data. Repairing the text once, in one
# place, beats teaching every pattern about typography.
_DEHYPHEN_RE = re.compile(r"(?<=[a-z])-\s*\n\s*(?=[a-z])")


def normalize(text: str) -> str:
    """Undo hyphenated line-wrapping. `macro-\\nphage` -> `macrophage`.

    PDF-extracted grant abstracts wrap words across lines with a hyphen. Left
    alone, every such word silently becomes two, and `\\bphage\\b` matches the
    tail of *macrophage* with a genuine word boundary in front of it.
    """
    return _DEHYPHEN_RE.sub("", text or "")

_PHAGE_CONCEPTS_SOURCE: tuple[Concept, ...] = (
    Concept(
        "phage_biology", "phage biology (bench)",
        _PHAGE_WORD + r"|prophage|lysogen\w*|lytic\s+cycle|"
        r"plaque\s+assay|top\s+agar|host\s+range|efficiency\s+of\s+plating|"
        r"phage\s+cocktail|phage\s+therapy|endolysin|virulent\s+phage",
        "Bench phage work: plaque assays, host range, lysogeny, therapy "
        "cocktails. The core of the field this vocabulary was written for.",
        disqualifiers=(_PHAGE_DISPLAY, _PHAGE_VLP, _PHAGE_AS_TOOL,
                       _PHAGE_AS_SELECTION_OR_MODEL),
    ),
    Concept(
        "antiphage_defense", "antiphage defense systems",
        r"anti-?phage|defen[cs]e\s+system|\bcbass\b|pycsar|retron|thoeris|"
        r"restriction[- ]modification|abortive\s+infection|toxin-?antitoxin|"
        r"cyclic\s+oligonucleotide|\bgabija\b|\bhachiman\b|phage\s+resistance|"
        r"phage\s+defen[cs]e|"
        # MEASURED, 2026-10-20: two CRISPR-against-phage grants in the labelled
        # set reached only tier 1. The module's own docstring promises that
        # "restriction-modification never says the word antiphage, and it IS
        # antiphage defense" -- and CRISPR is the same case, missed because the
        # pattern never named it. The field's own phrasing is "prokaryotic
        # adaptive immune system" and "immunity against their viruses", which
        # is why these are phrases and not the bare word CRISPR: CRISPR as a
        # GENE-EDITING tool is everywhere in this corpus and is not defence.
        r"prokaryotic\s+(?:adaptive\s+)?immun\w*|"
        r"(?:adaptive\s+)?immunity\s+against\s+(?:their\s+)?"
        r"(?:viruses|phages?|bacteriophages?|invad\w+|mobile\s+genetic)|"
        r"crispr[- ]cas\s+(?:immun|defen|adapt|interferen)\w*|"
        r"spacer\s+acquisition|primed\s+adaptation|anti-?crispr",
        "Bacterial immunity: CBASS, retrons, restriction-modification, "
        "toxin-antitoxin. Rarely says the word 'antiphage' and is exactly "
        "that.",
    ),
    Concept(
        "bacterial_genetics", "bacterial genetics",
        r"bacterial\s+genetic|recombineer|lambda\s+red|allelic\s+exchange|"
        r"markerless\s+deletion|transposon\s+(mutagenesis|librar|insertion)|"
        r"knockout\s+(strain|librar)|bacterial\s+conjugation|suicide\s+vector|"
        r"crispri",
        "Markerless deletions, recombineering, transposon work: the hands a "
        "phage or bacterial-genetics lab actually needs.",
    ),
    Concept(
        "amr", "antimicrobial resistance",
        r"antimicrobial\s+resistan|antibiotic\s+resistan|\bamr\b|\bmdr\b|"
        r"multi-?drug[- ]resistan|\bmic\b|minimum\s+inhibitory|"
        r"susceptibility\s+testing|checkerboard|synergy\s+assay",
        "Antimicrobial resistance: the applied frame most phage-therapy and "
        "bacterial-defense funding sits inside.",
    ),
    Concept(
        "microbiology_bench", "general microbiology bench work",
        # Deliberately NOT the bare word "microbiology": it appears in
        # qualification boilerplate ("theoretical knowledge of biology,
        # microbiology, social sciences") on clinical-coordinator postings that
        # involve no culture work at all. What identifies bench bacteriology is
        # an ACT, so these are acts.
        r"microbiolog\w*\s+(assay|techni|method|lab|bench|culture|testing)|"
        r"bacteriolog\w*|aseptic\s+techni|sterile\s+techni|"
        r"overnight\s+cultur|bacterial\s+cultur|growth\s+curve|\bod600\b|"
        r"colony[- ]forming|\bcfu\b|streak\s+plate|anaerobic\s+(chamber|cultur)|"
        r"broth\s+microdilution|\bmic\s+(assay|testing|determination)|"
        r"plating\s+(assay|efficiency)|serial\s+dilution",
        "Routine bacteriology. Necessary but not differentiating: nearly every "
        "wet-lab microbiology group does this.",
    ),
    Concept(
        "genomics", "microbial genomics / bioinformatics",
        r"genome\s+(assembl|annotat|sequenc)|comparative\s+genomic|nanopore|"
        r"illumina|bioinformatic|\bblast\b|phylogen\w*|\bpangenom|variant\s+call",
        "Genome assembly, annotation, comparative work. Adjacent rather than "
        "core: a dry-lab group doing this is a different kind of lab from a "
        "bench group.",
    ),
    Concept(
        "eukaryotic_cell", "eukaryotic cell culture",
        r"mammalian\s+cell|cell\s+cultur|tissue\s+cultur|hek\s?293|\bcho\b|"
        r"hela|primary\s+cells?|passag\w+\s+cells|organoid|ipsc|"
        r"flow\s+cytometr|\bfacs\b",
        "Mammalian cell culture. Whether this is `blocked` or `evidenced` for "
        "you is in your `profile.json`, not here -- see `config.CONCEPT_RELATIONS`.",
    ),
    Concept(
        "clinical_research", "clinical research / trials coordination",
        r"clinical\s+(trial|research\s+coordinat|protocol)|irb\b|informed\s+consent|"
        r"patient\s+(recruit|enroll)|case\s+report\s+form|\bgcp\b|study\s+coordinat|"
        r"regulatory\s+submission",
        "Trial coordination, IRB, patient enrolment. Not bench science; a "
        "different profession that shares job titles with one.",
    ),
    Concept(
        "phage_display_method", "phage display / antibody engineering",
        _PHAGE_DISPLAY,
        "Uses the word phage for an antibody method. Recognised so it can be "
        "told apart from phage biology, not to score it: bench phage "
        "experience does not particularly transfer, and claiming it would "
        "overstate.",
    ),
)

# ── CONCEPTS NOW COME FROM A FIELD PACK ─────────────────────────────────────
# The literal phage `CONCEPTS` tuple that used to be written out here moved
# verbatim into `openfaculty/fields/phage.json` (G1, 2026-11-29): same keys,
# same patterns, same disqualifiers, same `why` text. This module builds
# `Concept` objects from a loaded `fields.FieldPack` instead of defining them
# itself, so a field with no concept layer yet (civil engineering today)
# gets an empty tuple rather than this module silently reusing phage's.
#
# `_PHAGE_WORD`/`_PHAGE_DISPLAY`/etc. above are kept as the SOURCE the phage
# pack's patterns were generated from (and as a readable account of each
# measured defect); they are no longer read at runtime. Regenerating
# `fields/phage.json` from them is `bench/` tooling's job, not this module's.


def concepts_for(pack: "_fields.FieldPack") -> tuple[Concept, ...]:
    """Build this field's `Concept` objects from a loaded pack."""
    return tuple(
        Concept(key=c.key, label=c.label, pattern=c.pattern, why=c.why,
                disqualifiers=c.disqualifiers)
        for c in pack.concepts
    )


_DEFAULT_PACK = _fields.load("phage")
CONCEPTS: tuple[Concept, ...] = concepts_for(_DEFAULT_PACK)
CONCEPTS_BY_KEY = {c.key: c for c in CONCEPTS}


def _around(text: str, start: int, end: int, pad: int = 60) -> str:
    """The matched phrase in its sentence, whitespace-collapsed."""
    seg = text[max(0, start - pad): min(len(text), end + pad)]
    return re.sub(r"\s+", " ", seg).strip()


# ── READING A TEXT ───────────────────────────────────────────────────────────
# Asepsis is REQUIRED by bacteriology and does not IDENTIFY it: mammalian
# tissue culture, parenteral filling and QC manufacturing all demand it. Used
# by is_bench_microbiology to refuse promotion on this signal alone.
_ASEPSIS_ONLY_RE = re.compile(r"aseptic\s+techni\w*|sterile\s+techni\w*", re.I)

# The acts that DO identify bacteriology, as opposed to accompanying it. This
# is the microbiology_bench pattern minus asepsis: what remains after the
# shared technique is removed.
_MICRO_BENCH_ACT_RE = re.compile(
    r"microbiolog\w*\s+(assay|techni|method|lab|bench|culture|testing)|"
    r"bacteriolog\w*|overnight\s+cultur|bacterial\s+cultur|growth\s+curve|"
    r"\bod600\b|colony[- ]forming|\bcfu\b|streak\s+plate|"
    r"anaerobic\s+(chamber|cultur)|broth\s+microdilution|"
    r"\bmic\s+(assay|testing|determination)|plating\s+(assay|efficiency)|"
    r"serial\s+dilution",
    re.I,
)


@dataclass
class Understanding:
    """What a text is actually about, and how it relates to your own work.

    Deliberately not a single score. A score answers "how much" when the useful
    question is "which parts, and why" -- and a score cannot be argued with,
    while a quote can.
    """
    organisms: dict[str, str] = field(default_factory=dict)      # name -> quote
    groups: dict[str, list[str]] = field(default_factory=dict)   # group -> members
    readings: list[Reading] = field(default_factory=list)
    text_len: int = 0

    def by_relation(self, relation: str) -> list[Reading]:
        return [r for r in self.readings
                if r.ok and r.concept.relation == relation]

    @property
    def evidenced(self) -> list[Reading]:
        return self.by_relation("evidenced")

    @property
    def blocked(self) -> list[Reading]:
        return self.by_relation("blocked")

    @property
    def wrong_sense(self) -> list[Reading]:
        return [r for r in self.readings if not r.ok]

    @property
    def evidenced_organisms(self) -> list[str]:
        return sorted(set(self.organisms) & EVIDENCED_ORGANISMS)

    def is_bench_microbiology(self) -> bool:
        """Does this describe bacteriology at the bench?

        Requires a *concept*, not a word: an organism name alone appears in
        clinical and epidemiological postings that involve no culture work.

        2026-09-05. Two corrections, both found by reading the board rather
        than the regex.

        **A hard-boundary block disqualifies.** All three jobs under "Your
        subject" were mammalian: *Stem Cell Research Associate*, *Cancer
        Center*, *Cell Culture / Stem Cell*. Each one ALREADY carried
        `eukaryotic cell culture` in `blocked`, and the section printed them
        anyway under a heading promising "bacteriology at the bench... read
        these first". The section that exists to say *this is your science*
        was recommending the one thing he has never done.

        **Aseptic technique is not evidence of bacteriology.** It caused 17 of
        the 22 false positives on its own, because mammalian tissue culture,
        parenteral filling and QC manufacturing all demand it -- the
        aseptic-only postings were *Manufacturing Associate II, Parenteral
        Filling* and *Manufacturing Chemist II, 2nd Shift*. It stays in the
        concept as a supporting signal, but it can no longer promote a posting
        into this section by itself. An act shared with three other
        professions does not identify one.
        """
        if self.blocked:
            return False
        keys = {r.concept.key for r in self.readings if r.ok}
        if keys & {"phage_biology", "antiphage_defense", "bacterial_genetics"}:
            return True
        # microbiology_bench qualifies only on evidence beyond bare asepsis.
        # The quote is the surrounding sentence, so it can contain BOTH: strip
        # the asepsis phrases and ask whether any bacteriological act is left.
        # Checking "does the quote mention asepsis" instead would suppress
        # "sterile technique, overnight cultures and CFU enumeration", which is
        # exactly the thing this section exists to surface.
        return any(
            r.concept.key == "microbiology_bench" and r.ok
            and _MICRO_BENCH_ACT_RE.search(_ASEPSIS_ONLY_RE.sub(" ", r.quote or ""))
            for r in self.readings)

    def summary(self) -> str:
        """One line a human can check against the text."""
        if not self.text_len:
            return "no text to read"
        bits = []
        if self.organisms:
            bits.append("organisms: " + ", ".join(sorted(self.organisms)))
        for group, members in self.groups.items():
            bits.append(f"{group} ({len(members)}): {', '.join(members)}")
        if self.evidenced:
            bits.append("evidenced: " + ", ".join(r.concept.label
                                                 for r in self.evidenced))
        if self.blocked:
            bits.append("blocked: " + ", ".join(r.concept.label
                                                for r in self.blocked))
        if self.wrong_sense:
            bits.append("wrong sense: " + ", ".join(r.concept.label
                                                    for r in self.wrong_sense))
        return " · ".join(bits) or "no domain concept found"


def understand(text: str, pack: "_fields.FieldPack | None" = None) -> Understanding:
    """Read a job description or grant abstract for what it is about.

    Deterministic and quotable. This is the layer a model would otherwise be
    asked to do badly: naming which organisms and concepts a text invokes is a
    lookup once the vocabulary is written down, and PRINCIPLES says code goes
    where a rule exists.

    `pack` selects the field (default: the phage pack this module always
    shipped with, so existing callers and the bench numbers are unchanged).
    Pass a loaded `fields.FieldPack` to read a different field's concepts --
    `concepts_for(pack)` builds the `Concept` objects once per call; a
    caller reading many abstracts in one field should build that tuple once
    and loop `Concept.read` directly rather than calling this per abstract
    if the loop becomes hot.
    """
    text = normalize(text or "")
    u = Understanding(text_len=len(text))
    if not text.strip():
        return u

    for group, members in ORGANISM_GROUPS.items():
        found = []
        for name, pattern in members.items():
            m = re.search(pattern, text, re.I)
            if not m:
                continue
            found.append(name)
            u.organisms.setdefault(name, _around(text, m.start(), m.end()))
        if found:
            u.groups[group] = sorted(found)

    active_concepts = CONCEPTS if pack is None else concepts_for(pack)
    for concept in active_concepts:
        reading = concept.read(text)
        if reading:
            u.readings.append(reading)
    return u


def generic_relevance(u: "Understanding") -> int:
    """Relevance tier for a pack with no measured bench (`pack.measured`
    False -- see `fields.FieldPack.measured`).

    `grants.relevance` / `nsf.read_lead` are calibrated scorers, fitted and
    checked against labelled phage abstracts in `bench/`. A field written by
    `init_field()` has no such calibration, so this function does not try to
    imitate that scorer -- it counts the DISTINCT pack concepts the abstract
    read ANY reading for (right or wrong-sense; an init-field concept has no
    disqualifiers, so every reading is `ok`), and maps that count to the same
    1-4 tier scale so callers can reuse one `--min-rel` flag:

        0 concepts -> 1 (incidental/no match)
        1 concept  -> 2
        2 concepts -> 3
        3+ concepts -> 4

    This is a count, not a verdict, and every caller using it must print the
    UNMEASURED line (see `fields.FieldPack.measured` and the callers in
    `nsf.py` / `outreach.py`).
    """
    n = len({r.concept.key for r in u.readings})
    return min(4, n + 1)


# ── WHY IT FITS, IN SENTENCES ────────────────────────────────────────────────
def fit_reasons(u: Understanding) -> list[str]:
    """Sentences explaining the fit, each carrying the phrase that justified it.

    No quote, no claim. This is the rule that would have caught every phantom
    skill this project has shipped.
    """
    out: list[str] = []
    for name in u.evidenced_organisms:
        out.append(f"**{name}** — documented work. Posting says: “{u.organisms[name]}”")

    for group, members in u.groups.items():
        overlap = sorted(set(members) & EVIDENCED_ORGANISMS)
        if len(members) > 1 and overlap:
            out.append(
                f"Names {len(members)} {group} — {', '.join(members)} — of which "
                f"{', '.join(overlap)} is evidenced work.")

    for r in u.evidenced:
        out.append(f"**{r.concept.label}** — {r.concept.why} Posting says: “{r.quote}”")
    for r in u.by_relation("adjacent"):
        out.append(f"*{r.concept.label}* (adjacent) — {r.concept.why} "
                   f"Posting says: “{r.quote}”")
    for r in u.blocked:
        out.append(f"⚠ **{r.concept.label}** — {r.concept.why} Posting says: “{r.quote}”")
    for r in u.wrong_sense:
        out.append(f"✗ mentions {r.concept.label.split(' (')[0]} but in the wrong "
                   f"sense — “{r.note}”")
    return out


if __name__ == "__main__":
    import sys
    text = sys.stdin.read() if not sys.stdin.isatty() else " ".join(sys.argv[1:])
    u = understand(text)
    print(u.summary())
    print()
    for line in fit_reasons(u):
        print(" -", line)
