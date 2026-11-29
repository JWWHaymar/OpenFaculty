#!/usr/bin/env python3
"""
compare.py - does the embedding layer beat the hand-written one, or not?

THE QUESTION, STATED SO IT CAN BE LOST
--------------------------------------
Both scorers answer the same binary: is bacteriophage biology the SUBJECT of
this grant? `concepts.py` answers it as tier >= 3. `bench/semantic.py` answers
it as margin >= t for some threshold t. The labels in labels.jsonl were written
by a third party that saw neither.

WHY THE COMPARISON IS DELIBERATELY UNFAIR IN THE CHALLENGER'S FAVOUR
--------------------------------------------------------------------
The incumbent is FIXED: tier >= 3, no tuning, the code that ships today. The
challenger gets to pick the single best threshold ON THE TEST SET -- an
advantage the incumbent does not have and which inflates its score. That is
intentional. If the challenger cannot win even with its threshold fitted to the
answers, the honest conclusion is not "needs more tuning"; it is that it loses.
The optimistic bound is reported as such, alongside the AUROC, which is
threshold-free and so is the number to quote.

A tie is a LOSS, because the challenger costs ~2 GB of PyTorch and a 440 MB
model against the incumbent's zero dependencies. The win has to pay for that.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_jsonl(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]


def prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    return prec, rec, f1


def auroc(scores: list[float], labels: list[bool]) -> float:
    """Rank-based AUROC with tie correction; no sklearn, no dependency."""
    pairs = sorted(zip(scores, labels))
    ranks: list[float] = [0.0] * len(pairs)
    i = 0
    while i < len(pairs):
        j = i
        while j + 1 < len(pairs) and pairs[j + 1][0] == pairs[i][0]:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[k] = avg
        i = j + 1
    pos = sum(1 for _, l in pairs if l)
    neg = len(pairs) - pos
    if not pos or not neg:
        return float("nan")
    rsum = sum(r for r, (_, l) in zip(ranks, pairs) if l)
    return (rsum - pos * (pos + 1) / 2) / (pos * neg)


def main() -> int:
    labels = {d["project_num"]: d for d in load_jsonl(HERE / "labels.jsonl")}
    spath = HERE / "scores.jsonl"
    scores = {d["project_num"]: d["margin"] for d in load_jsonl(spath)} if spath.exists() else {}

    sys.path.insert(0, str(HERE.parent))
    from openfaculty.grants import relevance
    import os
    import sqlite3
    db = Path(os.environ.get("OPENFACULTY_DB", Path.home() / ".openfaculty" / "openfaculty.db"))
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row

    rows = []
    for pn, lab in labels.items():
        r = conn.execute("select title,abstract,dept_type,pi_name from grant_leads"
                         " where project_num=?", (pn,)).fetchone()
        if not r:
            continue
        rows.append({
            "pn": pn, "pi": r["pi_name"], "title": r["title"],
            "truth": bool(lab["subject"]) and not bool(lab.get("tool_only")),
            "quote": lab.get("quote", ""),
            "tier": relevance(r["title"], r["dept_type"] or "", r["abstract"] or ""),
            "margin": scores.get(pn),
        })

    n = len(rows)
    pos = sum(1 for r in rows if r["truth"])
    print(f"\n  LABELLED SET: {n} grant abstracts, {pos} phage-biology, {n - pos} not")
    print(f"  (stratified 40 per incumbent tier; labels from openai/gpt-oss-120b,"
          f" which saw neither scorer)\n")

    # ── INCUMBENT, exactly as it ships ──────────────────────────────────────
    tp = sum(1 for r in rows if r["tier"] >= 3 and r["truth"])
    fp = sum(1 for r in rows if r["tier"] >= 3 and not r["truth"])
    fn = sum(1 for r in rows if r["tier"] < 3 and r["truth"])
    tn = n - tp - fp - fn
    p, rc, f1 = prf(tp, fp, fn)
    print(f"  INCUMBENT  concepts.py, tier >= 3, UNTUNED")
    print(f"    precision {p:.3f}  recall {rc:.3f}  F1 {f1:.3f}"
          f"  (tp {tp} fp {fp} fn {fn} tn {tn})")
    a_inc = auroc([float(r["tier"]) for r in rows], [r["truth"] for r in rows])
    print(f"    AUROC {a_inc:.3f}  (on the 1-4 tier as a ranking)")

    if not scores:
        print("\n  CHALLENGER not scored yet: run bench/semantic.py first.\n")
        return 2

    have = [r for r in rows if r["margin"] is not None]
    print(f"\n  CHALLENGER  SPECTER embeddings, margin, threshold FITTED ON THESE LABELS")
    a_sem = auroc([r["margin"] for r in have], [r["truth"] for r in have])
    best = None
    for r0 in sorted(have, key=lambda x: x["margin"]):
        t = r0["margin"]
        tp2 = sum(1 for r in have if r["margin"] >= t and r["truth"])
        fp2 = sum(1 for r in have if r["margin"] >= t and not r["truth"])
        fn2 = sum(1 for r in have if r["margin"] < t and r["truth"])
        _, _, f = prf(tp2, fp2, fn2)
        if best is None or f > best[0]:
            best = (f, t, tp2, fp2, fn2)
    f1s, t, tp2, fp2, fn2 = best
    p2, rc2, _ = prf(tp2, fp2, fn2)
    print(f"    precision {p2:.3f}  recall {rc2:.3f}  F1 {f1s:.3f}"
          f"  (tp {tp2} fp {fp2} fn {fn2} tn {len(have) - tp2 - fp2 - fn2})")
    print(f"    AUROC {a_sem:.3f}   best threshold {t:+.4f} (fitted on the test set)")

    print(f"\n  VERDICT")
    print(f"    F1    incumbent {f1:.3f}  vs  challenger {f1s:.3f} (optimistic)"
          f"   -> {'challenger' if f1s > f1 else 'INCUMBENT'}")
    print(f"    AUROC incumbent {a_inc:.3f}  vs  challenger {a_sem:.3f}"
          f"   -> {'challenger' if a_sem > a_inc else 'INCUMBENT'}")
    wins = f1s > f1 and a_sem > a_inc
    print(f"\n    {'SHIPS' if wins else 'DOES NOT SHIP'}: the release standard requires the semantic layer"
          f" to BEAT the\n    layer it replaces, and a tie loses because it costs ~2GB of"
          f" PyTorch.\n")

    # ── WHERE THE INCUMBENT IS WRONG, with the labeller's own quote ─────────
    wrong = [r for r in rows if (r["tier"] >= 3) != r["truth"]]
    print(f"  THE INCUMBENT'S {len(wrong)} DISAGREEMENTS WITH THE LABELS"
          f" (its own errors, quotable):")
    for r in wrong[:12]:
        kind = "FALSE POSITIVE" if r["tier"] >= 3 else "MISSED"
        print(f"    [{kind}] tier {r['tier']}  {r['title'][:66]}")
        if r["quote"]:
            print(f"        label quoted: \"{r['quote'][:110]}\"")
    if len(wrong) > 12:
        print(f"    ... and {len(wrong) - 12} more")
    print()
    return 0 if scores else 2


if __name__ == "__main__":
    raise SystemExit(main())
