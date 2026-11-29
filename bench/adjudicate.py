#!/usr/bin/env python3
"""
adjudicate.py - the label set has its OWN error rate, and it has to be stated.

WHY
---
`compare.py` reports the incumbent at precision 0.613, from 31 false positives.
Reading those 31 by hand, a good share are not the scorer's mistakes at all --
they are the LABELLER's. "The Center for Phage Pharmaceuticals", "CRISPR-Cas13
immunity in Listeria seeligeri" and "Therapeutic potential of mycobacteriophage
LysB" are phage biology by any reading, and the model called them not-subject.

A benchmark that treats its own labeller as ground truth launders that error
into the incumbent's score, and the number then gets quoted in a release report. So the
31 are adjudicated here, IN THIS FILE, by project number, with the reason --
not silently dropped and not silently kept.

THE RULE USED, applied before looking at which side it helps:
  * CODE ERROR  -- the grant uses phage as a TOOL, scaffold, reagent, model
    system or selection marker for a question that is not about phage. A phage
    biologist is not especially qualified for it.
  * LABEL ERROR -- the grant studies phage, phage therapy, or bacterial
    antiphage defence as its subject, and the labeller said otherwise.

This file does not change any score by itself. It prints the adjudicated
precision beside the raw one so both are visible, because the raw number is
the conservative one and the adjudicated number is the honest one.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

# ── THE ADJUDICATION, one line of reasoning each ────────────────────────────
# Keyed on a distinctive fragment of the title, because project numbers are
# unreadable and the point of this file is that a human can check it.
LABEL_ERRORS = {
    "CRISPR-Cas13 immunity in Listeria":
        "A CRISPR-Cas system studied as prokaryotic immunity against phage IS "
        "antiphage defence -- the concept this project calls antiphage_defense.",
    "Center for Phage Pharmaceuticals":
        "Phage therapy in cystic fibrosis. Phage is the entire subject.",
    "Therapeutic potential of mycobacteriophage LysB":
        "An engineered mycobacteriophage endolysin as a therapeutic. Phage biology.",
    "Spacer acquisition during the type III-A CRISPR":
        "Spacer acquisition from phage during CRISPR immunity. Antiphage defence.",
    "Engineering non-replicating self-recirculating phages":
        "Phage engineering as the therapeutic agent, not as a carrier for "
        "something else.",
    "Targeting Multidrug-Resistant Pseudomonas aeruginosa with R Pyocins":
        "R pyocins are phage-tail-derived killing particles in P. aeruginosa; "
        "this is phage-adjacent bench work in an evidenced organism.",
    "Identifying the genetic basis of strain specific antimicrobial":
        "Tailocins are phage tails coopted as antimicrobials. Phage structural "
        "biology applied, with the phage element as the subject.",
    "Fluorescence-based Lyobead Assay for Rapid Phage Detection":
        "Detecting phage contamination in bioreactors IS phage work -- phage "
        "presence is what the assay measures.",
}

CODE_ERRORS = {
    "continuous evolution platform for cyclic peptide":
        "PACE: phage-assisted continuous evolution, a directed-evolution tool. "
        "The subject is cyclic peptides.",
    "Structural basis of replisome mediated DNA replication":
        "Phage T7 replisome used as a MODEL SYSTEM for replication structure.",
    "Chemoenzymatic Strategies for Molecular Discovery":
        "Phage display for enzyme discovery. Already a named disqualifier in "
        "concepts.py, so the disqualifier did not fire -- see below.",
    "Linking SARS-CoV-2 Aerosol Viability":
        "Bacteriophage MS2 as a REFERENCE AEROSOL. The subject is SARS-CoV-2.",
    "Antibody targeting of the virome":
        "Serology against the virome using phage-based antibody profiling.",
    "Engineering Bacteriophage T4 as a Targeted Gene Therapy":
        "T4 capsid as a gene-therapy NANOPARTICLE. The phage is a carrier.",
    "Structural and functional insights into mpox entry":
        "A human antibody phage library for mpox neutralisation.",
    "Core 3":
        "Phage Antibody Bead Sorting -- antibody discovery infrastructure.",
    "Highly parallelized characterization of histone reader":
        "PANCS, a phage-assisted selection platform. Subject is histone readers.",
    "Deciphering Genetic Susceptibility of Pemphigus":
        "Massively parallel phage sequencing as a serological assay (PhIP-like).",
    "Molecular Mechanism of the Parkinson's Disease-associated protein":
        "Phage-derived biologics against LRRK2. Subject is Parkinson's.",
    "Ligand-dependent structural dynamics assays":
        "Phage T7 DNA ligase as a reagent.",
    "Building a unified framework for understanding bacterial gene regulati":
        "Transposable phage Mu as a CROSSLINKING tool for 3D genome structure.",
    "Discovering a multi-protein lipid export system in Mycobacteria":
        "Phage Bxz1 resistance used as a SELECTION for lipid-export mutants.",
    "Is Obesity an Infectious Disease":
        "Phage-mediated killing proposed as a future tool; subject is obesity "
        "and gut translocation.",
    "Biospecimen Analysis Core":
        "A sequencing core maximising phage sequence RECOVERY as one of many "
        "outputs. Not a phage research programme.",
    "Molecular analysis of genetic recombination and DNA break repair":
        "Recombination in yeast and E. coli; phage appears incidentally.",
    "Regulation of quiescence in bacteria":
        "Phage infection named as one of several stressors inducing quiescence. "
        "The subject is bacterial quiescence -- adjacent, not phage biology.",
    "A Foundation for the Oral Microbiome and Metagenome":
        "A microbiome survey in which phages are one carrier of resistance "
        "genes among several. Not a phage programme.",
    "The Molecular Mechanism of a Male Killing Gene":
        "Wolbachia male-killing; the phage element is incidental machinery.",
    "Rapid selection approaches to understand and reprogram proteins":
        "PANCS-Binders, a phage-assisted selection platform for binders.",
    "Mechanism and Evolutionary Design of DNA Polymerase Clamp Loaders":
        "Phage T4 clamp loader as a MODEL SYSTEM for replication machinery. "
        "The subject is polymerase mechanism, not the phage.",
    "DNA Replication, Repair, and Mutagenesis In Eukaryotic And Prokaryotic":
        "Replication and mutagenesis across yeast and bacteria; phage appears "
        "as reagent and model, not subject.",
}


def classify(title: str) -> tuple[str, str] | None:
    for frag, why in LABEL_ERRORS.items():
        if frag.lower() in title.lower():
            return "LABEL", why
    for frag, why in CODE_ERRORS.items():
        if frag.lower() in title.lower():
            return "CODE", why
    return None


def main() -> int:
    from openfaculty.grants import relevance
    labels = {d["project_num"]: d for d in
              (json.loads(l) for l in (HERE / "labels.jsonl").read_text().splitlines() if l.strip())}
    db = Path(os.environ.get("OPENFACULTY_DB", Path.home() / ".openfaculty" / "openfaculty.db"))
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row

    fps, unclassified = [], []
    tp = fn = 0
    for pn, lab in labels.items():
        r = conn.execute("select title,abstract,dept_type from grant_leads where project_num=?",
                         (pn,)).fetchone()
        if not r:
            continue
        tier = relevance(r["title"], r["dept_type"] or "", r["abstract"] or "")
        truth = bool(lab["subject"]) and not bool(lab.get("tool_only"))
        if tier >= 3 and truth:
            tp += 1
        elif tier < 3 and truth:
            fn += 1
        elif tier >= 3 and not truth:
            c = classify(r["title"])
            if c is None:
                unclassified.append(r["title"])
            else:
                fps.append((c[0], r["title"], c[1]))

    code = [f for f in fps if f[0] == "CODE"]
    lab_ = [f for f in fps if f[0] == "LABEL"]
    print(f"\n  {len(fps)} false positives adjudicated"
          f"  ({len(code)} the SCORER's fault, {len(lab_)} the LABELLER's)")
    if unclassified:
        print(f"  !! {len(unclassified)} NOT adjudicated -- this file is stale:")
        for t in unclassified:
            print(f"     {t[:78]}")

    raw_p = tp / (tp + len(fps)) if tp + len(fps) else 0.0
    adj_p = tp / (tp + len(code)) if tp + len(code) else 0.0
    print(f"\n  INCUMBENT PRECISION")
    print(f"    raw, trusting the labeller completely : {raw_p:.3f}  ({tp} tp, {len(fps)} fp)")
    print(f"    adjudicated, label errors removed     : {adj_p:.3f}  ({tp + len(lab_)} tp,"
          f" {len(code)} fp)")
    print(f"    recall is unchanged at {tp / (tp + fn):.3f}\n")
    print(f"  WHAT THE {len(code)} REAL ERRORS HAVE IN COMMON: nearly all are phage used as a")
    print(f"  TOOL -- phage-assisted evolution/selection, a capsid as a nanoparticle, a")
    print(f"  phage protein as a reagent, a phage as a model system or a selection marker.")
    print(f"  concepts.py already has the IDEA (its disqualifiers name phage display, PhIP-seq")
    print(f"  and VLP scaffolds); the LIST is short by exactly these families.\n")
    for _, t, why in code:
        print(f"    {t[:70]}")
        print(f"        {why}")
    print()
    return 1 if unclassified else 0


if __name__ == "__main__":
    raise SystemExit(main())
