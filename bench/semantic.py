#!/usr/bin/env python3
"""
semantic.py - the CANDIDATE scorer: SPECTER-2 embeddings instead of a concept list.

This is the thing the release standard proposes shipping as `openfaculty[semantic]`. It
lives in bench/ and NOT in the package until it has beaten the layer it would
replace, because the standard's refusal is explicit: "Not ship a semantic layer
that loses to the one it replaces."

HOW AN EMBEDDING IS TURNED INTO A JUDGEMENT
-------------------------------------------
An embedding model returns a vector, not an answer. To get "is this phage
biology" out of it you need ANCHORS: short texts describing the work you want,
and -- this is the part a naive implementation omits -- anchors describing the
work that LOOKS like it and is not. The incumbent's whole value is in its
`disqualifiers` (phage display, PhIP-seq, VLP scaffolds), so a fair challenger
must be given the same chance to express them.

So the score is:

    score = max cos(text, WANT anchors) - max cos(text, NOT-WANT anchors)

Both halves matter. Scoring against WANT alone is the version that cannot tell
phage display from phage biology, which is the exact failure `concepts.py` was
written for. The margin form lets the model say "this is nearer to antibody
discovery than to phage biology" without anybody writing a regex.

Tier 4 is NOT attempted here. Tier 4 means "phage work in an organism the user
has DOCUMENTED work in", which is a fact about the user, not about the text.
No embedding can supply it and it is cheap to look up, so `EVIDENCED_ORGANISMS`
survives either outcome. The question under test is strictly the tier-3
judgement: is phage biology the subject?
"""
from __future__ import annotations

import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent

# ── ANCHORS ─────────────────────────────────────────────────────────────────
# Written from the SAME concepts concepts.py encodes, so the comparison is
# between two mechanisms and not between two vocabularies.
WANT = [
    "Bacteriophage biology: the molecular mechanisms by which lytic and "
    "lysogenic bacteriophages infect bacterial hosts, replicate, and lyse them.",
    "Bacteriophage therapy for antibiotic-resistant bacterial infections, "
    "including phage cocktails, dosing, and clinical case series.",
    "Phage-host coevolution and receptor-mediated phage resistance in bacterial "
    "populations; phage ecology in natural and host-associated communities.",
    "Bacterial antiphage defence systems: CRISPR-Cas immunity against phage, "
    "restriction-modification, retrons, CBASS, Thoeris, and anti-CRISPR proteins.",
    "Bacteriophage genomics, taxonomy and engineering: genome sequencing, "
    "annotation, synthetic phage genome assembly and recombineering of phages.",
    "Prophage induction and lysogeny: temperate phage integration, excision, "
    "and the contribution of prophages to bacterial virulence.",
]

NOT_WANT = [
    "Phage display libraries used to discover monoclonal antibodies, peptides "
    "or nanobodies against a protein target.",
    "PhIP-seq phage immunoprecipitation sequencing used as a serological assay "
    "to profile human autoantibody repertoires.",
    "Phage-derived virus-like particles used purely as a scaffold or carrier in "
    "a vaccine or a nanomaterial, where the phage is not studied.",
    "Lambda red recombineering or M13 used as a routine cloning or "
    "nanotechnology tool in a project about something else.",
    "Eukaryotic virology: influenza, SARS-CoV-2, HIV or herpesvirus replication "
    "and immune evasion in human or animal cells.",
    "Clinical immunology, cancer biology or human genetics with no bacterial or "
    "phage component.",
]

DEFAULT_MODELS = [
    "allenai/specter2_base",            # the model the design note names
    "sentence-transformers/allenai-specter",  # SPECTER v1, packaged for ST
]


def load(model_name: str | None = None):
    from sentence_transformers import SentenceTransformer
    names = [model_name] if model_name else DEFAULT_MODELS
    last = None
    for n in names:
        try:
            return SentenceTransformer(n), n
        except Exception as e:  # noqa: BLE001 - we want the next candidate
            last = e
            print(f"  could not load {n}: {type(e).__name__}: {e}")
    raise SystemExit(f"no embedding model could be loaded: {last}")


def score_texts(texts: list[str], model_name: str | None = None,
                batch_size: int = 8) -> tuple[list[float], str]:
    """margin = max cos(text, WANT) - max cos(text, NOT_WANT), in [-2, 2]."""
    import numpy as np
    model, used = load(model_name)
    anchors = model.encode(WANT + NOT_WANT, normalize_embeddings=True,
                           batch_size=batch_size, show_progress_bar=False)
    out: list[float] = []
    n = len(texts)
    for i in range(0, n, batch_size):
        chunk = model.encode(texts[i:i + batch_size], normalize_embeddings=True,
                             batch_size=batch_size, show_progress_bar=False)
        sims = np.asarray(chunk) @ np.asarray(anchors).T
        want = sims[:, :len(WANT)].max(axis=1)
        nope = sims[:, len(WANT):].max(axis=1)
        out += (want - nope).tolist()
        print(f"  embedded {min(i + batch_size, n)}/{n}", flush=True)
    return out, used


def main() -> int:
    import argparse
    import sqlite3
    import sys
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=os.environ.get("OPENFACULTY_EMBED_MODEL"))
    ap.add_argument("--labels", default=str(HERE / "labels.jsonl"))
    ap.add_argument("--out", default=str(HERE / "scores.jsonl"))
    a = ap.parse_args()

    want = [json.loads(l)["project_num"] for l in Path(a.labels).read_text().splitlines() if l.strip()]
    # RESUMABLE, and not as a convenience: embedding 133 abstracts on this CPU
    # takes ~8 minutes, and the first run was launched while labelling was
    # still in flight, so it covered 94 of them. A "w" open would have silently
    # thrown away the expensive half and reported a verdict on a subset.
    out_path = Path(a.out)
    done: dict[str, dict] = {}
    if out_path.exists():
        for line in out_path.read_text().splitlines():
            if line.strip():
                d = json.loads(line)
                done[d["project_num"]] = d
    want = [pn for pn in want if pn not in done]
    db = Path(os.environ.get("OPENFACULTY_DB", Path.home() / ".openfaculty" / "openfaculty.db"))
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    rows = []
    for pn in want:
        r = conn.execute("select project_num,title,abstract from grant_leads where project_num=?",
                         (pn,)).fetchone()
        if r:
            rows.append(dict(r))
    print(f"{len(rows)} abstracts to embed", file=sys.stderr)
    texts = [f"{r['title']}{chr(10)}{(r['abstract'] or '')[:4000]}" for r in rows]
    scores, used = score_texts(texts, a.model) if rows else ([], a.model or "cached")
    with open(a.out, "w") as fh:
        for d in done.values():
            fh.write(json.dumps(d) + "\n")
        for r, s in zip(rows, scores):
            fh.write(json.dumps({"project_num": r["project_num"], "margin": s,
                                 "model": used}) + "\n")
    print(f"wrote {a.out} using {used} ({len(done)} reused, {len(rows)} new)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
