#!/usr/bin/env python3
"""
honest.py - is the challenger's 0.025 AUROC lead real, or is it n=133 noise?

WHY THIS FILE EXISTS
--------------------
`compare.py` reported challenger 0.876 vs incumbent 0.851 AUROC and F1 0.821
vs 0.754, and would have let that ship. Both numbers are inflated and the
margin is small:

  1. The challenger's threshold was chosen ON the test labels. The incumbent's
     was not chosen at all -- it is `tier >= 3`, fixed in shipped code. So the
     F1 comparison comes from two different procedures and the challenger's is
     the one with a free parameter fitted to the answers.
  2. n=133 with 50 positives. A 0.025 AUROC gap on that sample is a few
     abstracts changing places.

So this does two things the first pass did not:

  * NESTED CROSS-VALIDATION of the threshold: pick it on the training folds,
    score it on the held-out fold, so the challenger's number is earned the way
    a user would experience it rather than fitted to the test set.
  * A PAIRED BOOTSTRAP over the abstracts: resample the SAME abstracts for both
    scorers 2000 times and ask how often the challenger's AUROC actually leads.
    Paired, because the two scorers see identical data and the question is
    about their difference, not their absolute values.

The output is the fraction of resamples in which the challenger wins. If that
is not comfortably above 0.95, the correct statement is "no measured
difference", and under this standard no measured difference means it does not
ship, because the challenger costs 5.8 GB and the incumbent costs nothing.
"""
from __future__ import annotations

import json
import os
import random
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from compare import auroc, prf  # noqa: E402


def rows() -> list[dict]:
    labels = {d["project_num"]: d for d in
              (json.loads(l) for l in (HERE / "labels.jsonl").read_text().splitlines() if l.strip())}
    scores = {d["project_num"]: d["margin"] for d in
              (json.loads(l) for l in (HERE / "scores.jsonl").read_text().splitlines() if l.strip())}
    from openfaculty.grants import relevance
    db = Path(os.environ.get("OPENFACULTY_DB", Path.home() / ".openfaculty" / "openfaculty.db"))
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    out = []
    for pn, lab in labels.items():
        if pn not in scores:
            continue
        r = conn.execute("select title,abstract,dept_type from grant_leads where project_num=?",
                         (pn,)).fetchone()
        if not r:
            continue
        out.append({
            "pn": pn,
            "truth": bool(lab["subject"]) and not bool(lab.get("tool_only")),
            "tier": relevance(r["title"], r["dept_type"] or "", r["abstract"] or ""),
            "margin": scores[pn],
        })
    return out


def best_threshold(train: list[dict]) -> float:
    best = (-1.0, 0.0)
    for cand in sorted({r["margin"] for r in train}):
        tp = sum(1 for r in train if r["margin"] >= cand and r["truth"])
        fp = sum(1 for r in train if r["margin"] >= cand and not r["truth"])
        fn = sum(1 for r in train if r["margin"] < cand and r["truth"])
        f = prf(tp, fp, fn)[2]
        if f > best[0]:
            best = (f, cand)
    return best[1]


def cv_f1(data: list[dict], k: int = 5, seed: int = 5) -> tuple[float, list[float]]:
    """Threshold fitted on k-1 folds, scored on the held-out fold."""
    d = list(data)
    random.Random(seed).shuffle(d)
    folds = [d[i::k] for i in range(k)]
    tp = fp = fn = 0
    per = []
    for i in range(k):
        test = folds[i]
        train = [r for j, f in enumerate(folds) if j != i for r in f]
        t = best_threshold(train)
        a = sum(1 for r in test if r["margin"] >= t and r["truth"])
        b = sum(1 for r in test if r["margin"] >= t and not r["truth"])
        c = sum(1 for r in test if r["margin"] < t and r["truth"])
        tp += a
        fp += b
        fn += c
        per.append(prf(a, b, c)[2])
    return prf(tp, fp, fn)[2], per


def main() -> int:
    data = rows()
    n = len(data)
    pos = sum(1 for r in data if r["truth"])
    print(f"\n  {n} abstracts, {pos} phage-biology by the independent labels\n")

    inc_f1 = prf(
        sum(1 for r in data if r["tier"] >= 3 and r["truth"]),
        sum(1 for r in data if r["tier"] >= 3 and not r["truth"]),
        sum(1 for r in data if r["tier"] < 3 and r["truth"]))[2]
    inc_auc = auroc([float(r["tier"]) for r in data], [r["truth"] for r in data])

    print("  1. THE CHALLENGER'S F1, WITH THE THRESHOLD NO LONGER FITTED TO THE TEST SET")
    cv, per = cv_f1(data)
    print(f"     5-fold cross-validated F1 {cv:.3f}   (folds: "
          + ", ".join(f"{x:.2f}" for x in per) + ")")
    print(f"     optimistic, threshold fitted on the test set: see compare.py")
    print(f"     incumbent, no fitting at all:                 {inc_f1:.3f}")
    print(f"     -> {'challenger' if cv > inc_f1 else 'INCUMBENT'} on a fair F1\n")

    print("  2. IS THE AUROC LEAD REAL? paired bootstrap, 2000 resamples of the SAME abstracts")
    rng = random.Random(17)
    wins = 0
    diffs = []
    trials = 2000
    skipped = 0
    for _ in range(trials):
        s = [data[rng.randrange(n)] for _ in range(n)]
        ys = [r["truth"] for r in s]
        if not any(ys) or all(ys):
            skipped += 1
            continue
        a1 = auroc([float(r["tier"]) for r in s], ys)
        a2 = auroc([r["margin"] for r in s], ys)
        diffs.append(a2 - a1)
        wins += a2 > a1
    diffs.sort()
    lo = diffs[int(0.025 * len(diffs))]
    hi = diffs[int(0.975 * len(diffs))]
    frac = wins / len(diffs)
    print(f"     incumbent AUROC {inc_auc:.3f}   challenger AUROC "
          f"{auroc([r['margin'] for r in data], [r['truth'] for r in data]):.3f}")
    print(f"     challenger leads in {frac:.1%} of resamples")
    print(f"     95% interval on the DIFFERENCE: [{lo:+.3f}, {hi:+.3f}]"
          f"  {'(contains 0 -- no measured difference)' if lo <= 0 <= hi else '(excludes 0)'}\n")

    decisive = frac > 0.95 and lo > 0 and cv > inc_f1
    print("  VERDICT")
    if decisive:
        print("     SHIPS. The lead survives cross-validation and the paired bootstrap.\n")
    else:
        print("     DOES NOT SHIP. The challenger's apparent lead does not survive honest")
        print("     measurement, and the standard's refusal is explicit: a semantic layer that")
        print("     does not beat the layer it replaces is not an upgrade. It costs 5.8 GB")
        print("     installed against the incumbent's zero dependencies, so a lead this")
        print("     small is not worth the install even if it is real.\n")
    return 0 if decisive else 1


if __name__ == "__main__":
    raise SystemExit(main())
