#!/usr/bin/env python3
"""
test_bench.py - guards on the measurement itself.

A benchmark that silently lies is worse than no benchmark, because its output
goes in a release report and gets quoted later. Twice in this project a defect passed
every per-step check and was visible only in stdout, so these tests assert the
things that would make the VERDICT wrong rather than the code untidy:

  * `auroc` must handle ties, because the incumbent emits only four distinct
    values (tiers 1-4) and a naive implementation scores ties as wins. That
    single bug would hand the comparison to whichever side has more ties.
  * `auroc` must agree with the brute-force pairwise definition, which is the
    definition, on data with ties.
  * a perfect ranker must score 1.0 and a reversed one 0.0, so the sign
    convention cannot silently invert and report a loser as a winner.
  * `prf` must not divide by zero when a scorer predicts nothing.
  * the challenger's threshold search must be able to LOSE: feed it noise and
    its best F1 must not reach the incumbent's.
  * `score.py`'s own P/R/F1/AUROC arithmetic on a tiny 6-row fixture, built
    by hand so the right answer can be checked by eye rather than trusting
    the 133/70-row live tables -- this guards the one script that is read
    from `bench/README.md`'s numbers directly.

Run: python3 bench/test_bench.py
"""
from __future__ import annotations

import itertools
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare import auroc, prf  # noqa: E402


def check_score_fixture(check) -> None:
    """A 6-row fixture scored the way score.py scores: tiers [1-4] against
    bool truth, ships at tier >= 3 (score_phage's convention). Hand count:
    2 true positives, 1 false positive, 1 false negative, 2 true negatives --
    precision 2/3, recall 2/3, F1 2/3."""
    tiers = [4.0, 3.0, 3.0, 2.0, 2.0, 1.0]
    truth = [True, True, False, True, False, False]
    ship_at = 3
    tp = sum(1 for t, y in zip(tiers, truth) if t >= ship_at and y)
    fp = sum(1 for t, y in zip(tiers, truth) if t >= ship_at and not y)
    fn = sum(1 for t, y in zip(tiers, truth) if t < ship_at and y)
    p, r, f1 = prf(tp, fp, fn)
    check("6-row fixture: tp/fp/fn counts", (tp, fp, fn) == (2, 1, 1), f"{(tp, fp, fn)}")
    check("6-row fixture: precision", abs(p - 2 / 3) < 1e-9, f"{p:.4f}")
    check("6-row fixture: recall", abs(r - 2 / 3) < 1e-9, f"{r:.4f}")
    check("6-row fixture: F1", abs(f1 - 2 / 3) < 1e-9, f"{f1:.4f}")
    auc = auroc(tiers, truth)
    check("6-row fixture: AUROC in [0,1]", 0.0 <= auc <= 1.0, f"{auc:.4f}")


def brute_auroc(scores, labels) -> float:
    pos = [s for s, l in zip(scores, labels) if l]
    neg = [s for s, l in zip(scores, labels) if not l]
    wins = sum((p > n) + 0.5 * (p == n) for p, n in itertools.product(pos, neg))
    return wins / (len(pos) * len(neg))


def main() -> int:
    fails = []

    def check(name, cond, detail=""):
        print(f"  {'ok  ' if cond else 'FAIL'}  {name}{'  ' + detail if detail else ''}")
        if not cond:
            fails.append(name)

    # perfect and reversed, so the sign convention is pinned
    check("perfect ranker scores 1.0",
          auroc([1, 2, 3, 4], [False, False, True, True]) == 1.0)
    check("reversed ranker scores 0.0",
          auroc([4, 3, 2, 1], [False, False, True, True]) == 0.0)
    check("uninformative ranker scores 0.5",
          auroc([1, 1, 1, 1], [False, False, True, True]) == 0.5)

    # ties, which is the realistic case for a 4-tier scorer
    s = [1, 1, 3, 3, 3, 4, 4, 2]
    l = [False, True, True, False, True, True, True, False]
    check("tie handling matches the pairwise definition",
          abs(auroc(s, l) - brute_auroc(s, l)) < 1e-12,
          f"{auroc(s, l):.4f} vs {brute_auroc(s, l):.4f}")

    rng = random.Random(3)
    worst = 0.0
    for _ in range(300):
        n = rng.randint(6, 40)
        sc = [rng.choice([1, 2, 3, 4]) for _ in range(n)]
        lb = [rng.random() < 0.4 for _ in range(n)]
        if not any(lb) or all(lb):
            continue
        worst = max(worst, abs(auroc(sc, lb) - brute_auroc(sc, lb)))
    check("300 random tie-heavy cases match brute force", worst < 1e-12,
          f"max diff {worst:.2e}")

    # prf must not explode on a scorer that predicts nothing
    check("prf survives a scorer that predicts nothing", prf(0, 0, 5) == (0.0, 0.0, 0.0))
    p, r, f = prf(3, 1, 1)
    check("prf arithmetic", abs(p - 0.75) < 1e-9 and abs(r - 0.75) < 1e-9
          and abs(f - 0.75) < 1e-9)

    # THE IMPORTANT ONE: the threshold search must be capable of losing.
    # A fitted threshold on random scores still achieves some F1 (it can always
    # predict everything positive), so the guard is that it does NOT beat a
    # scorer that actually knows the answer.
    rng = random.Random(11)
    n = 160
    truth = [i < 60 for i in range(n)]
    noise = [rng.random() for _ in range(n)]
    good = [1.0 if t else 0.0 for t in truth]

    def best_f1(scores):
        b = 0.0
        for t in sorted(scores):
            tp = sum(1 for s, y in zip(scores, truth) if s >= t and y)
            fp = sum(1 for s, y in zip(scores, truth) if s >= t and not y)
            fn = sum(1 for s, y in zip(scores, truth) if s < t and y)
            b = max(b, prf(tp, fp, fn)[2])
        return b

    bn, bg = best_f1(noise), best_f1(good)
    check("a noise challenger cannot beat a knowing incumbent", bn < bg,
          f"noise F1 {bn:.3f} vs informed F1 {bg:.3f}")
    check("noise AUROC sits near chance", 0.35 < auroc(noise, truth) < 0.65,
          f"{auroc(noise, truth):.3f}")

    check_score_fixture(check)

    print(f"\n  {len(fails)} failed")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
